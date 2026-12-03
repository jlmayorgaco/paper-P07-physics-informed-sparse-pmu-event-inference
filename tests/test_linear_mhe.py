import numpy as np
from scipy.stats import multivariate_normal

from models.linear_mhe import solve_linear_mhe


def _batch_posterior(F, H, Q, R, y, mask, xmean, xcov, B=None, D=None,
                     amean=None, acov=None):
    """Independent joint-Gaussian construction from primitive noises."""
    t_count, m = y.shape
    n = xmean.size
    k = 0 if B is None and D is None else (B.shape[-1] if B is not None else D.shape[-1])
    ampdim = k
    process_start = n + ampdim
    latent_dim = process_start + max(t_count - 1, 0) * n
    latent_cov = np.zeros((latent_dim, latent_dim))
    latent_cov[:n, :n] = xcov
    if k:
        latent_cov[n:n+k, n:n+k] = acov
    for t in range(t_count - 1):
        sl = slice(process_start + t*n, process_start + (t+1)*n)
        latent_cov[sl, sl] = Q[t]
    amp_map = np.zeros((k, latent_dim))
    if k:
        amp_map[:, n:n+k] = np.eye(k)
    state_maps = [np.zeros((n, latent_dim)) for _ in range(t_count)]
    state_maps[0][:, :n] = np.eye(n)
    for t in range(t_count - 1):
        state_maps[t+1] = F[t] @ state_maps[t]
        if k and B is not None:
            state_maps[t+1] += B[t] @ amp_map
        process = slice(process_start + t*n, process_start + (t+1)*n)
        state_maps[t+1][:, process] += np.eye(n)
    rows, values = [], []
    observed_cov_blocks = []
    for t in range(t_count):
        live = np.flatnonzero(mask[t])
        if not live.size:
            continue
        obs_map = H[t, live] @ state_maps[t]
        if k and D is not None:
            obs_map += D[t, live] @ amp_map
        rows.append(obs_map)
        values.extend(y[t, live])
        observed_cov_blocks.append(R[t][np.ix_(live, live)])
    design = np.vstack(rows)
    observed_cov = np.zeros((design.shape[0], design.shape[0]))
    cursor = 0
    for block in observed_cov_blocks:
        observed_cov[cursor:cursor+len(block), cursor:cursor+len(block)] = block
        cursor += len(block)
    prior_mean = np.zeros(latent_dim)
    prior_mean[:n] = xmean
    if k:
        prior_mean[n:n+k] = amean
    obs_mean = design @ prior_mean
    obs_cov = design @ latent_cov @ design.T + observed_cov
    residual = np.asarray(values) - obs_mean
    gain = np.linalg.solve(obs_cov, design @ latent_cov).T
    post_mean = prior_mean + gain @ residual
    post_cov = latent_cov - gain @ design @ latent_cov
    post_cov = (post_cov + post_cov.T) / 2
    trajectory_map = np.stack([s @ post_mean for s in state_maps])
    trajectory_cov = np.stack([s @ post_cov @ s.T for s in state_maps])
    log_evidence = multivariate_normal.logpdf(values, mean=obs_mean, cov=obs_cov)
    amp_mean = post_mean[n:n+k] if k else None
    amp_cov = post_cov[n:n+k, n:n+k] if k else None
    return trajectory_map, trajectory_cov, amp_mean, amp_cov, log_evidence


def _problem(seed=19):
    rng = np.random.default_rng(seed)
    t_count, n, m, k = 5, 3, 4, 2
    f = np.array([[[.88, .08, 0.], [-.03, .93, .05], [0., .02, .9]],
                  [[.9, -.02, .04], [.06, .86, 0.], [.01, 0., .94]],
                  [[.92, 0., -.03], [.01, .91, .06], [0., -.02, .89]],
                  [[.87, .05, 0.], [0., .96, -.02], [.03, 0., .91]]])
    h = rng.normal(size=(t_count, m, n))
    q = np.stack([np.diag([.12, .08, .16]) * (1 + .1*t) for t in range(t_count-1)])
    r = np.stack([np.diag([.3, .5, .4, .6]) for _ in range(t_count)])
    b = rng.normal(scale=.15, size=(t_count-1, n, k))
    d = rng.normal(scale=.2, size=(t_count, m, k))
    xmean = np.array([.3, -.5, .2])
    xcov = np.array([[.7, .1, -.04], [.1, .55, .08], [-.04, .08, .6]])
    amean = np.array([.15, -.25])
    acov = np.array([[.8, .12], [.12, .45]])
    mask = np.array([[1, 1, 1, 1], [1, 0, 1, 1], [0, 1, 1, 0],
                      [1, 1, 0, 1], [1, 1, 1, 1]], dtype=bool)
    y = rng.normal(size=(t_count, m))
    return f, h, q, r, b, d, xmean, xcov, amean, acov, mask, y


