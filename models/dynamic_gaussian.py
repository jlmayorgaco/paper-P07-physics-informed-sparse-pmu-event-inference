"""Causal masked linear-Gaussian filtering and windowed input comparison.

This module is a small dynamic-state counterpart to the fixed-interval linear
MHE reference. It accepts user-supplied F/H/Q/R matrices and makes no plant or
simulator assumptions.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.special import log_ndtr


def _matrices(value, count, rows, cols, name):
    a = np.asarray(value, dtype=float)
    if a.shape == (rows, cols):
        return np.broadcast_to(a, (count, rows, cols))
    if a.shape == (count, rows, cols):
        return a
    raise ValueError(f"{name} must have shape ({rows},{cols}) or ({count},{rows},{cols})")


def _offsets(value, count, dimension, name):
    if value is None:
        return np.zeros((count, dimension), dtype=float)
    a = np.asarray(value, dtype=float)
    if a.shape == (dimension,):
        return np.broadcast_to(a, (count, dimension))
    if a.shape == (count, dimension):
        return a
    raise ValueError(f"{name} must have shape ({dimension},) or ({count},{dimension})")


def _amplitude_factor(value, count, dimension, name):
    if value is None:
        return None
    a = np.asarray(value, dtype=float)
    if a.shape == (dimension,):
        return np.broadcast_to(a, (count, dimension))
    if a.shape == (count, dimension):
        return a
    raise ValueError(f"{name} must have shape ({dimension},) or ({count},{dimension})")


def _check_symmetric(matrix, name, *, positive_definite=False):
    a = np.asarray(matrix, dtype=float)
    if a.ndim != 2 or a.shape[0] != a.shape[1] or not np.isfinite(a).all():
        raise ValueError(f"{name} must be finite and square")
    if not np.allclose(a, a.T, rtol=1e-10, atol=1e-12):
        raise ValueError(f"{name} must be symmetric")
    if positive_definite:
        np.linalg.cholesky(a)
    else:
        eigenvalues = np.linalg.eigvalsh(0.5*(a+a.T))
        scale = max(1.0, float(np.max(np.abs(eigenvalues))))
        if float(eigenvalues[0]) < -1e-10*scale:
            raise ValueError(f"{name} must be positive semidefinite")
    return a


@dataclass(frozen=True)
class GaussianFilterResult:
    """Causal posterior and normalized innovation evidence for a sequence."""
    final_mean: np.ndarray
    final_covariance: np.ndarray
    log_evidence: float
    predicted_means: np.ndarray
    predicted_covariances: np.ndarray
    filtered_means: np.ndarray
    filtered_covariances: np.ndarray
    innovations: tuple[np.ndarray, ...]
    innovation_covariances: tuple[np.ndarray, ...]
    innovation_nis: np.ndarray
    observed_counts: np.ndarray


@dataclass(frozen=True)
class InputWindowComparison:
    """Continuation and input likelihoods plus conditional amplitude moments."""
    null: GaussianFilterResult
    alternative: GaussianFilterResult
    log_evidence_alternative: float
    log_bayes_factor: float
    amplitude_mean: float
    amplitude_variance: float
    state_mean: np.ndarray
    state_covariance: np.ndarray
    state_moment_matched: bool


@dataclass(frozen=True)
class InputBankComparison:
    """Independent scalar-amplitude alternatives evaluated from one null KF."""
    null: GaussianFilterResult
    log_bayes_factors: np.ndarray
    amplitude_means: np.ndarray
    amplitude_variances: np.ndarray
    state_means: np.ndarray
    final_sensitivities: np.ndarray
    q_statistics: np.ndarray
    d_statistics: np.ndarray
    log_evidence_alternatives: np.ndarray

    def posterior_state(self, candidate_index):
        """Return one candidate's state moments without storing K dense matrices."""
        k = int(candidate_index)
        if k < 0 or k >= len(self.amplitude_means):
            raise IndexError("candidate_index out of range")
        u = self.final_sensitivities[:, k]
        covariance = self.null.final_covariance + self.amplitude_variances[k]*np.outer(u, u)
        return self.state_means[k].copy(), covariance


