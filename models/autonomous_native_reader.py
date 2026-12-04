"""Causal seven-class prototype with native state and joint input inference.

This is a development reader. Discrete fault/line proposals are screened by a
short electrical window, then replayed through the same normalized predictive
Gaussian density as continuous-input alternatives. Pruning, local DAE
linearization, moment projection, and plug-in operating scale are explicit
approximations; this implementation is not a globally optimal nonlinear filter.
"""
from __future__ import annotations

from collections import OrderedDict
import copy
import gc
import hashlib
from pathlib import Path
import time

import numpy as np
from scipy.linalg import block_diag
from scipy.special import logsumexp

from models.sampled_native_model import SampledNativeModel
from models.operating_point import estimate_load_scale, load_operating_point_bank
from models.physical_input_tracker import PhysicalInputTracker
from models.streaming_physical_decoder import StreamingPhysicalDecoder
from models.likelihood_bound import bounds, candidate_upper_logmass, within_pruning_budget

ROOT = Path(__file__).resolve().parents[1]
PMUS = (2, 5, 6, 10, 19, 22, 29, 39)


class _BoundedModePrune(Exception):
    def __init__(self, upper_logmass):
        self.upper_logmass = float(upper_logmass)


class AutonomousNativeReader:
    """Consume owned PMU frames only; no design, state, or onset labels accepted."""

    def __init__(self, *, fitted_inputs=None, input_priors=None, batch_size=3,
                 false_action_cost=1000., window=32, association_radius=10,
                 discrepancy=None, discrepancy_coordinates='polar', warmup=True,
                 transition_error=None, topology_end_prior=None, topology_end_policy=None):
        folder = Path(fitted_inputs or ROOT/'reproducibility/state_observer_development')
        self.bank = load_operating_point_bank(folder/'operating_point_bank.npz')
        with np.load(folder/'noise_fit.npz', allow_pickle=False) as z:
            self.sensor_noise = {k: z[k].copy() for k in z.files}
        self.noise = dict(self.sensor_noise)
        self.transition_error_names = None
        if transition_error is not None:
            with np.load(transition_error, allow_pickle=False) as fit:
                self.noise['physical_Q'] = fit['Q'].copy()
                self.transition_error_names = fit['free_state_names'].astype(str).copy()
                contexts = {key[2:]: fit[key].copy() for key in fit.files if key.startswith('Q_')}
                if contexts:
                    self.noise['physical_Q_contexts'] = contexts
        if discrepancy is not None:
            from models.native_discrepancy import NativeDiscrepancy
            model_error = NativeDiscrepancy.load(discrepancy)
            aug = model_error.augment(self.noise['F'], self.noise['H'],
                                     self.noise['Q'], self.noise['R'])
            self.noise.update(F=aug['F'], H=aug['H'], Q=aug['Q'], R=aug['R'],
                P=block_diag(self.noise['P'], model_error.stationary_covariance),
                observation_offset=aug['measurement_offset'])
            if discrepancy_coordinates == 'cartesian':
                self.noise.update(model_error_coordinates='cartesian_current',
                    sensor_state_count=self.sensor_noise['F'].shape[0],
                    sensor_H=self.sensor_noise['H'], model_error_mean=model_error.mean)
            elif discrepancy_coordinates != 'polar':
                raise ValueError('discrepancy coordinates must be polar or cartesian')
        self.prior_path = Path(input_priors or ROOT/
            'reproducibility/native_seven_development/input_priors.npz')
        self.batch_size, self.cost, self.window = int(batch_size), float(false_action_cost), int(window)
        self.association_radius = int(association_radius)
        self.raw, self.alarms, self.losses, self.pending_physical = [], [], [], []
        self.controls, self.mode_diagnostics = {}, []
        self.topology_end_hazards = None
        if topology_end_prior is not None and topology_end_policy is None:
            raise ValueError('an experimental topology-end prior requires an explicit topology-end policy')
        self.topology_end_policy = topology_end_policy or 'template'
        if self.topology_end_policy not in ('template', 'instant', 'native_replay'):
            raise ValueError('unknown topology end policy')
        if self.topology_end_policy != 'template' and topology_end_prior is None:
            raise ValueError('native topology-end policies need TRAIN duration priors')
        self.graph_controller_audit = None
        self.topology_end_diagnostics = []
        self._mode_closure_seeds = {}
        if topology_end_prior is not None:
            from models.native_duration_prior import load_duration_prior
            self.topology_end_hazards = load_duration_prior(topology_end_prior)
        self.checkpoints = OrderedDict()
        self.input_checkpoints = OrderedDict()
        self.refinement_diagnostics = []
        self.tracker = self.decoder = self.proposer = None
        self.scale_fit = None
        self.warmup_enabled = bool(warmup)
        self.nominal_warmup_seconds = 0.
        if self.warmup_enabled:
            self._warmup_nominal_model()

    def _warmup_nominal_model(self):
        """Warm ANDES import/nominal DAE setup outside the report clock.

        This model is discarded. The data-dependent scale estimate and the
        actual per-record plant/filter initialization remain in report 23.
        """
        started = time.perf_counter()
        model = None
        linearization = None
        try:
            model = SampledNativeModel(load_scale=1.)
            linearization = model.linearize()
        finally:
            if model is not None:
                model.close()
            linearization = None
            model = None
            gc.collect()
        self.nominal_warmup_seconds = time.perf_counter()-started

    def _initialize(self):
        self.scale_fit = estimate_load_scale(np.asarray(self.raw)[:24, :, 2],
                                             self.bank, self.sensor_noise)
        plant = SampledNativeModel(load_scale=self.scale_fit['gamma'])
        if self.transition_error_names is not None:
            actual_names = np.asarray(plant.system.dae.x_name).astype(str)[plant._nonzero_x][plant._free]
            if not np.array_equal(actual_names, self.transition_error_names):
                plant.close()
                raise ValueError('transition-error fit uses a different native state coordinate order')
        tr = PhysicalInputTracker(plant, self.noise, self.bank['current_center_A'],
                                  batch_size=self.batch_size, window=1)
        # Startup is specified to be nominal. Assimilate its 24 reports using
        # the equilibrium tangent, without repeating nonlinear equilibrium
        # solves. The data-dependent model initialization is part of step cost.
        lin = tr._batch_lin
        F, _ = tr._augmented_transition(lin)
        equilibrium = np.r_[plant.state(), np.zeros(tr.nn)]
        c = equilibrium-F@equilibrium
        for k, frame in enumerate(self.raw):
            if k:
                tr.filter.predict(F, tr.Q, c)
            H, predicted = tr._measurement_model(lin, np.empty((32, 0)))
            d = predicted-H@tr.filter.mean
            y, mask = tr._observation(frame, predicted)
            tr.filter.update(y, H, tr.R, mask, d)
        tr.index = 23
        plant.system.dae.t = 23*plant.dt
        tr._refresh_tangent()
        self.tracker = tr
        self.decoder = StreamingPhysicalDecoder(tr, self.prior_path,
            false_action_cost=self.cost, window=self.window,
            birth_refiner=self._refine_birth)
        from models.native_mode_proposals import NativeModeProposer
        self.proposer = NativeModeProposer(matched_fraction_threshold=.66,
            native_end_proposals=self.topology_end_policy == 'native_replay')
        if self.topology_end_policy == 'native_replay':
            from models.graph_observability_certificate import audit_native_controllers
            import andes
            case = Path(andes.get_case('ieee39/ieee39_full.xlsx'))
            case_hash = hashlib.sha256(case.read_bytes()).hexdigest()
            pinned = case_hash == '9c2048dc94201ee48ffe816de65d53831fa1f4b0e7fdf32f24c50f1017edcfe5'
            # The pinned wrapper adds only bus-local fault activation and
            # generator-local torque. An unfamiliar case cannot inherit that
            # audit of model-table and external signal paths.
            self.graph_controller_audit = audit_native_controllers(
                plant.system, external_paths_reviewed=pinned)
            self.graph_controller_audit['pinned_case_sha256'] = case_hash
        # Healthy startup is not processed as a sequence of possible births.
        self.proposer.cursor = 25
        self._checkpoint(23)

    def _core_snapshot(self):
        return self.tracker.snapshot(), self.decoder.snapshot()

    def _restore(self, state):
        self.tracker.restore(state[0]); self.decoder.restore(state[1])

    def _checkpoint(self, k):
        state = self._core_snapshot()
        self.checkpoints[k] = state
        # Reuse each tracker's owned checkpoint, without copying the much
        # larger onset bank for the full input-refinement horizon.
        self.input_checkpoints[k] = state[0]
        while len(self.checkpoints) > 12:
            self.checkpoints.popitem(last=False)
        while len(self.input_checkpoints) > self.window+2:
            self.input_checkpoints.popitem(last=False)

    def _refine_birth(self, bank, choice, indices):
        from models.native_candidate_projection import refine_candidate
        code, site, onset = map(int, bank.labels[choice])
        # A torque/PQ intervention acts after the onset report. Its entire
        # unchanged observation prefix is shared with the null arrival state.
        checkpoint = self.input_checkpoints.get(onset)
        if checkpoint is None:
            self.refinement_diagnostics.append(dict(report=self.tracker.index,
                label=[code, site, onset], status='checkpoint_unavailable'))
            return None
        if (any(onset <= a['published'] <= self.tracker.index for a in self.decoder.history)
                or any(onset <= a['decided'] <= self.tracker.index for a in self.decoder.ends)):
            self.refinement_diagnostics.append(dict(report=self.tracker.index,
                label=[code, site, onset], status='immutable_input_history_conflict'))
            return None
        prior_mean, prior_variance = self.decoder.priors[code]
        reference_ll = self.tracker.filter.log_evidence-checkpoint['log_evidence']
        controls = {}
        for k, items in self.controls.items():
            if k < onset or k >= len(self.raw):
                continue
            events = [dict(code=p['code'], site=p['site'], active=not p['closing'],
                           after_observation=True) for p in items]
            readouts = [(p['site'], bool(p['closing'])) for p in items if p['code'] == 2]
            if len(readouts) > 1:
                raise ValueError('multiple terminal readout switches need an explicit joint operator')
            controls[k] = dict(events=events, current_readout=readouts[0] if readouts else None)
        result = refine_candidate(self.tracker, checkpoint, np.asarray(self.raw),
            (code, site, onset), prior_mean, prior_variance,
            amplitude_anchor=float(bank.amplitude_means[choice]),
            time_coefficient_anchor=float(bank.phase_means[choice]),
            max_iterations=2, controls=controls,
            phase_halfwidth=self.decoder.torque_phase_halfwidth if code == 3 else 0.,
            checkpoint_after_onset=True)
        diagnostics = copy.deepcopy(result['diagnostics'])
        diagnostics.update(report=self.tracker.index, label=[code, site, onset], status='refined')
        self.refinement_diagnostics.append(diagnostics)
        return dict(index=choice, mean_aug=result['mean_aug'],
            covariance_aug=result['covariance_aug'],
            log_bayes_factor=float(result['log_evidence_increment']-reference_ll))

    def _input_masses(self):
        masses, _ = self.decoder.hypothesis_masses()
        return list(masses.values())

    def _structural_fault_certificate(self, proposal, k):
        audit = self.graph_controller_audit
        if (audit is None or not audit['complete'] or proposal['closing']
                or int(proposal['code']) != 1):
            return None
        from models.graph_observability_certificate import (
            certify_fault_unobservable, native_lines_from_plant,
            native_monitored_current_line_ids)
        frame = self.raw[k]
        live = (frame[:, 4] > .5)[:, None] & np.isfinite(frame[:, :4])
        mask = np.column_stack((live, frame[:, 4] > .5))
        plant = self.tracker.plant
        lines = native_lines_from_plant(plant)
        observed_i = native_monitored_current_line_ids(plant, mask)
        # At a tagged boundary the archive may expose current computed with
        # the closed branch operator before its topology has been switched.
        # Refuse this certificate when an available monitored branch is open.
        if any(line.ue <= .5 and line.idx in observed_i for line in lines):
            return None
        certificate = certify_fault_unobservable(
            bus=int(str(proposal['site']).replace('BUS', '')),
            bus_ids=plant.system.Bus.idx.v, lines=lines,
            voltage_pmu_buses=[PMUS[j] for j in range(8) if live[j, :2].any()],
            monitored_current_lines=observed_i,
            controller_dependencies=audit['dependencies'], controller_audit_complete=True,
            global_controller_path=audit['global_or_unknown'])
        return certificate if certificate.certified else None

    def _replay_candidate(self, checkpoint, start, stop, proposal, action_at, *,
                          density_caps, log_prior, reference_ll, reference_mass,
                          candidate_count):
        self._restore(checkpoint)
        if start == action_at:
            # All observations through this checkpoint are unaffected by this
            # action. Reuse that common posterior and switch after its report.
            self.tracker.apply_mode_now(proposal['code'], proposal['site'],
                                         active=not proposal['closing'])
        for k in range(start+1, stop+1):
            readout = ((proposal['site'], bool(proposal['closing']))
                       if (proposal['code'] == 2 and k == action_at
                           and str(proposal['site']) in self.proposer.terminals) else None)
            row = self.tracker.step(self.raw[k], current_readout=readout)
            self.decoder.update(row, decide=False)
            partial = self.tracker.filter.log_evidence-checkpoint[0]['log_evidence']
            ratio = candidate_upper_logmass(partial, density_caps[k-start:],
                                            log_prior, reference_ll)
            if within_pruning_budget(ratio, (self.cost+1.)**-2, candidate_count):
                raise _BoundedModePrune(ratio+reference_mass)
            for control in self.controls.get(k, []):
                self.tracker.apply_mode_now(control['code'], control['site'],
                                             active=not control['closing'])
            if k == action_at:
                self.tracker.apply_mode_now(proposal['code'], proposal['site'],
                                             active=not proposal['closing'])
        return self._core_snapshot()

    def _adjudicate_modes(self, proposals, k):
        if not proposals:
            return [], [], False
        current = self._core_snapshot()
        alternatives = self._input_masses()
        earliest = min(int(p['onset']) for p in proposals)-2
        starts = [j for j in self.checkpoints if j <= earliest]
        if not starts:
            self.mode_diagnostics.append(dict(report=k, status='checkpoint_unavailable'))
            return [], [], False
        start = max(starts); checkpoint = self.checkpoints[start]
        if (any(start < a['published'] <= k for a in self.decoder.history)
                or any(start < a['decided'] <= k for a in self.decoder.ends)):
            self.mode_diagnostics.append(dict(report=k, status='immutable_history_conflict'))
            return [], [], False
        base_evidence = self.tracker.filter.log_evidence-checkpoint[0]['log_evidence']
        prefix = np.asarray(self.raw[start+1:k+1])
        mask = np.repeat(prefix[:, :, 4] > .5, 4, axis=1)
        mask &= np.isfinite(prefix[:, :, :4].reshape(len(prefix), 32))
        density_caps = bounds(mask, self.tracker.R)
        candidates, pruned_masses = [], []
        retained_masses = list(alternatives)
        candidate_count = 2*len(proposals)
        bank = self.decoder.latest_birth
        onset_count = len({label[-1] for label in bank.labels}) if bank is not None else self.window
        try:
            for p in sorted(proposals, key=lambda item: item['profile_gain'], reverse=True):
                self._restore(current)
                certificate = self._structural_fault_certificate(p, k)
                if certificate is not None:
                    # Keep both neutral alignment masses. Noise-context
                    # reassignment cannot create evidence in a component with
                    # no causal route to an observed channel.
                    neutral = float(np.log(.05/39/max(1, onset_count)))
                    pruned_masses.extend([neutral, neutral])
                    self.mode_diagnostics.append(dict(report=k, proposal=p,
                        status='structurally_indistinguishable', certificate=certificate.to_dict()))
                    continue
                for action_at in (int(p['onset']), int(p['onset'])-1):
                    try:
                        # Only a monitored current changes on the tagged
                        # action report. Otherwise that report belongs to the
                        # unchanged common prefix as well.
                        readout_changes = (p['code'] == 2 and str(p['site']) in self.proposer.terminals)
                        candidate_start = action_at-int(readout_changes)
                        if candidate_start not in self.checkpoints:
                            candidate_start = start
                        candidate_checkpoint = self.checkpoints[candidate_start]
                        count = 39 if int(p['code']) == 1 else 46
                        # Two screened alignments retain their original mass
                        # within the common rolling onset catalogue. Do not
                        # renormalize a data-selected subset to unit mass.
                        if p['closing'] and self.topology_end_policy == 'native_replay':
                            hazard = self.topology_end_hazards[int(p['code'])]
                            # Conditional geometric end-time mass divided by
                            # survival through k; no renormalization over the
                            # subset selected by the computation screen.
                            continuation = np.log(.70 if self.tracker.inputs else .75)
                            log_prior = (continuation+np.log(hazard)
                                -(k-action_at+1)*np.log1p(-hazard))
                        else:
                            log_prior = np.log(.05/count/max(1, onset_count))
                        reference_mass = float(logsumexp(retained_masses))
                        state = self._replay_candidate(candidate_checkpoint, candidate_start, k, p, action_at,
                            density_caps=density_caps[candidate_start-start:], log_prior=log_prior,
                            reference_ll=(current[0]['log_evidence']
                                          -candidate_checkpoint[0]['log_evidence']+reference_mass),
                            reference_mass=reference_mass, candidate_count=candidate_count)
                        bf = state[0]['log_evidence']-current[0]['log_evidence']
                        # Source and two possible reporter alignments retain
                        # their prior mass after computational pruning.
                        logmass = log_prior+bf
                        candidates.append((float(logmass), p, action_at, state, float(bf)))
                        retained_masses.append(float(logmass))
                    except _BoundedModePrune as exc:
                        pruned_masses.append(exc.upper_logmass)
                        self.mode_diagnostics.append(dict(report=k, proposal=p,
                            action_at=action_at, status='likelihood_bound_pruned',
                            upper_logmass_vs_null=exc.upper_logmass,
                            pruning_budget=(self.cost+1.)**-2))
                    except (RuntimeError, ValueError, np.linalg.LinAlgError) as exc:
                        self.mode_diagnostics.append(dict(report=k, proposal=p,
                            action_at=action_at, status='inadmissible', failure=str(exc)))
        finally:
            self._restore(current)
        if not candidates:
            return [], pruned_masses, False
        # Multiple alignments of one source form one source hypothesis.
        groups = {}
        for candidate in candidates:
            p = candidate[1]
            groups.setdefault((p['code'], p['site'], p['closing']), []).append(candidate)
        group_mass = {key: float(logsumexp([c[0] for c in items]))
                      for key, items in groups.items()}
        key = max(group_mass, key=group_mass.get)
        # Using omitted-mass upper bounds as rivals makes the winning odds
        # conservative relative to completing those proposed Gaussian branches.
        rivals = alternatives+pruned_masses+[v for label, v in group_mass.items() if label != key]
        odds = group_mass[key]-logsumexp(rivals)
        best = max(groups[key], key=lambda item: item[0])
        _, p, action_at, state, bf = best
        self.mode_diagnostics.append(dict(report=k, proposal=p, action_at=action_at,
                                          log_bayes_factor=bf, log_odds=float(odds), status='scored'))
        required = 0. if p['closing'] else np.log(self.cost)
        if odds < required:
            return [], list(group_mass.values())+pruned_masses, False
        # A publication already emitted after this checkpoint cannot be erased
        # or silently reinterpreted by a late replay. Abstain from that branch.
        if any(start < a['published'] < k for a in self.decoder.history):
            self.mode_diagnostics[-1]['status'] = 'immutable_publication_conflict'
            return [], list(group_mass.values())+pruned_masses, False
        self._restore(state)
        self.controls.setdefault(action_at, []).append(copy.deepcopy(p))
        self.proposer.accept(p)
        mode_key = (int(p['code']), str(p['site']))
        if p['closing']:
            self._mode_closure_seeds.pop(mode_key, None)
        else:
            seed = self.checkpoints.get(action_at, checkpoint)[0]['native']
            self._mode_closure_seeds[mode_key] = {name: seed[name].copy() for name in ('x', 'y')}
        # Checkpoints from the superseded physical branch are no longer valid.
        self.checkpoints.clear()
        self.input_checkpoints.clear()
        if p['closing']:
            return [], [], True
        return [dict(code=int(p['code']), source=str(p['site']), onset_est=action_at,
                     published=k, detected=k, log_posterior_odds=float(odds),
                     route='native_mode_predictive_density')], [], True

    def _try_topology_end(self, row, network_masses=()):
        """Competing-risk, one-report topology-end approximation.

        The no-change prior mass is split across persistence and the end of
        each accepted electrical mode. TRAIN geometric hazards determine the
        split. The same received report replaces the null update; it is never
        assimilated a second time. This is an instantaneous algebraic branch,
        not a fully marginalized switched-DAE trajectory posterior.
        """
        if (self.topology_end_policy != 'instant' or self.topology_end_hazards is None
                or not self.proposer.active):
            return False
        from models.native_topology_end import compare_instant_end
        from models.cached_gaussian import CachedGaussianFilter
        active = list(self.proposer.active.items())
        odds_prior = [self.topology_end_hazards[int(key[0])]/
                      (1-self.topology_end_hazards[int(key[0])]) for key, _ in active]
        log_normalizer = np.log1p(sum(odds_prior))
        masses, _ = self.decoder.hypothesis_masses()
        continue_mass = masses[('continue',)]
        rivals = [value for key, value in masses.items() if key != ('continue',)]
        rivals += list(network_masses)+[continue_mass-log_normalizer]
        candidates = []
        for (key, original), prior_odds in zip(active, odds_prior, strict=True):
            code, site = int(key[0]), str(key[1])
            try:
                # A tagged close report retains the pre-close voltage. Only
                # its monitored current readout changes before assimilation.
                # For faults/unmonitored edges this one report has BF=0;
                # evidence from subsequent flow requires native_replay.
                result = compare_instant_end(self.tracker, row, code, site,
                    readout_only=True)
                bf = float(result['log_bayes_factor_closed_vs_open'])
                mass = continue_mass-log_normalizer+np.log(prior_odds)+bf
                candidates.append((float(mass), key, original, result))
            except (RuntimeError, ValueError, np.linalg.LinAlgError) as exc:
                self.topology_end_diagnostics.append(dict(report=self.tracker.index,
                    code=code, site=site, status='branch_failed', failure=str(exc)))
                # A failed solve is computational uncertainty, not evidence
                # of physical impossibility. Do not commit another end here.
                return False
        best = max(candidates, key=lambda item: item[0])
        odds = best[0]-logsumexp(rivals+[item[0] for item in candidates if item is not best])
        _, key, original, result = best
        self.topology_end_diagnostics.append(dict(report=self.tracker.index,
            code=int(key[0]), site=str(key[1]), log_odds=float(odds),
            log_bayes_factor=float(result['log_bayes_factor_closed_vs_open']),
            status='accepted' if odds > 0 else 'continued'))
        if odds <= 0:
            return False
        tr = self.tracker
        prior_snapshot = result['native_report_prior_snapshot']
        old_log, old_count = tr.filter.log_evidence, tr.filter.report_count
        tr.plant.restore(prior_snapshot)
        tr.filter = CachedGaussianFilter(result['posterior_mean'], result['posterior_covariance'])
        tr.filter.log_evidence = old_log+result['log_bayes_factor_closed_vs_open']
        tr.filter.report_count = old_count
        # The observation is complete. Preserve its corrected physical state
        # in the old mode, then install the topology for the next interval.
        tr.plant.set_state(tr.filter.mean[:tr.np])
        tr.plant.apply_electrical(int(key[0]), str(key[1]), active=False)
        tr._electrical_process_context(int(key[0]), False)
        tr.rows.clear()
        tr._refresh_tangent()
        closing = dict(code=int(key[0]), site=str(key[1]), closing=True,
            onset=tr.index-1, proposed_at=tr.index, proposal_kind='native_instant_end',
            profile_gain=0., matched_fraction=None)
        self.controls.setdefault(tr.index-1, []).append(copy.deepcopy(closing))
        # The proposer's minimum spacing is a computation screen for its
        # windowed templates. A native posterior end uses its duration prior,
        # so it does not inherit that screening rule.
        del self.proposer.active[key]
        self.proposer.last_transition = tr.index-1
        self._mode_closure_seeds.pop((int(key[0]), str(key[1])), None)
        self.decoder._reset_epoch()
        self.decoder.latest_birth = None
        self.decoder._latest_row = None
        self.decoder._latest_end_results = []
        self.checkpoints.clear()
        self.input_checkpoints.clear()
        return True

    def _loss_edges(self, frame, k):
        now = np.asarray(frame)[:, 4] > .5
        previous = np.ones(8, bool) if k == 0 else self.raw[-2][:, 4] > .5
        for j in np.flatnonzero(previous & ~now):
            self.losses.append(dict(index=int(j), pmu=f'PMU{PMUS[j]}', onset=k, resolved=False))

    def _mixed_mass(self, loss):
        bank = self.decoder.latest_birth
        if bank is None:
            return 0.
        # This is a conditional physical-vs-nominal posterior over the input
        # bank, with a uniform source/onset prior in the association interval.
        r, onset = self.association_radius, loss['onset']
        ix = [j for j, label in enumerate(bank.labels)
              if label[0] in (3, 4) and abs(int(label[2])-onset) <= r]
        if not ix:
            return 0.
        logmixed = np.log(.1)+logsumexp(bank.log_bayes_factors[ix])-np.log(len(ix))
        return float(np.exp(logmixed-np.logaddexp(np.log(.9), logmixed)))

    def _publish(self, fresh, k):
        for alarm in fresh:
            if alarm['code'] in (1, 2, 3, 4):
                self.pending_physical.append(dict(alarm))
            else:
                self.alarms.append(dict(alarm))
        pending = []
        for a in self.pending_physical:
            matches = [x for x in self.losses if not x['resolved'] and
                       abs(x['onset']-a['onset_est']) <= self.association_radius]
            if matches:
                loss = min(matches, key=lambda x: abs(x['onset']-a['onset_est']))
                a.update(physical_code=a['code'], code=6, pmu=loss['pmu'],
                         pmu_index=loss['index'], published=k, detected=k)
                loss['resolved'] = True
                self.alarms.append(a)
            elif k-a['onset_est'] >= self.association_radius:
                a.update(published=k, detected=k)
                self.alarms.append(a)
            else:
                pending.append(a)
        self.pending_physical = pending
        for loss in self.losses:
            # The last possible associated electrical action also needs its
            # post-switch proposal samples before pure loss can be decided.
            if loss['resolved'] or k-loss['onset'] < self.association_radius+self.proposer.post:
                continue
            if self._mixed_mass(loss) > 1/(self.cost+1):
                continue
            self.alarms.append(dict(code=5, source=loss['pmu'], pmu=loss['pmu'],
                pmu_index=loss['index'], onset_est=loss['onset'], detected=k,
                published=k, route='availability_conditional_integrity'))
            loss['resolved'] = True

    def _proposal_prefix(self):
        raw = np.asarray(self.raw).copy()
        # Accepted sensor bias belongs to the measurement model, not the
        # network-step proposer. Correct its observable additive coordinates.
        for alarm in self.decoder.history:
            if alarm['code'] != 7:
                continue
            start = int(alarm['onset_est']); stop = len(raw)
            ends = [e['end'] for e in self.decoder.ends if e['code'] == 7 and
                    e['site'] == PMUS[alarm['pmu_index']] and e['onset'] == start]
            if ends:
                stop = min(stop, int(ends[0]))
            amp = float(alarm['amplitude_scale']); j = alarm['pmu_index']
            raw[start:stop, j, 0] -= .015*amp
            raw[start:stop, j, 2] -= 25.*amp
        return raw

    def step(self, frame):
        frame = np.asarray(frame, float)
        if frame.shape != (8, 5):
            raise ValueError('one PMU frame must have shape (8,5)')
        before = len(self.alarms)
        self.raw.append(frame.copy()); k = len(self.raw)-1
        self._loss_edges(frame, k)
        if k < 23:
            return []
        if k == 23:
            self._initialize()
            return []
        row = self.tracker.step(frame)
        self.decoder.update(row, decide=False)
        proposals = self.proposer.update(self._proposal_prefix())
        if self.topology_end_policy == 'instant':
            # End proposals come from the native likelihood, not a sign-flipped
            # opening template. Keep the old path for explicit ablation runs.
            proposals = [p for p in proposals if not p['closing']]
        fresh, network_masses, mode_accepted = self._adjudicate_modes(proposals, k)
        if not mode_accepted:
            mode_accepted = self._try_topology_end(row, network_masses)
        if not mode_accepted:
            fresh += self.decoder.decide_current(network_masses=network_masses)
        self._publish(fresh, k)
        self._checkpoint(k)
        return copy.deepcopy(self.alarms[before:])

    def close(self):
        if self.tracker is not None:
            self.tracker.plant.close()


def build(**kwargs):
    return AutonomousNativeReader(**kwargs)
