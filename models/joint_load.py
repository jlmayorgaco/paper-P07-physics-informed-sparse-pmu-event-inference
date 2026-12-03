"""Causal Gaussian adjudication for code-4 load-step proposals.

This is an experimental companion to ``JointTorque``. It does not alter the
frozen electrical detector: it evaluates each proposal against accepted load
history using the same finite covariance and report-wise trend quotient.
"""
from __future__ import annotations

from pathlib import Path
import numpy as np
from scipy.special import logsumexp

from models.available_projection import AvailableProjection
from models.joint_recovery import (PRE, LENGTH, SCALE, QNULL, LowRankGaussian,
                                   load_weights)
from models.joint_window import DEFAULT_WEIGHTS, _log_halfnormal_many

P_CONTINUE, P_END, P_BIRTH, P_BIAS = .75, .10, .10, .05


def _time_response(response, onset, end, start, n=28):
    """Construct native step response, subtracting a native restoration."""
    out = np.zeros((n, 8, 4), dtype=float)
    for origin, sign in ((int(onset), 1.), *(([(int(end), -1.)] if end is not None else []))):
        rel = origin - int(start)
        lo = max(0, rel)
        if lo >= n:
            continue
        ix = np.minimum(np.arange(lo, n) - rel, len(response)-1)
        out[lo:] += sign * response[ix]
    return out


