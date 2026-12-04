"""Linear trapezoidal discretization matching a fixed-step ITM subintegrator."""
from __future__ import annotations

import numpy as np
from scipy.linalg import lu_factor, lu_solve


def discretize_trapezoid(A, B, interval, max_step=1/128):
    """Discretize ``xdot=A x+B u`` over an output interval by trapezoid steps.

    The number of equal substeps is ``ceil(interval/max_step)``. One LU
    factorization of ``I-h*A/2`` is reused for the state and all input columns.
    The returned ``F`` and ``Gamma`` satisfy the exact repeated trapezoid
    recurrence for frozen A and B. This is not an exact discretization of a
    nonlinear DAE whose Jacobian changes during the interval.
    """
    a = np.asarray(A, dtype=float)
    b = np.asarray(B, dtype=float)
    dt, limit = float(interval), float(max_step)
    if a.ndim != 2 or a.shape[0] != a.shape[1] or a.shape[0] == 0:
        raise ValueError("A must be a nonempty square matrix")
    if b.ndim == 1:
        b = b[:, None]
    if b.ndim != 2 or b.shape[0] != a.shape[0]:
        raise ValueError("B must have one row per state")
    if not np.isfinite(a).all() or not np.isfinite(b).all():
        raise ValueError("A and B must be finite")
    if not np.isfinite(dt) or not np.isfinite(limit) or dt <= 0 or limit <= 0:
        raise ValueError("interval and max_step must be finite and positive")
    nstep = int(np.ceil(dt / limit))
    h = dt / nstep
    eye = np.eye(a.shape[0])
    lhs = eye - 0.5*h*a
    rhs_state = eye + 0.5*h*a
    try:
        lu, piv = lu_factor(lhs, check_finite=False)
        fstep = lu_solve((lu, piv), rhs_state, check_finite=False)
        bstep = lu_solve((lu, piv), h*b, check_finite=False)
    except (ValueError, np.linalg.LinAlgError) as exc:
        raise ValueError("trapezoidal left-hand matrix is singular") from exc
    if not np.isfinite(fstep).all() or not np.isfinite(bstep).all():
        raise ValueError("trapezoidal solve produced nonfinite operators")
    f_report = eye.copy()
    gamma = np.zeros_like(b)
    for _ in range(nstep):
        gamma = fstep @ gamma + bstep
        f_report = fstep @ f_report
    meta = {"interval": dt, "max_step": limit, "substeps": nstep,
            "step_size": h, "method": "implicit_trapezoid_frozen_linearization"}
    return f_report, gamma, meta
