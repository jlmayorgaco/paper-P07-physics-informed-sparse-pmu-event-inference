"""Exact linear-Gaussian moving-horizon reference with a finite arrival prior.

This is a fixed-interval Kalman filter/RTS smoother for at most 45 reports.
It is not the nonlinear DAE solver or the seven-class PMU reader.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class LinearMHEResult:
    """Posterior summary returned by :func:`solve_linear_mhe`."""

    trajectory_map: np.ndarray  # (T,n), smoothed Gaussian mean / joint MAP
    trajectory_covariance: np.ndarray  # marginal blocks, (T,n,n)
    final_mean: np.ndarray  # filtered posterior at the final report, (n,)
    final_covariance: np.ndarray  # (n,n)
    amplitude_mean: np.ndarray | None  # posterior, (k,), or None
    amplitude_covariance: np.ndarray | None  # posterior, (k,k), or None
    log_evidence: float  # normalized p(observed reports | supplied priors/model)


def _time_matrices(value, count, rows, cols, name):
    a = np.asarray(value, dtype=float)
    if a.shape == (rows, cols):
        return np.broadcast_to(a, (count, rows, cols))
    if a.shape == (count, rows, cols):
        return a
    raise ValueError(f"{name} must have shape ({rows},{cols}) or ({count},{rows},{cols})")


def _spd(matrix, name):
    a = np.asarray(matrix, dtype=float)
    if a.ndim != 2 or a.shape[0] != a.shape[1] or not np.allclose(a, a.T, rtol=1e-10, atol=1e-12):
        raise ValueError(f"{name} must be symmetric square")
    np.linalg.cholesky(a)
    return a


def _factor(value, count, rows, name):
    """Normalize constant (rows,k) or time-varying (count,rows,k) factors."""
    if value is None:
        return None
    a = np.asarray(value, dtype=float)
    if a.ndim == 2 and a.shape[0] == rows:
        return np.broadcast_to(a, (count, *a.shape))
    if a.ndim == 3 and a.shape[0] == count and a.shape[1] == rows:
        return a
    raise ValueError(f"{name} must have leading shape ({rows},) or ({count},{rows})")


def solve_linear_mhe(F, H, Q, R, Y, observed_mask=None, *,
                     arrival_mean=None, arrival_covariance=None,
                     transition_amplitude=None, observation_amplitude=None,
                     amplitude_mean=None, amplitude_covariance=None):
    """Solve a masked linear-Gaussian moving horizon exactly.

    Model (zero offsets): ``x[t+1] = F[t] x[t] + B[t] a + w[t]`` and
    ``y[t] = H[t] x[t] + D[t] a + v[t]``. ``w`` and ``v`` have covariances
    ``Q[t]`` and ``R[t]``; ``x[0]`` has the finite arrival Gaussian. The optional
    constant intervention amplitude ``a`` has its own independent Gaussian
    prior. At least one of B/D must be provided to include that variable.

    Matrices may be constant or time-varying as documented by their shape.
    Missing reports are selected by ``observed_mask`` before the update; their
    Y entries may be NaN and are never interpreted as zeros. The result is the
    smoothed trajectory mean (the joint Gaussian MAP), the final filtered state
    posterior, optional amplitude posterior, and normalized innovation log
    evidence. Physical state dimension is limited to 30 and horizon to 45.
    In a moving-window caller, the arrival prior must condition only on
    observations before the new window. Reusing a previous final posterior
    as a prior at an earlier window start would count observations twice.
    """
    y = np.asarray(Y, dtype=float)
    if y.ndim != 2 or not (1 <= y.shape[0] <= 45):
        raise ValueError("Y must have shape (T,m), with 1 <= T <= 45")
    t_count, m = y.shape
    h_in = np.asarray(H, dtype=float)
    if h_in.ndim == 2:
        if h_in.shape[0] != m:
            raise ValueError("H measurement dimension must match Y")
        n = h_in.shape[1]
    elif h_in.ndim == 3 and h_in.shape[:2] == (t_count, m):
        n = h_in.shape[2]
    else:
        raise ValueError("H must have shape (m,n) or (T,m,n)")
    if not (1 <= n <= 30):
        raise ValueError("physical state dimension must be between 1 and 30")
    h = _time_matrices(h_in, t_count, m, n, "H")
    f = _time_matrices(F, t_count - 1, n, n, "F")
    q_in = np.asarray(Q, dtype=float)
    q = _time_matrices(q_in, t_count - 1, n, n, "Q")
    r_in = np.asarray(R, dtype=float)
    r = _time_matrices(r_in, t_count, m, m, "R")

    mask = np.isfinite(y) if observed_mask is None else np.asarray(observed_mask, dtype=bool)
    if mask.shape != y.shape:
        raise ValueError("observed_mask must have shape (T,m)")
    if np.any(~np.isfinite(y[mask])):
        raise ValueError("observed Y entries must be finite")

    b = _factor(transition_amplitude, t_count - 1, n, "transition_amplitude")
    d = _factor(observation_amplitude, t_count, m, "observation_amplitude")
    if b is None and d is None:
        k = 0
    else:
        k = (b.shape[2] if b is not None else d.shape[2])
        if k < 1 or (b is not None and b.shape[2] != k) or (d is not None and d.shape[2] != k):
            raise ValueError("transition and observation amplitude dimensions must agree")
    if k:
        am = np.zeros(k) if amplitude_mean is None else np.asarray(amplitude_mean, dtype=float)
        ac = np.eye(k) if amplitude_covariance is None else np.asarray(amplitude_covariance, dtype=float)
        if am.shape != (k,):
            raise ValueError("amplitude_mean must have shape (k,)")
        _spd(ac, "amplitude_covariance")
    else:
        if amplitude_mean is not None or amplitude_covariance is not None:
            raise ValueError("amplitude prior supplied without an intervention operator")
        am, ac = np.empty(0), np.empty((0, 0))

    xm = np.zeros(n) if arrival_mean is None else np.asarray(arrival_mean, dtype=float)
    xp = np.eye(n) if arrival_covariance is None else np.asarray(arrival_covariance, dtype=float)
    if xm.shape != (n,):
        raise ValueError("arrival_mean must have shape (n,)")
    _spd(xp, "arrival_covariance")
    for j in range(t_count - 1):
        _spd(q[j], f"Q[{j}]")

    zdim = n + k
    zmean = np.concatenate((xm, am))
    zcov = np.zeros((zdim, zdim))
    zcov[:n, :n] = xp
    if k:
        zcov[n:, n:] = ac
    filtered_mean, filtered_cov = [], []
    predicted_mean, predicted_cov = [zmean.copy()], [zcov.copy()]
    transitions = []
    log_evidence = 0.0

    for t in range(t_count):
        live = np.flatnonzero(mask[t])
        if live.size:
            obs = np.zeros((live.size, zdim))
            obs[:, :n] = h[t, live]
            if k and d is not None:
                obs[:, n:] = d[t, live]
            noise = r[t][np.ix_(live, live)]
            _spd(noise, f"observed R[{t}]")
            innovation = y[t, live] - obs @ zmean
            innovation_cov = obs @ zcov @ obs.T + noise
            chol = np.linalg.cholesky(innovation_cov)
            whitened = np.linalg.solve(chol, innovation)
            log_evidence += -0.5 * (live.size * np.log(2 * np.pi)
                                    + 2 * np.log(np.diag(chol)).sum()
                                    + whitened @ whitened)
            cross = zcov @ obs.T
            gain = np.linalg.solve(innovation_cov, cross.T).T
            zmean = zmean + gain @ innovation
            # Joseph form is stable and preserves symmetry under roundoff.
            identity_minus = np.eye(zdim) - gain @ obs
            zcov = identity_minus @ zcov @ identity_minus.T + gain @ noise @ gain.T
            zcov = 0.5 * (zcov + zcov.T)
        filtered_mean.append(zmean.copy())
        filtered_cov.append(zcov.copy())
        if t < t_count - 1:
            transition = np.eye(zdim)
            transition[:n, :n] = f[t]
            if k and b is not None:
                transition[:n, n:] = b[t]
            process_cov = np.zeros((zdim, zdim))
            process_cov[:n, :n] = q[t]
            zmean = transition @ zmean
            zcov = transition @ zcov @ transition.T + process_cov
            transitions.append(transition)
            predicted_mean.append(zmean.copy())
            predicted_cov.append(zcov.copy())

    # RTS backward pass on the augmented state. The amplitude is static, so
    # Q_aug is singular by construction; only predicted innovation/state
    # covariances are factored, and they remain SPD from the proper arrival prior.
    smoothed_mean = [v.copy() for v in filtered_mean]
    smoothed_cov = [v.copy() for v in filtered_cov]
    for t in range(t_count - 2, -1, -1):
        transition = np.eye(zdim)
        transition[:n, :n] = f[t]
        if k and b is not None:
            transition[:n, n:] = b[t]
        pred_cov = predicted_cov[t + 1]
        gain = np.linalg.solve(pred_cov, (filtered_cov[t] @ transition.T).T).T
        smoothed_mean[t] += gain @ (smoothed_mean[t + 1] - predicted_mean[t + 1])
        smoothed_cov[t] += gain @ (smoothed_cov[t + 1] - pred_cov) @ gain.T
        smoothed_cov[t] = 0.5 * (smoothed_cov[t] + smoothed_cov[t].T)

    traj = np.stack([v[:n] for v in smoothed_mean])
    traj_cov = np.stack([v[:n, :n] for v in smoothed_cov])
    final_state_cov = filtered_cov[-1][:n, :n]
    if k:
        amp_post_mean = filtered_mean[-1][n:].copy()
        amp_post_cov = filtered_cov[-1][n:, n:].copy()
    else:
        amp_post_mean = amp_post_cov = None
    return LinearMHEResult(
        trajectory_map=traj,
        trajectory_covariance=traj_cov,
        final_mean=filtered_mean[-1][:n].copy(),
        final_covariance=final_state_cov.copy(),
        amplitude_mean=amp_post_mean,
        amplitude_covariance=amp_post_cov,
        log_evidence=float(log_evidence),
    )
