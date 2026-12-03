"""Finite Gaussian adjudication of physical steps and PMU magnitude bias.

This module is a standalone companion to the joint-window reader. It scores a
single causal 24-pre/4-post window and never reads truth labels or changes
state while scoring. Only an explicit ``accept(result)`` records an accepted
integrity-bias start or clear.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import numpy as np
from scipy.special import log_ndtr, logsumexp

from models.available_projection import AvailableProjection

PRE = 24
POST = 4
WINDOW = PRE + POST
# Indices in AvailableProjection map to these IEEE-39 PMU bus numbers.
PMU_BUSES = (2, 5, 6, 10, 19, 22, 29, 39)
# Normalized family priors: continuation .80, physical .15, instrument bias .05.
FAMILY_PRIORS = {"continue": 0.80, "physical": 0.15, "bias": 0.05}
PHYSICAL_CODES = {1: "fault", 2: "line", 3: "torque", 4: "load"}


def _q48():
    t = np.arange(48, dtype=float) - PRE
    trend = np.column_stack((np.ones(48), t))
    return np.linalg.qr(trend, mode="complete")[0][:, 2:]


def _load_weights(weights):
    if isinstance(weights, (str, Path)):
        with np.load(weights, allow_pickle=False) as z:
            return {key: z[key] for key in z.files}
    return {key: np.asarray(value) if isinstance(value, (list, tuple, np.ndarray)) else value
            for key, value in dict(weights).items()}


def _log_normal_logpdf(y, mean, covariance):
    z = np.asarray(y, dtype=float) - np.asarray(mean, dtype=float)
    sign, logdet = np.linalg.slogdet(covariance)
    if sign <= 0:
        raise ValueError("projected covariance is not positive definite")
    return float(-0.5 * (len(z) * np.log(2*np.pi) + logdet + z @ np.linalg.solve(covariance, z)))


class _LowRankCovariance:
    """Exact rho I + F F.T Gaussian using rank-space Woodbury algebra."""
    def __init__(self, factors, rho):
        f = np.asarray(factors, dtype=float)
        self.rho = float(rho)
        if f.ndim != 2 or not np.isfinite(f).all() or not np.isfinite(self.rho) or self.rho <= 0:
            raise ValueError("invalid low-rank Gaussian covariance")
        self.factors = f
        self.chol = np.linalg.cholesky(np.eye(f.shape[1]) + (f.T @ f) / self.rho)
        self.logdet = float(f.shape[0]*np.log(self.rho) + 2*np.log(np.diag(self.chol)).sum())

    def solve(self, value):
        y = np.asarray(value, dtype=float)
        rhs = self.factors.T @ y
        z = np.linalg.solve(self.chol, rhs)
        correction = np.linalg.solve(self.chol.T, z)
        return y/self.rho - (self.factors @ correction)/(self.rho*self.rho)

    def logpdf(self, value):
        y = np.asarray(value, dtype=float)
        return float(-0.5*(len(y)*np.log(2*np.pi) + self.logdet + y @ self.solve(y)))


def _halfnormal_logbf_many(y, covariance, signatures, scales):
    """Exact log Bayes factors for independent positive half-normal amplitudes."""
    h = np.asarray(signatures, dtype=float)
    if h.ndim != 2 or h.shape[0] != len(y):
        raise ValueError("signature matrix must be [observation_dimension, candidates]")
    if h.shape[1] == 0:
        return np.empty(0), np.empty(0)
    tau = np.broadcast_to(np.asarray(scales, dtype=float), (h.shape[1],))
    if np.any(~np.isfinite(tau)) or np.any(tau <= 0):
        raise ValueError("half-normal scales must be finite and positive")
    si_y = covariance.solve(y)
    si_h = covariance.solve(h)
    q = h.T @ si_y
    norm = np.sum(h * si_h, axis=0)
    n = norm*tau*tau
    z = tau*q/np.sqrt(1+n)
    logbf = .5*tau*tau*q*q/(1+n) - .5*np.log1p(n) + np.log(2.) + log_ndtr(z)
    mu = tau*tau*q/(1+n)
    sd = tau/np.sqrt(1+n)
    log_ratio = -.5*z*z - .5*np.log(2*np.pi) - log_ndtr(z)
    posterior_mean = mu + sd*np.exp(np.clip(log_ratio, -700, 100))
    return np.asarray(logbf, dtype=float), np.asarray(posterior_mean, dtype=float)


def _atomic_physical_hypotheses(family, code, entries, logbf, amplitudes, *, family_count=4):
    """Build family/site MAP hypotheses, marginalizing nuisance alignments."""
    logbf = np.asarray(logbf, dtype=float)
    amplitudes = np.asarray(amplitudes, dtype=float)
    if not len(entries) or logbf.shape != (len(entries),) or amplitudes.shape != (len(entries),):
        raise ValueError("physical family candidates and scores must align")
    by_site = {}
    for i, entry in enumerate(entries):
        by_site.setdefault(str(entry[0]), []).append(i)
    if family_count < 1:
        raise ValueError("physical family count must be positive")
    per_site_prior = FAMILY_PRIORS["physical"] / (family_count*len(by_site))
    hypotheses = []
    site_logbf = {}
    for site, indices in by_site.items():
        ix = np.asarray(indices, dtype=int)
        scores = logbf[ix]
        site_bf = float(logsumexp(scores)-np.log(len(ix)))
        probs = np.exp(scores-logsumexp(scores))
        amp_mean = float(probs @ amplitudes[ix])
        map_offset = int(entries[int(ix[np.argmax(scores)])][1])
        site_logbf[site] = site_bf
        hypotheses.append({"decision": "physical", "family": family, "code": int(code),
            "site": site, "offset_map": map_offset, "pmu": None,
            "logbf": site_bf, "amplitude": amp_mean,
            "logposterior": float(np.log(per_site_prior)+site_bf)})
    family_log_evidence = float(logsumexp(list(site_logbf.values()))-np.log(len(site_logbf)))
    return hypotheses, family_log_evidence


class IntegrityGaussian:
    """Compare code-7 bias with known electrical-bank steps under one Gaussian.

    ``score`` accepts a full prefix ending at the candidate's fourth post-onset
    report, or exactly a 28-report local window. The result is pure; call
    ``accept`` only after the outer observer accepts a bias transition.
    """
    def __init__(self, weights, bank_path=None):
        self.weights = _load_weights(weights)
        # In the common-window architecture this head only adjudicates an
        # electrical jump proposal. Torque/bias birth belongs to the longer
        # shared-window decoder; this conditional comparison is not a second
        # generic four-family classifier.
        self.physical_codes = ({code: PHYSICAL_CODES[code] for code in (1, 2, 4)}
                               if bool(self.weights.get("fast_electrical_only", False))
                               else dict(PHYSICAL_CODES))
        required = {"basis", "eigenvalues", "noise_scale", "native_response", "native_sites",
                    "native_load_response", "native_load_sites", "pulse_mean", "pulse_variance",
                    "load_mean", "load_variance", "pulse_scale", "load_scale", "bias_scale",
                    "bias_log_voltage", "bias_current_A"}
        missing = required - self.weights.keys()
        if missing:
            raise ValueError(f"integrity weights missing {sorted(missing)}")
        self.q48 = _q48()
        self.active_biases: dict[int, int] = {}
        self._geometry: dict[str, dict] = {}
        self._bank_path = Path(bank_path) if bank_path is not None else self._default_bank_path()
        self._load_electrical_bank(self._bank_path)
        basis = np.asarray(self.weights["basis"], dtype=float)
        eigenvalues = np.asarray(self.weights["eigenvalues"], dtype=float)
        self.include_current_phase39 = bool(self.weights.get("include_current_phase39", False))
        spatial_coordinates = 32 if self.include_current_phase39 else 31
        if basis.ndim != 2 or basis.shape[1] != 46*spatial_coordinates or eigenvalues.shape != (basis.shape[0],):
            raise ValueError(f"integrity basis must be [rank,46*{spatial_coordinates}] with one eigenvalue per row")
        if np.any(~np.isfinite(basis)) or np.any(~np.isfinite(eigenvalues)) or np.any(eigenvalues < 0):
            raise ValueError("invalid integrity covariance basis or eigenvalues")
        if float(self.weights["noise_scale"]) <= 0:
            raise ValueError("noise_scale must be positive")

    @staticmethod
    def _default_bank_path():
        root = os.environ.get("P07_RUNTIME_ROOT")
        if root:
            return Path(root) / "src/bayes_v3/native_bank.npz"
        return Path(__file__).resolve().parent / "physics/native_bank.npz"

    def _load_electrical_bank(self, path):
        with np.load(path, allow_pickle=False) as z:
            codes = np.asarray(z["codes"], dtype=int)
            sites = np.asarray(z["sites"]).astype(str)
            response = np.asarray(z["response"], dtype=float)
            valid = np.asarray(z["valid_reports"], dtype=int)
        if response.ndim != 4 or response.shape[1:] != (31, 8, 4):
            raise ValueError("native electrical response bank must have shape [N,31,8,4]")
        if len(codes) != len(sites) or len(codes) != len(response) or len(valid) != len(codes):
            raise ValueError("inconsistent native electrical bank arrays")
        if not np.isfinite(response).all():
            raise ValueError("native electrical bank contains nonfinite responses")
        self._bank_codes, self._bank_sites, self._bank_response = codes, sites, response
        self._bank_valid = valid

    def _window(self, rawprefix, onset):
        raw = np.asarray(rawprefix, dtype=float)
        if raw.ndim != 3 or raw.shape[1:] != (8, 5):
            raise ValueError("rawprefix must have shape [T,8,5]")
        if raw.shape[0] == WINDOW:
            window = raw.copy()
            window_onset = PRE
        else:
            start, stop = int(onset)-PRE, int(onset)+POST
            if start < 0 or stop > len(raw):
                raise ValueError("rawprefix does not contain the full 24-pre/4-post candidate window")
            window = raw[start:stop].copy()
            window_onset = PRE
        if window.shape != (WINDOW, 8, 5):
            raise ValueError("candidate window must contain exactly 28 reports")
        pattern = window[:, :, 4] > .5
        projection = AvailableProjection(pattern,
            excludephase39=not self.include_current_phase39)
        if len(projection.active_pmus) < 3 or projection.dimension == 0:
            return window, projection, None, window_onset
        y = projection.apply(window[:, :, :4])
        if not np.isfinite(y).all():
            raise ValueError("projected available observations are not finite")
        return window, projection, y, window_onset

    def _physical_templates(self, projection):
        key = projection.key
        if key in self._geometry:
            return self._geometry[key]
        families = {1: [], 2: [], 3: [], 4: []}
        for index, (code, site, valid) in enumerate(zip(self._bank_codes, self._bank_sites,
                                                         self._bank_valid, strict=True)):
            if int(code) not in families or int(valid) < POST:
                continue
            for offset in (0, 1):
                if offset + POST > min(int(valid), self._bank_response.shape[1]):
                    continue
                raw = np.zeros((WINDOW, 8, 4), dtype=float)
                raw[PRE:] = self._bank_response[index, offset:offset+POST]
                signature = projection.apply(raw)
                if np.linalg.norm(signature) <= 1e-10:
                    continue
                families[int(code)].append((str(site), offset, signature))
        # The electrical bank may omit torque. Its accepted native trajectory
        # bank is already part of the fitted joint weights and supplies the
        # same first-report alignments as the other physical families.
        if not families[3]:
            torque_response = np.asarray(self.weights["native_response"], dtype=float)
            torque_sites = np.asarray(self.weights["native_sites"]).astype(str)
            if (torque_response.ndim == 4 and torque_response.shape[2:] == (8, 4)
                    and len(torque_response) == len(torque_sites) and torque_response.shape[1] >= POST):
                for index, site in enumerate(torque_sites):
                    for offset in (0, 1):
                        if offset+POST > torque_response.shape[1]:
                            continue
                        raw = np.zeros((WINDOW, 8, 4), dtype=float)
                        raw[PRE:] = torque_response[index, offset:offset+POST]
                        signature = projection.apply(raw)
                        if np.linalg.norm(signature) > 1e-10:
                            families[3].append((str(site), offset, signature))
        sites = sorted({pmu for pmu in projection.active_pmus
                        if np.any(projection.pattern[PRE:, pmu])})
        positive_bias = []
        end_bias = []
        for pmu in sites:
            raw = np.zeros((WINDOW, 8, 4), dtype=float)
            raw[PRE:, pmu, 0] = float(self.weights["bias_log_voltage"])
            raw[PRE:, pmu, 2] = float(self.weights["bias_current_A"])
            positive_bias.append((pmu, projection.apply(raw)))
            raw[PRE:, pmu, 0] *= -1
            raw[PRE:, pmu, 2] *= -1
            end_bias.append((pmu, projection.apply(raw)))
        geometry = {"physical": families, "bias_birth": positive_bias, "bias_end": end_bias,
                    "live_pmus": sites}
        self._geometry[key] = geometry
        if len(self._geometry) > 64:
            self._geometry.pop(next(iter(self._geometry)))
        return geometry

    def _history(self, history, family, onset, projection):
        if not history:
            return np.zeros(projection.dimension), []
        response_key = "native_response" if family == "torque" else "native_load_response"
        sites_key = "native_sites" if family == "torque" else "native_load_sites"
        response = np.asarray(self.weights[response_key], dtype=float)
        sites = np.asarray(self.weights[sites_key]).astype(str)
        default_mean = float(self.weights["pulse_mean" if family == "torque" else "load_mean"])
        default_var = float(self.weights["pulse_variance" if family == "torque" else "load_variance"])
        total = np.zeros(projection.dimension)
        factors = []
        for event in history:
            source = str(event.get("site", event.get("source", "")))
            index = event.get("site_index")
            if index is None:
                matches = np.flatnonzero(sites == source)
                if not len(matches):
                    raise ValueError(f"unknown {family} history source {source!r}")
                index = int(matches[0])
            index = int(index)
            if not 0 <= index < len(response):
                raise ValueError(f"invalid {family} history source index")
            wave = response[index]
            raw = np.zeros((WINDOW, 8, 4), dtype=float)
            event_onset = int(event["onset"])
            event_end = event.get("end")
            absolute_window_start = int(onset) - PRE
            for t in range(WINDOW):
                absolute_t = absolute_window_start + t
                relative = absolute_t - event_onset
                if relative >= 0:
                    raw[t] += wave[min(relative, len(wave)-1)]
                if event_end is not None and absolute_t >= int(event_end):
                    clear_relative = absolute_t-int(event_end)
                    raw[t] -= wave[min(clear_relative, len(wave)-1)]
            signature = projection.apply(raw)
            mean = float(event.get("amplitude_scale", event.get("scale", default_mean)))
            variance = float(event.get("amplitude_variance", default_var))
            if not np.isfinite(mean) or not np.isfinite(variance) or variance < 0:
                raise ValueError("history amplitude prior must be finite with nonnegative variance")
            total += mean * signature
            if variance > 0:
                factors.append(signature * np.sqrt(variance))
        return total, factors

    def score(self, rawprefix, onset, torque_history=(), load_history=()) -> dict[str, Any]:
        """Return the MAP finite-covariance hypothesis for one candidate window."""
        window, projection, observed, _ = self._window(rawprefix, onset)
        if observed is None:
            return {"decision": "continue", "family": "continue", "pmu": None, "site": None,
                    "onset": int(onset), "amplitude": 0.0, "logBayes": 0.0,
                    "log_posterior_odds": 0.0, "log_evidence": 0.0, "usable": False,
                    "reason": "insufficient_available_pmus",
                    "available_pmus": list(projection.active_pmus)}
        geometry = self._physical_templates(projection)
        mean_t, factors_t = self._history(torque_history, "torque", onset, projection)
        mean_l, factors_l = self._history(load_history, "load", onset, projection)
        factors = [projection.basis_from_reduced(self.weights["basis"], self.q48)
                   * np.sqrt(np.asarray(self.weights["eigenvalues"], dtype=float))[None, :]]
        factors.extend(factors_t)
        factors.extend(factors_l)
        covariance = _LowRankCovariance(np.column_stack(factors), float(self.weights["noise_scale"]))
        residual = observed - mean_t - mean_l
        null_logpdf = covariance.logpdf(residual)

        hypotheses = [{"decision": "continue", "family": "continue", "logposterior": np.log(FAMILY_PRIORS["continue"]),
                       "logbf": 0.0, "amplitude": 0.0, "site": None, "pmu": None}]
        family_log_evidence = {}
        for code, family in self.physical_codes.items():
            entries = geometry["physical"][code]
            if not entries:
                continue
            signatures = np.column_stack([entry[2] for entry in entries])
            if code in (1, 2):
                scale = 1.0
            elif code == 3:
                scale = float(self.weights["pulse_scale"])
            else:
                scale = float(self.weights["load_scale"])
            logbf, amplitude = _halfnormal_logbf_many(residual, covariance, signatures, scale)
            family_rows, family_log_evidence[family] = _atomic_physical_hypotheses(
                family, code, entries, logbf, amplitude,
                family_count=len(self.physical_codes))
            hypotheses.extend(family_rows)

        birth_entries = [(pmu, h) for pmu, h in geometry["bias_birth"]
                         if pmu not in self.active_biases]
        end_entries = [(pmu, h) for pmu, h in geometry["bias_end"]
                       if pmu in self.active_biases]
        bias_entries = [("bias_birth", pmu, h) for pmu, h in birth_entries]
        bias_entries.extend(("bias_end", pmu, h) for pmu, h in end_entries)
        if bias_entries:
            signatures = np.column_stack([item[2] for item in bias_entries])
            logbf, amplitude = _halfnormal_logbf_many(
                residual, covariance, signatures, float(self.weights["bias_scale"]))
            prior = FAMILY_PRIORS["bias"] / len(bias_entries)
            for i, (decision, pmu, _) in enumerate(bias_entries):
                hypotheses.append({"decision": decision, "family": "bias", "pmu": int(pmu),
                    "site": None, "logposterior": np.log(prior)+float(logbf[i]),
                    "logbf": float(logbf[i]), "amplitude": float(amplitude[i]),
                    "log_evidence": float(logbf[i])})

        winner = max(hypotheses, key=lambda h: h["logposterior"])
        if winner["decision"] == "continue":
            return {"decision": "continue", "family": "continue", "pmu": None, "site": None,
                    "onset": int(onset), "amplitude": 0.0, "logBayes": 0.0,
                    "log_posterior_odds": 0.0, "log_evidence": null_logpdf,
                    "available_pmus": list(projection.active_pmus), "usable": True,
                    "family_log_evidence": family_log_evidence}
        log_odds = float(winner["logposterior"] - np.log(FAMILY_PRIORS["continue"]))
        if log_odds <= 0:
            return {"decision": "continue", "family": "continue", "pmu": None, "site": None,
                    "onset": int(onset), "amplitude": 0.0, "logBayes": 0.0,
                    "log_posterior_odds": log_odds, "log_evidence": null_logpdf,
                    "available_pmus": list(projection.active_pmus), "usable": True,
                    "family_log_evidence": family_log_evidence}
        pmu_index = winner["pmu"]
        pmu_label = None if pmu_index is None else f"PMU{PMU_BUSES[int(pmu_index)]}"
        result = {"decision": winner["decision"], "family": winner["family"],
            "code": (7 if winner["family"] == "bias" else
                     next((c for c, label in PHYSICAL_CODES.items() if label == winner["family"]), None)),
            "pmu": pmu_label, "pmu_index": pmu_index,
            "site": winner["site"], "source": winner["site"] if pmu_label is None else pmu_label,
            "onset": int(onset), "amplitude": float(winner["amplitude"]),
            "logBayes": float(winner["logbf"]),
            "candidate_logBayes": float(winner["logbf"]), "log_posterior_odds": log_odds,
            "log_evidence": float(null_logpdf + winner["logbf"]),
            "available_pmus": list(projection.active_pmus), "usable": True,
            "family_log_evidence": family_log_evidence}
        if "offset_map" in winner:
            result["offset_map"] = int(winner["offset_map"])
        if pmu_index is not None:
            result["pmu_bus"] = PMU_BUSES[int(pmu_index)]
        return result

    def accept(self, result: dict[str, Any]) -> None:
        """Commit an already accepted bias transition; physical state is external."""
        decision = result.get("decision")
        if decision not in {"bias_birth", "bias_end"}:
            return
        pmu_value = result["pmu_index"] if "pmu_index" in result else result["pmu"]
        pmu = int(pmu_value)
        if decision == "bias_birth":
            if pmu in self.active_biases:
                raise ValueError(f"PMU {pmu} already has an accepted active bias")
            self.active_biases[pmu] = int(result["onset"])
        else:
            if pmu not in self.active_biases:
                raise ValueError(f"PMU {pmu} has no accepted active bias to clear")
            del self.active_biases[pmu]
