"""Exact polar-to-Cartesian current-residual coordinates for PMU error models."""
from __future__ import annotations

import numpy as np

FEATURES_PER_PMU = 4
PMUS = 8
DIM = FEATURES_PER_PMU * PMUS
CURRENT_MAG_SCALE_A = 5.0
CURRENT_ANGLE_SCALE_DEG = 0.012


def polar_current_error_to_cartesian(amplitude_obs_a, angle_obs_deg,
                                     polar_residual_mag_norm,
                                     polar_residual_angle_norm,
                                     *, magnitude_scale_a: float = CURRENT_MAG_SCALE_A,
                                     angle_scale_deg: float = CURRENT_ANGLE_SCALE_DEG) -> np.ndarray:
    """Return exact complex current error / magnitude_scale in Re,Im columns.

    Polar residuals are observation-minus-prediction and already normalized:
    magnitude by ``magnitude_scale_a`` and angle by ``angle_scale_deg``. No
    division by current magnitude is used, so small nonzero phasors are stable.
    A zero-current placeholder must be marked unavailable by the caller.
    """
    a_obs = np.asarray(amplitude_obs_a, dtype=float)
    phi_obs = np.deg2rad(np.asarray(angle_obs_deg, dtype=float))
    r_a = np.asarray(polar_residual_mag_norm, dtype=float)
    r_phi = np.asarray(polar_residual_angle_norm, dtype=float)
    a_obs, phi_obs, r_a, r_phi = np.broadcast_arrays(a_obs, phi_obs, r_a, r_phi)
    if not all(np.all(np.isfinite(v)) for v in (a_obs, phi_obs, r_a, r_phi)):
        raise ValueError("polar current coordinates and residuals must be finite")
    if magnitude_scale_a <= 0 or angle_scale_deg <= 0:
        raise ValueError("current feature scales must be positive")
    a_pred = a_obs - magnitude_scale_a * r_a
    phi_pred = phi_obs - np.deg2rad(angle_scale_deg * r_phi)
    e = (a_obs * np.exp(1j * phi_obs) - a_pred * np.exp(1j * phi_pred)) / magnitude_scale_a
    return np.stack((e.real, e.imag), axis=-1)


