"""Streaming Gaussian filter with cached process-covariance validation."""
from __future__ import annotations

import numpy as np

from models.dynamic_gaussian import StreamingGaussianFilter, _check_symmetric


class CachedGaussianFilter(StreamingGaussianFilter):
    """Streaming filter with cached PSD checks and an O(n²m) Joseph update.

    Distinct process-covariance values are validated once and kept as immutable
    copies. Each later prediction compares against those copies, so mutation of
    a caller-owned Q array cannot bypass validation. Innovation covariance
    Cholesky remains report-specific; the resulting gain is exposed as
    ``last_gain`` for sensitivity-bank propagation.
    """

    def __init__(self, mean, covariance):
        super().__init__(mean, covariance)
        self._validated_process_covariances: list[np.ndarray] = []
        self.last_gain: np.ndarray | None = None
        self.last_innovation_covariance: np.ndarray | None = None

    def _cached_process_covariance(self, value):
        q = np.asarray(value, dtype=float)
        if q.shape != self.covariance.shape:
            raise ValueError("Q must match state dimension")
        if not np.isfinite(q).all():
            raise ValueError("Q must be finite")
        for previous in self._validated_process_covariances:
            if np.array_equal(q, previous):
                return previous
        validated = np.array(_check_symmetric(q, "Q"), dtype=float, copy=True)
        validated.setflags(write=False)
        self._validated_process_covariances.append(validated)
        return validated

    def predict(self, F, Q, offset=None):
        f = np.asarray(F, dtype=float)
        q = self._cached_process_covariance(Q)
        if f.shape != self.covariance.shape or not np.isfinite(f).all():
            raise ValueError("F must be finite and match state dimension")
        c = np.zeros(len(self.mean)) if offset is None else np.asarray(offset, dtype=float)
        if c.shape != self.mean.shape or not np.isfinite(c).all():
            raise ValueError("offset must be finite with state shape")
        self.mean = f @ self.mean + c
        self.covariance = f @ self.covariance @ f.T + q
        self.covariance = 0.5 * (self.covariance + self.covariance.T)
        return self.mean.copy(), self.covariance.copy()

    def update(self, observation, H, R, observed_mask=None, offset=None):
        y = np.asarray(observation, dtype=float)
        h = np.asarray(H, dtype=float)
        r = np.asarray(R, dtype=float)
        if y.ndim != 1 or h.shape != (len(y), len(self.mean)) or r.shape != (len(y), len(y)):
            raise ValueError("observation, H, and R dimensions disagree")
        mask = np.isfinite(y) if observed_mask is None else np.asarray(observed_mask, dtype=bool)
        if mask.shape != y.shape or np.any(~np.isfinite(y[mask])):
            raise ValueError("observed_mask must match y and selected observations must be finite")
        d = np.zeros(len(y)) if offset is None else np.asarray(offset, dtype=float)
        if d.shape != y.shape or not np.isfinite(d).all():
            raise ValueError("observation offset must be finite and match y")
        live = np.flatnonzero(mask)
        self.report_count += 1
        self.last_gain = None
        self.last_innovation_covariance = None
        if not len(live):
            return np.empty(0), np.empty((0, 0)), np.nan

        ht = h[live]
        rt = _check_symmetric(r[np.ix_(live, live)], "observed R", positive_definite=True)
        innovation = y[live] - ht @ self.mean - d[live]
        innovation_cov = ht @ self.covariance @ ht.T + rt
        innovation_cov = 0.5 * (innovation_cov + innovation_cov.T)
        chol = np.linalg.cholesky(innovation_cov)
        whitened = np.linalg.solve(chol, innovation)
        logp = -.5 * (len(live)*np.log(2*np.pi)
                      + 2*np.log(np.diag(chol)).sum() + whitened@whitened)
        cross = self.covariance @ ht.T
        gain = np.linalg.solve(innovation_cov, cross.T).T
        self.mean = self.mean + gain @ innovation

        # Expanded Joseph form, algebraically equal to (I-KH)P(I-KH)'+KRK'
        # for the optimal gain, but only O(n²m) rather than a dense O(n³) pair.
        updated = (self.covariance - gain@cross.T - cross@gain.T
                   + gain@innovation_cov@gain.T)
        updated = 0.5 * (updated + updated.T)
        diagonal_scale = max(1., float(np.max(np.abs(np.diag(self.covariance))))
                             if len(self.mean) else 1.)
        roundoff = 64*np.finfo(float).eps*diagonal_scale
        if float(np.min(np.diag(updated))) < -roundoff:
            # Stability fallback only; no jitter or eigenvalue clipping.
            left = np.eye(len(self.mean)) - gain @ ht
            updated = left @ self.covariance @ left.T + gain @ rt @ gain.T
            updated = 0.5 * (updated + updated.T)
            if float(np.min(np.diag(updated))) < -roundoff:
                raise np.linalg.LinAlgError("Joseph covariance update has a materially negative diagonal")
        self.covariance = updated
        self.last_gain = gain.copy()
        self.last_innovation_covariance = innovation_cov.copy()
        self.log_evidence += float(logp)
        return innovation.copy(), innovation_cov.copy(), float(whitened@whitened)