@dataclass(frozen=True)
class RemovalBankComparison:
    """Static-input end-time alternatives relative to continued input."""
    bank: InputBankComparison
    endpoints: np.ndarray
    continuation_log_evidence: float
    log_bayes_factors_vs_continuation: np.ndarray

    def posterior_augmented_state(self, endpoint_index):
        """Return posterior moments for [remaining_state, static_amplitude]."""
        k = int(endpoint_index)
        if k < 0 or k >= len(self.endpoints):
            raise IndexError("endpoint_index out of range")
        mean_w, cov_w = self.bank.posterior_state(k)
        amp_mean = self.bank.amplitude_means[k]
        amp_var = self.bank.amplitude_variances[k]
        cross = self.bank.final_sensitivities[:, k]*amp_var
        mean = np.r_[mean_w, amp_mean]
        cov = np.empty((len(mean), len(mean)))
        cov[:-1, :-1] = cov_w
        cov[:-1, -1] = cross
        cov[-1, :-1] = cross
        cov[-1, -1] = amp_var
        return mean, cov

    def continuation_posterior_augmented_state(self):
        """Return posterior moments for the internal endpoint tau=T model."""
        k = len(self.endpoints)
        mean_w, cov_w = self.bank.posterior_state(k)
        amp_mean = self.bank.amplitude_means[k]
        amp_var = self.bank.amplitude_variances[k]
        cross = self.bank.final_sensitivities[:, k]*amp_var
        mean = np.r_[mean_w, amp_mean]
        cov = np.empty((len(mean), len(mean)))
        cov[:-1, :-1] = cov_w
        cov[:-1, -1] = cross
        cov[-1, :-1] = cross
        cov[-1, -1] = amp_var
        return mean, cov


def _candidate_prior(value, count, name, *, nonnegative=False):
    a = np.asarray(value, dtype=float)
    if a.ndim == 0:
        a = np.full(count, float(a))
    if a.shape != (count,) or not np.isfinite(a).all():
        raise ValueError(f"{name} must be finite scalar or shape (K,)")
    if nonnegative and np.any(a < 0):
        raise ValueError(f"{name} must be nonnegative")
    return a


