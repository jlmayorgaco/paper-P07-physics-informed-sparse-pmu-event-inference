"""Causal profile likelihoods for competing interventions on the ANDES graph.

The state of the continuation is represented by a conditional Gaussian law for
phasor increments. Its mean and covariance are fitted to TRAIN windows of
quiet operation and recovery without a new intervention. The same available
phasors and continuation law are used for every rival in one decision.
"""
from __future__ import annotations

from collections import OrderedDict
from pathlib import Path

import numpy as np
from scipy.linalg import cho_factor, cho_solve

PMUS = np.array([2, 5, 6, 10, 19, 22, 29, 39])
BIN = 4
PAST = 4
FUTURE = 7
LENGTH = (PAST + FUTURE) * BIN
CHANNEL_SCALE = np.array([.001, .001, 4., .01])
# The angular coordinates are radians for voltage and degrees for current.
PERIODS = {1: 2 * np.pi, 3: 360.}
FEATURES = ("profile_log_score", "explained_fraction", "site_margin",
            "amplitude", "reports_since_onset", "available_fraction",
            "new_loss", "torque_gain", "continuation_mean_square")


def _blocks(raw, pubs):
    indices = pubs[:, None] + np.arange(1-LENGTH, 1)
    window = np.asarray(raw[indices], dtype=np.float64)
    valid = (window[..., 4] > .5) & np.all(np.isfinite(window[..., :4]), axis=-1)
    observations = np.where(valid[..., None], window[..., :4], 0.)
    anchor = observations[:, (PAST-1)*BIN:(PAST-1)*BIN+1]
    delta = observations - anchor
    for col, period in PERIODS.items():
        delta[..., col] = (delta[..., col] + period/2) % period - period/2
    # Comparisons use only sites present throughout this window. The availability
    # flag itself remains observed throughout, including a loss and its return.
    means = (delta.reshape(len(pubs), PAST+FUTURE, BIN, 8, 4).mean(axis=2)
             / CHANNEL_SCALE)
    means -= means[:, PAST-1:PAST].copy()
    bits = valid.all(axis=1).astype(int) @ (1 << np.arange(len(PMUS)))
    mask = window[..., 4] > .5
    edges = mask[:, :-1] & ~mask[:, 1:]
    new_losses = edges[:, PAST*BIN-1:]
    return means.reshape(len(pubs), PAST+FUTURE, 32), bits, new_losses


