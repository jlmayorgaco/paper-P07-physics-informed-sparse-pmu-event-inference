"""Joint incremental input decisions with correlated event-end alternatives."""
from __future__ import annotations

import copy

import numpy as np
from scipy.special import logsumexp

from models.dynamic_gaussian import StreamingGaussianFilter
from models.streaming_input_bank import StreamingScalarInputBank, StreamingScalarRemovalBank
from models.source_moments import source_moments
from models.streaming_timed_input_bank import StreamingTimedInputBank

PMUS = (2, 5, 6, 10, 19, 22, 29, 39)


def _immutable_tuple(value):
    """Whether a tuple contains only deeply immutable scalar/tuple values."""
    if not isinstance(value, tuple):
        return False
    return all(item is None or isinstance(item, (str, bytes, int, float, bool))
               or _immutable_tuple(item) for item in value)


def _memo_immutable_tuple(value, memo):
    """Tell deepcopy to reuse immutable labels and recurse through containers."""
    if isinstance(value, tuple):
        if _immutable_tuple(value):
            memo[id(value)] = value
        else:
            for item in value:
                _memo_immutable_tuple(item, memo)
    elif isinstance(value, list):
        for item in value:
            _memo_immutable_tuple(item, memo)
    elif isinstance(value, dict):
        for key, item in value.items():
            _memo_immutable_tuple(key, memo)
            _memo_immutable_tuple(item, memo)


class _ConditionalEnd:
    def __init__(self, tracker, input_index, window):
        tr, j = tracker, int(input_index)
        self.target = tr.np+tr.nn+j
        self.keep = np.delete(np.arange(tr.n), self.target)
        self.inverse = np.argsort(np.r_[self.keep, self.target])
        m, P = tr.filter.mean, tr.filter.covariance
        pa = float(P[self.target, self.target])
        if pa <= 0:
            raise ValueError("accepted input has no amplitude uncertainty")
        cross = P[self.keep, self.target]
        sensitivity = cross/pa
        covariance = P[np.ix_(self.keep, self.keep)]-np.outer(cross, cross)/pa
        covariance = (covariance+covariance.T)/2
        self.filter = tr.filter.__class__(m[self.keep]-sensitivity*m[self.target], covariance)
        item = tr.inputs[j]
        self.bank = StreamingScalarRemovalBank((item["code"], item["site"]),
            m[self.target], pa, sensitivity, window=window,
            end_observation_delay=int(item["code"] == 4))

    def update(self, row):
        keep, target, f = self.keep, self.target, row["F"]
        fw = f[np.ix_(keep, keep)]
        self.filter.predict(fw, row["Q"][np.ix_(keep, keep)], row["c"][keep])
        hw = row["H"][:, keep]
        prior = self.filter.covariance.copy()
        e, S, _ = self.filter.update(row["Y"], hw, row["R"], row["mask"], row["d"])
        live = np.flatnonzero(row["mask"])
        gain = np.linalg.solve(S, (prior@hw[live].T).T).T if len(live) else np.empty((len(keep), 0))
        return self.bank.step(row["index"], fw, hw[live], e, S, gain,
            f[keep, target], row["H"][live, target], self.filter.mean, self.filter.covariance)


