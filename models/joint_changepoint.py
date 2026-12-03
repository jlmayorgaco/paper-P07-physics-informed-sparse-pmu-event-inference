"""Joint causal onset/source decoder for torque and PMU-bias changes.

Every hypothesis is evaluated on the same trailing 48-report window and the
same availability projection.  Onset is integrated over the final 24 samples
before source or PMU selection.  This is a research candidate; it is not the
published reader and has not been calibrated on evaluation data.
"""
from __future__ import annotations

from collections import OrderedDict
from pathlib import Path

import numpy as np
from scipy.special import logsumexp

from models.available_projection import AvailableProjection
from models.joint_recovery import conditional_model, load_weights, QNULL, SCALE
from models.joint_window import JointTorque, _WoodburyHistoryGaussian
from models.positive_gaussian import log_evidence, posterior_mean

PRE, POST, LENGTH = 24, 24, 48
PMU_BUSES = (2, 5, 6, 10, 19, 22, 29, 39)
P_CONTINUE, P_OTHER, P_END, P_TORQUE, P_BIAS = .75, .10, .05, .05, .05
LOAD_PRIOR = .10


class JointChangePoint:
    """Causal full-window decoder; ``update`` accepts a growing PMU prefix."""

    latest_window_only = True
    torque_association_radius = 10
    bias_duration_bounds = (20, 60)

    def __init__(self, weights=None):
        self.weights_path = Path(weights) if weights is not None else None
        self.weights = load_weights(self.weights_path) if self.weights_path else None
        self.pulses: list[dict] = []
        self.biases: list[dict] = []
        self.load_history: list[dict] = []
        self.cursor = 0
        self._last_prefix = None
        self.latest_window_only = True
        self.last_alarm = -1
        self.geometry: OrderedDict[bytes, dict] = OrderedDict()
        self._signature_helper = None
        self._canonical_templates = None

    def _load(self):
        if self.weights is None:
            if self.weights_path is None:
                raise ValueError("weights path is required")
            self.weights = load_weights(self.weights_path)
        if self._signature_helper is None:
            # Reuse only the canonical response-to-window transforms. No
            # incumbent/legacy reader is constructed or called.
            self._signature_helper = object.__new__(JointTorque)
            self._signature_helper.weights = self.weights
        if getattr(self, "_canonical_templates", None) is None:
            self._canonical_templates = self._build_canonical_templates(self.weights)

    @staticmethod
    def _step_raw_signature(response, onset, length=LENGTH):
        """Native clamped step response at one relative onset."""
        values = np.asarray(response, dtype=float)
        raw = np.zeros((int(length), 8, 4), dtype=float)
        first = max(0, int(onset))
        if first < int(length) and len(values):
            ix = np.minimum(np.arange(first, int(length))-int(onset), len(values)-1)
            raw[first:] = values[ix]
        return raw

    @staticmethod
    def _bias_raw_signature(pmu, onset, end=None, length=LENGTH):
        raw = np.zeros((int(length), 8, 4), dtype=float)
        start = max(0, int(onset))
        if start < int(length):
            raw[start:, int(pmu), 0] = .015
            raw[start:, int(pmu), 2] = 25.
        if end is not None and int(end) < int(length):
            raw[max(0, int(end)):, int(pmu), 0] -= .015
            raw[max(0, int(end)):, int(pmu), 2] -= 25.
        return raw

    @staticmethod
    def _canonicalize_raw_signatures(raw_bank):
        """Reduce full-window templates into the shared QNULL×32 basis."""
        raw = np.asarray(raw_bank, dtype=float).copy()
        if raw.ndim != 4 or raw.shape[1:] != (LENGTH, 8, 4):
            raise ValueError("raw signature bank must have shape N x 48 x 8 x 4")
        # Match AvailableProjection.unwrap_available for a fully observed
        # channel before scaling and orthogonal temporal reduction.
        raw[:, :, :, 1] = np.unwrap(raw[:, :, :, 1], axis=1)
        current_phase = np.deg2rad(raw[:, :, :, 3])
        raw[:, :, :, 3] = np.rad2deg(np.unwrap(current_phase, axis=1))
        scaled = (raw/SCALE[None, None, None, :]).reshape(len(raw), LENGTH, 32)
        reduced = np.einsum("ta,ntc->nac", QNULL, scaled, optimize=True).reshape(len(raw), -1)
        if not np.isfinite(reduced).all():
            raise ValueError("canonical signatures contain nonfinite values")
        reduced.setflags(write=False)
        return reduced

    @classmethod
    def _build_canonical_templates(cls, weights):
        """Build one immutable full-availability response bank for all masks."""
        raw, ids, boundaries = [], {"torque": [], "bias": [], "load": []}, {}
        for onset in range(PRE, LENGTH):
            for i, site in enumerate(weights["native_sites"]):
                raw.append(cls._step_raw_signature(weights["native_response"][i], onset))
                ids["torque"].append((str(site), int(onset)))
        boundaries["torque"] = (0, len(raw))
        for onset in range(PRE, LENGTH):
            for pmu in range(8):
                for duration in (20, 21, 22, 23, None):
                    raw.append(cls._bias_raw_signature(
                        pmu, onset, None if duration is None else onset+duration))
                    ids["bias"].append((pmu, int(onset), duration))
        boundaries["bias"] = (boundaries["torque"][1], len(raw))
        for onset in range(PRE, LENGTH):
            for i, site in enumerate(weights["native_load_sites"]):
                response = np.asarray(weights["native_load_response"][i], dtype=float)
                for sign in (-1., 1.):
                    raw.append(cls._load_raw_signature(response, onset, sign))
                    ids["load"].append((str(site), int(onset), int(sign)))
        boundaries["load"] = (boundaries["bias"][1], len(raw))
        raw_bank = np.asarray(raw, dtype=float)
        raw_bank.setflags(write=False)
        reduced = cls._canonicalize_raw_signatures(raw_bank)
        ids = {name: tuple(values) for name, values in ids.items()}
        return {"raw": raw_bank, "reduced": reduced, "ids": ids,
                "boundaries": boundaries}

    @staticmethod
    def _project_canonical_bank(mask, raw_bank, reduced):
        """Batch-project templates; repair phase branches on observed times.

        Magnitude channels are mapped from the canonical QNULL bank in one
        batch. Phase unwrap can depend on missing-report gaps, so its channels
        are recomputed in vectorized batches over all signatures for that PMU.
        This preserves AvailableProjection exactly without a Python loop over
        the thousands of candidate responses.
        """
        raw = np.asarray(raw_bank, dtype=float)
        projected = mask.basis_from_reduced(np.asarray(reduced, dtype=float), QNULL).copy()
        row_start = 0
        for pmu, channel, times, qnull in mask._channels:
            width = qnull.shape[1]
            if channel in (1, 3):
                values = raw[:, times, pmu, channel].copy()
                if channel == 1:
                    values = np.unwrap(values, axis=1)
                else:
                    values = np.rad2deg(np.unwrap(np.deg2rad(values), axis=1))
                piece = (values/float(SCALE[channel])) @ qnull
                projected[row_start:row_start+width, :] = piece.T
            row_start += width
        if row_start != projected.shape[0]:
            raise ValueError("available projection channel blocks do not fill output")
        return projected

    def set_load_history(self, history):
        """Copy the accepted JointLoad ledger for conditional prediction.

        Entries are expected to contain ``index`` (native template row),
        ``onset``, ``site`` and optional ``end``. A stored amplitude estimate
        is intentionally ignored: history uses TRAIN ``load_mean`` and
        ``load_variance`` like the torque and bias histories.
        """
        self.load_history = [dict(item) for item in history]

    def _geometry(self, pattern):
        key = np.asarray(pattern, dtype=bool).tobytes()
        if key in self.geometry:
            self.geometry.move_to_end(key)
            return self.geometry[key]
        mask = AvailableProjection(pattern, excludephase39=not bool(
            self.weights.get("include_current_phase39", False)))
        if len(mask.active_pmus) < 4:
            return None
        base = conditional_model(self.weights, mask)
        onsets = np.arange(PRE, LENGTH, dtype=int)
        bank = self._canonical_templates
        reduced = bank["reduced"]
        torque_ids = bank["ids"]["torque"]
        bias_ids = bank["ids"]["bias"]
        load_ids = bank["ids"]["load"]
        live_pmus = {pmu for pmu in range(8) if pattern[PRE:, pmu].sum() >= 3}
        # Transform the immutable canonical bank in batches for this specific
        # availability pattern; no per-candidate unwrap or projection loop.
        torque_h = self._project_canonical_bank(
            mask, bank["raw"][slice(*bank["boundaries"]["torque"])],
            reduced[slice(*bank["boundaries"]["torque"])])
        bias_h = self._project_canonical_bank(
            mask, bank["raw"][slice(*bank["boundaries"]["bias"])],
            reduced[slice(*bank["boundaries"]["bias"])])
        load_h = self._project_canonical_bank(
            mask, bank["raw"][slice(*bank["boundaries"]["load"])],
            reduced[slice(*bank["boundaries"]["load"])])
        all_h = np.column_stack((torque_h, bias_h, load_h))
        base_inv_h = base.solve(all_h)
        nt, nb = torque_h.shape[1], bias_h.shape[1]
        item = {"mask": mask, "base": base, "onsets": onsets,
                "torque_ids": torque_ids, "bias_ids": bias_ids, "load_ids": load_ids,
                "live_pmus": live_pmus,
                "all_h": all_h, "base_inv_h": base_inv_h,
                "base_norm_h": np.maximum(0., np.einsum("ij,ij->j", all_h, base_inv_h)),
                "slices": {"torque": slice(0, nt), "bias": slice(nt, nt+nb),
                           "load": slice(nt+nb, all_h.shape[1])}}
        self.geometry[key] = item
        if len(self.geometry) > 4:
            self.geometry.popitem(last=False)
        return item

    def _history(self, y, window_start, geom):
        mask = geom["mask"]
        tail = int(self.weights["native_response"].shape[1])
        pulse_items = [p for p in self.pulses
                       if p.get("end") is None or window_start-int(p["end"]) < tail]
        bias_items = [b for b in self.biases
                      if b.get("end") is None or window_start-int(b["end"]) < LENGTH]
        load_tail = int(self.weights["native_load_response"].shape[1])
        load_items = [h for h in self.load_history
                      if h.get("end") is None or window_start-int(h["end"]) < load_tail]
        pulse_sigs = [self._signature_helper._pulse_signature(
            int(np.flatnonzero(self.weights["native_sites"] == p["site"])[0]),
            p["onset"], p.get("end"), window_start, mask) for p in pulse_items]
        bias_sigs = [JointTorque._bias_signature(
            b["pmu_index"], b["onset"], b.get("end"), window_start, mask)
            for b in bias_items]
        load_sigs = [self._load_history_signature(h, window_start, mask) for h in load_items]
        mu = np.zeros_like(y)
        factors = []
        pmean = float(self.weights["pulse_mean"])
        pvar = max(0., float(self.weights["pulse_variance"]))
        bmean = float(self.weights.get("bias_mean", 0.))
        bvar = max(0., float(self.weights.get("bias_variance", 0.)))
        lmean = float(self.weights["load_mean"])
        lvar = max(0., float(self.weights["load_variance"]))
        for item, sig in zip(pulse_items, pulse_sigs, strict=True):
            mu += pmean*sig
            if pvar:
                factors.append(np.sqrt(pvar)*sig)
        for item, sig in zip(bias_items, bias_sigs, strict=True):
            mu += bmean*sig
            if bvar:
                factors.append(np.sqrt(bvar)*sig)
        for item, sig in zip(load_items, load_sigs, strict=True):
            mu += lmean*sig
            if lvar:
                factors.append(np.sqrt(lvar)*sig)
        history = np.column_stack(factors) if factors else np.empty((len(y), 0))
        return (y-mu, _WoodburyHistoryGaussian(geom["base"], history),
                pulse_items, pulse_sigs, bias_items, bias_sigs, load_items, load_sigs)

    def _load_history_signature(self, item, window_start, mask):
        sites = np.asarray(self.weights["native_load_sites"]).astype(str)
        if item.get("index") is not None:
            index = int(item["index"])
        else:
            found = np.flatnonzero(sites == str(item["site"]))
            if not len(found):
                raise ValueError(f"accepted load site {item['site']!r} is absent from native bank")
            index = int(found[0])
        response = self.weights["native_load_response"][index]
        onset = int(item["onset"])-int(window_start)
        end = None if item.get("end") is None else int(item["end"])-int(window_start)
        raw = self._load_raw_signature(response, onset, 1., end=end)
        return mask.apply(raw)

    @staticmethod
    def _cached_stats(residual, cov, geom, family, column_indices=None, mean=1., variance=0.,
                      shared_residual_solve=None):
        """Positive-Gaussian evidence from cached base solves + exact Woodbury correction."""
        sl = geom["slices"][family]
        if column_indices is None:
            base_inv = geom["base_inv_h"][:, sl]
            base_norm = geom["base_norm_h"][sl]
            h = geom["all_h"][:, sl]
        else:
            indices = sl.start+np.asarray(column_indices, dtype=int)
            if not len(indices):
                return np.empty(0), np.empty(0)
            base_inv = geom["base_inv_h"][:, indices]
            base_norm = geom["base_norm_h"][indices]
            h = geom["all_h"][:, indices]
        if h.shape[1] == 0:
            return np.empty(0), np.empty(0)
        if shared_residual_solve is None:
            base_inv_r = cov.base.solve(residual)
            history_core_r = (cov._core_solve(cov.history_factors.T@base_inv_r)
                              if cov.history_factors.shape[1] else None)
        else:
            base_inv_r, history_core_r = shared_residual_solve
        history = cov.history_factors
        if history.shape[1]:
            cross = history.T@base_inv
            q = base_inv.T@residual-cross.T@history_core_r
            correction = np.sum(cross*cov._core_solve(cross), axis=0)
            d = np.maximum(0., base_norm-correction)
        else:
            q = base_inv.T@residual
            d = np.maximum(0., base_norm)
        return np.asarray(log_evidence(q, d, mean, variance)), np.asarray(
            posterior_mean(q, d, mean, variance))

    @staticmethod
    def _candidate_stats(residual, cov, signatures, mean, variance):
        if signatures.shape[1] == 0:
            return np.empty(0), np.empty(0)
        inv = cov.solve(signatures)
        q = signatures.T @ cov.solve(residual)
        d = np.maximum(0., np.einsum("ij,ij->j", signatures, inv))
        return np.asarray(log_evidence(q, d, mean, variance)), np.asarray(
            posterior_mean(q, d, mean, variance))

    @staticmethod
    def _onset_grid(window_start):
        """Integer candidate onsets visible in the latest 48-report window."""
        return np.arange(int(window_start)+PRE, int(window_start)+LENGTH, dtype=int)

    @staticmethod
    def _source_marginals(log_evidence_by_onset_source):
        """Integrate uniform onset mass separately for each source."""
        values = np.asarray(log_evidence_by_onset_source, dtype=float)
        if values.ndim != 2 or values.shape[0] == 0 or values.shape[1] == 0:
            raise ValueError("candidate evidence must be a nonempty onset-by-source matrix")
        return logsumexp(values, axis=0)-np.log(values.shape[0])

    @staticmethod
    def _load_raw_signature(response, onset, sign, length=LENGTH, end=None):
        """Shift a native load response into a shared causal window."""
        values = np.asarray(response, dtype=float)
        raw = np.zeros((int(length), 8, 4), dtype=float)
        changes = [(int(onset), float(sign))]
        if end is not None:
            changes.append((int(end), -float(sign)))
        for origin, direction in changes:
            first = max(0, origin)
            if first < int(length) and len(values):
                ix = np.minimum(np.arange(first, int(length))-origin, len(values)-1)
                raw[first:] += direction*values[ix]
        return raw

    @staticmethod
    def _end_grid(onsets, birth, current):
        return [int(value) for value in onsets if int(birth) <= int(value) <= int(current)]

    @staticmethod
    def _map_label(logmass):
        """Choose one joint label and compare it with every other label."""
        if not logmass:
            raise ValueError("at least one posterior label is required")
        normalizer = float(logsumexp(list(logmass.values())))
        selected = max(logmass, key=logmass.get)
        others = [value for label, value in logmass.items() if label != selected]
        odds = float(logmass[selected]-logsumexp(others)) if others else np.inf
        return selected, odds, float(np.exp(logmass[selected]-normalizer))

    def _score(self, raw):
        window = np.asarray(raw[-LENGTH:], dtype=float)
        pattern = window[:, :, 4] > .5
        geom = self._geometry(pattern)
        if geom is None:
            return None
        mask = geom["mask"]
        y = mask.apply(window[:, :, :4])
        window_start = len(raw)-LENGTH
        (residual, cov, pulse_items, pulse_sigs, bias_items, bias_sigs,
         load_items, load_sigs) = self._history(
            y, window_start, geom)
        onsets = self._onset_grid(window_start)
        base_inv_r = cov.base.solve(residual)
        history_core_r = (cov._core_solve(cov.history_factors.T@base_inv_r)
                          if cov.history_factors.shape[1] else None)
        shared_solve = (base_inv_r, history_core_r)
        logmass: dict[tuple, float] = {}
        label_data: dict[tuple, dict] = {}
        duration_prior = {20: 1/41, 21: 1/41, 22: 1/41, 23: 1/41, None: 37/41}

        # Each source is a separate posterior label. Onsets are marginalized
        # within that label before the maximum label and its odds are chosen.
        t_lbf, t_amp = self._cached_stats(
            residual, cov, geom, "torque", mean=float(self.weights["pulse_mean"]),
            variance=float(self.weights["pulse_variance"]), shared_residual_solve=shared_solve)
        active_torque_sites = {str(p["site"]) for p in pulse_items if p.get("end") is None}
        eligible_torque = sorted({site for site, _ in geom["torque_ids"]}-active_torque_sites)
        n_torque = len(eligible_torque)
        t_marginals = {}
        for site in eligible_torque:
            ix = [i for i, key in enumerate(geom["torque_ids"]) if key[0] == site]
            t_marginals[site] = float(logsumexp(t_lbf[ix])-np.log(len(ix)))
            label = ("torque", site)
            logmass[label] = np.log(P_TORQUE)-np.log(n_torque)+t_marginals[site]
            best = max(ix, key=lambda i: t_lbf[i])
            label_data[label] = {"onset": window_start+geom["torque_ids"][best][1],
                                 "amplitude": float(t_amp[best])}
        if not eligible_torque:
            logmass[("torque_unavailable", "")] = np.log(P_TORQUE)

        # PMU labels integrate both onset and duration, with fixed TRAIN
        # positive-amplitude moments and the generator's duration prior.
        active_bias_pmus = {int(b["pmu_index"]) for b in bias_items
                           if b.get("end") is None or int(b["end"]) >= len(raw)}
        eligible_bias = sorted({key[0] for key in geom["bias_ids"]
                                if key[0] in geom["live_pmus"]}-active_bias_pmus)
        b_lbf, b_amp = self._cached_stats(
            residual, cov, geom, "bias", mean=float(self.weights.get("bias_mean", 1.)),
            variance=float(self.weights.get("bias_variance", 0.)),
            shared_residual_solve=shared_solve)
        b_marginals = {}
        for pmu in eligible_bias:
            ix = [i for i, key in enumerate(geom["bias_ids"]) if key[0] == pmu]
            weighted = np.asarray([b_lbf[i]-np.log(len(onsets))+
                                   np.log(duration_prior[geom["bias_ids"][i][2]]) for i in ix])
            b_marginals[pmu] = float(logsumexp(weighted))
            label = ("bias", pmu)
            logmass[label] = np.log(P_BIAS)-np.log(len(eligible_bias))+b_marginals[pmu]
            joint = np.asarray([b_lbf[i]+np.log(duration_prior[geom["bias_ids"][i][2]])
                                for i in ix])
            best = ix[int(np.argmax(joint))]
            label_data[label] = {"onset": window_start+geom["bias_ids"][best][1],
                                 "duration": geom["bias_ids"][best][2],
                                 "pmu_index": pmu, "amplitude": float(b_amp[best])}
        if not eligible_bias:
            logmass[("bias_unavailable", "")] = np.log(P_BIAS)

        # Load responses are onset-shifted just like the torque and bias
        # candidates, and load source remains its own competing label.
        load_lbf, _ = self._cached_stats(
            residual, cov, geom, "load", mean=float(self.weights["load_mean"]),
            variance=float(self.weights["load_variance"]), shared_residual_solve=shared_solve)
        load_sites = sorted({key[0] for key in geom["load_ids"]})
        load_marginals = {}
        for site in load_sites:
            ix = [i for i, key in enumerate(geom["load_ids"]) if key[0] == site]
            load_marginals[site] = float(logsumexp(load_lbf[ix])-np.log(len(ix)))
            label = ("load", site)
            logmass[label] = np.log(LOAD_PRIOR)-np.log(len(load_sites))+load_marginals[site]
            best = max(ix, key=lambda i: load_lbf[i])
            label_data[label] = {"onset": window_start+geom["load_ids"][best][1]}

        active = [p for p in pulse_items if p.get("end") is None]
        active += [b for b in bias_items if b.get("end") is None
                   and len(raw)-1-int(b["onset"]) >= self.bias_duration_bounds[0]]
        p_continue = P_CONTINUE if active else P_CONTINUE+P_END
        logmass[("continue", "")] = np.log(p_continue)
        # Integrate end time over all available points at/after each birth.
        # Mean and amplitude variance are the same TRAIN moments as history.
        end_details = []
        if active:
            end_each = P_END/len(active)
            records = ([('torque', item, sig, float(self.weights["pulse_variance"]),
                         float(self.weights["pulse_mean"]))
                        for item, sig in zip(pulse_items, pulse_sigs, strict=True)] +
                       [('bias', item, sig, float(self.weights.get("bias_variance", 0.)),
                         float(self.weights.get("bias_mean", 1.)))
                        for item, sig in zip(bias_items, bias_sigs, strict=True)] +
                       [('load', item, sig, float(self.weights["load_variance"]),
                         float(self.weights["load_mean"]))
                        for item, sig in zip(load_items, load_sigs, strict=True)])
            continued_ll = cov.logpdf(residual)
            current_report = len(raw)-1
            for kind, item, sig, variance, mean in records:
                if (kind == "load" or item.get("end") is not None or
                    (kind == "bias" and len(raw)-1-int(item["onset"]) < self.bias_duration_bounds[0])):
                    continue
                other_mean = sum((row[4]*row[2]
                                  for row in records if row[1] is not item),
                                 np.zeros_like(y))
                other_factors = [row[2]*np.sqrt(max(0., row[3])) for row in records
                                 if row[1] is not item and row[3] > 0]
                end_support = (np.arange(int(item["onset"])+self.bias_duration_bounds[0],
                                         int(item["onset"])+self.bias_duration_bounds[1]+1)
                               if kind == "bias" else onsets)
                end_onsets = self._end_grid(end_support, item["onset"], current_report)
                if not end_onsets:
                    continue
                endpoint_likelihoods = []
                for end_onset in end_onsets:
                    ended_raw = (self._signature_helper._pulse_signature(
                        int(np.flatnonzero(self.weights["native_sites"] == item["site"])[0]),
                        item["onset"], end_onset, window_start, mask) if kind == "torque" else
                        JointTorque._bias_signature(item["pmu_index"], item["onset"],
                                                    end_onset, window_start, mask))
                    factors = list(other_factors)
                    if variance > 0:
                        factors.append(ended_raw*np.sqrt(variance))
                    fac = np.column_stack(factors) if factors else np.empty((len(y), 0))
                    model = _WoodburyHistoryGaussian(geom["base"], fac)
                    ll_end = model.logpdf(y-other_mean-mean*ended_raw)
                    endpoint_likelihoods.append(ll_end-continued_ll)
                best_end_index = int(np.argmax(endpoint_likelihoods))
                identity = item.get("site", item.get("pmu_index"))
                end_label = ("end", kind, str(identity), int(item["onset"]))
                logmass[end_label] = (np.log(end_each) +
                                      float(logsumexp(endpoint_likelihoods))-
                                      np.log(len(endpoint_likelihoods)))
                label_data[end_label] = {"item": item, "end": end_onsets[best_end_index]}
        selected, log_odds, selected_posterior = self._map_label(logmass)
        threshold = float(self.weights["threshold"])
        event = None
        kind = selected[0]
        if kind == "torque" and log_odds >= threshold:
            data = label_data[selected]
            # A pure torque label cannot exclude a concurrent instrument loss
            # until the registered ±10-report association aperture has closed.
            # Keep evaluating the same data; do not commit or rewrite an alarm.
            if len(raw)-1-int(data["onset"]) < self.torque_association_radius:
                return None
            event = {"code": 3, "source": selected[1],
                         "onset_est": int(data["onset"]), "amplitude_scale": float(data["amplitude"]),
                         "route": "joint_changepoint", "log_posterior_odds": log_odds,
                         "posterior": selected_posterior}
        elif kind == "bias" and log_odds >= threshold:
                data = label_data[selected]
                pmu, onset, duration = data["pmu_index"], data["onset"], data["duration"]
                event = {"code": 7, "source": f"PMU{PMU_BUSES[pmu]}",
                         "pmu": f"PMU{PMU_BUSES[pmu]}", "pmu_index": int(pmu),
                         "onset_est": int(onset), "amplitude_scale": float(data["amplitude"]),
                         "route": "joint_changepoint", "log_posterior_odds": log_odds,
                         "posterior": selected_posterior}
                if duration is not None:
                    event["input_end"] = int(onset+duration)
                    self.biases.append({"pmu_index": int(pmu), "onset": int(onset),
                                        "end": int(onset+duration),
                                        "scale": float(data["amplitude"])})
                else:
                    self.biases.append({"pmu_index": int(pmu), "onset": int(onset),
                                        "end": None, "scale": float(data["amplitude"])})
        if event is not None:
            event["detected"] = int(len(raw)-1)
            event["published"] = int(len(raw)-1)
            self.last_alarm = int(len(raw)-1)
            if int(event["code"]) == 3:
                self.pulses.append({"site": event["source"], "onset": int(event["onset_est"]),
                                    "end": None, "scale": float(event["amplitude_scale"])})
        if kind == "end" and log_odds >= 0.:
            # End labels update state only; published births are immutable.
            label_data[selected]["item"]["end"] = int(label_data[selected]["end"])
        return event

    def update(self, raw, transitions=()):
        """Score only the newest causal window and return newly published alarms."""
        x = np.asarray(raw, dtype=float)
        if x.ndim != 3 or x.shape[1:] != (8, 5) or not np.isfinite(x).all():
            raise ValueError("expected finite prefix with shape T x 8 x 5")
        if (self._last_prefix is not None and
                (len(x) < len(self._last_prefix) or
                 not np.array_equal(x[:len(self._last_prefix)], self._last_prefix))):
            self.pulses.clear(); self.biases.clear(); self.load_history.clear(); self.geometry.clear()
            self.cursor = 0; self.last_alarm = -1; self._last_prefix = None
        if len(x) == self.cursor:
            return []
        self.cursor = len(x)
        self._last_prefix = x.copy()
        if len(x) < LENGTH:
            return []
        onset_start = len(x)-LENGTH+PRE
        if any(onset_start <= int(t[0]) < len(x) for t in transitions):
            return []
        self._load()
        result = self._score(x)
        return [result] if result is not None else []


def build(weights=None):
    """Build this research decoder without changing the canonical observer."""
    return JointChangePoint(weights)
