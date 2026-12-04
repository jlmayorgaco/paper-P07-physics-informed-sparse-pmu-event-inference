"""TRAIN-fitted additive native-model discrepancy for an augmented observer.

The existing PMU noise model is retained as-is.  This module estimates only
the residual covariance left after subtracting that known noise contribution.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

import numpy as np
from scipy.linalg import block_diag


def known_noise_covariances(noise_fit: Mapping[str, np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
    """Return stationary and lag-one covariances of the calibrated 19-state noise."""
    F = np.asarray(noise_fit["F"], float)
    P = np.asarray(noise_fit["P"], float)
    H = np.asarray(noise_fit["H"], float)
    R = np.asarray(noise_fit["R"], float)
    if F.shape != P.shape or H.shape[1] != F.shape[0] or R.shape != (H.shape[0], H.shape[0]):
        raise ValueError("noise-fit matrices have incompatible shapes")
    c0 = H @ P @ H.T + R
    c1 = H @ F @ P @ H.T
    return (c0 + c0.T) / 2, c1


def _psd_projection(matrix: np.ndarray, floor: float = 0.) -> tuple[np.ndarray, np.ndarray]:
    sym = (np.asarray(matrix, float) + np.asarray(matrix, float).T) / 2
    vals, vecs = np.linalg.eigh(sym)
    projected = (vecs * np.maximum(vals, floor)) @ vecs.T
    return (projected + projected.T) / 2, vals


@dataclass(frozen=True)
class NativeDiscrepancy:
    """Zero-mean AR(1) measurement discrepancy, separate from sensor noise."""

    mean: np.ndarray
    transition: np.ndarray
    process_covariance: np.ndarray
    stationary_covariance: np.ndarray
    known_noise_covariance: np.ndarray
    diagnostics: Mapping[str, object]

    def __post_init__(self):
        n = len(np.asarray(self.mean))
        if np.asarray(self.mean).shape != (n,):
            raise ValueError("mean must be a vector")
        for name in ("transition", "process_covariance", "stationary_covariance", "known_noise_covariance"):
            value = np.asarray(getattr(self, name), float)
            if value.shape != (n, n) or not np.all(np.isfinite(value)):
                raise ValueError(f"{name} must be finite [{n},{n}]")
        if not np.all(np.isfinite(self.mean)):
            raise ValueError("mean must be finite")
        if np.max(np.abs(np.linalg.eigvals(np.asarray(self.transition)))) >= 1.000001:
            raise ValueError("discrepancy transition must be stable")

    @property
    def dimension(self) -> int:
        return int(len(self.mean))

    def augment(self, F, H, Q, R) -> dict[str, np.ndarray]:
        """Append a latent discrepancy state; keep calibrated sensor R unchanged.

        The returned `measurement_offset` is added to the native predicted
        measurement mean. `measurement_covariance` is the known sensor noise
        covariance, unmodified, so the fitted discrepancy is not counted twice.
        """
        F, H, Q, R = map(lambda x: np.asarray(x, float), (F, H, Q, R))
        nstate, nobs = F.shape[0], H.shape[0]
        if F.shape != (nstate, nstate) or Q.shape != F.shape or H.shape[1] != nstate:
            raise ValueError("native F/H/Q dimensions are inconsistent")
        if nobs != self.dimension or R.shape != (nobs, nobs):
            raise ValueError("native observation dimension does not match discrepancy")
        return {
            "F": block_diag(F, self.transition),
            "H": np.concatenate((H, np.eye(nobs)), axis=1),
            "Q": block_diag(Q, self.process_covariance),
            "R": R.copy(),
            "measurement_offset": np.asarray(self.mean, float).copy(),
            "discrepancy_initial_covariance": np.asarray(self.stationary_covariance, float).copy(),
        }

    def save(self, path: str | Path) -> None:
        np.savez_compressed(path, mean=self.mean, transition=self.transition,
                            process_covariance=self.process_covariance,
                            stationary_covariance=self.stationary_covariance,
                            known_noise_covariance=self.known_noise_covariance)

    @classmethod
    def load(cls, path: str | Path, diagnostics: Mapping[str, object] | None = None):
        with np.load(path, allow_pickle=False) as z:
            return cls(*(z[k].copy() for k in ("mean", "transition", "process_covariance",
                                                "stationary_covariance", "known_noise_covariance")),
                       diagnostics or {})


def fit_native_discrepancy(residuals, known_noise_c0, known_noise_c1=None,
                           masks=None, stability_limit: float = .98,
                           time_indices=None) -> NativeDiscrepancy:
    """Fit a stable low-rank-capable AR(1) from TRAIN residual traces.

    `residuals` has shape [parents,reports,observations]. Each parent receives
    equal total weight. `masks` may omit unavailable coordinates per report;
    covariance entries are estimated pairwise and must have at least two
    observed parent-report pairs. Known sensor covariance is subtracted before
    projecting the model-discrepancy covariance onto the PSD cone.
    """
    x = np.asarray(residuals, float)
    if x.ndim != 3 or x.shape[0] < 2 or x.shape[1] < 3 or not np.all(np.isfinite(x)):
        raise ValueError("residuals must be finite [>=2 parents, >=3 reports, channels]")
    np_, nt, d = x.shape
    if not 0 < stability_limit < 1:
        raise ValueError("stability_limit must be between zero and one")
    cnoise0 = np.asarray(known_noise_c0, float)
    cnoise1 = np.zeros_like(cnoise0) if known_noise_c1 is None else np.asarray(known_noise_c1, float)
    if cnoise0.shape != (d, d) or cnoise1.shape != (d, d):
        raise ValueError("known noise covariance shape mismatch")
    m = np.ones_like(x, bool) if masks is None else np.broadcast_to(np.asarray(masks, bool), x.shape)
    if np.any(~np.isfinite(x[m])):
        raise ValueError("observed residual entries must be finite")
    # Equal parent weight; subtract a single fitted observation bias.
    per_parent = np.array([np.sum(np.where(m[i], x[i], 0.), axis=0) /
                           np.maximum(m[i].sum(axis=0), 1) for i in range(np_)])
    mean = np.average(per_parent, axis=0, weights=np.ones(np_))
    centered = x - mean[None, None, :]

    def pair_cov(left, right, left_mask, right_mask):
        cov = np.zeros((d, d)); count = np.zeros((d, d))
        parent_weight = 1. / np_
        for i in range(np_):
            valid = left_mask[i][:, :, None] & right_mask[i][:, None, :]
            cov += parent_weight * np.sum(np.where(valid, left[i][:, :, None] * right[i][:, None, :], 0.), axis=0)
            count += parent_weight * np.sum(valid, axis=0)
        if np.any(count < 2):
            raise ValueError("insufficient pairwise observations for covariance")
        return cov / count

    valid = m
    empirical0 = pair_cov(centered, centered, valid, valid)
    empirical0 = (empirical0 + empirical0.T) / 2
    cextra_raw = empirical0 - cnoise0
    cextra, eig_raw = _psd_projection(cextra_raw)

    left, right = centered[:, 1:], centered[:, :-1]
    mask_left, mask_right = valid[:, 1:], valid[:, :-1]
    consecutive_lag1_pairs = int(np.sum(np.all(mask_left & mask_right, axis=2)))
    if time_indices is not None:
        indices = np.asarray(time_indices, dtype=np.int64)
        if indices.shape != (np_, nt):
            raise ValueError("time_indices must match [parents,reports]")
        adjacent = ((indices[:, 1:] >= 0) & (indices[:, :-1] >= 0) &
                    (indices[:, 1:] == indices[:, :-1] + 1))
        mask_left = mask_left & adjacent[:, :, None]
        mask_right = mask_right & adjacent[:, :, None]
        consecutive_lag1_pairs = int(np.sum(np.all(mask_left & mask_right, axis=2)))
    empirical1 = pair_cov(left, right, mask_left, mask_right)
    cextra1 = empirical1 - cnoise1

    vals, vecs = np.linalg.eigh(cextra)
    keep = vals > max(float(vals.max(initial=0.)), 1.) * 1e-10
    if np.any(keep):
        U, lam = vecs[:, keep], vals[keep]
        root = U * np.sqrt(lam)
        invroot = U / np.sqrt(lam)
        whitened = invroot.T @ cextra1 @ invroot
        u, s, vh = np.linalg.svd(whitened, full_matrices=False)
        clipped = np.minimum(s, stability_limit)
        Aw = (u * clipped) @ vh
        transition = root @ Aw @ invroot.T
        qraw = cextra - transition @ cextra @ transition.T
        qextra, q_eigs = _psd_projection(qraw)
        spectral_radius = float(np.max(np.abs(np.linalg.eigvals(transition))))
    else:
        transition = np.zeros((d, d)); qextra = cextra.copy(); q_eigs = np.zeros(d)
        spectral_radius = 0.
    return NativeDiscrepancy(mean, transition, qextra, cextra, cnoise0.copy(), {
        "method": "equal-parent pairwise moments; subtract calibrated 19-state noise; PSD projection; stable AR(1)",
        "parents": int(np_), "reports_per_parent": int(nt),
        "true_consecutive_lag1_pairs": consecutive_lag1_pairs,
        "raw_extra_covariance_eigenvalues": eig_raw.tolist(),
        "extra_covariance_rank": int(np.sum(keep)),
        "process_covariance_eigenvalues_before_projection": q_eigs.tolist(),
        "transition_spectral_radius": spectral_radius,
        "stability_limit": float(stability_limit),
        "sensor_noise_double_counted": False,
    })
