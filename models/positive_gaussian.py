"""Exact local evidence for a Gaussian amplitude truncated at zero.

The functions consume the sufficient statistics ``q = g.T @ Sigma^-1 @ r``
and ``d = g.T @ Sigma^-1 @ g`` for a response with amplitude prior
Normal(mean, variance) conditioned on a nonnegative amplitude.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.special import log_ndtr


def _broadcast_inputs(q, d, mean, variance):
    q, d, mean, variance = np.broadcast_arrays(
        np.asarray(q, dtype=float), np.asarray(d, dtype=float),
        np.asarray(mean, dtype=float), np.asarray(variance, dtype=float))
    if (np.any(~np.isfinite(q)) or np.any(~np.isfinite(d))
            or np.any(~np.isfinite(mean)) or np.any(~np.isfinite(variance))):
        raise ValueError("q, d, mean, and variance must be finite")
    if np.any(d < 0):
        raise ValueError("d must be nonnegative")
    if np.any(variance < 0):
        raise ValueError("variance must be nonnegative")
    return q, d, mean, variance


def _scalarize(value, scalar):
    array = np.asarray(value)
    return float(array) if scalar else array


def log_evidence(q, d, mean, variance):
    """Return log evidence ratio for ``N(mean, variance)`` truncated to >=0.

    Inputs broadcast like NumPy arrays. For zero variance, the conditional
    prior is the point mass at ``max(mean, 0)`` (the weak limit of the
    truncated Gaussian), whose log evidence is ``a*q - d*a**2/2``.
    """
    scalar = all(np.ndim(x) == 0 for x in (q, d, mean, variance))
    q, d, mean, variance = _broadcast_inputs(q, d, mean, variance)
    out = np.empty_like(q)
    deterministic = variance == 0
    if np.any(deterministic):
        amplitude = np.maximum(mean[deterministic], 0.0)
        out[deterministic] = (amplitude*q[deterministic]
                              - .5*d[deterministic]*amplitude*amplitude)
    positive = ~deterministic
    if np.any(positive):
        qp, dp = q[positive], d[positive]
        mp, vp = mean[positive], variance[positive]
        den = 1.0 + vp*dp
        post_var = vp/den
        post_mean = (mp + vp*qp)/den
        z_post = post_mean/np.sqrt(post_var)
        z_prior = mp/np.sqrt(vp)
        # Algebraically equivalent to the canonical completed-square form,
        # but avoids explicitly forming q + mean/variance.
        completed_square = (vp*qp*qp + 2.0*mp*qp - mp*mp*dp)/den
        out[positive] = (-.5*np.log1p(vp*dp) + .5*completed_square
                         + log_ndtr(z_post) - log_ndtr(z_prior))
    return _scalarize(out, scalar)


def posterior_mean(q, d, mean, variance):
    """Return the posterior MMSE amplitude conditional on this hypothesis."""
    scalar = all(np.ndim(x) == 0 for x in (q, d, mean, variance))
    q, d, mean, variance = _broadcast_inputs(q, d, mean, variance)
    out = np.empty_like(q)
    deterministic = variance == 0
    if np.any(deterministic):
        out[deterministic] = np.maximum(mean[deterministic], 0.0)
    positive = ~deterministic
    if np.any(positive):
        vp, dp = variance[positive], d[positive]
        post_var = vp/(1.0 + vp*dp)
        post_mean = (mean[positive] + vp*q[positive])/(1.0 + vp*dp)
        z = post_mean/np.sqrt(post_var)
        post_sd = np.sqrt(post_var)
        values = post_mean + post_sd*np.exp(
            np.clip(-.5*z*z - .5*np.log(2*np.pi) - log_ndtr(z), -745.0, 700.0))
        # For a very negative z, m and the inverse-Mills correction nearly
        # cancel. Evaluate their sum by its asymptotic series to retain the
        # small positive conditional mean instead of subtracting large terms.
        tail = z < -10.0
        if np.any(tail):
            x = -z[tail]
            correction = (1/x - 2/x**3 + 10/x**5 - 74/x**7 + 706/x**9)
            values[tail] = post_sd[tail]*correction
        out[positive] = values
    return _scalarize(out, scalar)


@dataclass(frozen=True)
class PositiveGaussianCache:
    """Cache response geometry and compute q per residual.

    ``signatures`` and ``inverse_signatures`` are matrices with one response
    per column; the latter must equal ``Sigma^-1 @ signatures``. The cached
    diagonal ``d`` values are reused across every evaluated residual.
    """
    signatures: np.ndarray
    inverse_signatures: np.ndarray

    def __post_init__(self):
        g = np.asarray(self.signatures, dtype=float)
        si_g = np.asarray(self.inverse_signatures, dtype=float)
        if g.ndim != 2 or si_g.shape != g.shape:
            raise ValueError("signatures and inverse_signatures must share [dimension, count] shape")
        if not np.isfinite(g).all() or not np.isfinite(si_g).all():
            raise ValueError("cached signatures must be finite")
        d = np.einsum("ij,ij->j", g, si_g)
        if np.any(d < -1e-10):
            raise ValueError("inverse_signatures must come from a positive-definite covariance")
        d = np.maximum(d, 0.0)
        g = g.copy(); si_g = si_g.copy(); d.setflags(write=False)
        g.setflags(write=False); si_g.setflags(write=False)
        object.__setattr__(self, "signatures", g)
        object.__setattr__(self, "inverse_signatures", si_g)
        object.__setattr__(self, "d", d)

    def sufficient_statistics(self, residual):
        """Return vectorized q and cached d for one finite residual vector."""
        r = np.asarray(residual, dtype=float)
        if r.shape != (self.signatures.shape[0],) or not np.isfinite(r).all():
            raise ValueError("residual must be finite with shape [dimension]")
        return self.inverse_signatures.T @ r, self.d

    def evaluate(self, residual, mean, variance):
        """Return vectorized ``(log_evidence, posterior_mean)`` by response."""
        q, d = self.sufficient_statistics(residual)
        return log_evidence(q, d, mean, variance), posterior_mean(q, d, mean, variance)


class PositiveGaussianEvidence:
    """Fixed-prior evaluator useful when q,d are supplied by a cached solve."""
    def __init__(self, mean, variance):
        mean_array, variance_array = np.asarray(mean, dtype=float), np.asarray(variance, dtype=float)
        if (np.any(~np.isfinite(mean_array)) or np.any(~np.isfinite(variance_array))
                or np.any(variance_array < 0)):
            raise ValueError("prior mean/variance must be finite and variance nonnegative")
        self.mean, self.variance = mean_array, variance_array

    def evaluate(self, q, d):
        return (log_evidence(q, d, self.mean, self.variance),
                posterior_mean(q, d, self.mean, self.variance))
