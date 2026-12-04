"""Exact first-two-moment marginalization over onset alternatives for a source."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy.special import logsumexp


@dataclass(frozen=True)
class MomentMatchedInputComparison:
    """Single-input adapter carrying exact mixture moments for birth commits.

    The amplitude/source-onset mixture is generally non-Gaussian. These fields
    contain its exact first two moments; using the adapter as a Gaussian
    arrival state is a moment-matched approximation for subsequent filtering.
    """
    mean_aug: np.ndarray
    covariance_aug: np.ndarray
    log_bayes_factor: float
    map_index: int
    weights: np.ndarray

    @property
    def log_bayes_factors(self):
        return np.array([self.log_bayes_factor], dtype=float)

    @property
    def amplitude_means(self):
        return self.mean_aug[-1:]

    @property
    def amplitude_variances(self):
        return self.covariance_aug[-1:, -1]

    @property
    def state_means(self):
        return self.mean_aug[None, :-1]

    @property
    def final_sensitivities(self):
        variance = float(self.covariance_aug[-1, -1])
        cross = self.covariance_aug[:-1, -1]
        sensitivity = cross/variance if variance > 0 else np.zeros_like(cross)
        return sensitivity[:, None]

    def posterior_state(self, candidate_index=0):
        if int(candidate_index) != 0:
            raise IndexError("moment-matched source comparison has one candidate")
        return self.mean_aug[:-1].copy(), self.covariance_aug[:-1, :-1].copy()


def _base_covariance(bank):
    value = getattr(bank, '_base_covariance', None)
    if value is None:
        value = bank.null.final_covariance
    return np.asarray(value, dtype=float)


def _candidate_augmented_moments(bank, index):
    mean_x = np.asarray(bank.state_means[index], dtype=float)
    amp_mean = float(bank.amplitude_means[index])
    amp_var = float(bank.amplitude_variances[index])
    sensitivity = np.asarray(bank.final_sensitivities[:, index], dtype=float)
    base_cov = _base_covariance(bank)
    if (mean_x.ndim != 1 or base_cov.shape != (len(mean_x), len(mean_x))
            or sensitivity.shape != mean_x.shape or amp_var < 0):
        raise ValueError("bank candidate moments have incompatible dimensions or variance")
    cross = sensitivity*amp_var
    extra = getattr(bank, "extra_state_factors", None)
    if extra is None:
        extra_covariance = np.zeros_like(base_cov)
    else:
        factors = np.asarray(extra, dtype=float)
        if factors.shape != (len(mean_x), len(bank.amplitude_means)) or not np.isfinite(factors).all():
            raise ValueError("extra_state_factors must be finite with shape (n,K)")
        extra_covariance = np.outer(factors[:, index], factors[:, index])
    cov = np.empty((len(mean_x)+1, len(mean_x)+1), dtype=float)
    cov[:-1, :-1] = base_cov+amp_var*np.outer(sensitivity, sensitivity)+extra_covariance
    cov[:-1, -1] = cross
    cov[-1, :-1] = cross
    cov[-1, -1] = amp_var
    return np.r_[mean_x, amp_mean], cov


def _validate_override(override, n):
    if override is None:
        return None
    required = {"index", "mean_aug", "covariance_aug", "log_bayes_factor"}
    if not required.issubset(override):
        raise ValueError(f"override must provide {sorted(required)}")
    mean = np.asarray(override["mean_aug"], dtype=float)
    covariance = np.asarray(override["covariance_aug"], dtype=float)
    log_bf = float(override["log_bayes_factor"])
    if (mean.shape != (n+1,) or covariance.shape != (n+1,n+1)
            or not np.isfinite(mean).all() or not np.isfinite(covariance).all()
            or not np.isfinite(log_bf) or not np.allclose(covariance,covariance.T,rtol=1e-10,atol=1e-12)):
        raise ValueError("override moments must be finite, symmetric, and dimensionally valid")
    eig = np.linalg.eigvalsh(0.5*(covariance+covariance.T))
    if eig[0] < -1e-10*max(1.,float(np.max(np.abs(eig)))):
        raise ValueError("override covariance must be positive semidefinite")
    return {"index": int(override["index"]), "mean_aug": mean.copy(),
            "covariance_aug": 0.5*(covariance+covariance.T),
            "log_bayes_factor": log_bf}


def source_moments(bank, indices, override=None) -> dict[str, Any]:
    """Marginalize onset candidates for one source under a uniform onset prior.

    The onset posterior weights are proportional to each candidate's bank
    ``log_bayes_factors``. The returned evidence ratio is their log-mean-exp,
    ``logsumexp(logBF)-log(N)``. ``map_index`` is diagnostic only. `override`
    replaces one selected component with moments/score from a refined pass.

    State and amplitude covariance use common-base-plus-low-rank accumulation
    for ordinary bank components. The resulting mixture moments are exact, but
    the source posterior itself need not be Gaussian; committing these moments
    to a Gaussian filter is a moment-matched approximation.
    """
    candidate_ids = np.asarray(indices, dtype=int)
    log_bfs = np.asarray(bank.log_bayes_factors, dtype=float)
    if (candidate_ids.ndim != 1 or len(candidate_ids) == 0
            or len(np.unique(candidate_ids)) != len(candidate_ids)
            or np.any(candidate_ids < 0) or np.any(candidate_ids >= len(log_bfs))
            or not np.isfinite(log_bfs[candidate_ids]).all()):
        raise ValueError("indices must select unique finite bank candidates")
    n = int(np.asarray(bank.state_means).shape[1])
    replacement = _validate_override(override, n)
    selected_scores = log_bfs[candidate_ids].copy()
    if replacement is not None:
        matches = np.flatnonzero(candidate_ids == replacement["index"])
        if len(matches) != 1:
            raise ValueError("override index must be one of the selected candidate indices")
        selected_scores[matches[0]] = replacement["log_bayes_factor"]
    norm = float(logsumexp(selected_scores))
    weights = np.exp(selected_scores-norm)
    log_ratio = norm-np.log(len(candidate_ids))
    local_map = int(np.argmax(selected_scores))
    map_index = int(candidate_ids[local_map])

    means = np.empty((len(candidate_ids), n+1), dtype=float)
    covariance_adjustments = []
    sensitivities = np.asarray(bank.final_sensitivities[:, candidate_ids], dtype=float).copy()
    amp_vars = np.asarray(bank.amplitude_variances[candidate_ids], dtype=float).copy()
    base_cov = _base_covariance(bank)
    extra_bank = getattr(bank, "extra_state_factors", None)
    if extra_bank is None:
        extra_factors = np.zeros((n, len(candidate_ids)), dtype=float)
    else:
        extra_bank = np.asarray(extra_bank, dtype=float)
        if (extra_bank.shape != (n, len(log_bfs)) or not np.isfinite(extra_bank).all()):
            raise ValueError("extra_state_factors must be finite with shape (n,K)")
        extra_factors = extra_bank[:, candidate_ids].copy()
    for j, idx in enumerate(candidate_ids):
        means[j], _ = _candidate_augmented_moments(bank, int(idx))
    if replacement is not None:
        j = int(np.flatnonzero(candidate_ids == replacement["index"])[0])
        _, old_cov = _candidate_augmented_moments(bank, int(candidate_ids[j]))
        means[j] = replacement["mean_aug"]
        # Carry an explicit covariance adjustment only for the replaced onset.
        covariance_adjustments.append((j, replacement["covariance_aug"]-old_cov))

    mean_aug = weights @ means
    centered = means-mean_aug
    rootw = np.sqrt(weights)
    between = (centered*rootw[:, None]).T @ (centered*rootw[:, None])
    mean_x = means[:, :-1]
    mean_a = means[:, -1]
    cov_xx = base_cov.copy()
    if replacement is None:
        weighted_u = sensitivities*np.sqrt(np.maximum(weights*amp_vars, 0.))[None, :]
        cov_xx += weighted_u @ weighted_u.T
        weighted_extra = extra_factors*np.sqrt(weights)[None, :]
        cov_xx += weighted_extra @ weighted_extra.T
        cov_xa = sensitivities @ (weights*amp_vars)
        cov_aa = float(weights @ amp_vars)
    else:
        # Keep the shared-base low-rank sum for all bank components, then
        # replace the refined component's within-covariance contribution.
        weighted_u = sensitivities*np.sqrt(np.maximum(weights*amp_vars, 0.))[None, :]
        cov_xx += weighted_u @ weighted_u.T
        weighted_extra = extra_factors*np.sqrt(weights)[None, :]
        cov_xx += weighted_extra @ weighted_extra.T
        cov_xa = sensitivities @ (weights*amp_vars)
        cov_aa = float(weights @ amp_vars)
        j, delta_cov = covariance_adjustments[0]
        cov_xx += weights[j]*delta_cov[:-1, :-1]
        cov_xa += weights[j]*delta_cov[:-1, -1]
        cov_aa += weights[j]*delta_cov[-1, -1]
    cov_xx += between[:-1, :-1]
    cov_xa += between[:-1, -1]
    cov_aa += between[-1, -1]
    cov_aug = np.empty((n+1,n+1),dtype=float)
    cov_aug[:-1,:-1] = cov_xx
    cov_aug[:-1,-1] = cov_xa
    cov_aug[-1,:-1] = cov_xa
    cov_aug[-1,-1] = cov_aa
    cov_aug = 0.5*(cov_aug+cov_aug.T)
    comparison = MomentMatchedInputComparison(mean_aug.copy(),cov_aug.copy(),log_ratio,
                                               map_index,weights.copy())
    return {"mean_aug": mean_aug, "cov_aug": cov_aug,
            "log_evidence_ratio": log_ratio, "map_index": map_index,
            "weights": weights, "candidate_indices": candidate_ids.copy(),
            "comparison": comparison}