def compare_input_bank(F, H, Q, R, Y, transition_amplitudes=None,
                       observation_amplitudes=None, observed_mask=None, *,
                       arrival_mean=None, arrival_covariance=None,
                       initial_sensitivities=None,
                       transition_offset=None, observation_offset=None,
                       amplitude_means=0.0, amplitude_variances=1.0,
                       positive_amplitude=False) -> InputBankComparison:
    """Compare K separate input templates using one null Kalman pass.

    ``transition_amplitudes`` has shape ``(T-1,n,K)`` and
    ``observation_amplitudes`` has shape ``(T,m,K)``. Each column is one
    alternative with its own scalar amplitude; columns are never summed into
    a joint-input hypothesis. The null filter gains and innovation
    factorizations are shared, while K sensitivity vectors are propagated.
    This is exact for the supplied linear Gaussian model, including optional
    nonnegative truncation of each independent amplitude prior.
    """
    y = np.asarray(Y, dtype=float)
    if y.ndim != 2 or y.shape[0] < 1:
        raise ValueError("Y must have shape (T,m), with T >= 1")
    t_count, m = y.shape
    h_in = np.asarray(H, dtype=float)
    if h_in.ndim == 2 and h_in.shape[0] == m:
        n = h_in.shape[1]
    elif h_in.ndim == 3 and h_in.shape[:2] == (t_count, m):
        n = h_in.shape[2]
    else:
        raise ValueError("H must have shape (m,n) or (T,m,n)")
    h = _matrices(h_in, t_count, m, n, "H")
    f = _matrices(F, t_count-1, n, n, "F")
    q = _matrices(Q, t_count-1, n, n, "Q")
    r = _matrices(R, t_count, m, m, "R")
    b = None if transition_amplitudes is None else np.asarray(transition_amplitudes, dtype=float)
    d = None if observation_amplitudes is None else np.asarray(observation_amplitudes, dtype=float)
    if b is None and d is None:
        raise ValueError("at least one bank of amplitude signatures is required")
    if b is not None and (b.ndim != 3 or b.shape[:2] != (t_count-1, n)):
        raise ValueError("transition_amplitudes must have shape (T-1,n,K)")
    if d is not None and (d.ndim != 3 or d.shape[:2] != (t_count, m)):
        raise ValueError("observation_amplitudes must have shape (T,m,K)")
    k_count = b.shape[2] if b is not None else d.shape[2]
    if b is not None and d is not None and d.shape[2] != k_count:
        raise ValueError("signature banks must have matching K")
    if b is None:
        b = np.zeros((t_count-1, n, k_count))
    if d is None:
        d = np.zeros((t_count, m, k_count))
    if k_count < 1 or not np.isfinite(b).all() or not np.isfinite(d).all():
        raise ValueError("input bank must contain finite candidate columns")
    for i in range(t_count-1):
        _check_symmetric(q[i], f"Q[{i}]")
    mask = np.isfinite(y) if observed_mask is None else np.asarray(observed_mask, dtype=bool)
    if mask.shape != y.shape or np.any(~np.isfinite(y[mask])):
        raise ValueError("observed_mask must match Y and selected entries must be finite")
    mean = np.zeros(n) if arrival_mean is None else np.asarray(arrival_mean, dtype=float).copy()
    covariance = np.eye(n) if arrival_covariance is None else np.asarray(arrival_covariance, dtype=float).copy()
    if mean.shape != (n,) or not np.isfinite(mean).all():
        raise ValueError("arrival_mean must be finite with shape (n,)")
    _check_symmetric(covariance, "arrival_covariance")
    c = _offsets(transition_offset, t_count-1, n, "transition_offset")
    obs_off = _offsets(observation_offset, t_count, m, "observation_offset")
    if not np.isfinite(f).all() or not np.isfinite(h).all() or not np.isfinite(r).all():
        raise ValueError("F, H, and R must be finite")
    if not np.isfinite(c).all() or not np.isfinite(obs_off).all():
        raise ValueError("offsets must be finite")
    mus = _candidate_prior(amplitude_means, k_count, "amplitude_means")
    variances = _candidate_prior(amplitude_variances, k_count, "amplitude_variances",
                                 nonnegative=True)

    predicted_means = np.empty((t_count, n))
    predicted_covs = np.empty((t_count, n, n))
    filtered_means = np.empty_like(predicted_means)
    filtered_covs = np.empty_like(predicted_covs)
    innovations, innovation_covs = [], []
    nis = np.full(t_count, np.nan)
    counts = np.zeros(t_count, dtype=int)
    q_stats = np.zeros(k_count)
    d_stats = np.zeros(k_count)
    sensitivity = np.zeros((n, k_count))
    if initial_sensitivities is not None:
        sensitivity = np.asarray(initial_sensitivities, dtype=float).copy()
        if sensitivity.shape != (n, k_count) or not np.isfinite(sensitivity).all():
            raise ValueError("initial_sensitivities must be finite with shape (n,K)")
    logp = 0.0

    for t in range(t_count):
        predicted_means[t], predicted_covs[t] = mean, covariance
        live = np.flatnonzero(mask[t])
        counts[t] = len(live)
        if len(live):
            ht = h[t, live]
            rt = _check_symmetric(r[t][np.ix_(live, live)], f"observed R[{t}]",
                                  positive_definite=True)
            innovation = y[t, live]-ht@mean-obs_off[t, live]
            s = ht@covariance@ht.T+rt
            chol = np.linalg.cholesky(0.5*(s+s.T))
            whitened_innovation = np.linalg.solve(chol, innovation)
            logp += -.5*(len(live)*np.log(2*np.pi)
                         + 2*np.log(np.diag(chol)).sum()
                         + whitened_innovation@whitened_innovation)
            cross = covariance@ht.T
            gain = np.linalg.solve(s, cross.T).T
            # Sensitivity of this report's innovation to each unit amplitude.
            response = np.einsum("mn,nk->mk", ht, sensitivity)+d[t, live]
            white_response = np.linalg.solve(chol, response)
            q_stats += white_response.T@whitened_innovation
            d_stats += np.sum(white_response*white_response, axis=0)
            sensitivity -= gain@response
            mean = mean+gain@innovation
            left = np.eye(n)-gain@ht
            covariance = left@covariance@left.T+gain@rt@gain.T
            covariance = 0.5*(covariance+covariance.T)
            nis[t] = float(whitened_innovation@whitened_innovation)
            innovations.append(innovation.copy())
            innovation_covs.append(s.copy())
        else:
            innovations.append(np.empty(0))
            innovation_covs.append(np.empty((0, 0)))
        filtered_means[t], filtered_covs[t] = mean, covariance
        if t < t_count-1:
            sensitivity = f[t]@sensitivity+b[t]
            mean = f[t]@mean+c[t]
            covariance = f[t]@covariance@f[t].T+q[t]
            covariance = 0.5*(covariance+covariance.T)

    null = GaussianFilterResult(
        final_mean=mean.copy(), final_covariance=covariance.copy(), log_evidence=float(logp),
        predicted_means=predicted_means, predicted_covariances=predicted_covs,
        filtered_means=filtered_means, filtered_covariances=filtered_covs,
        innovations=tuple(innovations), innovation_covariances=tuple(innovation_covs),
        innovation_nis=nis, observed_counts=counts)

    post_means = np.empty(k_count)
    post_vars = np.empty(k_count)
    log_bf = np.empty(k_count)
    for k in range(k_count):
        mu, var, qv, dv = mus[k], variances[k], q_stats[k], d_stats[k]
        if var == 0.0:
            if positive_amplitude and mu < 0:
                raise ValueError("a degenerate positive-amplitude prior must be nonnegative")
            amp = max(mu, 0.0) if positive_amplitude else mu
            post_means[k], post_vars[k] = amp, 0.0
            log_bf[k] = qv*amp-.5*dv*amp*amp
        else:
            post_var = 1.0/(1.0/var+dv)
            post_mean = post_var*(mu/var+qv)
            log_bf[k] = (-.5*np.log1p(var*dv)
                         + .5*((qv+mu/var)**2*post_var-mu*mu/var))
            if positive_amplitude:
                _, _, log_prior_pos = _truncated_normal_moments(mu, var)
                _, _, log_post_pos = _truncated_normal_moments(post_mean, post_var)
                log_bf[k] += log_post_pos-log_prior_pos
                post_mean, post_var, _ = _truncated_normal_moments(post_mean, post_var)
            post_means[k], post_vars[k] = post_mean, post_var
    state_means = mean[:, None]+sensitivity*post_means[None, :]
    alternative_log_evidence = float(logp)+log_bf
    return InputBankComparison(
        null=null, log_bayes_factors=log_bf, amplitude_means=post_means,
        amplitude_variances=post_vars, state_means=state_means.T,
        final_sensitivities=sensitivity,
        q_statistics=q_stats, d_statistics=d_stats,
        log_evidence_alternatives=alternative_log_evidence)


