"""Conditional torque/bias decisions on a native state posterior.

Electrical modes are supplied by the caller. This component is not an
autonomous seven-class reader. Its Bayes action compares marginalized source
labels on identical windows, then carries the selected amplitude posterior.
"""
from __future__ import annotations

import numpy as np
from scipy.special import logsumexp


class NativeInputDecoder:
    def __init__(self, tracker, prior_fit, *, false_action_cost=1000., stride=3):
        if false_action_cost < 1 or stride < 1:
            raise ValueError("positive stride and false-action cost >=1 required")
        self.tracker = tracker
        self.cost = float(false_action_cost)
        self.stride = int(stride)
        with np.load(prior_fit, allow_pickle=False) as fit:
            self.priors = {3: (float(fit["pulse_mean"]), float(fit["pulse_variance"])),
                           7: (float(fit["bias_mean"]), float(fit["bias_variance"]))}
        self.history = []
        self.ends = []
        self.diagnostics = []

    def update(self):
        tr = self.tracker
        k = tr.index
        rows = list(tr.rows)
        if k < 75 or k % self.stride or len(rows) < 12:
            return []
        # Decisions may be batched, but every report-aligned onset remains in
        # the model. Decimating this support aliases onset and physical source.
        onsets = list(range(max(rows[0]["index"], k-23), k+1))
        if not onsets:
            return []
        n_times = len(onsets)
        mean = np.r_[np.full(10*n_times, self.priors[3][0]),
                     np.full(8*n_times, self.priors[7][0])]
        variance = np.r_[np.full(10*n_times, self.priors[3][1]),
                         np.full(8*n_times, self.priors[7][1])]
        labels, bank = tr.compare_births(onsets, amplitude_mean=mean, amplitude_variance=variance)
        mass = {("continue",): np.log(.85)}
        detail = {}
        active = {(item["code"], item["site"]) for item in tr.inputs}
        for code, count in ((3, 10), (7, 8)):
            for site in sorted({int(label[1]) for label in labels if label[0] == code}):
                if (code, site) in active:
                    continue
                ix = [i for i, label in enumerate(labels) if label[:2] == (code, site)]
                key = ("birth", code, site)
                scores = bank.log_bayes_factors[ix]
                mass[key] = float(np.log(.05/count)+logsumexp(scores)-np.log(len(ix)))
                best = ix[int(np.argmax(scores))]
                detail[key] = (best, labels[best])
        # Ends compete using the same already-estimated, correlated amplitude.
        # Duration bounds are the pre-existing benchmark support, not a fit to
        # these diagnostic records. No new alarm is emitted for an input end.
        for j, item in enumerate(tr.inputs):
            minimum, maximum = (20, 60) if item["code"] == 7 else (25, 64)
            earliest = max(rows[0]["index"], item["onset"]+minimum)
            latest = min(k, item["onset"]+maximum)
            endpoints = list(range(earliest, latest+1))
            if not endpoints:
                continue
            comparison, inverse = tr.compare_ends(j, endpoints)
            key = ("end", j)
            scores = comparison.log_bayes_factors_vs_continuation
            mass[key] = float(np.log(.05/max(len(tr.inputs), 1))
                              +logsumexp(scores)-np.log(len(scores)))
            best = int(np.argmax(scores))
            detail[key] = (comparison, inverse, best, endpoints[best])
        selected = max(mass, key=mass.get)
        others = [value for key, value in mass.items() if key != selected]
        odds = float(mass[selected]-logsumexp(others))
        self.diagnostics.append(dict(report=k, selected=list(selected), log_odds=odds))
        if selected[0] == "continue":
            return []
        if selected[0] == "end":
            if odds < 0:
                return []
            comparison, inverse, best, endpoint = detail[selected]
            item = dict(tr.inputs[selected[1]])
            tr.commit_end(selected[1], comparison, best, inverse)
            self.ends.append(dict(item, end=int(endpoint), decided=k, log_odds=odds))
            return []
        best, label = detail[selected]
        code, site, onset = label
        if odds < np.log(self.cost) or (code == 3 and k-onset < 10):
            return []
        tr.commit_birth(label, bank, best)
        alarm = dict(code=int(code), source=f"BUS{site}" if code == 3 else f"PMU{site}",
                     onset_est=int(onset), published=k, log_posterior_odds=odds,
                     amplitude=float(bank.amplitude_means[best]))
        self.history.append(alarm)
        return [alarm]