def polar_to_cartesian_residuals(raw: np.ndarray, polar_residuals: np.ndarray,
                                 current_center_a: np.ndarray,
                                 *, open_placeholder: np.ndarray | None = None
                                 ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Replace per-PMU (Δ|I|, Δφ) with (ΔI_re, ΔI_im), preserving voltage.

    Args:
        raw: ``[reports,8,5]`` source rows; fields 2/3 are current magnitude A
            and current angle degrees, field 4 is the reporting-valid flag.
        polar_residuals: ``[reports,32]`` normalized Vmag,Vangle,Imag,Iangle
            residuals from the same saved V4 one-step predictions.
        current_center_a: eight calibrated additive channel centers.
        open_placeholder: optional ``[reports,8]`` mask for channels whose
            current was synthetically replaced by zero/phase zero. Their
            Cartesian residual rows are masked from model-discrepancy fitting.

    Returns ``(cartesian_residuals, feature_mask, predicted_current_phasors)``.
    Per PMU feature order is Vmag,Vangle,Ire,Iim; the phasor is in the channel's
    relative angle reference frame. The predicted phasor is returned for the
    time-varying covariance Jacobian.
    """
    x = np.asarray(raw, dtype=float)
    r = np.asarray(polar_residuals, dtype=float)
    center = np.asarray(current_center_a, dtype=float)
    if x.ndim != 3 or x.shape[1:] != (PMUS, 5):
        raise ValueError("raw must have shape [reports,8,5]")
    if r.shape != (len(x), DIM):
        raise ValueError("polar_residuals must have shape [reports,32]")
    if center.shape != (PMUS,) or not np.all(np.isfinite(center)):
        raise ValueError("current_center_a must contain eight finite values")
    if not np.all(np.isfinite(x)) or not np.all(np.isfinite(r)):
        raise ValueError("inputs must be finite")
    opened = np.zeros((len(x), PMUS), dtype=bool) if open_placeholder is None else np.asarray(open_placeholder, bool)
    if opened.shape != (len(x), PMUS):
        raise ValueError("open_placeholder must have shape [reports,8]")

    out = r.copy()
    mask = np.ones((len(x), DIM), dtype=bool)
    valid = x[:, :, 4] > .5
    mask[:, 0::4] = valid
    mask[:, 1::4] = valid
    predicted = np.empty((len(x), PMUS), dtype=complex)
    for j in range(PMUS):
        sl = slice(4*j, 4*j+4)
        amplitude_obs = x[:, j, 2] - center[j]
        angle_obs = x[:, j, 3]
        cart = polar_current_error_to_cartesian(amplitude_obs, angle_obs,
                                                 r[:, 4*j+2], r[:, 4*j+3])
        a_pred = amplitude_obs - CURRENT_MAG_SCALE_A * r[:, 4*j+2]
        phi_pred = np.deg2rad(angle_obs - CURRENT_ANGLE_SCALE_DEG * r[:, 4*j+3])
        predicted[:, j] = a_pred * np.exp(1j * phi_pred)
        out[:, 4*j+2:4*j+4] = cart
        current_valid = valid[:, j] & ~opened[:, j]
        mask[:, 4*j+2:4*j+4] = current_valid[:, None]
        out[~current_valid, 4*j+2:4*j+4] = 0.
    return out, mask, predicted


def polar_to_cartesian_jacobians(predicted_current_phasors: np.ndarray) -> np.ndarray:
    """Jacobian from normalized polar errors to normalized Cartesian errors.

    For each PMU the input coordinates are (Δ|I|/5 A, Δφ/.012 degrees), and
    outputs are (ΔI_re/5 A, ΔI_im/5 A). The Jacobian is evaluated at the
    predicted phasor, and remains finite at zero current.
    """
    p = np.asarray(predicted_current_phasors, dtype=complex)
    if p.ndim != 2 or p.shape[1] != PMUS or not np.all(np.isfinite(p)):
        raise ValueError("predicted_current_phasors must have shape [reports,8]")
    n = len(p)
    jac = np.zeros((n, DIM, DIM), dtype=float)
    for j in range(PMUS):
        phi = np.angle(p[:, j])
        amp = np.abs(p[:, j])
        c, s = np.cos(phi), np.sin(phi)
        jac[:, 4*j, 4*j] = 1.
        jac[:, 4*j+1, 4*j+1] = 1.
        jac[:, 4*j+2, 4*j+2] = c
        jac[:, 4*j+3, 4*j+2] = s
        scale = amp * np.deg2rad(CURRENT_ANGLE_SCALE_DEG) / CURRENT_MAG_SCALE_A
        jac[:, 4*j+2, 4*j+3] = -s * scale
        jac[:, 4*j+3, 4*j+3] = c * scale
    return jac


def average_transformed_noise(noise_c0: np.ndarray, noise_c1: np.ndarray,
                              jacobians: np.ndarray, time_indices: np.ndarray,
                              masks: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray, dict]:
    """Equal-parent averages of J_t C0 J_t' and J_t C1 J_(t-1)'.

    ``time_indices`` contains actual report indices with -1 for padding. Lag-one
    covariance uses only adjacent reports. Pairwise masks exclude current
    placeholder coordinates while preserving known sensor noise on valid rows.
    """
    j = np.asarray(jacobians, dtype=float)
    t = np.asarray(time_indices, dtype=int)
    c0, c1 = np.asarray(noise_c0, float), np.asarray(noise_c1, float)
    if j.ndim != 4 or j.shape[2:] != (DIM, DIM) or t.shape != j.shape[:2]:
        raise ValueError("jacobians must be [parents,reports,32,32] and align with time_indices")
    if c0.shape != (DIM, DIM) or c1.shape != (DIM, DIM):
        raise ValueError("known noise covariances must be 32×32")
    m = np.ones(t.shape + (DIM,), bool) if masks is None else np.asarray(masks, bool)
    if m.shape != t.shape + (DIM,):
        raise ValueError("masks must be [parents,reports,32]")

    def parent_equal_pair_average(values, pair_masks):
        parent_means, parent_counts = [], []
        for p in range(len(t)):
            valid = pair_masks[p]
            count = valid.sum(axis=0)
            sums = np.sum(np.where(valid, values[p], 0.), axis=0)
            parent_means.append(np.divide(sums, np.maximum(count, 1)))
            parent_counts.append(count)
        pm, pc = np.asarray(parent_means), np.asarray(parent_counts)
        included = pc > 0
        num_parents = included.sum(axis=0)
        result = np.divide(np.sum(np.where(included, pm, 0.), axis=0), np.maximum(num_parents, 1))
        return result, num_parents

    val0 = np.empty((len(t), t.shape[1], DIM, DIM), float)
    for p in range(len(t)):
        val0[p] = j[p] @ c0 @ np.swapaxes(j[p], -1, -2)
    pair0 = m[:, :, :, None] & m[:, :, None, :] & (t[:, :, None, None] >= 0)
    avg0, count0 = parent_equal_pair_average(val0, pair0)
    avg0 = (avg0 + avg0.T) / 2

    val1 = np.empty((len(t), max(t.shape[1]-1, 0), DIM, DIM), float)
    for p in range(len(t)):
        val1[p] = j[p, 1:] @ c1 @ np.swapaxes(j[p, :-1], -1, -2)
    adjacent = (t[:, 1:] >= 0) & (t[:, :-1] >= 0) & (t[:, 1:] == t[:, :-1] + 1)
    pair1 = (m[:, 1:, :, None] & m[:, :-1, None, :] & adjacent[:, :, None, None])
    avg1, count1 = parent_equal_pair_average(val1, pair1)
    return avg0, avg1, {"c0_parent_counts_min_max": [int(count0.min()), int(count0.max())],
                        "c1_parent_counts_min_max": [int(count1.min()), int(count1.max())],
                        "adjacent_report_pairs": int(np.sum(adjacent))}
