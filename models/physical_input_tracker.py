"""Batched joint state/input tracker for torque, PQ load and PMU corruption."""
from __future__ import annotations

import copy
from collections import deque

import numpy as np
from scipy.linalg import block_diag

from models.batched_native_tracker import BatchedNativeTracker
from models.dynamic_gaussian import StreamingGaussianFilter, _check_symmetric
from models.cached_gaussian import CachedGaussianFilter

PMUS = (2, 5, 6, 10, 19, 22, 29, 39)


class PhysicalInputTracker(BatchedNativeTracker):
    def __init__(self, *args, **kwargs):
        self.input_anchor_overrides = {}
        super().__init__(*args, **kwargs)
        self.filter = CachedGaussianFilter(self.filter.mean, self.filter.covariance)
        self.process_context = 'normal'
        self._physical_process_base = self.Q[:self.np, :self.np].copy()
        self._physical_context_covariances = {}
        for name, covariance in self.noise.get('physical_Q_contexts', {}).items():
            checked = _check_symmetric(covariance, f'physical Q/{name}')
            if checked.shape != (self.np, self.np):
                raise ValueError('physical process covariance must match native state dimension')
            self._physical_context_covariances[name] = checked.copy()
        if self._physical_context_covariances:
            self._install_process_context('normal')
        elif 'physical_Q' in self.noise:
            physical_Q = _check_symmetric(self.noise['physical_Q'], 'physical Q')
            if physical_Q.shape != (self.np, self.np):
                raise ValueError('physical process covariance must match native state dimension')
            self.Q[:self.np, :self.np] += physical_Q

    def _install_process_context(self, context):
        if not self._physical_context_covariances:
            return
        if context not in self._physical_context_covariances:
            raise ValueError(f'no TRAIN process covariance for known context {context}')
        # Rows/checkpoints may retain the preceding Q. Never mutate it in place
        # when an accepted electrical action changes the conditional noise law.
        self.Q = self.Q.copy()
        self.Q[:self.np, :self.np] = (self._physical_process_base
            +self._physical_context_covariances[context])
        self.process_context = context

    def _electrical_process_context(self, code, active):
        if int(code) in (1, 2):
            family = 'fault' if int(code) == 1 else 'line'
            self._install_process_context(family+('_active' if active else '_recovery'))

    def _apply_queued_electrical(self, queue, *, flush=True):
        if not queue:
            return False
        if flush:
            self.flush()
        for code, site, active, amplitude in queue:
            self.plant.apply_electrical(code, site, active=active, amplitude=amplitude)
            self._electrical_process_context(code, active)
        queue.clear()
        self._refresh_tangent()
        return True

    def _refresh_tangent(self):
        super()._refresh_tangent()
        self._native_amp_anchor = np.array([
            self.input_anchor_overrides.get((item['code'], item['site']),
                self.filter.mean[self.np+self.nn+j]) for j, item in enumerate(self.inputs)])

    def step(self, report, *, current_readout=None):
        if current_readout is not None:
            site, closed = current_readout
            with self.plant.current_readout(site, closed=closed):
                self._refresh_tangent()
                return self.step(report)
        incoming = self._batch_lin
        row = super().step(report)
        row["Gamma_load_in"] = None if self.index == 0 else incoming["Gamma_load"]
        row["D_load_current"] = getattr(self, '_last_physical_output_map', np.eye(32))@incoming["D_load"]
        row['B_torque_out'] = self._batch_lin.get('B_torque')
        return row

    def _measurement_model(self, lin, D):
        if self.noise.get('model_error_coordinates') != 'cartesian_current':
            self._last_physical_output_map = np.eye(32)
            return super()._measurement_model(lin, D)
        from models.phasor_observation import apply_complex_discrepancy
        sensor_count = int(self.noise['sensor_state_count'])
        sensor_H = self.noise['sensor_H']
        eta = self.filter.mean[self.np:self.np+self.nn]
        error = eta[sensor_count:]+self.noise['model_error_mean']
        physical_delta = lin['H']@(self.filter.mean[:self.np]-self.plant.state())
        instrument = np.zeros(32)
        native_load = self.plant.load_amplitudes()
        loads = {int(b): j for j, b in enumerate(self.plant.load_buses)}
        for j, item in enumerate(self.inputs):
            amp = self.filter.mean[self.np+self.nn+j]
            if item['code'] == 4:
                physical_delta += D[:, j]*(amp-native_load[loads[item['site']]])
            elif item['code'] == 7:
                instrument += D[:, j]*amp
        opened = np.array([not self.plant._current_readout.get(
            line, bool(self.plant.system.Line.u.v[line])) for line in self.plant._terminal_lines])
        predicted, Jphysical, Jerror = apply_complex_discrepancy(
            self.plant.measurement(), physical_delta, error, self.base_current, self.scale, opened)
        self._last_physical_output_map = Jphysical
        D_effective = D.copy()
        for j, item in enumerate(self.inputs):
            if item['code'] == 4:
                D_effective[:, j] = Jphysical@D[:, j]
        H = np.column_stack((Jphysical@lin['H'], sensor_H, Jerror, D_effective))
        predicted += sensor_H@eta[:sensor_count]+instrument
        return H, predicted

    def _input_maps(self, lin):
        B = np.zeros((self.np, len(self.inputs)))
        D = self.observation_input_map(lin)
        generators = {int(bus): j for j, bus in enumerate(self.plant.system.GENROU.bus.v)}
        loads = {int(bus): j for j, bus in enumerate(self.plant.load_buses)}
        for j, item in enumerate(self.inputs):
            if item["code"] == 3 and "Gamma" in lin:
                B[:, j] = lin["Gamma"][:, generators[item["site"]]]*item["unit"]
            elif item["code"] == 4:
                B[:, j] = lin["Gamma_load"][:, loads[item["site"]]]
        return B, D

    def observation_input_map(self, lin):
        """Direct output map for the active inputs; requires no flow operators.

        This is the observation-only counterpart of ``_input_maps``. In
        particular, an instantaneous closure likelihood can request D_load
        from ``observation_model`` without constructing Gamma_load.
        """
        D = np.zeros((32, len(self.inputs)))
        loads = {int(bus): j for j, bus in enumerate(self.plant.load_buses)}
        pmus = {bus: j for j, bus in enumerate(PMUS)}
        for j, item in enumerate(self.inputs):
            if item["code"] == 4:
                D[:, j] = lin["D_load"][:, loads[item["site"]]]
            elif item["code"] == 7:
                channel = 4*pmus[item["site"]]
                D[channel, j] = .015/self.scale[channel]
                D[channel+2, j] = 25./self.scale[channel+2]
        return D

    def _sync_native_input(self):
        torque = np.zeros(self.plant.system.GENROU.n)
        load = np.zeros(len(self.plant.load_buses))
        generators = {int(b): j for j, b in enumerate(self.plant.system.GENROU.bus.v)}
        loads = {int(b): j for j, b in enumerate(self.plant.load_buses)}
        for j, item in enumerate(self.inputs):
            amp = self.input_anchor_overrides.get((item['code'], item['site']),
                                                  self.filter.mean[self.np+self.nn+j])
            if item["code"] == 3:
                torque[generators[item["site"]]] += item["unit"]*amp
            elif item["code"] == 4:
                load[loads[item["site"]]] += amp
        self.plant.set_physical_inputs(torque, load, project=False)

    def _observation_offset(self, D):
        output = np.asarray(self.noise.get("observation_offset", np.zeros(32))).copy()
        loads = {int(b): j for j, b in enumerate(self.plant.load_buses)}
        native_load = self.plant.load_amplitudes()
        for j, item in enumerate(self.inputs):
            amp = self.filter.mean[self.np+self.nn+j]
            if item["code"] == 7:
                output += D[:, j]*amp
            elif item["code"] == 4:
                # Native mean already contains the held physical load. Include
                # only the Gaussian correction relative to that native anchor.
                output += D[:, j]*(amp-native_load[loads[item["site"]]])
        return output

    def commit_birth(self, label, comparison, candidate_index, *, torque_unit=.1):
        self.flush()
        k = int(candidate_index)
        code, site, onset = map(int, label)
        if code not in (3, 4, 7):
            raise ValueError("unknown continuous physical/instrument input")
        mean, covariance = comparison.posterior_state(k)
        amp, variance = comparison.amplitude_means[k], comparison.amplitude_variances[k]
        cross = comparison.final_sensitivities[:, k]*variance
        augmented = np.block([[covariance, cross[:, None]],
                              [cross[None, :], np.array([[variance]])]])
        old_log, old_count = self.filter.log_evidence, self.filter.report_count
        self.filter = CachedGaussianFilter(np.r_[mean, amp], augmented)
        self.filter.log_evidence = old_log+float(comparison.log_bayes_factors[k])
        self.filter.report_count = old_count
        self.inputs.append(dict(code=code, site=site, onset=onset, unit=torque_unit))
        self.n += 1
        self.Q = block_diag(self.Q, np.zeros((1, 1)))
        self.rows.clear()
        self._refresh_tangent()

    def apply_mode_now(self, code, site, *, active=True, amplitude=0.):
        """Apply an accepted discrete mode after the current sampled report."""
        self.flush()
        self.plant.apply_electrical(code, site, active=active, amplitude=amplitude)
        self._electrical_process_context(code, active)
        self._refresh_tangent()
        if self.rows:
            self.rows[-1]["Gamma"] = self._batch_lin["Gamma"].copy()

    def commit_end(self, *args, **kwargs):
        old_log, old_count = self.filter.log_evidence, self.filter.report_count
        comparison = args[1] if len(args) > 1 else kwargs['comparison']
        choice = args[2] if len(args) > 2 else kwargs['candidate_index']
        result = super().commit_end(*args, **kwargs)
        self.filter = CachedGaussianFilter(self.filter.mean, self.filter.covariance)
        self.filter.log_evidence = old_log+float(comparison.log_bayes_factors_vs_continuation[int(choice)])
        self.filter.report_count = old_count
        self._native_amp_anchor = self.filter.mean[self.np+self.nn:].copy()
        return result

    def snapshot(self):
        """Posterior checkpoint for short causal mode replay; no labels stored."""
        return dict(native=self.plant.snapshot(), mean=self.filter.mean.copy(),
                    covariance=self.filter.covariance.copy(), log_evidence=self.filter.log_evidence,
                    report_count=self.filter.report_count, index=self.index, n=self.n,
                    Q=self.Q.copy(), inputs=copy.deepcopy(self.inputs),
                    rows=copy.deepcopy(list(self.rows)), row_limit=self.rows.maxlen,
                    batch_count=self._batch_count, batch_lin=copy.deepcopy(self._batch_lin),
                    input_anchor_overrides=copy.deepcopy(self.input_anchor_overrides),
                    process_context=self.process_context,
                    native_amp_anchor=self._native_amp_anchor.copy())

    def restore(self, state):
        self.plant.restore(state["native"])
        self.filter = CachedGaussianFilter(state["mean"], state["covariance"])
        self.filter.log_evidence = state["log_evidence"]
        self.filter.report_count = state["report_count"]
        self.index, self.n = state["index"], state["n"]
        self.Q, self.inputs = state["Q"].copy(), copy.deepcopy(state["inputs"])
        self.process_context = state.get('process_context', 'normal')
        self.input_anchor_overrides = copy.deepcopy(state.get('input_anchor_overrides', {}))
        self.rows = deque(copy.deepcopy(state["rows"]), maxlen=state.get("row_limit", 48))
        self._batch_count = state["batch_count"]
        self._batch_lin = copy.deepcopy(state["batch_lin"])
        self._native_amp_anchor = state["native_amp_anchor"].copy()
        self.previous_linearization = self._batch_lin
        self.pending_electrical.clear(); self.pending_after_observation.clear()