def compare_removal_bank(F, H, Q, R, Y, endpoints, observed_mask=None, *,
                        arrival_mean, arrival_covariance,
                        transition_offset=None, observation_offset=None,
                        symmetry_tolerance=1e-10) -> RemovalBankComparison:
    """Compare removal times for a static active input in the final state slot.

    The supplied full state is ``[w, a]`` where ``a`` is static:
    its transition row is identity, its process-noise row/column is zero, and
    its arrival covariance may correlate it with ``w``. Endpoint ``tau`` means
    the direct observation and transition input act for indices ``t < tau``.
    The continuation hypothesis is always included internally at ``tau=T``;
    returned endpoint indices correspond only to the requested alternatives.
    The amplitude prior is the given untruncated Gaussian marginal of the
    arrival state.
    """
    y = np.asarray(Y, dtype=float)
    if y.ndim != 2 or y.shape[0] < 1:
        raise ValueError("Y must have shape (T,m), with T >= 1")
    T, m = y.shape
    h_in = np.asarray(H, dtype=float)
    if h_in.ndim == 2 and h_in.shape[0] == m:
        n = h_in.shape[1]
    elif h_in.ndim == 3 and h_in.shape[:2] == (T, m):
        n = h_in.shape[2]
    else:
        raise ValueError("H must have shape (m,n) or (T,m,n)")
    if n < 2:
        raise ValueError("full state must contain w and a static amplitude")
    mean = np.asarray(arrival_mean, dtype=float)
    cov = np.asarray(arrival_covariance, dtype=float)
    if mean.shape != (n,) or not np.isfinite(mean).all():
        raise ValueError("arrival_mean must be finite with shape (n,)")
    _check_symmetric(cov, "arrival_covariance")
    ffull = _matrices(F, T-1, n, n, "F")
    qfull = _matrices(Q, T-1, n, n, "Q")
    hfull = _matrices(h_in, T, m, n, "H")
    scale_f = max(1.0, float(np.max(np.abs(ffull))))
    scale_q = max(1.0, float(np.max(np.abs(qfull))))
    tol_f, tol_q = symmetry_tolerance*scale_f, symmetry_tolerance*scale_q
    if not np.allclose(ffull[:, -1, :-1], 0.0, atol=tol_f, rtol=0.0) or not np.allclose(
            ffull[:, -1, -1], 1.0, atol=tol_f, rtol=0.0):
        raise ValueError("last state coordinate must be static under F")
    if not np.allclose(qfull[:, -1, :], 0.0, atol=tol_q, rtol=0.0) or not np.allclose(
            qfull[:, :, -1], 0.0, atol=tol_q, rtol=0.0):
        raise ValueError("static amplitude must have zero process noise and cross-noise")

    raw_endpoints = np.asarray(endpoints)
    if raw_endpoints.ndim != 1 or not np.issubdtype(raw_endpoints.dtype, np.integer):
        raise ValueError("endpoints must be a one-dimensional integer vector")
    endpoints = raw_endpoints.astype(int, copy=False)
    if endpoints.ndim != 1 or np.any(endpoints < 0) or np.any(endpoints > T):
        raise ValueError("endpoints must be a vector of integers in [0,T]")
    if len(np.unique(endpoints)) != len(endpoints):
        raise ValueError("endpoints must be unique")
    all_endpoints = np.r_[endpoints, T]
    nw = n-1
    pa = float(cov[-1, -1])
    if pa <= 0:
        raise ValueError("static amplitude arrival variance must be positive")
    cross0 = cov[:nw, -1]
    initial_sensitivity = cross0/pa
    conditional_cov = cov[:nw, :nw]-np.outer(cross0, cross0)/pa
    conditional_cov = 0.5*(conditional_cov+conditional_cov.T)
    conditional_mean = mean[:nw]-initial_sensitivity*mean[-1]

    b = np.zeros((T-1, nw, len(all_endpoints)))
    d = np.zeros((T, m, len(all_endpoints)))
    for k, tau in enumerate(all_endpoints):
        if tau:
            d[:tau, :, k] = hfull[:tau, :, -1]
        transitions_live = min(int(tau), T-1)
        if transitions_live:
            b[:transitions_live, :, k] = ffull[:transitions_live, :nw, -1]
    initial_sensitivities = np.repeat(initial_sensitivity[:, None], len(all_endpoints), axis=1)
    if transition_offset is None:
        c_full = np.zeros((T-1, n))
    else:
        c_full = np.asarray(transition_offset, dtype=float)
        if c_full.shape == (n,):
            c_full = np.broadcast_to(c_full, (T-1, n))
        if c_full.shape != (T-1, n) or not np.isfinite(c_full).all():
            raise ValueError("transition_offset must have shape (n,) or (T-1,n)")
    if not np.allclose(c_full[:, -1], 0.0, atol=tol_f, rtol=0.0):
        raise ValueError("static amplitude transition offset must be zero")
    obs_off = _offsets(observation_offset, T, m, "observation_offset")
    bank = compare_input_bank(
        ffull[:, :nw, :nw], hfull[:, :, :nw], qfull[:, :nw, :nw], R, y,
        transition_amplitudes=b, observation_amplitudes=d,
        observed_mask=observed_mask, arrival_mean=conditional_mean,
        arrival_covariance=conditional_cov, initial_sensitivities=initial_sensitivities,
        transition_offset=c_full[:, :nw], observation_offset=obs_off,
        amplitude_means=float(mean[-1]), amplitude_variances=pa)
    continuation_log_evidence = float(bank.log_evidence_alternatives[-1])
    end_log_evidence = bank.log_evidence_alternatives[:-1]
    return RemovalBankComparison(
        bank=bank, endpoints=endpoints.copy(),
        continuation_log_evidence=continuation_log_evidence,
        log_bayes_factors_vs_continuation=end_log_evidence-continuation_log_evidence)