class StreamingPhysicalDecoder:
    """One posterior action across T/load/bias births and active-input ends.

    The continuous-state model is locally affine. Electrical fault/line modes
    are supplied by an autonomous network-step proposer, not by truth labels.
    The outer reader resolves missing-PMU composition before publication.
    """
    def __init__(self, tracker, prior_fit, *, false_action_cost=1000., window=32,
                 decision_stride=1, minimum_bias_age=3, birth_refiner=None,
                 torque_phase_halfwidth=0.):
        self.tracker, self.window = tracker, int(window)
        self.cost, self.stride = float(false_action_cost), int(decision_stride)
        self.minimum_bias_age = int(minimum_bias_age)
        self.birth_refiner = birth_refiner
        self.torque_phase_halfwidth = float(torque_phase_halfwidth)
        if not np.isfinite(self.torque_phase_halfwidth) or self.torque_phase_halfwidth < 0:
            raise ValueError('torque phase halfwidth must be finite and nonnegative')
        with np.load(prior_fit, allow_pickle=False) as fit:
            self.priors = {3: (float(fit["pulse_mean"]), float(fit["pulse_variance"])),
                           4: (float(fit["load_mean"]), float(fit["load_variance"])),
                           7: (float(fit["bias_mean"]), float(fit["bias_variance"]))}
        self.sources = tuple([(3, int(b)) for b in tracker.plant.system.GENROU.bus.v]
                             +[(4, int(b)) for b in tracker.plant.load_buses]
                             +[(7, b) for b in PMUS])
        self.history, self.ends, self.decisions = [], [], []
        self.latest_birth = None
        self._latest_end_results = []
        self._latest_row = None
        self._reset_epoch()

    def _reset_epoch(self):
        mean = [self.priors[c][0] for c, _ in self.sources]
        var = [self.priors[c][1] for c, _ in self.sources]
        self.births = StreamingTimedInputBank(self.sources, mean, var, window=self.window,
            phase_halfwidths=[self.torque_phase_halfwidth if code == 3 else 0.
                              for code, _ in self.sources], phase_nodes=33)
        self.end_banks = [_ConditionalEnd(self.tracker, j, self.window)
                          for j in range(len(self.tracker.inputs))]

    def _templates(self, row):
        tr, J = self.tracker, len(self.sources)
        B, D = np.zeros((tr.n, J)), np.zeros((32, J))
        generators = {int(b): j for j, b in enumerate(tr.plant.system.GENROU.bus.v)}
        loads = {int(b): j for j, b in enumerate(tr.plant.load_buses)}
        for j, (code, bus) in enumerate(self.sources):
            if code == 3 and row["Gamma_in"] is not None:
                B[:tr.np, j] = row["Gamma_in"][:, generators[bus]]*.1
            elif code == 4:
                if row["Gamma_load_in"] is not None:
                    B[:tr.np, j] = row["Gamma_load_in"][:, loads[bus]]
                D[:, j] = row["D_load_current"][:, loads[bus]]
            elif code == 7:
                channel = 4*PMUS.index(bus)
                D[channel, j] = .015/tr.scale[channel]
                D[channel+2, j] = 25./tr.scale[channel+2]
        new_D = D.copy()
        new_D[:, [j for j, (code, _) in enumerate(self.sources) if code == 4]] = 0.
        live = np.flatnonzero(row["mask"])
        return B, D[live], new_D[live], live

    def update(self, row, *, decide=True):
        tr, k = self.tracker, row["index"]
        B, D, new_D, live = self._templates(row)
        impulses = np.zeros_like(B)
        if row.get('B_torque_out') is not None:
            generators = {int(b): j for j, b in enumerate(tr.plant.system.GENROU.bus.v)}
            for j, (code, site) in enumerate(self.sources):
                if code == 3:
                    impulses[:tr.np, j] = row['B_torque_out'][:, generators[site]]*.1
        bank = self.births.step(k, row["F"], row["H"][live], row["innovation"],
            row["innovation_covariance"], row["gain"], B, D,
            tr.filter.mean, tr.filter.covariance, new_observation_templates=new_D,
            birth_impulses=impulses)
        self.latest_birth = bank
        end_results = [item.update(row) for item in self.end_banks]
        self._latest_end_results, self._latest_row = end_results, row
        if not decide:
            return []
        return self.decide_current()

    def hypothesis_masses(self):
        """Unnormalized common-prior masses relative to continued operation.

        Fault and line families each retain 0.05 prior mass for the outer
        native-mode bank. Input removal has 0.05 when an input is active.
        A missing network proposal does not reassign its prior to continuation.
        """
        tr, bank = self.tracker, self.latest_birth
        end_results = self._latest_end_results
        mass, details = {("continue",): np.log(.70 if tr.inputs else .75)}, {}
        if bank is None:
            return mass, details
        active = {(item["code"], item["site"]) for item in tr.inputs}
        # Each surviving onset cohort contains the same ordered source list.
        # Group by that catalogue axis once, rather than searching all source/
        # onset tuples separately for every source at every report.
        source_count = len(self.sources)
        groups = np.arange(len(bank.labels)).reshape(-1, source_count)
        site_counts = {code: sum(c == code for c, _ in self.sources) for code in (3, 4, 7)}
        for j, (code, site) in enumerate(self.sources):
            if (code, site) in active:
                continue
            ix = groups[:, j]
            score = bank.log_bayes_factors[ix]
            key = ("birth", code, site)
            mass[key] = float(np.log(.05/site_counts[code])+logsumexp(score)-np.log(len(ix)))
            best = int(ix[int(np.argmax(score))])
            details[key] = (best, bank.labels[best])
        for j, (item, result) in enumerate(zip(tr.inputs, end_results, strict=True)):
            lo, hi = (20, 60) if item["code"] == 7 else (25, 64)
            ix = [i for i, label in enumerate(result.labels) if lo <= label[-1]-item["onset"] <= hi]
            if not ix:
                continue
            key = ("end", j)
            score = result.log_bayes_factors_vs_continuation[ix]
            mass[key] = float(np.log(.05/len(tr.inputs))+logsumexp(score)-np.log(len(ix)))
            details[key] = (result, ix[int(np.argmax(score))])
        return mass, details

    def decide_current(self, *, network_masses=()):
        tr, row = self.tracker, self._latest_row
        if row is None:
            return []
        k, bank = row["index"], self.latest_birth
        if k < 24 or k % self.stride:
            return []
        mass, details = self.hypothesis_masses()
        for j, value in enumerate(network_masses):
            mass[("network", j)] = float(value)
        selected = max(mass, key=mass.get)
        odds = float(mass[selected]-logsumexp([v for key, v in mass.items() if key != selected]))
        self.decisions.append(dict(report=k, selected=list(selected), log_odds=odds))
        if selected[0] in ("continue", "network"):
            return []
        if selected[0] == "end":
            if odds < 0:
                return []
            j = selected[1]
            result, choice = details[selected]
            item = dict(tr.inputs[j])
            tr.commit_end(j, result, choice, self.end_banks[j].inverse)
            self.ends.append(dict(item, end=result.labels[choice][-1], decided=k, log_odds=odds))
            self._reset_epoch()
            return []
        choice, label = details[selected]
        code, site, onset = map(int, label)
        min_age = 10 if code in (3, 4) else self.minimum_bias_age
        if odds < np.log(self.cost) or k-onset < min_age:
            return []
        source_column = self.sources.index((code, site))
        indices = np.arange(source_column, len(bank.labels), len(self.sources))
        moments = source_moments(bank, indices)
        if self.birth_refiner is not None and code in (3, 4):
            # Refinement changes the local physical expansion, never its TRAIN
            # prior. Its absolute evidence must replace the screened component
            # before rechecking the same source-level posterior action.
            override = self.birth_refiner(bank, int(moments['map_index']), indices)
            if override is not None:
                moments = source_moments(bank, indices, override=override)
                site_count = sum(c == code for c, _ in self.sources)
                mass[selected] = float(np.log(.05/site_count)+moments['log_evidence_ratio'])
                odds = float(mass[selected]-logsumexp(
                    [v for key, v in mass.items() if key != selected]))
                self.decisions[-1].update(log_odds=odds, refined=True)
                if max(mass, key=mass.get) != selected or odds < np.log(self.cost):
                    return []
        label = bank.labels[moments['map_index']]
        code, site, onset = map(int, label)
        comparison = moments['comparison']
        tr.commit_birth(label, comparison, 0)
        alarm = dict(code=code, source=f"PMU{site}" if code == 7 else f"BUS{site}",
                     onset_est=onset, published=k, detected=k,
                     amplitude_scale=float(comparison.amplitude_means[0]),
                     amplitude_variance=float(comparison.amplitude_variances[0]),
                     log_posterior_odds=odds, route="streaming_native_input")
        if code == 7:
            alarm.update(pmu=f"PMU{site}", pmu_index=PMUS.index(site))
        self.history.append(alarm)
        self._reset_epoch()
        return [alarm]

    def snapshot(self):
        # Keep mutable numerical state isolated while sharing only immutable
        # tuple labels. One deepcopy call also preserves intentional aliases,
        # such as births._candidate_u and latest_birth.final_sensitivities.
        memo = {}
        _memo_immutable_tuple(self.sources, memo)
        _memo_immutable_tuple(getattr(self.births, 'source_labels', ()), memo)
        for end in self.end_banks:
            _memo_immutable_tuple(getattr(end.bank, 'source_label', ()), memo)
        if self.latest_birth is not None:
            _memo_immutable_tuple(self.latest_birth.labels, memo)
        for result in self._latest_end_results:
            _memo_immutable_tuple(result.labels, memo)
        algorithm_state = copy.deepcopy((self.births, self.end_banks, self.history,
            self.ends, self.latest_birth, self._latest_end_results,
            self._latest_row), memo)
        decision_state = tuple((int(item['report']), tuple(item['selected']),
                                float(item['log_odds'])) for item in self.decisions)
        return algorithm_state, decision_state

    def restore(self, state):
        algorithm_state, decision_state = state
        memo = {}
        births, end_banks, _history, _ends, latest_birth, end_results, _row = algorithm_state
        _memo_immutable_tuple(getattr(self, 'sources', ()), memo)
        _memo_immutable_tuple(getattr(births, 'source_labels', ()), memo)
        for end in end_banks:
            _memo_immutable_tuple(getattr(end.bank, 'source_label', ()), memo)
        if latest_birth is not None:
            _memo_immutable_tuple(latest_birth.labels, memo)
        for result in end_results:
            _memo_immutable_tuple(result.labels, memo)
        # Restores must not alias the reusable checkpoint's mutable arrays.
        algorithm_state = copy.deepcopy(algorithm_state, memo)
        (self.births, self.end_banks, self.history, self.ends, self.latest_birth,
         self._latest_end_results, self._latest_row) = algorithm_state
        self.decisions = [dict(report=report, selected=list(selected), log_odds=odds)
                          for report, selected, odds in decision_state]