class PhysicalEvidence:
    def __init__(self, path=None):
        if path is None:
            from reproducibility.bootstrap import DEFAULT_RUNTIME
            path = Path(DEFAULT_RUNTIME) / "src/bayes_v3/native_bank.npz"
        with np.load(path, allow_pickle=False) as bank:
            self.codes = bank["codes"].tolist()
            self.sites = bank["sites"].tolist()
            response = bank["response"].copy()
            valid_reports = bank["valid_reports"].tolist()
        # The benchmark bias is one joint offset in local log|V| and |I|.
        bias = np.zeros((8, response.shape[1], 8, 4))
        for index, pmu in enumerate(PMUS):
            bias[index, :, index, [0, 2]] = np.array([.015, 25.])[:, None]
            self.sites.append(f"PMU{pmu}")
            self.codes.append(7)
            valid_reports.append(response.shape[1])
        response = np.concatenate((response, bias)) / CHANNEL_SCALE
        bank_rows, families, sites, offsets = [], [], [], []
        for row, (family, site) in enumerate(zip(self.codes, self.sites)):
            for offset in range(0, FUTURE*BIN, BIN):
                length = FUTURE*BIN-offset
                if length > valid_reports[row]:
                    continue
                trace = np.zeros((FUTURE*BIN, 8, 4))
                trace[offset:] = response[row, :length]
                bank_rows.append(trace.reshape(FUTURE, BIN, 32).mean(axis=1))
                families.append(family)
                sites.append(site)
                offsets.append(offset)
        self.templates = np.asarray(bank_rows)
        self.families = np.asarray(families)
        self.candidates = np.asarray(sites)
        self.times = np.asarray(offsets)
        self.mean = np.zeros((PAST-1+FUTURE)*32)
        self.cov = np.eye(len(self.mean))
        self.background_fit = {}
        self.loss_log_ratio = 0.
        self._cache = OrderedDict()

    def _fit_paired_responses(self, records, design):
        """Estimate an alternate site response from matched TRAIN integrations.

        Average within each parent first, so extra strengths/views cannot give
        its operating point disproportionate weight. A nominal graph signature
        remains available for every site, including those absent from TRAIN.
        """
        controls = {r["matched_family"]: i for i, r in enumerate(design)
                    if r.get("arm") == "no_second" and "matched_family" in r}
        responses = {}
        for i, row in enumerate(design):
            family = row.get("matched_family")
            if family not in controls or row.get("overlay") or len(row["truth"]) != 2:
                continue
            event = row["truth"][-1]
            code, site = int(event["code"]), event["source"]
            if code not in (1, 2, 3, 4) or not np.any((self.families == code) & (self.candidates == site)):
                continue
            onset = int(event["onset"])
            end = onset + FUTURE*BIN
            if end > int(event["end"]):
                continue
            control = records[controls[family]]
            if not np.allclose(records[i][:onset], control[:onset], rtol=0., atol=1.e-6):
                raise ValueError(f"Unmatched prehistory: {family} / {site}")
            delta = np.asarray(records[i][onset:end, :, :4], dtype=float) - control[onset:end, :, :4]
            for col, period in PERIODS.items():
                delta[...,col] = (delta[...,col]+period/2) % period-period/2
            multiplier = float(event["strength"])/.1 if code in (3,4) else 1.
            if multiplier <= 0:
                raise ValueError("The matched study requires a positive intervention multiplier")
            responses.setdefault((code,site), {}).setdefault(family, []).append(delta/(CHANNEL_SCALE*multiplier))
        new, codes, sites, offsets = [], [], [], []
        for (code, site), grouped in responses.items():
            trace = np.mean([np.mean(samples, axis=0) for samples in grouped.values()], axis=0)
            for offset in range(0, FUTURE*BIN, BIN):
                aligned = np.zeros_like(trace)
                aligned[offset:] = trace[:len(trace)-offset]
                new.append(aligned.reshape(FUTURE, BIN, 32).mean(axis=1))
                codes.append(code)
                sites.append(site)
                offsets.append(offset)
        if new:
            self.templates = np.concatenate([self.templates, new])
            self.families = np.concatenate([self.families, codes])
            self.candidates = np.concatenate([self.candidates, sites])
            self.times = np.concatenate([self.times, offsets])
        return {f"{code}/{site}":len(parents) for (code,site), parents in responses.items()}

    def fit_background(self, records, design):
        """Use each physical parent once; labelled active periods are excluded."""
        if self.background_fit:
            raise RuntimeError("Create a new PhysicalEvidence before refitting")
        paired = self._fit_paired_responses(records, design)
        blocks, parents = [], set()
        mask_counts = np.zeros((2, 2), dtype=int)
        recovery_count = 0
        for raw, row in zip(records, design, strict=True):
            probe = np.arange(LENGTH-1, len(raw), BIN)
            mask_at = np.asarray(raw)[...,4] > .5
            dropped = np.zeros(len(mask_at), dtype=bool)
            dropped[1:] = np.any(mask_at[:-1] & ~mask_at[1:], axis=1)
            edges_cumulative = np.r_[0, np.cumsum(dropped)]
            observed = (edges_cumulative[probe+1]-edges_cumulative[probe+1-BIN*FUTURE]) > 0
            loss_episode = np.zeros(len(probe), dtype=bool)
            for event in row["truth"]:
                if int(event["code"]) in (5, 6):
                    onset = int(event["onset"])
                    loss_episode |= (onset <= probe) & (probe < onset+BIN*FUTURE)
            np.add.at(mask_counts, (loss_episode.astype(int), observed.astype(int)), 1)
            parent = row["parent"]
            if parent in parents or any(e["code"] in (5, 6, 7) for e in row["truth"]):
                continue
            parents.add(parent)
            ends = np.arange(LENGTH-1, len(raw), 12)
            allowed = np.ones(len(ends), dtype=bool)
            recovering = np.zeros(len(ends), dtype=bool)
            for event in row["truth"]:
                last = int(event["end"])
                # An already cleared event may be in the past conditioning bins.
                allowed &= (ends < int(event["onset"])) | (ends - FUTURE*BIN >= last)
                recovering |= (ends >= last) & (ends < last+120)
            selected = []
            for idx in (np.flatnonzero(allowed & recovering), np.flatnonzero(allowed & ~recovering)):
                selected.extend(idx[np.linspace(0, len(idx)-1, min(len(idx), 8), dtype=int)])
            if not selected:
                continue
            b, mask, _ = _blocks(raw, ends[selected])
            recovery_count += int(recovering[selected][mask == 255].sum())
            b = b[mask == 255]
            if len(b):
                blocks.append(np.concatenate((b[:, :PAST-1], b[:, PAST:]), axis=1).reshape(len(b), -1))
        if not blocks or sum(map(len, blocks)) < 3:
            raise ValueError("Insufficient quiet/recovery TRAIN windows for a continuation fit")
        mat = np.concatenate(blocks)
        self.mean = mat.mean(axis=0)
        sample = np.cov(mat, rowvar=False)
        # Shrink towards independent channels in scaled units; retain a noise
        # floor for the binned measurement and its common reference.
        self.cov = .95 * sample + np.diag(.05*np.diag(sample) + 1./BIN)
        self._cache.clear()
        # Smooth the Bernoulli edge frequency under each hypothesis. Counting
        # correlated prefixes fits a working score; these are not independent trials.
        edge_probability = (mask_counts[:,1]+.5)/(mask_counts.sum(axis=1)+1.)
        self.loss_log_ratio = float(np.log(edge_probability[1]/edge_probability[0]))
        self.background_fit = dict(windows=len(mat), recovery_windows=recovery_count, parents=len(parents),
                                   availability_counts=mask_counts.tolist(), loss_log_ratio=self.loss_log_ratio,
                                   matched_train_parents_by_site=paired)
        return self

    def _operators(self, bits, channels):
        key = (int(bits), channels)
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]
        keep = np.repeat((bits & (1 << np.arange(8))) != 0, 4)
        keep[-1] = False  # unverified current phase at the last terminal
        if channels in ("v", "V", "voltage"):
            keep &= np.tile([True, True, False, False], 8)
        elif channels in ("i", "I", "current"):
            keep &= np.tile([False, False, True, True], 8)
        elif channels != "both":
            raise ValueError("channels must be V, I, or both")
        past = np.flatnonzero(np.tile(keep, PAST-1))
        future = (PAST-1)*32 + np.flatnonzero(np.tile(keep, FUTURE))
        cross = self.cov[np.ix_(past, future)]
        gain = cho_solve(cho_factor(self.cov[np.ix_(past, past)]), cross)
        variance = self.cov[np.ix_(future, future)] - cross.T @ gain
        chol = cho_factor((variance + variance.T)/2)
        templates = self.templates[:, :, keep].reshape(len(self.templates), -1)
        weighted = cho_solve(chol, templates.T).T
        energy = np.einsum("ij,ij->i", templates, weighted).clip(min=0)
        entry = (keep, self.mean[past], self.mean[future], gain, chol,
                 np.ascontiguousarray(weighted.T), energy)
        if len(self._cache) >= 12:
            self._cache.popitem(last=False)
        self._cache[key] = entry
        return entry

    def evaluate(self, raw, pubs, channels="both"):
        """Return features, candidate site and onset at each zero-based publication report."""
        pubs = np.asarray(pubs, dtype=int)
        if pubs.ndim != 1 or np.any(pubs < LENGTH-1) or np.any(pubs >= len(raw)):
            raise ValueError("evaluation needs a complete past/future window ending at each publication")
        n = len(pubs)
        feat = np.zeros((n, 8, len(FEATURES)))
        feat[:, 5:7, 0] = -30.
        sites = np.full((n, 8), "", dtype="<U14")
        onsets = np.broadcast_to(pubs[:, None], (n,8)).copy()
        if not n:
            return feat, sites, onsets
        bins, bitmask, edges = _blocks(np.asarray(raw), pubs)
        for bits in np.unique(bitmask):
            rows = np.where(bitmask == bits)[0]
            feat[rows, :, 5] = int(bits).bit_count()/8
            if not bits:
                continue
            keep, mp, mf, gain, chol, weights, norms = self._operators(bits, channels)
            obs = bins[rows][:, :, keep]
            past = obs[:, :PAST-1].reshape(len(rows), -1)
            future = obs[:, PAST:].reshape(len(rows), -1)
            residual = future - (mf + (past-mp) @ gain)
            null = np.einsum("ij,ij->i", residual, cho_solve(chol, residual.T).T)
            dot = residual @ weights
            amplitude = dot / np.maximum(norms, 1.e-12)
            # Known benchmark interventions have positive multipliers of their
            # signed native signatures. The bound avoids unlimited compensation.
            amplitude = np.clip(amplitude, 0., 2.)
            score = amplitude*dot - .5*amplitude**2*norms
            feat[rows, :, 8] = np.log1p(np.maximum(null, 0)/residual.shape[1])[:, None]
            for code in (1, 2, 3, 4, 7):
                candidates = self.families == code
                if code == 7:
                    available_sites = [f"PMU{pmu}" for j, pmu in enumerate(PMUS) if bits & (1 << j)]
                    candidates &= np.isin(self.candidates, available_sites)
                ids = np.flatnonzero(candidates)
                # Equal prior across the family's sites and then across available
                # shape/onset alternatives for each site. Use the best term of
                # that mixture rather than letting well-sampled sites win by count.
                unique, inverse, counts = np.unique(self.candidates[ids], return_inverse=True, return_counts=True)
                adjusted = score[:, ids] - np.log(len(unique)*counts[inverse])
                pos = np.argmax(adjusted, axis=1)
                candidate = ids[pos]
                best = adjusted[np.arange(len(rows)), pos]
                distinct = self.candidates[ids][None, :] != self.candidates[candidate][:, None]
                second = np.max(np.where(distinct, adjusted, -np.inf), axis=1)
                second = np.where(np.isfinite(second), second, best)
                feat[rows, code, 0] = best
                feat[rows, code, 1] = 2*score[np.arange(len(rows)), candidate]/np.maximum(null, 1.e-12)
                feat[rows, code, 2] = best-second
                feat[rows, code, 3] = amplitude[np.arange(len(rows)), candidate]
                feat[rows, code, 4] = FUTURE*BIN-1 - self.times[candidate]
                onsets[rows, code] = pubs[rows] - feat[rows, code, 4].astype(int)
                sites[rows, code] = self.candidates[candidate]
                if code == 3:
                    for j in np.flatnonzero(edges[rows].any(axis=(1,2))):
                        k = rows[j]
                        t, dev = np.nonzero(edges[k])
                        if len(np.unique(dev)) != 1:
                            continue
                        eligible = np.flatnonzero(abs(self.times[ids] - t[0]) <= 10)
                        if not len(eligible):
                            continue
                        best_local = eligible[np.argmax(adjusted[j, eligible])]
                        hit = ids[best_local]
                        onset = pubs[k] - FUTURE*BIN + 1 + self.times[hit]
                        rivals = eligible[self.candidates[ids[eligible]] != self.candidates[hit]]
                        value = adjusted[j, best_local]
                        feat[k,6,:5] = (value + self.loss_log_ratio,
                            2*score[j,hit]/max(null[j], 1.e-12),
                            value-np.max(adjusted[j,rivals]) if len(rivals) else 0.,
                            amplitude[j,hit], pubs[k]-onset)
                        sites[k,6] = self.candidates[hit]
                        onsets[k,6] = min(onset, pubs[k]-FUTURE*BIN+1+t[0])
        feat[:, :, 7] = feat[:, 3, 0, None]
        # A loss edge is observed directly. A new mixed event must carry both a
        # compatible torque onset and an observed loss at a unique instrument.
        for k in np.flatnonzero(edges.any(axis=(1,2))):
            t, dev = np.nonzero(edges[k])
            if len(np.unique(dev)) != 1:
                continue
            loss = int(pubs[k] - FUTURE*BIN + 1 + t[0])
            sites[k,5] = f"PMU{PMUS[dev[0]]}"
            onsets[k,5] = loss
            feat[k,:,6] = 1.
            feat[k,5,0] = self.loss_log_ratio
            feat[k,5,4] = pubs[k]-loss
        return feat, sites, onsets

    def __getstate__(self):
        state = dict(self.__dict__)
        state["_cache"] = OrderedDict()
        return state