def filter_sequence(F, H, Q, R, Y, observed_mask=None, *,
                    arrival_mean=None, arrival_covariance=None,
                    transition_offset=None, observation_offset=None) -> GaussianFilterResult:
    """Run a causal Kalman filter with variable masks and normalized density.

    State model: ``x[t+1] = F[t] x[t] + c[t] + w[t]``;
    observation model: ``y[t] = H[t] x[t] + d[t] + v[t]``. ``Q`` may be
    positive semidefinite; each observed principal block of ``R`` must be
    positive definite. Missing coordinates are selected before forming the
    innovation covariance, and a fully missing report performs prediction
    only with zero log-likelihood contribution.

    Constant or time-varying F/H/Q/R are accepted. The state dimension is not
    capped; complexity per observed report is cubic in that report's observed
    measurement count, plus dense state covariance propagation.
    """
    y = np.asarray(Y, dtype=float)
    if y.ndim != 2 or y.shape[0] < 1:
        raise ValueError("Y must have shape (T,m), with T >= 1")
    t_count, m = y.shape
    h_in = np.asarray(H, dtype=float)
    if h_in.ndim == 2 and h_in.shape[0] == m:
        n = h_in.shape[1]
    elif h_in.ndim == 3 and h_in.shape[:2] == (t_count, m):
        n = h_in.shape[2]
    else:
        raise ValueError("H must have shape (m,n) or (T,m,n)")
    if n < 1:
        raise ValueError("state dimension must be positive")
    h = _matrices(h_in, t_count, m, n, "H")
    f = _matrices(F, t_count-1, n, n, "F")
    q = _matrices(Q, t_count-1, n, n, "Q")
    r = _matrices(R, t_count, m, m, "R")
    for i in range(t_count-1):
        _check_symmetric(q[i], f"Q[{i}]")
    mask = np.isfinite(y) if observed_mask is None else np.asarray(observed_mask, dtype=bool)
    if mask.shape != y.shape:
        raise ValueError("observed_mask must have shape (T,m)")
    if np.any(~np.isfinite(y[mask])):
        raise ValueError("observed Y entries must be finite")

    mean = np.zeros(n) if arrival_mean is None else np.asarray(arrival_mean, dtype=float).copy()
    covariance = np.eye(n) if arrival_covariance is None else np.asarray(arrival_covariance, dtype=float).copy()
    if mean.shape != (n,) or not np.isfinite(mean).all():
        raise ValueError("arrival_mean must be finite with shape (n,)")
    _check_symmetric(covariance, "arrival_covariance")
    transition_offsets = _offsets(transition_offset, t_count-1, n, "transition_offset")
    observation_offsets = _offsets(observation_offset, t_count, m, "observation_offset")
    if not np.isfinite(f).all() or not np.isfinite(h).all() or not np.isfinite(r).all():
        raise ValueError("F, H, and R must be finite")
    if not np.isfinite(transition_offsets).all() or not np.isfinite(observation_offsets).all():
        raise ValueError("offsets must be finite")

    predicted_means = np.empty((t_count, n), dtype=float)
    predicted_covariances = np.empty((t_count, n, n), dtype=float)
    filtered_means = np.empty_like(predicted_means)
    filtered_covariances = np.empty_like(predicted_covariances)
    innovations, innovation_covariances = [], []
    innovation_nis = np.full(t_count, np.nan, dtype=float)
    observed_counts = np.zeros(t_count, dtype=int)
    log_evidence = 0.0

    for t in range(t_count):
        predicted_means[t] = mean
        predicted_covariances[t] = covariance
        live = np.flatnonzero(mask[t])
        observed_counts[t] = len(live)
        if len(live):
            ht = h[t, live]
            rt = _check_symmetric(r[t][np.ix_(live, live)], f"observed R[{t}]",
                                  positive_definite=True)
            innovation = y[t, live] - ht@mean - observation_offsets[t, live]
            s = ht@covariance@ht.T + rt
            chol = np.linalg.cholesky(0.5*(s+s.T))
            whitened = np.linalg.solve(chol, innovation)
            log_evidence += -.5*(len(live)*np.log(2*np.pi)
                                 + 2*np.log(np.diag(chol)).sum()
                                 + whitened@whitened)
            cross = covariance@ht.T
            gain = np.linalg.solve(s, cross.T).T
            mean = mean + gain@innovation
            correction = np.eye(n)-gain@ht
            covariance = correction@covariance@correction.T + gain@rt@gain.T
            covariance = 0.5*(covariance+covariance.T)
            innovation_nis[t] = float(whitened@whitened)
            innovations.append(innovation.copy())
            innovation_covariances.append(s.copy())
        else:
            innovations.append(np.empty(0, dtype=float))
            innovation_covariances.append(np.empty((0, 0), dtype=float))
        filtered_means[t] = mean
        filtered_covariances[t] = covariance
        if t < t_count-1:
            mean = f[t]@mean + transition_offsets[t]
            covariance = f[t]@covariance@f[t].T + q[t]
            covariance = 0.5*(covariance+covariance.T)

    return GaussianFilterResult(
        final_mean=mean.copy(), final_covariance=covariance.copy(),
        log_evidence=float(log_evidence),
        predicted_means=predicted_means, predicted_covariances=predicted_covariances,
        filtered_means=filtered_means, filtered_covariances=filtered_covariances,
        innovations=tuple(innovations), innovation_covariances=tuple(innovation_covariances),
        innovation_nis=innovation_nis, observed_counts=observed_counts)