def test_smoothed_trajectory_covariances_and_evidence_match_independent_batch_gaussian():
    f, h, q, r, b, d, xm, xp, am, ap, mask, y = _problem()
    result = solve_linear_mhe(f, h, q, r, y, mask, arrival_mean=xm,
                              arrival_covariance=xp, transition_amplitude=b,
                              observation_amplitude=d, amplitude_mean=am,
                              amplitude_covariance=ap)
    expected = _batch_posterior(f, h, q, r, y, mask, xm, xp, b, d, am, ap)
    traj, cov, amp_mean, amp_cov, logev = expected
    np.testing.assert_allclose(result.trajectory_map, traj, rtol=2e-10, atol=2e-10)
    np.testing.assert_allclose(result.trajectory_covariance, cov, rtol=2e-10, atol=2e-10)
    np.testing.assert_allclose(result.final_mean, traj[-1], rtol=2e-10, atol=2e-10)
    np.testing.assert_allclose(result.final_covariance, cov[-1], rtol=2e-10, atol=2e-10)
    np.testing.assert_allclose(result.amplitude_mean, amp_mean, rtol=2e-10, atol=2e-10)
    np.testing.assert_allclose(result.amplitude_covariance, amp_cov, rtol=2e-10, atol=2e-10)
    np.testing.assert_allclose(result.log_evidence, logev, rtol=2e-10, atol=2e-10)


def test_masked_nan_values_do_not_leak_into_posterior_or_evidence():
    f, h, q, r, b, d, xm, xp, am, ap, mask, y = _problem(seed=23)
    y_nan = y.copy()
    y_nan[~mask] = np.nan
    a = solve_linear_mhe(f, h, q, r, y, mask, arrival_mean=xm,
                         arrival_covariance=xp, transition_amplitude=b,
                         observation_amplitude=d, amplitude_mean=am,
                         amplitude_covariance=ap)
    b_result = solve_linear_mhe(f, h, q, r, y_nan, mask, arrival_mean=xm,
                                arrival_covariance=xp, transition_amplitude=b,
                                observation_amplitude=d, amplitude_mean=am,
                                amplitude_covariance=ap)
    np.testing.assert_allclose(a.trajectory_map, b_result.trajectory_map, atol=0.)
    np.testing.assert_allclose(a.trajectory_covariance, b_result.trajectory_covariance, atol=0.)
    assert a.log_evidence == b_result.log_evidence


def test_no_event_posterior_propagates_arrival_mean_and_covariance_without_observations():
    f = np.array([[.9, .1], [-.05, .8]])
    q = np.array([[.12, .02], [.02, .08]])
    h = np.eye(2)
    r = np.eye(2)
    y = np.full((4, 2), np.nan)
    mask = np.zeros_like(y, dtype=bool)
    xm = np.array([1.2, -.7])
    xp = np.array([[.5, .1], [.1, .4]])
    result = solve_linear_mhe(f, h, q, r, y, mask, arrival_mean=xm,
                              arrival_covariance=xp)
    expected_mean = xm.copy()
    expected_cov = xp.copy()
    for _ in range(3):
        expected_mean = f @ expected_mean
        expected_cov = f @ expected_cov @ f.T + q
    np.testing.assert_allclose(result.final_mean, expected_mean, atol=2e-14)
    np.testing.assert_allclose(result.final_covariance, expected_cov, atol=2e-14)
    assert result.log_evidence == 0.
    assert result.amplitude_mean is None


def test_constant_matrices_and_intervention_observation_only_case():
    f = np.array([[.8]])
    h = np.array([[1.]])
    q = np.array([[.2]])
    r = np.array([[.4]])
    y = np.array([[.1], [.9], [.4]])
    d = np.array([[1.]])
    result = solve_linear_mhe(f, h, q, r, y, observation_amplitude=d,
                              amplitude_covariance=np.array([[.7]]))
    assert result.trajectory_map.shape == (3, 1)
    assert result.amplitude_mean.shape == (1,)
    assert result.amplitude_covariance.shape == (1, 1)
    assert np.isfinite(result.log_evidence)
