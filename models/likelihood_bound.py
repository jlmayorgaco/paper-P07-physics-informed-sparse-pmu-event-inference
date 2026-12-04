"""Rigorous Gaussian likelihood upper bounds for causal candidate replay.

The bound applies only after candidates share the same observed coordinates,
Gaussian observation covariance, and availability mask at each report.
"""
from __future__ import annotations

import numpy as np


def _validated_covariance(covariance):
    r = np.asarray(covariance, dtype=float)
    if r.ndim != 2 or r.shape[0] != r.shape[1] or r.shape[0] == 0:
        raise ValueError("R must be a nonempty square covariance")
    if not np.isfinite(r).all() or not np.allclose(r, r.T, rtol=1e-11, atol=1e-13):
        raise ValueError("R must be finite and symmetric")
    try:
        np.linalg.cholesky(r)
    except np.linalg.LinAlgError as exc:
        raise ValueError("R must be positive definite") from exc
    return r


def bounds(rawavailablefinitefieldmask, R) -> np.ndarray:
    """Return per-report upper bounds on Gaussian predictive log density.

    `rawavailablefinitefieldmask` has shape ``[T, ...]`` with the product of
    trailing dimensions equal to ``R.shape[0]``. True entries are observed
    coordinates after raw availability and finiteness have both been applied.
    For observed subset O, any predictive covariance ``S = HPH' + R`` with
    ``P >= 0`` obeys ``S_O >= R_O``. Thus its normalized Gaussian log density
    is at most ``-.5*(|O| log(2 pi) + logdet(R_O))``. Empty reports contribute
    zero. No jitter or covariance approximation is used.
    """
    r = _validated_covariance(R)
    mask = np.asarray(rawavailablefinitefieldmask)
    if mask.ndim < 2 or mask.shape[0] < 1 or int(np.prod(mask.shape[1:])) != r.shape[0]:
        raise ValueError("availability mask must be [T,...] and match R dimension")
    if mask.dtype != np.bool_:
        if not np.isfinite(mask).all() or not np.isin(mask, (0, 1)).all():
            raise ValueError("availability mask must contain only boolean/0-1 values")
        mask = mask.astype(bool)
    flat = mask.reshape(mask.shape[0], r.shape[0])
    out = np.zeros(len(flat), dtype=float)
    for t, row in enumerate(flat):
        ids = np.flatnonzero(row)
        if len(ids):
            sign, logdet = np.linalg.slogdet(r[np.ix_(ids, ids)])
            if sign <= 0 or not np.isfinite(logdet):
                # A principal submatrix of SPD R must be SPD; reaching this
                # branch means the supplied covariance failed numerically.
                raise ValueError("observed principal covariance is not positive definite")
            out[t] = -.5 * (len(ids) * np.log(2. * np.pi) + logdet)
    return out


def candidate_upper_logmass(partial_ll, remaining_bounds, log_prior,
                            reference_ll) -> float:
    """Upper bound a candidate's log mass relative to retained complete mass.

    `partial_ll` is the accumulated normalized log likelihood. `log_prior` is
    the candidate's log prior weight. `remaining_bounds` is the vector from
    :func:`bounds` for reports not yet processed. `reference_ll` is the
    log-sum-exp of likelihood-plus-log-prior masses for already completed,
    retained candidates under the same candidate bank. The result bounds the
    candidate-to-reference mass ratio in log space.
    """
    p = float(partial_ll)
    lp = float(log_prior)
    ref = float(reference_ll)
    rem = np.asarray(remaining_bounds, dtype=float)
    if (not np.isfinite(p) or not np.isfinite(lp) or not np.isfinite(ref)
            or rem.ndim > 1 or not np.isfinite(rem).all()):
        raise ValueError("likelihoods, prior, and remaining bounds must be finite scalars/vector")
    return float(lp + p + rem.sum() - ref)


def within_pruning_budget(log_upper_mass_ratio, epsilon, candidate_count=1) -> bool:
    """Whether a candidate fits an equal share of a total pruning budget.

    If at most ``candidate_count`` candidates are pruned under the same
    retained reference mass, allocating ``epsilon/candidate_count`` to each
    makes the summed omitted-mass ratio at most ``epsilon``.
    """
    value, budget = float(log_upper_mass_ratio), float(epsilon)
    count = int(candidate_count)
    if (not np.isfinite(value) or not np.isfinite(budget) or not 0. < budget < 1.
            or count < 1 or float(candidate_count) != count):
        raise ValueError("finite log ratio, epsilon in (0,1), and positive integer count required")
    return bool(value <= np.log(budget) - np.log(count))