class StreamingGaussianFilter:
    """Report-by-report stateful interface; retain state across mode changes."""
    def __init__(self, mean, covariance):
        self.mean = np.asarray(mean, dtype=float).copy()
        self.covariance = _check_symmetric(covariance, "arrival_covariance").copy()
        if self.mean.shape != (len(self.covariance),) or not np.isfinite(self.mean).all():
            raise ValueError("mean must be finite with shape matching covariance")
        self.log_evidence = 0.0
        self.report_count = 0

    def predict(self, F, Q, offset=None):
        f = np.asarray(F, dtype=float)
        q = _check_symmetric(Q, "Q")
        if f.shape != self.covariance.shape or q.shape != self.covariance.shape:
            raise ValueError("F and Q must match state dimension")
        c = np.zeros(len(self.mean)) if offset is None else np.asarray(offset, dtype=float)
        if c.shape != self.mean.shape or not np.isfinite(f).all() or not np.isfinite(c).all():
            raise ValueError("offset must be finite with state shape")
        self.mean = f@self.mean+c
        self.covariance = f@self.covariance@f.T+q
        self.covariance = 0.5*(self.covariance+self.covariance.T)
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
        if not len(live):
            return np.empty(0), np.empty((0, 0)), np.nan
        ht = h[live]
        rt = _check_symmetric(r[np.ix_(live, live)], "observed R", positive_definite=True)
        innovation = y[live]-ht@self.mean-d[live]
        s = ht@self.covariance@ht.T+rt
        chol = np.linalg.cholesky(0.5*(s+s.T))
        whitened = np.linalg.solve(chol, innovation)
        logp = -.5*(len(live)*np.log(2*np.pi)+2*np.log(np.diag(chol)).sum()+whitened@whitened)
        cross = self.covariance@ht.T
        gain = np.linalg.solve(s, cross.T).T
        self.mean = self.mean+gain@innovation
        left = np.eye(len(self.mean))-gain@ht
        self.covariance = left@self.covariance@left.T+gain@rt@gain.T
        self.covariance = 0.5*(self.covariance+self.covariance.T)
        self.log_evidence += float(logp)
        return innovation, s, float(whitened@whitened)


