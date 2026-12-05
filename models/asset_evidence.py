"""Ranked asset evidence derived from the frozen physical response bank.

Each onset hypothesis is evaluated once on its complete causal prefix, so
overlapping publication windows are never counted twice.
"""
from __future__ import annotations

import numpy as np
from collections import OrderedDict

from models.rival_evidence import BIN, FUTURE, PAST


class AssetEvidence:
    """Expose all torque source alternatives from an already fitted reader.

    ``fitted`` is a fitted rival reader (or a PhysicalEvidence instance). The
    fourth return value is a mapping with ``sites``, ``onsets``, ``margin`` and
    ``pmus`` arrays, each of shape ``(N, 8)``. ``ranked`` additionally carries
    per-publication source score diagnostics for code 3.
    """

    def __init__(self, fitted):
        self.evidence = getattr(fitted, "evidence", fitted)
        self._whitened = OrderedDict()

    def evaluate(self, raw, pubs):
        feat, sites, onsets = self.evidence.evaluate(raw, pubs)
        pubs = np.asarray(pubs, dtype=int)
        n = len(pubs)
        out_sites = np.asarray(sites).copy()
        out_onsets = np.asarray(onsets).copy()
        margin = np.zeros((n, 8), dtype=float)
        pmus = np.full((n, 8), "", dtype="<U14")
        ranked = np.empty((n, 8), dtype=object)
        ranked.fill(None)
        if n:
            raw = np.asarray(raw)
            for row, pub in enumerate(pubs):
                loss_site = str(sites[row, 5])
                loss_onset = int(onsets[row, 5]) if loss_site else None
                entries, mixed_entries = self._accumulate_torque(
                    raw, int(pub), int(onsets[row, 3]), loss_onset)
                ranked[row, 3] = entries
                ranked[row, 6] = mixed_entries
                if entries:
                    best = entries[0]
                    second = entries[1]["score"] if len(entries) > 1 else best["score"]
                    out_sites[row, 3], out_onsets[row, 3] = best["site"], best["onset"]
                    margin[row, 3] = best["score"] - second
                else:
                    out_sites[row, 3], out_onsets[row, 3] = "", int(pub)
        # A mixed event requires a torque onset compatible with a directly
        # observed loss onset. The common reader supplies the loss source.
        for row in range(n):
            pmu = str(sites[row, 5])
            compatible = ranked[row, 6]
            loss_onset = int(onsets[row, 5])
            if compatible and pmu:
                out_sites[row, 6] = compatible[0]["site"]
                out_onsets[row, 6] = min(int(compatible[0]["onset"]), loss_onset)
                pmus[row, 6] = pmu
                margin[row, 6] = compatible[0]["score"] - (compatible[1]["score"] if len(compatible)>1 else compatible[0]["score"])
                ranked[row, 6] = tuple(compatible)
            else:
                out_sites[row, 6] = ""
                out_onsets[row, 6] = pubs[row]
        return feat, sites, onsets, {
            "sites": out_sites, "onsets": out_onsets, "margin": margin,
            "pmus": pmus, "ranked": ranked,
        }

    @staticmethod
    def _bin_means(raw, start, count, anchor):
        """Four-report binned, wrapped increments relative to the pre-onset bin."""
        from models.rival_evidence import CHANNEL_SCALE, PERIODS
        refbin = np.asarray(raw[anchor:anchor+BIN, :, :4], dtype=float)
        if len(refbin) != BIN:
            return None
        x = np.asarray(raw[start:start+count*BIN, :, :4], dtype=float)
        if len(x) != count*BIN:
            return None
        ref = refbin[0]
        d = x - ref[None, :, :]
        for col, period in PERIODS.items():
            d[..., col] = (d[..., col] + period/2) % period - period/2
        baseline = refbin - ref[None, :, :]
        for col, period in PERIODS.items():
            baseline[..., col] = (baseline[..., col] + period/2) % period - period/2
        baseline = baseline.mean(axis=0)
        delta = d.reshape(count, BIN, 8, 4).mean(axis=1) - baseline[None, :, :]
        return delta.reshape(count, 32) / np.tile(CHANNEL_SCALE, 8)

    def _accumulate_torque(self, raw, pub, base_onset, loss_onset=None):
        """Score one onset against all source templates using each prefix bin once.

        Onset proposals are a fixed ±6-report grid around the causal profile
        onset. For each proposal, a single joint Gaussian is evaluated on its
        completed post-onset bins. Nested prefixes use leading covariance
        blocks; no overlapping publication scores are summed.
        """
        from scipy.linalg import solve_triangular
        if not len(self.evidence.templates):
            return (), ()
        ids = np.flatnonzero((self.evidence.families == 3) & (self.evidence.times == 0))
        if not len(ids):
            return (), ()
        names = self.evidence.candidates[ids]
        unique = np.unique(names)
        proposals = sorted(set(int(base_onset + d) for d in (-6, -3, 0, 3, 6)))
        scores_by_site = {str(name): (-np.inf, int(base_onset)) for name in unique}
        mixed_by_site = {str(name): (-np.inf, int(base_onset)) for name in unique}
        proposals = [(tau, min(FUTURE, (pub-tau+1)//BIN)) for tau in proposals]
        proposals = [(tau, m) for tau, m in proposals
                     if tau-PAST*BIN >= 0 and m >= 1]
        if not proposals:
            return (), ()
        selected_taus = {tau for tau, _ in proposals
                         if loss_onset is not None and abs(tau-loss_onset) <= 10}
        # One shared terminal mask across the union of windows prevents source
        # rankings from changing when individual PMUs drop out mid-prefix.
        start = min(tau-PAST*BIN for tau, _ in proposals)
        end = max(tau+m*BIN for tau, m in proposals)
        observed = raw[start:end]
        live = np.all(observed[:, :, 4] > .5, axis=0)
        live &= np.all(np.isfinite(observed[:, :, :4]), axis=(0, 2))
        bits = sum((1 << j) for j in np.flatnonzero(live))
        if not bits:
            return (), ()
        keep, mp, mf, gain, chol, _, _ = self.evidence._operators(bits, "both")
        for tau, m in proposals:
            anchor = tau - BIN
            past = self._bin_means(raw, tau - PAST*BIN, PAST-1, anchor)
            future = self._bin_means(raw, tau, m, anchor)
            # Both intervals must be fully observed to share a stable covariance.
            if past is None or future is None:
                continue
            past = past[:, keep].reshape(-1)
            future = future[:, keep].reshape(-1)
            channels = int(keep.sum())
            d = m * channels
            residual = future - (mf[:d] + (past-mp) @ gain[:, :d])
            c, lower = chol
            factor = c[:d, :d] if lower else c[:d, :d].T
            white = solve_triangular(factor, residual, lower=True, check_finite=False)
            cache_key = (int(bits), int(m))
            wh = self._whitened.get(cache_key)
            if wh is None:
                h = self.evidence.templates[ids, :m, :][:, :, keep].reshape(len(ids), d)
                wh = solve_triangular(factor, h.T, lower=True, check_finite=False).T
                if len(self._whitened) >= 56:
                    self._whitened.popitem(last=False)
                self._whitened[cache_key] = wh
            else:
                self._whitened.move_to_end(cache_key)
            dot = wh @ white
            norm = np.einsum("ij,ij->i", wh, wh).clip(min=1.e-12)
            amp = np.clip(dot / norm, 0., 2.)
            profiled = amp*dot - .5*amp*amp*norm
            # Null terms cancel in the likelihood ratio, including for the
            # leading covariance block as the prefix grows.
            ll = profiled
            for name in unique:
                local = np.flatnonzero(names == name)
                best = float(np.max(ll[local]) - np.log(max(1, len(unique)*len(local))))
                old_score, old_tau = scores_by_site[str(name)]
                if best > old_score or (best == old_score and abs(tau-base_onset) < abs(old_tau-base_onset)):
                    scores_by_site[str(name)] = (best, tau)
                if tau in selected_taus:
                    mix_score, mix_tau = mixed_by_site[str(name)]
                    if best > mix_score or (best == mix_score and abs(tau-base_onset) < abs(mix_tau-base_onset)):
                        mixed_by_site[str(name)] = (best, tau)
        def ordered(scores):
            return tuple(sorted((dict(site=site, onset=onset, score=float(score))
                                 for site, (score, onset) in scores.items() if np.isfinite(score)),
                                key=lambda x: (-x["score"], x["site"], x["onset"])))
        return ordered(scores_by_site), ordered(mixed_by_site)
