"""Finite-covariance predictive torque reader (research candidate).

The reader conditions each candidate on accepted pulse history and compares
continuation, termination and a new signed torque input.  It is deliberately
separate from the frozen response-bank reader.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from collections import OrderedDict
import os
import numpy as np
from scipy.linalg import solve_triangular
from scipy.special import log_ndtr, logsumexp

from models.joint_recovery import (LENGTH, PRE, POST, SCALE, QNULL, trend_basis,
                                   load_weights, project, observation_mask,
                                   feature_indices, conditional_model,
                                   BIAS_LOG_VOLTAGE, BIAS_CURRENT_A)
from models.available_projection import (AvailableProjection, FULL_SPATIAL_31,
                                         FULL_SPATIAL_32)

DEFAULT_WEIGHTS = Path(__file__).resolve().parents[1] / "output/review_campaign_20261203/weights/joint_torque.npz"
P_CONTINUE, P_LOAD, P_END, P_BIRTH, P_BIAS = 0.75, 0.10, 0.05, 0.05, 0.05
P_CURRENT_LOAD_WITH_PENDING, P_PENDING_ELECTRICAL = 0.5, 0.5
PMU_BUSES = (2, 5, 6, 10, 19, 22, 29, 39)


def _pending_rival_mixture(current_load_logbf, electrical_logbf):
    """Combine current load and not-yet-confirmed electrical rivals at 1/2 each."""
    return float(logsumexp([np.log(P_CURRENT_LOAD_WITH_PENDING)+current_load_logbf,
                            np.log(P_PENDING_ELECTRICAL)+electrical_logbf]))


def _log_halfnormal(residual, covariance, signature, scale):
    """Log predictive density with alpha~HalfNormal(scale), relative to null."""
    if signature is None or not np.any(signature):
        return 0.0, 0.0
    si_r = covariance.solve(residual)
    si_h = covariance.solve(signature)
    q = float(signature @ si_r)
    n = float(signature @ si_h) * scale * scale
    z = scale * q / np.sqrt(1.0 + n)
    logbf = (0.5 * scale * scale * q * q / (1.0 + n)
             - 0.5 * np.log1p(n) + np.log(2.0) + float(log_ndtr(z)))
    # Mean under the amplitude posterior truncated to alpha >= 0.
    mu = scale * scale * q / (1.0 + n)
    sd = scale / np.sqrt(1.0 + n)
    log_phi_over_Phi = -0.5*z*z - 0.5*np.log(2*np.pi) - float(log_ndtr(z))
    amp_mean = mu + sd * np.exp(np.clip(log_phi_over_Phi, -700, 100))
    return float(logbf), float(amp_mean)


def _log_halfnormal_many(residual, covariance, signatures, scale):
    """Vectorized exact evidence for columns sharing one covariance factorization."""
    h = np.asarray(signatures, dtype=float)
    si_r = covariance.solve(residual)
    si_h = covariance.solve(h)
    q = h.T @ si_r
    scales = np.broadcast_to(np.asarray(scale, dtype=float), (h.shape[1],))
    n = np.sum(h * si_h, axis=0) * scales**2
    z = scales*q/np.sqrt(1+n)
    logbf = .5*scales**2*q*q/(1+n)-.5*np.log1p(n)+np.log(2.)+log_ndtr(z)
    mu = scales**2*q/(1+n)
    sd = scales/np.sqrt(1+n)
    log_ratio = -.5*z*z-.5*np.log(2*np.pi)-log_ndtr(z)
    amp = mu + sd*np.exp(np.clip(log_ratio, -700, 100))
    return logbf, amp


class _WoodburyHistoryGaussian:
    """Base predictive covariance plus a small, finite pulse-history update."""
    def __init__(self, base, history_factors=()):
        self.base = base
        h = np.asarray(history_factors, dtype=float)
        if h.size == 0:
            h = np.zeros((base.factors.shape[0], 0), dtype=float)
        if h.ndim != 2 or h.shape[0] != base.factors.shape[0]:
            raise ValueError("history factors have incompatible dimension")
        self.history_factors = h
        self.base_inv_history = base.solve(h) if h.shape[1] else h
        self.core = np.eye(h.shape[1]) + h.T @ self.base_inv_history
        self.chol = np.linalg.cholesky(self.core) if h.shape[1] else None
        self.logdet_update = (float(2*np.log(np.diag(self.chol)).sum())
                              if self.chol is not None else 0.0)

    def _core_solve(self, rhs):
        return solve_triangular(self.chol.T,
                                solve_triangular(self.chol, rhs, lower=True),
                                lower=False)

    def solve(self, value):
        base_value = self.base.solve(value)
        if not self.history_factors.shape[1]:
            return base_value
        return base_value - self.base_inv_history @ self._core_solve(
            self.history_factors.T @ base_value)

    def solve_cached_signatures(self, base_inv_signatures):
        if not self.history_factors.shape[1]:
            return base_inv_signatures
        cross = self.history_factors.T @ base_inv_signatures
        return base_inv_signatures - self.base_inv_history @ self._core_solve(cross)

    def logpdf(self, value):
        x = np.asarray(value, dtype=float)
        return float(-0.5*(len(x)*np.log(2*np.pi) + self.base.logdet +
                           self.logdet_update + x @ self.solve(x)))


def _log_halfnormal_many_cached(residual, signatures, scale, covariance,
                                base_inv_signatures, base_signature_norm):
    """Exact half-normal evidence using geometry-cached base solves."""
    h = np.asarray(signatures, dtype=float)
    base_inv_r = covariance.base.solve(residual)
    cross = covariance.history_factors.T @ base_inv_signatures
    if covariance.history_factors.shape[1]:
        core_r = covariance._core_solve(covariance.history_factors.T @ base_inv_r)
        q = h.T @ base_inv_r - cross.T @ core_r
        norm_correction = np.sum(cross*covariance._core_solve(cross), axis=0)
    else:
        q = h.T @ base_inv_r
        norm_correction = 0.0
    n = (np.asarray(base_signature_norm) - norm_correction)
    scales = np.broadcast_to(np.asarray(scale, dtype=float), (h.shape[1],))
    n = n * scales**2
    z = scales*q/np.sqrt(1+n)
    logbf = .5*scales**2*q*q/(1+n)-.5*np.log1p(n)+np.log(2.)+log_ndtr(z)
    mu = scales**2*q/(1+n)
    sd = scales/np.sqrt(1+n)
    log_ratio = -.5*z*z-.5*np.log(2*np.pi)-log_ndtr(z)
    amp = mu + sd*np.exp(np.clip(log_ratio, -700, 100))
    return logbf, amp


@lru_cache(maxsize=256)
def _bias_signatures_cached(mask_bytes):
    """Return finite code-7 signatures and normalized component log priors.

    Simulator overlays add ``amplitude * (.015 log|V|, 25 A current)`` on one
    PMU, with zero phase change and sign shared by both magnitude channels.
    Candidate windows contain 24 post-onset reports. Durations 20–23 are
    represented separately; every duration 24–60 has the same censored
    signature. Duration priors match the generator's integer-uniform [20,60].
    """
    mask = np.frombuffer(mask_bytes, dtype=np.bool_).reshape(8, 4)
    live = [j for j in range(8) if mask[j, 0] and mask[j, 2]]
    durations = (20, 21, 22, 23, None)  # None means still active after POST
    dur_probs = np.asarray([1/41, 1/41, 1/41, 1/41, 37/41], dtype=float)
    signatures, logweights, identities = [], [], []
    for j in live:
        for sign in (-1, 1):
            for duration, p_duration in zip(durations, dur_probs, strict=True):
                w = np.zeros((LENGTH, 8, 4), dtype=float)
                stop = LENGTH if duration is None else PRE + duration
                w[PRE:stop, j, 0] = sign*BIAS_LOG_VOLTAGE
                w[PRE:stop, j, 2] = sign*BIAS_CURRENT_A
                signatures.append(project(w/SCALE, mask).ravel())
                logweights.append(-np.log(len(live))-np.log(2.)+np.log(p_duration))
                identities.append((j, sign, duration))
    return np.stack(signatures, axis=1), np.asarray(logweights), identities


def bias_signatures(mask):
    """Cached finite bias bank for this available-PMU mask."""
    if hasattr(mask, "apply"):
        live = [j for j in mask.active_pmus if np.any(mask.pattern[PRE:, j])]
        durations = (20, 21, 22, 23, None)
        probabilities = (1/41, 1/41, 1/41, 1/41, 37/41)
        hs, lw, ids = [], [], []
        for j in live:
            for sign in (-1, 1):
                for duration, probability in zip(durations, probabilities, strict=True):
                    raw = np.zeros((LENGTH, 8, 4))
                    stop = LENGTH if duration is None else PRE+duration
                    raw[PRE:stop, j, 0] = sign*BIAS_LOG_VOLTAGE
                    raw[PRE:stop, j, 2] = sign*BIAS_CURRENT_A
                    hs.append(mask.apply(raw))
                    lw.append(-np.log(len(live))-np.log(2.)+np.log(probability))
                    ids.append((j, sign, duration))
        if not hs:
            return np.zeros((mask.dimension, 0)), np.empty(0), []
        return np.column_stack(hs), np.asarray(lw), ids
    return _bias_signatures_cached(np.asarray(mask, dtype=np.bool_).tobytes())


def _pending_candidate_rows(codes, sites, valid_reports):
    code_array = np.asarray(codes, dtype=int)
    site_array = np.asarray(sites).astype(str)
    valid_array = np.asarray(valid_reports, dtype=int)
    if not (len(code_array) == len(site_array) == len(valid_array)):
        raise ValueError("inconsistent pending electrical bank arrays")
    candidates, logweights, identities = [], [], []
    for code in (1, 2, 4):
        site_rows = {}
        for i in np.flatnonzero(code_array == code):
            options = [(int(i), offset, count) for offset in (0, 1) for count in (1, 2, 3)
                       if valid_array[i] >= offset+count]
            if options:
                site_rows.setdefault(str(site_array[i]), []).extend(options)
        if not site_rows:
            continue
        for site, options in sorted(site_rows.items()):
            variants_per_site = len(options)*2
            logprior = -np.log(3.) - np.log(len(site_rows)) - np.log(variants_per_site)
            for i, offset, count in options:
                for sign in (1, -1):
                    candidates.append((int(i), int(offset), int(count), int(sign)))
                    logweights.append(logprior)
                    identities.append((int(code), site, int(offset), int(count), int(sign)))
    if not candidates:
        raise ValueError("native electrical bank has no valid pending templates for codes 1/2/4")
    weights = np.asarray(logweights, dtype=float)
    weights -= logsumexp(weights)
    return candidates, weights, identities


def _canonical_pending_bank(codes, sites, responses, valid_reports, include_phase39):
    """Project all bank candidates once in full-window time-major QNULL space."""
    code_array = np.asarray(codes, dtype=int)
    site_array = np.asarray(sites).astype(str)
    response_array = np.asarray(responses, dtype=float)
    valid_array = np.asarray(valid_reports, dtype=int)
    if response_array.ndim != 4 or response_array.shape[1:] != (31, 8, 4):
        raise ValueError("pending electrical bank responses must have shape [N,31,8,4]")
    if not (len(code_array) == len(site_array) == len(response_array) == len(valid_array)):
        raise ValueError("inconsistent pending electrical bank arrays")
    candidates, logweights, identities = _pending_candidate_rows(code_array, site_array, valid_array)
    raw = np.zeros((len(candidates), LENGTH, 8, 4), dtype=np.float64)
    for j, (row, offset, count, sign) in enumerate(candidates):
        raw[j, LENGTH-count:] = sign*response_array[row, offset:offset+count]
    # Full-window availability is complete at this canonicalization stage.
    # Vectorized unwrapping along time reproduces unwrap_available exactly.
    for pmu in range(8):
        raw[:, :, pmu, 1] = np.unwrap(raw[:, :, pmu, 1], axis=1)
        phase_i = np.deg2rad(raw[:, :, pmu, 3])
        raw[:, :, pmu, 3] = np.rad2deg(np.unwrap(phase_i, axis=1))
    scaled = raw / SCALE[None, None, None, :]
    spatial = FULL_SPATIAL_32 if include_phase39 else FULL_SPATIAL_31
    full = scaled.reshape(len(candidates), LENGTH, 32)[:, :, spatial]
    q48 = QNULL
    reduced = np.einsum("ta,ntc->nac", q48, full, optimize=True).reshape(len(candidates), -1)
    if not np.isfinite(reduced).all():
        raise ValueError("canonical pending electrical bank is nonfinite")
    return {"reduced": reduced, "logweights": logweights, "identities": identities,
            "codes": np.asarray([row[0] for row in identities], dtype=int),
            "include_current_phase39": bool(include_phase39)}


@lru_cache(maxsize=2)
def _canonical_pending_bank_path(path: str, include_phase39: bool):
    with np.load(path, allow_pickle=False) as bank:
        values = {key: np.asarray(bank[key]) for key in ("codes", "sites", "response", "valid_reports")}
    return _canonical_pending_bank(values["codes"], values["sites"], values["response"],
                                   values["valid_reports"], include_phase39)


def build_pending_electrical_signatures(projection, codes, sites, responses, valid_reports):
    """Project normalized pending bank rivals through one report mask.

    With EPOST=4, switches are represented after only 1--3 reports, before a
    complete electrical window can distinguish their family. The canonical
    bank is first reduced once using full-window availability; a mask then
    transforms all candidate columns in one batched basis operation.
    """
    bank = _canonical_pending_bank(codes, sites, responses, valid_reports,
                                   include_phase39=not projection.excludephase39)
    signatures = projection.basis_from_reduced(bank["reduced"], QNULL)
    return signatures, bank["logweights"], bank["identities"], np.ones(len(bank["identities"]))


class JointTorque:
    """Incremental candidate implementing ``update(raw, transitions)``."""
    def __init__(self, weights=None):
        self.weights_path = Path(weights) if weights is not None else DEFAULT_WEIGHTS
        self.weights = load_weights(self.weights_path)
        self.cursor = LENGTH
        self.buffer = []
        self.last = -LENGTH
        self.pulses = []  # accepted onset/site/end/scale, causal state only
        self.biases = []  # accepted PMU magnitude-bias history, with causal ends
        self.trace = []
        self.geometry = OrderedDict()
        self.pending_electrical_rivals = bool(self.weights.get("pending_electrical_rivals", False))
        if self.pending_electrical_rivals:
            self._pending_electrical_bank = self._load_pending_electrical_bank(
                bool(self.weights.get("include_current_phase39", False)))

    @staticmethod
    def _load_pending_electrical_bank(include_phase39=False):
        runtime = Path(os.environ.get("P07_RUNTIME_ROOT",
            Path(__file__).resolve().parents[1] / "output/reproducibility/runtime"))
        path = runtime / "src/bayes_v3/native_bank.npz"
        return _canonical_pending_bank_path(str(path.resolve()), bool(include_phase39))

    def _window_model(self, window, onset):
        pattern = window[:, :, 4] > .5
        if pattern[PRE:].any(axis=0).sum() < 4:
            return None
        key = pattern.tobytes()
        if key not in self.geometry:
            include_phase39 = bool(self.weights.get("include_current_phase39", False))
            projection = AvailableProjection(pattern, excludephase39=not include_phase39)
            self.geometry[key] = {
                "projection": projection,
                "loads": np.column_stack([projection.from_reduced_vector(h, trend_basis())
                                           for h in self.weights["load_signatures"]]),
                "bias": bias_signatures(projection),
            }
            pending = bool(self.weights.get("pending_electrical_rivals", False))
            if pending:
                bank = getattr(self, "_pending_electrical_bank", None)
                if bank is None:
                    bank = self._load_pending_electrical_bank(include_phase39)
                elif "reduced" not in bank:
                    bank = _canonical_pending_bank(bank["codes"], bank["sites"], bank["response"],
                        bank["valid_reports"], include_phase39)
                self._pending_electrical_bank = bank
                templates = projection.basis_from_reduced(bank["reduced"], QNULL)
                self.geometry[key]["pending_electrical"] = (templates, bank["logweights"], bank["identities"])
            if len(self.geometry) > (4 if pending else 32):
                self.geometry.popitem(last=False)
        self.geometry.move_to_end(key)
        projection = self.geometry[key]["projection"]
        if len(projection.active_pmus) < 4:
            return None
        y = projection.apply(window[:, :, :4])
        tail = int(self.weights["native_response"].shape[1])
        active = [p for p in self.pulses if p["end"] is None or onset-p["end"] < tail]
        return y, active, projection

    def _pulse_signature(self, site_index, absolute_onset, absolute_end, window_onset, mask):
        t = np.arange(LENGTH)
        response = self.weights["native_response"][site_index]
        out = np.zeros((LENGTH, 8, 4), dtype=float)
        rel = int(absolute_onset) - int(window_onset)
        active = t >= rel
        ix = np.minimum(np.maximum(t[active] - rel, 0), len(response)-1)
        out[active] = response[ix]
        if absolute_end is not None:
            rel_end = int(absolute_end) - int(window_onset)
            ended = t >= rel_end
            ix = np.minimum(np.maximum(t[ended] - rel_end, 0), len(response)-1)
            out[ended] -= response[ix]
        if hasattr(mask, "apply"):
            return mask.apply(out)
        return project(out/SCALE, mask).ravel()

    @staticmethod
    def _bias_signature(pmu_index, absolute_onset, absolute_end, window_onset, mask):
        """Project a positive PMU bias step and optional causal restoration."""
        raw = np.zeros((LENGTH, 8, 4), dtype=float)
        start = int(absolute_onset)-int(window_onset)
        if start < LENGTH:
            raw[max(0, start):, int(pmu_index), 0] = BIAS_LOG_VOLTAGE
            raw[max(0, start):, int(pmu_index), 2] = BIAS_CURRENT_A
        if absolute_end is not None:
            end = int(absolute_end)-int(window_onset)
            if end < LENGTH:
                raw[max(0, end):, int(pmu_index), 0] -= BIAS_LOG_VOLTAGE
                raw[max(0, end):, int(pmu_index), 2] -= BIAS_CURRENT_A
        return mask.apply(raw)

    def _prepare_evidence_geometry(self, key, onset, mask):
        geometry = self.geometry[key]
        if "base_covariance" in geometry:
            return geometry
        pending = bool(self.weights.get("pending_electrical_rivals", False))
        base_cov = conditional_model(self.weights, mask)
        window_start = int(onset)-PRE
        source_h = np.column_stack([
            self._pulse_signature(i, onset, None, window_start, mask)
            for i in range(len(self.weights["native_sites"]))])
        load_h = geometry["loads"]
        bias_h, _, _ = geometry["bias"]
        _, bias_weights, bias_identities = geometry["bias"]
        positive_ix = np.asarray([i for i, identity in enumerate(bias_identities)
                                  if int(identity[1]) == 1], dtype=int)
        bias_birth_h = bias_h[:, positive_ix]
        bias_birth_weights = bias_weights[positive_ix] + np.log(2.)
        bias_birth_identities = [bias_identities[i] for i in positive_ix]
        parts = [source_h, load_h, bias_birth_h]
        nsource, nload = source_h.shape[1], load_h.shape[1]
        start_pending = nsource+nload+bias_birth_h.shape[1]
        if pending:
            parts.append(geometry["pending_electrical"][0])
        all_h = np.column_stack(parts)
        all_scales = np.concatenate((
            np.full(nsource, float(self.weights["pulse_scale"])),
            np.full(nload, float(self.weights["load_scale"])),
            np.full(bias_birth_h.shape[1], float(self.weights["bias_scale"])),
            np.asarray([float(self.weights["load_scale"]) if item[0] == 4 else 1.0
                        for item in geometry["pending_electrical"][2]])
            if pending else np.empty(0)))
        base_inv_h = base_cov.solve(all_h)
        geometry.update({
            "base_covariance": base_cov,
            "source": source_h,
                "bias_birth": bias_birth_h,
                "bias_birth_weights": bias_birth_weights,
                "bias_birth_identities": bias_birth_identities,
            "all_h": all_h,
            "all_scales": all_scales,
            "base_inv_all_h": base_inv_h,
            "base_norm_all_h": np.sum(all_h*base_inv_h, axis=0),
            "evidence_slices": {
                "source": slice(0, nsource),
                "load": slice(nsource, nsource+nload),
                "bias": slice(nsource+nload, start_pending),
                "pending": slice(start_pending, all_h.shape[1]),
            },
        })
        return geometry

    def _score(self, window, window_start):
        onset = window_start + PRE
        packed = self._window_model(window, onset)
        if packed is None:
            return None
        y, active, mask = packed
        self._prepare_evidence_geometry(mask.pattern.tobytes(), onset, mask)
        active_sigs = [self._pulse_signature(p["site_index"], p["onset"], p["end"], window_start, mask)
                       for p in active]
        active_biases = [b for b in getattr(self, "biases", [])
                         if b.get("end") is None or int(b["end"]) >= int(window_start)]
        active_bias_sigs = [self._bias_signature(b["pmu_index"], b["onset"], b.get("end"),
                                                 window_start, mask)
                            for b in active_biases]
        pulse_mean = float(self.weights["pulse_mean"])
        bias_scale = float(self.weights["bias_scale"])
        bias_mean = float(self.weights.get("bias_mean", bias_scale*np.sqrt(2/np.pi)))
        bias_variance = max(0., float(self.weights.get(
            "bias_variance", bias_scale**2*(1-2/np.pi))))
        mu0 = (pulse_mean * sum(active_sigs, np.zeros_like(y)) +
               bias_mean * sum(active_bias_sigs, np.zeros_like(y)))
        pulse_variance = max(0., float(self.weights["pulse_variance"]))
        history_parts = []
        if active_sigs and pulse_variance > 0:
            history_parts.append(np.column_stack(active_sigs)*np.sqrt(pulse_variance))
        if active_bias_sigs and bias_variance > 0:
            history_parts.append(np.column_stack(active_bias_sigs)*np.sqrt(bias_variance))
        history_factors = (np.column_stack(history_parts) if history_parts
                           else np.empty((len(y), 0)))
        geometry = self.geometry[mask.pattern.tobytes()]
        cov = _WoodburyHistoryGaussian(geometry["base_covariance"], history_factors)
        residual = y - mu0
        sites = self.weights["native_sites"]
        source_h = geometry["source"]
        load_h = geometry["loads"]
        bias_h = geometry["bias_birth"]
        bias_logweights = geometry["bias_birth_weights"]
        bias_identity = geometry["bias_birth_identities"]
        evidence_slices = geometry["evidence_slices"]
        all_lps, all_amps = _log_halfnormal_many_cached(
            residual, geometry["all_h"], geometry["all_scales"], cov,
            geometry["base_inv_all_h"], geometry["base_norm_all_h"])
        nsource, nload = source_h.shape[1], load_h.shape[1]
        source_lps = all_lps[evidence_slices["source"]]
        source_amps = all_amps[evidence_slices["source"]]
        all_load_lps = all_lps[evidence_slices["load"]]
        bias_lps_all = all_lps[evidence_slices["bias"]]
        bias_amps_all = all_amps[evidence_slices["bias"]]
        active_bias_pmus = {int(b["pmu_index"]) for b in active_biases
                            if b.get("end") is None}
        live_bias_pmus = {int(identity[0]) for identity in bias_identity}
        eligible_bias_pmus = live_bias_pmus-active_bias_pmus
        bias_indices = [i for i, identity in enumerate(bias_identity)
                        if int(identity[0]) in eligible_bias_pmus]
        if bias_indices:
            renormalize = np.log(len(live_bias_pmus)/len(eligible_bias_pmus))
            bias_lps = bias_lps_all[bias_indices]
            bias_amps = bias_amps_all[bias_indices]
            bias_logweights = bias_logweights[bias_indices]+renormalize
            bias_identity = [bias_identity[i] for i in bias_indices]
        else:
            bias_lps = np.empty(0)
            bias_amps = np.empty(0)
            bias_logweights = np.empty(0)
            bias_identity = []
        by_site = {site: (source_lps[i], source_amps[i]) for i, site in enumerate(sites)}
        bias_lse = float(logsumexp(bias_lps + bias_logweights)) if len(bias_lps) else -np.inf
        bias_by_pmu = {}
        for pmu in eligible_bias_pmus:
            ix = [i for i, identity in enumerate(bias_identity) if int(identity[0]) == pmu]
            if not ix:
                continue
            component = bias_lps[ix]+bias_logweights[ix]
            pmu_evidence = float(logsumexp(component))
            posterior_component = np.exp(component-pmu_evidence)
            best_duration = int(np.argmax(component))
            duration = bias_identity[ix[best_duration]][2]
            bias_by_pmu[pmu] = {
                "log_evidence": pmu_evidence,
                "amplitude": float(posterior_component @ bias_amps[ix]),
                "duration": duration,
                "pmu_index": int(pmu),
            }

        history_scores = []
        for pulse in (p for p in active if p["end"] is None):
            si = pulse["site_index"]
            continued = self._pulse_signature(si, pulse["onset"], None, window_start, mask)
            stopped = self._pulse_signature(si, pulse["onset"], onset, window_start, mask)
            other = [s for p, s in zip(active, active_sigs, strict=True) if p is not pulse]
            base_mean = float(self.weights["pulse_mean"]) * sum(other, np.zeros_like(y))
            other_factors = (np.column_stack(other)*np.sqrt(pulse_variance)
                             if other and pulse_variance > 0 else np.empty((len(y), 0)))
            continued_factors = np.column_stack((other_factors, continued*np.sqrt(pulse_variance)))
            stopped_factors = np.column_stack((other_factors, stopped*np.sqrt(pulse_variance)))
            continued_model = _WoodburyHistoryGaussian(geometry["base_covariance"], continued_factors)
            stopped_model = _WoodburyHistoryGaussian(geometry["base_covariance"], stopped_factors)
            vcont = base_mean + float(self.weights["pulse_mean"]) * continued
            vstop = base_mean + float(self.weights["pulse_mean"]) * stopped
            # Prior integration is Gaussian for a remembered pulse amplitude;
            # a likelihood ratio compares end-at-k with continued input.
            lc = continued_model.logpdf(y-vcont)
            ls = stopped_model.logpdf(y-vstop)
            history_scores.append((pulse, lc, ls))
        bias_history_scores = []
        for bias_i, bias in enumerate(active_biases):
            if bias.get("end") is not None:
                continue
            continued = self._bias_signature(bias["pmu_index"], bias["onset"], None,
                                             window_start, mask)
            stopped = self._bias_signature(bias["pmu_index"], bias["onset"], onset,
                                           window_start, mask)
            other_torque = [s for pulse, s in zip(active, active_sigs, strict=True)
                            if pulse is not bias]
            other_biases = [s for j, s in enumerate(active_bias_sigs) if j != bias_i]
            base_mean = (pulse_mean*sum(other_torque, np.zeros_like(y)) +
                         bias_mean*sum(other_biases, np.zeros_like(y)))
            factor_parts = []
            if other_torque and pulse_variance > 0:
                factor_parts.append(np.column_stack(other_torque)*np.sqrt(pulse_variance))
            if other_biases and bias_variance > 0:
                factor_parts.append(np.column_stack(other_biases)*np.sqrt(bias_variance))
            other_factors = np.column_stack(factor_parts) if factor_parts else np.empty((len(y), 0))
            cont_parts = [other_factors]
            stop_parts = [other_factors]
            if bias_variance > 0:
                cont_parts.append(continued[:, None]*np.sqrt(bias_variance))
                stop_parts.append(stopped[:, None]*np.sqrt(bias_variance))
            continued_model = _WoodburyHistoryGaussian(
                geometry["base_covariance"], np.column_stack(cont_parts))
            stopped_model = _WoodburyHistoryGaussian(
                geometry["base_covariance"], np.column_stack(stop_parts))
            vcont = base_mean+bias_mean*continued
            vstop = base_mean+bias_mean*stopped
            lc = continued_model.logpdf(y-vcont)
            ls = stopped_model.logpdf(y-vstop)
            bias_history_scores.append((bias, lc, ls))
        # Torque and positive bias are peer birth hypotheses with separate
        # family priors. Their posterior odds use the same shared alternatives.
        new_lps = np.asarray([v[0] for v in by_site.values()])
        new_lse = float(logsumexp(new_lps) - np.log(len(new_lps)))
        current_load_lse = (float(logsumexp(all_load_lps) - np.log(len(all_load_lps)))
                            if len(all_load_lps) else -np.inf)
        load_lse = current_load_lse
        if bool(self.weights.get("pending_electrical_rivals", False)):
            # Only add not-yet-confirmable electrical changes when the V3
            # weight seal explicitly enables them. V1/V2 keep current-load-only
            # rivals and their historical priors exactly.
            electrical_h, electrical_logweights, electrical_ids = geometry["pending_electrical"]
            electrical_lps = all_lps[evidence_slices["pending"]]
            electrical_lse = float(logsumexp(electrical_lps+electrical_logweights))
            load_lse = _pending_rival_mixture(current_load_lse, electrical_lse)
        end_items = ([ ("torque", pulse, lc, ls) for pulse, lc, ls in history_scores ] +
                     [("bias", bias, lc, ls) for bias, lc, ls in bias_history_scores])
        end_lps = [ls-lc for _, _, lc, ls in end_items]
        if end_items:
            p_continue, p_load, p_end = P_CONTINUE, P_LOAD, P_END
        else:
            p_continue, p_load, p_end = P_CONTINUE+P_END, P_LOAD, 0.0
        common_mass = [np.log(p_continue), np.log(p_load)+load_lse]
        if end_items:
            common_mass.extend(np.log(P_END/len(end_items))+delta for delta in end_lps)
        common_lse = float(logsumexp(common_mass))
        torque_rival_prior = float(logsumexp([common_lse, np.log(P_BIAS)+bias_lse]))
        bias_rival_prior = float(logsumexp([common_lse, np.log(P_BIRTH)+new_lse]))
        rival_lse = torque_rival_prior-np.log(1.-P_BIRTH)
        score = new_lse-rival_lse
        log_birth_odds = np.log(P_BIRTH)+new_lse-torque_rival_prior
        bias_score = bias_lse-(bias_rival_prior-np.log(1.-P_BIAS))
        log_bias_odds = np.log(P_BIAS)+bias_lse-bias_rival_prior
        site, (raw_score, amplitude) = max(by_site.items(), key=lambda x: x[1][0])
        selected_bias = max(bias_by_pmu.values(), key=lambda item: item["log_evidence"],
                            default=None)
        bias_data = {"score": float(bias_score), "log_posterior_odds": float(log_bias_odds),
                     "candidate": selected_bias,
                     "history_scores": bias_history_scores,
                     "end_items": end_items}
        result = (site, float(score), float(amplitude), float(raw_score), history_scores,
                  float(log_birth_odds), float(load_lse), float(new_lse), float(bias_lse))
        # Older lightweight __new__-constructed helper fixtures have no bias
        # ledger; keep their historical nine-value diagnostic contract.
        return (*result, bias_data) if hasattr(self, "biases") else result

    def update(self, raw, transitions=()):
        raw = np.asarray(raw)
        if raw.ndim != 3 or raw.shape[1:] != (8, 5):
            raise ValueError("expected reports with shape T x 8 x 5")
        fresh = []
        for end in range(self.cursor, len(raw) + 1):
            onset = end - POST
            if onset % 2:
                continue
            if any(onset - PRE <= int(t[0]) < end for t in transitions):
                self.buffer.clear()
                continue
            result = self._score(raw[end-LENGTH:end], end-LENGTH)
            if result is None:
                self.buffer.clear()
                continue
            self.trace.append((onset, result[0], result[1]))
            self.buffer.append((onset, result))
            if len(self.buffer) < 3:
                continue
            left, peak, right = self.buffer[-3:]
            self.buffer = self.buffer[-2:]
            k, values = peak
            site, score, amplitude, raw_score, history_scores = values[:5]
            log_birth_odds, load_lse, new_lse, bias_lse = values[5:9]
            bias_data = values[9] if len(values) > 9 else {"score": -np.inf,
                "log_posterior_odds": -np.inf, "candidate": None,
                "history_scores": [], "end_items": []}
            # Threshold is calibrated from a separate calibration directory;
            # absence means no declaration rather than an arbitrary default.
            threshold = float(self.weights["threshold"])
            torque_birth = (score >= threshold and log_birth_odds >= 0.0
                            and score >= left[1][1] and score >= right[1][1]
                            and k-self.last >= 8)
            bias_candidate = bias_data.get("candidate")
            left_bias = left[1][9].get("score", -np.inf) if len(left[1]) > 9 else -np.inf
            right_bias = right[1][9].get("score", -np.inf) if len(right[1]) > 9 else -np.inf
            last_bias = int(getattr(self, "last_bias", -LENGTH))
            bias_birth = (bias_candidate is not None and bias_data["score"] >= threshold
                          and bias_data["log_posterior_odds"] >= 0.
                          and bias_data["score"] >= left_bias and bias_data["score"] >= right_bias
                          and k-last_bias >= 8)
            if torque_birth:
                site_i = int(np.flatnonzero(self.weights["native_sites"] == site)[0])
                # A proposed new pulse supersedes no earlier pulse; its finite
                # end is updated only by subsequent competing termination fits.
                self.pulses.append({"onset": k, "site": site, "site_index": site_i,
                                    "end": None, "scale": amplitude})
                fresh.append(dict(code=3, source=site, onset_est=k, detected=end-1,
                                  published=end-1, route="joint_predictive_torque",
                                  log_bayes_factor=score, log_posterior_odds=log_birth_odds,
                                  amplitude_scale=amplitude))
                self.last = k
                self.buffer.clear()
            elif bias_birth:
                pmu_index = int(bias_candidate["pmu_index"])
                pmu = f"PMU{PMU_BUSES[pmu_index]}"
                duration = bias_candidate["duration"]
                item = {"pmu_index": pmu_index, "onset": int(k), "end": None,
                        "scale": float(bias_candidate["amplitude"])}
                alarm = {"code": 7, "source": pmu, "pmu": pmu, "pmu_index": pmu_index,
                         "onset_est": int(k), "detected": int(end-1), "published": int(end-1),
                         "route": "joint_predictive_bias",
                         "log_bayes_factor": float(bias_data["score"]),
                         "log_posterior_odds": float(bias_data["log_posterior_odds"]),
                         "amplitude_scale": item["scale"]}
                if not hasattr(self, "biases"):
                    self.biases = []
                if duration is not None:
                    item["end"] = int(k)+int(duration)
                    alarm["input_end"] = item["end"]
                # Keep completed interventions in finite memory while a
                # 48-report score window can still contain their step/tail.
                self.biases.append(item)
                fresh.append(alarm)
                self.last_bias = int(k)
                self.buffer.clear()

            end_items = values[9].get("end_items", []) if len(values) > 9 else []
            end_likelihoods = [(kind, item, ls-lc) for kind, item, lc, ls in end_items]
            # Torque and bias end hypotheses share one P_END prior, divided
            # across all currently active remembered inputs.
            for kind, pulse, delta in end_likelihoods:
                deltas = []
                for item in (left, right):
                    item_values = item[1]
                    if kind == "torque":
                        candidates = [("torque", q[0], q[1], q[2]) for q in item_values[4]]
                    else:
                        item_bias = item_values[9].get("history_scores", []) if len(item_values) > 9 else []
                        candidates = [("bias", q[0], q[1], q[2]) for q in item_bias]
                    other_score = next((x for x in candidates if x[0] == kind and x[1] is pulse), None)
                    deltas.append((other_score[3]-other_score[2]) if other_score else -np.inf)
                other_ends = [np.log(P_END/max(1, len(end_likelihoods)))+d
                              for other_kind, other_item, d in end_likelihoods
                              if not (other_kind == kind and other_item is pulse)]
                end_log_weight = np.log(P_END/max(1, len(end_likelihoods)))+delta
                competing = [np.log(P_CONTINUE), np.log(P_LOAD)+load_lse,
                             np.log(P_BIAS)+bias_lse, np.log(P_BIRTH)+new_lse, *other_ends]
                if (pulse["end"] is None and delta >= max(deltas, default=-np.inf)
                        and end_log_weight >= max(competing)):
                    pulse["end"] = k
        self.cursor = max(self.cursor, len(raw)+1)
        return fresh


def build(weights=None):
    """Alias the canonical standalone seven-family observer factory."""
    from models.joint_observer import build as build_canonical
    return build_canonical(weights)