def _truncated_normal_moments(mean, variance):
    """Moments of N(mean, variance) conditional on a nonnegative draw."""
    sd = np.sqrt(variance)
    z = mean/sd
    log_mills = -.5*z*z-.5*np.log(2*np.pi)-log_ndtr(z)
    mills = np.exp(np.clip(log_mills, -745., 700.))
    if z < -10:
        x = -z
        mean_shift_sd = 1/x-2/x**3+10/x**5-74/x**7+706/x**9
        # Var[Z | Z>-x], asymptotic expansion avoids subtracting O(x^2) terms.
        var_factor = 1/x**2-6/x**4+50/x**6-518/x**8+6354/x**10
        return sd*mean_shift_sd, variance*max(var_factor, 0.), float(log_ndtr(z))
    truncated_mean = mean+sd*mills
    var_factor = 1.-mills*(mills+z)
    return truncated_mean, variance*max(var_factor, 0.), float(log_ndtr(z))


def _condition_augmented_positive(means, covariances, state_dimension):
    """Condition Gaussian moments on its final static amplitude being >=0."""
    out_mean = np.empty((len(means), state_dimension))
    out_cov = np.empty((len(means), state_dimension, state_dimension))
    for i, (mean, cov) in enumerate(zip(means, covariances, strict=True)):
        ma, va = float(mean[state_dimension]), float(cov[state_dimension, state_dimension])
        mplus, vplus, _ = _truncated_normal_moments(ma, va)
        cross = cov[:state_dimension, state_dimension]
        out_mean[i] = mean[:state_dimension]+cross/va*(mplus-ma)
        out_cov[i] = (cov[:state_dimension, :state_dimension]
                      - np.outer(cross, cross)/va
                      + np.outer(cross, cross)*(vplus/(va*va)))
        out_cov[i] = 0.5*(out_cov[i]+out_cov[i].T)
    return out_mean, out_cov


