"""Map native polar PMU predictions plus Cartesian current discrepancy to observations."""
from __future__ import annotations

import numpy as np

from models.phasor_error_coordinates import (
    CURRENT_ANGLE_SCALE_DEG,
    CURRENT_MAG_SCALE_A,
    DIM,
    PMUS,
    polar_to_cartesian_jacobians,
)


def apply_complex_discrepancy(native_mean32, physical_delta32, cart_error32,
                              base_current_A8, feature_scale32,
                              zero_current_mask8):
    """Return polar predictions and Jacobians after adding complex-current error.

    Inputs use per-PMU feature order ``(Vmag,Vangle,Imag,Iangle)``. The native
    current mean and physical increment are normalized polar coordinates;
    current error coordinates are normalized Cartesian ``(Re/5 A,Im/5 A)``.
    Voltage coordinates remain additive and unchanged. ``zero_current_mask8``
    marks known open-terminal zero readouts: their current prediction is the
    recorded ``(-|I0|/5, 0)`` placeholder and is insensitive to either model
    discrepancy or state perturbations.

    Returns ``(polar_prediction32, Jphysical32x32, Jerror32x32)``. The physical
    increment is pushed through the fixed native-point polar-to-Cartesian
    tangent; the error Jacobian is the inverse polar tangent at the corrected
    phasor. An exactly zero corrected current is singular in
    phase and raises rather than imposing a phase-variance cap.
    """
    mean = np.asarray(native_mean32, dtype=float)
    delta = np.asarray(physical_delta32, dtype=float)
    error = np.asarray(cart_error32, dtype=float)
    base = np.asarray(base_current_A8, dtype=float)
    scale = np.asarray(feature_scale32, dtype=float)
    opened = np.asarray(zero_current_mask8)
    if mean.shape != (DIM,) or delta.shape != (DIM,) or error.shape != (DIM,):
        raise ValueError("native mean, physical delta, and Cartesian error must each have shape (32,)")
    if base.shape != (PMUS,) or scale.shape != (DIM,) or opened.shape != (PMUS,):
        raise ValueError("base_current_A8, feature_scale32, or zero_current_mask8 has invalid shape")
    if not all(np.isfinite(a).all() for a in (mean, delta, error, base, scale)):
        raise ValueError("inputs must be finite")
    if np.any(base <= 0) or np.any(scale <= 0):
        raise ValueError("base current magnitudes and feature scales must be positive")
    if opened.dtype != np.bool_:
        if not np.isfinite(opened).all() or not np.isin(opened, (0, 1)).all():
            raise ValueError("zero_current_mask8 must contain boolean/0-1 values")
        opened = opened.astype(bool)
    if not np.allclose(scale.reshape(PMUS, 4)[:, 2:],
                       np.array([CURRENT_MAG_SCALE_A,
                                 CURRENT_ANGLE_SCALE_DEG])[:, None].T,
                       rtol=0., atol=1e-12):
        # The channel scales are part of this coordinate definition. Voltage
        # scales can vary by deployment, but current coordinates cannot.
        raise ValueError("current feature scales must be [5 A, 0.012 deg] per PMU")

    prediction = mean + delta + error
    Jphysical = np.eye(DIM)
    Jerror = np.eye(DIM)
    native_phasors = np.empty(PMUS, dtype=complex)
    corrected_phasors = np.empty(PMUS, dtype=complex)
    angle_scale_rad = np.deg2rad(CURRENT_ANGLE_SCALE_DEG)

    for j in range(PMUS):
        idx = 4*j
        magnitude = base[j] + CURRENT_MAG_SCALE_A * mean[idx+2]
        zero_tol = 32*np.finfo(float).eps*max(base[j], 1.)
        if not opened[j] and magnitude <= zero_tol:
            if magnitude >= -zero_tol:
                raise ValueError(f"native PMU current is numerically zero at channel {j}; phase is undefined")
            raise ValueError(f"native PMU current magnitude is nonpositive at channel {j}")
        magnitude = base[j] if opened[j] else magnitude
        native_phasors[j] = magnitude * np.exp(1j*angle_scale_rad*mean[idx+3])
    Jin_all = polar_to_cartesian_jacobians(native_phasors[None, :])[0]

    for j in range(PMUS):
        idx = 4*j
        if opened[j]:
            prediction[idx+2] = -base[j] / CURRENT_MAG_SCALE_A
            prediction[idx+3] = 0.
            Jphysical[idx+2:idx+4, :] = 0.
            Jerror[idx+2:idx+4, :] = 0.
            corrected_phasors[j] = 0j
            continue

        # Use only the local 2x2 current block of the polar-to-Cartesian map.
        block = slice(idx+2, idx+4)
        native_cart = np.array([native_phasors[j].real,
                                native_phasors[j].imag]) / CURRENT_MAG_SCALE_A
        cart = native_cart + Jin_all[block, block] @ delta[block] + error[block]
        corrected = CURRENT_MAG_SCALE_A * complex(cart[0], cart[1])
        corrected_phasors[j] = corrected
        amplitude = abs(corrected)
        zero_tol = 32*np.finfo(float).eps*max(base[j], 1.)
        if amplitude <= zero_tol:
            raise ValueError(f"corrected PMU current is numerically zero at channel {j}; phase is undefined")
        phase = np.angle(corrected)
        prediction[idx+2] = (amplitude-base[j])/CURRENT_MAG_SCALE_A
        prediction[idx+3] = phase/angle_scale_rad

        c, s = np.cos(phase), np.sin(phase)
        L = np.array([[c, s],
                      [-s, c]])
        L[1] *= CURRENT_MAG_SCALE_A/(amplitude*angle_scale_rad)
        Jphysical[block, :] = 0.
        Jerror[block, :] = 0.
        Jphysical[block, block] = L @ Jin_all[block, block]
        Jerror[block, block] = L

    if not all(np.isfinite(a).all() for a in (prediction, Jphysical, Jerror)):
        raise ValueError("polar transformation produced nonfinite values")
    return prediction, Jphysical, Jerror
