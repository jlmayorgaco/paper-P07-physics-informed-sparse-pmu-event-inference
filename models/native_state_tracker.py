"""Observation-conditioned native DAE state tracker for development diagnostics.

This is a conditional continuous-state observer, not the seven-class event
reader. Accepted electrical modes/inputs are explicit controls. It retains
physical state through their clearance and carries the fitted colored PMU
noise as latent state. Linearized input evidence is exact only conditional on
the saved local affine models, not for the nonlinear switched DAE globally.
"""
from __future__ import annotations

from collections import deque
from pathlib import Path
from time import perf_counter

import numpy as np
from scipy.linalg import block_diag

from models.dynamic_gaussian import (StreamingGaussianFilter, compare_input_bank,
                                     compare_removal_bank)


class NativeStateTracker:
    def __init__(self, plant, noise_fit, current_center, *,
                 initial_variance=1e-10, physical_process_variance=0.,
                 model_observation_variance=0., assimilate=True, window=48):
        self.plant = plant
        if isinstance(noise_fit, (str, Path)):
            with np.load(noise_fit, allow_pickle=False) as fit:
                self.noise = {key: fit[key] for key in fit.files}
        else:
            self.noise = dict(noise_fit)
        self.center = np.asarray(current_center, float)
        self.scale = np.asarray(self.noise["scale"], float)
        self.np = len(plant.state())
        self.nn = self.noise["F"].shape[0]
        self.n = self.np+self.nn
        self.inputs = []
        if self.center.shape != (8,) or self.scale.shape != (32,):
            raise ValueError("eight current centers and 32 feature scales required")
        if min(initial_variance, physical_process_variance, model_observation_variance) < 0:
            raise ValueError("covariance parameters must be nonnegative")
        if initial_variance == 0:
            raise ValueError("initial variance must be positive")
        self.base_current = np.abs(plant._base_i).copy()
        self.R = self.noise["R"]+np.eye(32)*model_observation_variance
        self.Q = block_diag(np.eye(self.np)*physical_process_variance, self.noise["Q"])
        self.filter = StreamingGaussianFilter(
            np.r_[plant.state(), np.zeros(self.nn)],
            block_diag(np.eye(self.np)*initial_variance, self.noise["P"]))
        self.assimilate = bool(assimilate)
        self.rows = deque(maxlen=int(window))
        self.index = -1
        self.previous_linearization = None
        self.timings = []
        self.pending_electrical = []
        self.pending_after_observation = []

    def queue_electrical(self, code, site, active=True, amplitude=0., *,
                         after_observation=False):
        """Apply a mode change at the next report, after the preceding interval.

        The caller supplies an accepted mode; this is not event inference.
        The differential state and its posterior survive the algebraic jump.
        """
        target = self.pending_after_observation if after_observation else self.pending_electrical
        target.append((int(code), site, bool(active), float(amplitude)))

    def _input_maps(self, lin):
        B = np.zeros((self.np, len(self.inputs)))
        D = np.zeros((32, len(self.inputs)))
        buses = {int(b): j for j, b in enumerate(self.plant.system.GENROU.bus.v)}
        pmus = {b: j for j, b in enumerate((2, 5, 6, 10, 19, 22, 29, 39))}
        for j, item in enumerate(self.inputs):
            if item["code"] == 3 and "Gamma" in lin:
                B[:, j] = lin["Gamma"][:, buses[item["site"]]]*item["unit"]
            elif item["code"] == 7:
                channel = 4*pmus[item["site"]]
                D[channel, j] = .015/self.scale[channel]
                D[channel+2, j] = 25./self.scale[channel+2]
        return B, D

    def _sync_native_input(self):
        force = np.zeros(len(self.plant.system.GENROU.bus.v))
        buses = {int(b): j for j, b in enumerate(self.plant.system.GENROU.bus.v)}
        for j, item in enumerate(self.inputs):
            if item["code"] == 3:
                force[buses[item["site"]]] += item["unit"]*self.filter.mean[self.np+self.nn+j]
        self.plant.set_torque(force)

    def _observation(self, report, predicted):
        raw = np.asarray(report, float)
        if raw.shape != (8, 5):
            raise ValueError("a report must have shape (8,5)")
        values = raw[:, :4].copy()
        values[:, 2] -= self.center+self.base_current
        y = values.reshape(32)/self.scale
        # Select the nearest phase branch to the causal predicted observation.
        for channel, period in ((1, 2*np.pi), (3, 360.)):
            fields = np.arange(channel, 32, 4)
            residual = (y[fields]-predicted[fields])*self.scale[fields]
            y[fields] = predicted[fields]+((residual+period/2)%period-period/2)/self.scale[fields]
        mask = np.repeat(raw[:, 4] > .5, 4) & self.plant.measurement_mask()
        mask &= np.isfinite(y)
        return y, mask

    def step(self, report):
        """Assimilate one current report; no future reports or labels accepted."""
        start = perf_counter()
        self.index += 1
        oldmean = self.filter.mean.copy()
        if self.index:
            lin = self.previous_linearization
            F = block_diag(lin["F"], self.noise["F"], np.eye(len(self.inputs)))
            B, _ = self._input_maps(lin)
            F[:self.np, self.np+self.nn:] = B
            if self.inputs:
                self._sync_native_input()
            self.plant.advance(self.plant.dt)
            predicted_mean = np.r_[self.plant.state(),
                                    self.noise["F"]@oldmean[self.np:self.np+self.nn],
                                    oldmean[self.np+self.nn:]]
            c = predicted_mean-F@oldmean
            self.filter.predict(F, self.Q, c)
        else:
            F, c = None, None
        for code, site, active, amplitude in self.pending_electrical:
            self.plant.apply_electrical(code, site, active=active, amplitude=amplitude)
        if self.pending_electrical:
            self.plant.set_state(self.filter.mean[:self.np])
            self.pending_electrical.clear()
        observation_model = getattr(self.plant, "observation_model", self.plant.linearize)
        lin = observation_model() if self.assimilate else self.plant.linearize()
        _, D = self._input_maps(lin)
        H = np.column_stack((lin["H"], self.noise["H"], D))
        predicted_observation = (lin["physical_mean"]
                                 + self.noise["H"]@self.filter.mean[self.np:self.np+self.nn]
                                 + D@self.filter.mean[self.np+self.nn:])
        d = predicted_observation-H@self.filter.mean
        y, mask = self._observation(report, predicted_observation)
        prior_mean, prior_cov = self.filter.mean.copy(), self.filter.covariance.copy()
        log_before = self.filter.log_evidence
        if self.assimilate:
            innovation, S, nis = self.filter.update(y, H, self.R, mask, d)
            if self.inputs:
                self._sync_native_input()
            self.plant.set_state(self.filter.mean[:self.np])
        else:
            fields = np.flatnonzero(mask)
            innovation = y[fields]-predicted_observation[fields]
            S = H[fields]@prior_cov@H[fields].T+self.R[np.ix_(fields, fields)]
            nis = float(innovation@np.linalg.solve(S, innovation)) if len(fields) else np.nan
        row = dict(index=self.index, F=F, c=c, Q=self.Q, H=H, d=d, Y=y,
                   mask=mask, R=self.R, prior_mean=prior_mean, prior_cov=prior_cov,
                   Gamma=lin.get("Gamma"), nis=float(nis), observed=int(mask.sum()),
                   log_evidence=self.filter.log_evidence-log_before,
                   state=self.filter.mean[:self.np].copy())
        self.rows.append(row)
        # Some reporters sample a switching instant before applying its timed
        # action. Preserve that explicit measurement convention: the current
        # likelihood uses the old mode and the outgoing transition the new one.
        for code, site, active, amplitude in self.pending_after_observation:
            self.plant.apply_electrical(code, site, active=active, amplitude=amplitude)
        if self.pending_after_observation:
            self.plant.set_state(self.filter.mean[:self.np])
            self.pending_after_observation.clear()
        # The local tangent for the next transition is evaluated at the
        # corrected state. The current observation tangent remains immutable.
        self.previous_linearization = self.plant.linearize() if self.assimilate else lin
        row["Gamma"] = self.previous_linearization["Gamma"].copy()
        elapsed = perf_counter()-start
        self.timings.append(elapsed)
        row["compute_seconds"] = elapsed
        return row

    def compare_births(self, onset_indices, *, amplitude_mean=1., amplitude_variance=.09,
                       torque_unit=.1, include_bias=True):
        """Compare independent T/bias births over this common causal window.

        An onset at report k acts on the transition k->k+1 for torque,
        and directly on report k for instrument bias. All alternatives use
        the same arrival distribution, selected channels and normalized density.
        """
        rows = list(self.rows)
        if not rows:
            raise RuntimeError("no reports have been processed")
        indices = [int(x) for x in onset_indices]
        if any(x < rows[0]["index"] or x > rows[-1]["index"] for x in indices):
            raise ValueError("onset candidates must lie inside the saved window")
        labels = [(3, bus, onset) for onset in indices for bus in self.plant.system.GENROU.bus.v]
        if include_bias:
            labels += [(7, pmu, onset) for onset in indices for pmu in (2, 5, 6, 10, 19, 22, 29, 39)]
        T, K = len(rows), len(labels)
        B = np.zeros((T-1, self.n, K))
        D = np.zeros((T, 32, K))
        generator = {int(b): j for j, b in enumerate(self.plant.system.GENROU.bus.v)}
        pmus = {b: j for j, b in enumerate((2, 5, 6, 10, 19, 22, 29, 39))}
        for k, (code, site, onset) in enumerate(labels):
            for t, row in enumerate(rows):
                if row["index"] < onset:
                    continue
                if code == 3 and t < T-1:
                    B[t, :self.np, k] = row["Gamma"][:, generator[int(site)]]*torque_unit
                elif code == 7:
                    j = pmus[int(site)]
                    D[t, 4*j, k] = .015/self.scale[4*j]
                    D[t, 4*j+2, k] = 25./self.scale[4*j+2]
        args = dict(F=np.asarray([r["F"] for r in rows[1:]]).reshape(T-1, self.n, self.n),
                    H=np.asarray([r["H"] for r in rows]), Q=self.Q, R=self.R,
                    Y=np.asarray([r["Y"] for r in rows]),
                    observed_mask=np.asarray([r["mask"] for r in rows]),
                    arrival_mean=rows[0]["prior_mean"], arrival_covariance=rows[0]["prior_cov"],
                    transition_offset=np.asarray([r["c"] for r in rows[1:]]).reshape(T-1, self.n),
                    observation_offset=np.asarray([r["d"] for r in rows]),
                    transition_amplitudes=B, observation_amplitudes=D,
                    amplitude_means=amplitude_mean, amplitude_variances=amplitude_variance,
                    positive_amplitude=True)
        return labels, compare_input_bank(**args)

    def commit_birth(self, label, comparison, candidate_index, *, torque_unit=.1):
        """Carry a selected branch's state/amplitude moments into future reports.

        Selection is the caller's explicit decision. This method does not
        claim globally optimal hypothesis pruning or set an alarm threshold.
        """
        k = int(candidate_index)
        code, site, onset = map(int, label)
        if code not in (3, 7):
            raise ValueError("only torque and instrument-bias inputs are supported")
        state_mean, state_cov = comparison.posterior_state(k)
        if state_mean.shape != self.filter.mean.shape:
            raise ValueError("comparison state dimensions differ from the current epoch")
        amp, var = comparison.amplitude_means[k], comparison.amplitude_variances[k]
        cross = comparison.final_sensitivities[:, k]*var
        covariance = np.block([[state_cov, cross[:, None]], [cross[None, :], np.array([[var]])]])
        self.filter = StreamingGaussianFilter(np.r_[state_mean, amp], covariance)
        self.inputs.append(dict(code=code, site=site, onset=onset, unit=float(torque_unit)))
        self.n += 1
        self.Q = block_diag(self.Q, np.zeros((1, 1)))
        self._sync_native_input()
        self.plant.set_state(self.filter.mean[:self.np])
        self.rows.clear()
        self.previous_linearization = self.plant.linearize()

    def compare_ends(self, input_index, end_indices):
        """Compare ends of the same correlated amplitude against continuation."""
        j = int(input_index)
        if not 0 <= j < len(self.inputs):
            raise IndexError("active input index out of range")
        rows = list(self.rows)
        if not rows:
            raise RuntimeError("no reports in the current state epoch")
        target = self.np+self.nn+j
        order = np.r_[np.delete(np.arange(self.n), target), target]
        inverse = np.argsort(order)
        lookup = {row["index"]: t for t, row in enumerate(rows)}
        endpoints = [lookup[int(k)] for k in end_indices]
        T = len(rows)
        F = np.asarray([r["F"] for r in rows[1:]]).reshape(T-1, self.n, self.n)
        H = np.asarray([r["H"] for r in rows])
        c = np.asarray([r["c"] for r in rows[1:]]).reshape(T-1, self.n)
        comparison = compare_removal_bank(
            F[:, order][:, :, order], H[:, :, order], self.Q[np.ix_(order, order)], self.R,
            np.asarray([r["Y"] for r in rows]), np.asarray(endpoints),
            observed_mask=np.asarray([r["mask"] for r in rows]),
            arrival_mean=rows[0]["prior_mean"][order],
            arrival_covariance=rows[0]["prior_cov"][np.ix_(order, order)],
            transition_offset=c[:, order], observation_offset=np.asarray([r["d"] for r in rows]))
        return comparison, inverse

    def commit_end(self, input_index, comparison, candidate_index, inverse_order):
        """Drop ended input while preserving the posterior physical state."""
        j = int(input_index)
        mean, cov = comparison.posterior_augmented_state(int(candidate_index))
        order = np.asarray(inverse_order, int)
        mean, cov = mean[order], cov[np.ix_(order, order)]
        target = self.np+self.nn+j
        keep = np.delete(np.arange(self.n), target)
        self.filter = StreamingGaussianFilter(mean[keep], cov[np.ix_(keep, keep)])
        del self.inputs[j]
        self.n -= 1
        self.Q = self.Q[np.ix_(keep, keep)]
        self._sync_native_input()
        self.plant.set_state(self.filter.mean[:self.np])
        self.rows.clear()
        self.previous_linearization = self.plant.linearize()