def compare_input_window(F, H, Q, R, Y, observed_mask=None, *,
                         arrival_mean=None, arrival_covariance=None,
                         transition_amplitude=None, observation_amplitude=None,
                         transition_offset=None, observation_offset=None,
                         amplitude_mean=0.0, amplitude_variance=1.0,
                         positive_amplitude=False) -> InputWindowComparison:
    """Compare continuation with one static-amplitude response over a window.

    Null and alternative use identical dynamics, masks, noise principal blocks,
    and finite arrival prior. The alternative adds a static scalar amplitude
    ``a`` through the supplied transition/observation signatures. For the
    option ``a~N(mean,variance)|a>=0``, evidence uses the exact marginal
    truncation correction. State moments returned under that option are exact
    first two moments of the truncated joint posterior; replacing that
    non-Gaussian marginal with them for later prediction is a moment-matched
    Gaussian approximation.
    """
    y = np.asarray(Y, dtype=float)
    if y.ndim != 2:
        raise ValueError("Y must be a two-dimensional report matrix")
    t_count, m = y.shape
    h = np.asarray(H, dtype=float)
    n = h.shape[-1] if h.ndim in (2, 3) else 0
    base_kwargs = dict(observed_mask=observed_mask, arrival_mean=arrival_mean,
                       arrival_covariance=arrival_covariance,
                       transition_offset=transition_offset,
                       observation_offset=observation_offset)
    null = filter_sequence(F, H, Q, R, y, **base_kwargs)
    b = _amplitude_factor(transition_amplitude, t_count-1, n, "transition_amplitude")
    d = _amplitude_factor(observation_amplitude, t_count, m, "observation_amplitude")
    if b is None and d is None:
        raise ValueError("at least one amplitude response operator is required")
    if not np.isfinite(amplitude_mean) or not np.isfinite(amplitude_variance) or amplitude_variance < 0:
        raise ValueError("amplitude prior must have finite mean and nonnegative variance")
    if amplitude_variance == 0:
        if positive_amplitude and amplitude_mean < 0:
            raise ValueError("a degenerate amplitude prior must be nonnegative")
        amplitude = max(float(amplitude_mean), 0.) if positive_amplitude else float(amplitude_mean)
        trans_off = _offsets(transition_offset, t_count-1, n, "transition_offset").copy()
        obs_off = _offsets(observation_offset, t_count, m, "observation_offset").copy()
        if b is not None:
            trans_off += b*amplitude
        if d is not None:
            obs_off += d*amplitude
        alternative = filter_sequence(F, H, Q, R, y, observed_mask=observed_mask,
                                      arrival_mean=arrival_mean,
                                      arrival_covariance=arrival_covariance,
                                      transition_offset=trans_off,
                                      observation_offset=obs_off)
        log_alt = alternative.log_evidence
        return InputWindowComparison(null, alternative, log_alt,
                                     float(log_alt-null.log_evidence), amplitude, 0.,
                                     alternative.final_mean, alternative.final_covariance, False)

    f = np.asarray(F, dtype=float)
    if f.ndim == 2:
        f = np.broadcast_to(f, (t_count-1, n, n))
    else:
        f = np.asarray(f, dtype=float)
    hfull = _matrices(H, t_count, m, n, "H")
    qfull = _matrices(Q, t_count-1, n, n, "Q")
    rfull = _matrices(R, t_count, m, m, "R")
    if b is None:
        b = np.zeros((t_count-1, n))
    if d is None:
        d = np.zeros((t_count, m))
    f_aug = np.zeros((t_count-1, n+1, n+1))
    f_aug[:, :n, :n] = f
    f_aug[:, :n, n] = b
    f_aug[:, n, n] = 1.
    h_aug = np.zeros((t_count, m, n+1))
    h_aug[:, :, :n] = hfull
    h_aug[:, :, n] = d
    q_aug = np.zeros((t_count-1, n+1, n+1))
    q_aug[:, :n, :n] = qfull
    transition_aug_offset = np.zeros((t_count-1, n+1))
    transition_aug_offset[:, :n] = _offsets(transition_offset, t_count-1, n,
                                             "transition_offset")
    observation_aug_offset = _offsets(observation_offset, t_count, m,
                                      "observation_offset")
    am = np.zeros(n) if arrival_mean is None else np.asarray(arrival_mean, dtype=float)
    ap = np.eye(n) if arrival_covariance is None else np.asarray(arrival_covariance, dtype=float)
    aug_mean = np.r_[am, float(amplitude_mean)]
    aug_cov = np.zeros((n+1, n+1))
    aug_cov[:n, :n] = ap
    aug_cov[n, n] = float(amplitude_variance)
    alternative = filter_sequence(
        f_aug, h_aug, q_aug, rfull, y, observed_mask=observed_mask,
        arrival_mean=aug_mean, arrival_covariance=aug_cov,
        transition_offset=transition_aug_offset,
        observation_offset=observation_aug_offset)
    amp_post_mean = float(alternative.final_mean[n])
    amp_post_var = float(alternative.final_covariance[n, n])
    log_alt = alternative.log_evidence
    if positive_amplitude:
        amp_mean_plus, amp_var_plus, log_prior_positive = _truncated_normal_moments(
            float(amplitude_mean), float(amplitude_variance))
        amp_mean_post, amp_var_post, log_post_positive = _truncated_normal_moments(
            amp_post_mean, amp_post_var)
        log_alt += log_post_positive-log_prior_positive
        filtered_mean, filtered_cov = _condition_augmented_positive(
            alternative.filtered_means, alternative.filtered_covariances, n)
        state_mean = filtered_mean[-1]
        state_covariance = filtered_cov[-1]
        return InputWindowComparison(null, alternative, float(log_alt),
                                     float(log_alt-null.log_evidence), amp_mean_post,
                                     amp_var_post, state_mean, state_covariance, True)
    return InputWindowComparison(null, alternative, float(log_alt),
                                 float(log_alt-null.log_evidence), amp_post_mean,
                                 amp_post_var, alternative.final_mean[:n].copy(),
                                 alternative.final_covariance[:n, :n].copy(), False)