class JointLoad:
    """Score new loads, continuation, and endings in a 24+4 causal window."""
    def __init__(self, weights=None):
        self.weights_path = Path(weights) if weights is not None else DEFAULT_WEIGHTS
        self.weights = load_weights(self.weights_path)
        self.history = []
        self.decisions = []

    def _window(self, raw, onset):
        start = int(onset)-PRE
        if start < 0 or int(onset)+4 > len(raw):
            return None
        w = np.asarray(raw[start:int(onset)+4], dtype=float)
        pattern = w[:, :, 4] > .5
        include_phase39 = bool(self.weights.get("include_current_phase39", False))
        projection = AvailableProjection(pattern, length=28,
                                        excludephase39=not include_phase39)
        if projection.dimension < 48 or len(projection.active_pmus) < 4:
            return None
        y = projection.apply(w[:, :, :4])
        return start, projection, y

    def _signature(self, response, onset, end, start, projection):
        raw = _time_response(response, onset, end, start, projection.length)
        # Native responses are physical, and AvailableProjection scales once.
        return projection.apply(raw)

    def _covariance(self, projection):
        basis = projection.basis_from_reduced(self.weights["basis"], QNULL)
        return LowRankGaussian(basis*np.sqrt(np.maximum(0., self.weights["eigenvalues"]))[None, :],
                               float(self.weights["noise_scale"]))

    def score(self, raw, onset, proposal_site=None):
        """Return normalized birth-vs-rival log BF and MAP adjudication.

        ``proposal_site`` is used only to identify the runtime proposal. All 19
        native load templates are scored with their uniform mixture prior.
        """
        packed = self._window(raw, onset)
        if packed is None:
            return None
        start, projection, y = packed
        response = self.weights["native_load_response"]
        sites = self.weights["native_load_sites"].astype(str)
        # Recently ended inputs still contribute their native tail to H0,
        # but only still-open inputs may receive a competing end hypothesis.
        contributors = [(i, h) for i, h in enumerate(self.history)
                        if h["end"] is None or onset-h["end"] < len(response[0])]
        ongoing = [(i, h) for i, h in contributors if h["end"] is None]
        hsig = [self._signature(response[h["index"]], h["onset"], h["end"], start, projection)
                for _, h in contributors]
        mean_amp = float(self.weights["load_mean"])
        var_amp = max(0., float(self.weights["load_variance"]))
        mu = mean_amp*sum(hsig, np.zeros_like(y))
        # Independent finite amplitude uncertainty for each accepted load.
        base = self._covariance(projection)
        factors = [base.factors]
        if var_amp > 0:
            factors += [s[:, None]*np.sqrt(var_amp) for s in hsig]
        cov = LowRankGaussian(np.column_stack(factors), base.noise_variance)
        resid = y-mu
        # The no-history first load remains accepted by the frozen electrical
        # design; later arrivals are adjudicated predictively.
        if not self.history:
            return {"log_bf": None, "decision": "birth", "site": proposal_site,
                    "amplitude": mean_amp, "reason": "initial_native_acceptance",
                    "log_components": {"first_load": 0.0}}

        templates = np.column_stack([self._signature(response[i], onset, None, start, projection)
                                     for i in range(len(response))])
        tau = max(1.e-6, float(self.weights["load_scale"]))
        birth_lps, birth_amp = _log_halfnormal_many(resid, cov, templates, tau)
        birth_mix = float(logsumexp(birth_lps)-np.log(len(birth_lps)))
        null_lp = cov.logpdf(resid)
        # Candidate-time end hypotheses keep each remembered amplitude prior
        # and integrate its uncertainty in the covariance.
        end_lps = []
        for _, h in ongoing:
            stopped = [self._signature(response[x["index"]], x["onset"],
                                       onset if x is h else x["end"], start, projection)
                       for _, x in contributors]
            m = mean_amp*sum(stopped, np.zeros_like(y))
            ff = [base.factors]
            if var_amp > 0:
                ff += [s[:, None]*np.sqrt(var_amp) for s in stopped]
            c = LowRankGaussian(np.column_stack(ff), base.noise_variance)
            end_lps.append(c.logpdf(y-m)-null_lp)
        # All components are relative to the same integrated continuation
        # density before family priors are combined.
        continue_lp = 0.0
        # A one-PMU bias rival protects load inference from local magnitude
        # steps. It uses the existing code-7 physical dose and learned RMS.
        bias_sigs = []
        for j in projection.active_pmus:
            b = np.zeros((28, 8, 4), dtype=float)
            b[PRE:, j, 0] = .015
            b[PRE:, j, 2] = 25.
            bias_sigs.extend((projection.apply(b), projection.apply(-b)))
        bias_lps, _ = _log_halfnormal_many(resid, cov, np.column_stack(bias_sigs),
                                            max(1.e-6, float(self.weights["bias_scale"])))
        bias_mix = float(logsumexp(bias_lps)-np.log(len(bias_lps)))
        active_end = bool(ongoing)
        pc, pe, pb, pbi = ((P_CONTINUE, P_END/len(ongoing), P_BIRTH, P_BIAS)
                            if active_end else (.80, 0., .15, .05))
        weighted = [np.log(pc)+continue_lp,
                    np.log(pbi)+bias_mix]
        if active_end:
            weighted.extend(np.log(pe)+v for v in end_lps)
        rival = float(logsumexp(weighted)-np.log1p(-pb))
        log_bf = birth_mix-rival
        choices = [(np.log(pb)+birth_mix, "birth", None)]
        choices += [(np.log(pc)+continue_lp, "continue", None),
                    (np.log(pbi)+bias_mix, "bias", None)]
        choices += [(np.log(pe)+v, "end", ongoing[i][0])
                    for i, v in enumerate(end_lps)] if active_end else []
        _, decision, ended = max(choices, key=lambda x: x[0])
        best = int(np.argmax(birth_lps))
        return {"log_bf": float(log_bf), "decision": decision,
                "site": str(sites[best]), "amplitude": float(birth_amp[best]),
                "end_index": ended,
                "log_components": {"continue": continue_lp, "birth": birth_mix,
                                   "bias": bias_mix, "end": end_lps}}

    def accept(self, raw, onset, site):
        result = self.score(raw, onset, site)
        # Preserve the runtime's first-load frozen decision, including starts
        # before a complete 24-report lookback exists.
        if result is None and not self.history:
            sites = self.weights["native_load_sites"].astype(str)
            ix = np.flatnonzero(sites == str(site))
            if len(ix):
                result = {"log_bf": None, "decision": "birth", "site": str(site),
                          "amplitude": float(self.weights.get("load_mean", 1.0)), "end_index": None,
                          "reason": "initial_native_acceptance",
                          "log_components": {"first_load": 0.0}}
        if result is None or result["decision"] != "birth":
            self.decisions.append((int(onset), result))
            return result
        sites = self.weights["native_load_sites"].astype(str)
        i = int(np.flatnonzero(sites == result["site"])[0])
        self.history.append({"onset": int(onset), "index": i, "site": result["site"], "end": None})
        self.decisions.append((int(onset), result))
        return result


def build(weights=None):
    """Alias the canonical standalone seven-family observer factory."""
    from models.joint_observer import build as build_canonical
    return build_canonical(weights)
