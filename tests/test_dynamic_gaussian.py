import numpy as np
from scipy.integrate import quad
from scipy.special import ndtr

from models.dynamic_gaussian import (
    StreamingGaussianFilter,
    compare_input_window,
    compare_input_bank,
    compare_removal_bank,
    filter_sequence,
)


def _logpdf_zero(x, covariance):
    sign, logdet = np.linalg.slogdet(covariance)
    assert sign > 0
    return -0.5 * (len(x) * np.log(2 * np.pi) + logdet + x @ np.linalg.solve(covariance, x))


def _dense_observation_covariance(F, H, Q, R, P0, mask):
    """Independent state-to-observation covariance construction for tests."""
    T, m = mask.shape
    n = P0.shape[0]
    maps = []
    for t in range(T):
        maps.append(np.linalg.matrix_power(F, t))
    blocks = np.empty((T * m, T * m))
    for t in range(T):
        for s in range(T):
            cov = maps[t] @ P0 @ maps[s].T
            for k in range(min(t, s)):
                cov += np.linalg.matrix_power(F, t - 1 - k) @ Q @ np.linalg.matrix_power(F, s - 1 - k).T
            blocks[t*m:(t+1)*m, s*m:(s+1)*m] = H @ cov @ H.T
            if t == s:
                blocks[t*m:(t+1)*m, s*m:(s+1)*m] += R
    live = np.flatnonzero(mask.reshape(-1))
    return blocks[np.ix_(live, live)]


def test_normalized_filter_evidence_matches_dense_joint_gaussian_dimension_over_30():
    rng = np.random.default_rng(20261203)
    n, m, T = 34, 3, 4
    F = np.eye(n) * 0.91
    F[:3, :3] += rng.normal(scale=0.01, size=(3, 3))
    Q = np.diag(np.linspace(0.001, 0.02, n))
    H = rng.normal(size=(m, n)) / np.sqrt(n)
    R = np.array([[0.3, 0.08, 0.0], [0.08, 0.25, 0.03], [0.0, 0.03, 0.4]])
    P0 = np.diag(np.linspace(0.2, 0.8, n))
    Y = rng.normal(size=(T, m))
    mask = np.array([[1, 1, 0], [1, 0, 1], [0, 0, 0], [1, 1, 1]], dtype=bool)
    result = filter_sequence(F, H, Q, R, Y, mask, arrival_covariance=P0)
    dense_cov = _dense_observation_covariance(F, H, Q, R, P0, mask)
    expected = _logpdf_zero(Y[mask], dense_cov)
    assert np.isclose(result.log_evidence, expected, atol=1e-10, rtol=1e-10)
    assert result.observed_counts.tolist() == [2, 2, 0, 3]
    assert np.isnan(result.innovation_nis[2])


def test_singular_psd_arrival_is_valid_when_observation_noise_is_spd():
    rng = np.random.default_rng(612)
    n, m, T = 34, 2, 4
    F = np.eye(n)*.9
    Q = np.zeros((n,n)); Q[:3,:3] = np.diag([.01,.02,.03])
    H = rng.normal(scale=.2,size=(m,n))
    R = np.array([[.3,.07],[.07,.4]])
    P0 = np.zeros((n,n)); P0[:2,:2] = [[.5,.1],[.1,.25]]
    Y = rng.normal(size=(T,m))
    result = filter_sequence(F,H,Q,R,Y,arrival_mean=np.zeros(n),arrival_covariance=P0)
    dense_cov = _dense_observation_covariance(F,H,Q,R,P0,np.ones((T,m),bool))
    assert np.isclose(result.log_evidence,_logpdf_zero(Y.ravel(),dense_cov),atol=1e-10)

    stream = StreamingGaussianFilter(np.zeros(n),P0)
    stream.update(Y[0],H,R)
    assert np.all(np.isfinite(stream.covariance))

    B = rng.normal(scale=.03,size=(T-1,n))
    D = rng.normal(scale=.02,size=(T,m))
    amp_mean, amp_var = .2, .5
    window = compare_input_window(F,H,Q,R,Y,arrival_mean=np.zeros(n),
                                  arrival_covariance=P0,transition_amplitude=B,
                                  observation_amplitude=D,amplitude_mean=amp_mean,
                                  amplitude_variance=amp_var)
    Fa = np.zeros((T-1,n+1,n+1)); Fa[:,:n,:n]=F; Fa[:,:n,n]=B; Fa[:,n,n]=1.
    Ha = np.zeros((T,m,n+1)); Ha[:,:,:n]=H; Ha[:,:,n]=D
    Qa = np.zeros((T-1,n+1,n+1)); Qa[:,:n,:n]=Q
    Pa = np.zeros((n+1,n+1)); Pa[:n,:n]=P0; Pa[n,n]=amp_var
    alt = filter_sequence(Fa,Ha,Qa,R,Y,arrival_mean=np.r_[np.zeros(n),amp_mean],
                          arrival_covariance=Pa)
    assert np.isclose(window.log_evidence_alternative,alt.log_evidence,atol=1e-10)

    Fr = np.zeros((T-1,n+1,n+1)); Fr[:,:n,:n]=F; Fr[:,:n,n]=B; Fr[:,n,n]=1.
    Hr = np.column_stack((H,D[0]))
    Qr = np.zeros((n+1,n+1)); Qr[:n,:n]=Q
    Pr = Pa
    removal = compare_removal_bank(Fr,Hr,Qr,R,Y,[0,2],arrival_mean=np.r_[np.zeros(n),amp_mean],
                                   arrival_covariance=Pr)
    assert np.isfinite(removal.continuation_log_evidence)


def test_static_amplitude_evidence_matches_dense_joint_gaussian():
    rng = np.random.default_rng(23)
    n, m, T = 2, 2, 5
    F = np.array([[0.95, 0.1], [0.0, 0.8]])
    H = np.array([[1.0, 0.2], [-0.3, 0.7]])
    Q = np.array([[0.06, 0.01], [0.01, 0.04]])
    R = np.array([[0.3, 0.12], [0.12, 0.5]])
    P0 = np.array([[0.4, 0.05], [0.05, 0.3]])
    b = np.array([[0.4, 0.0], [0.0, 0.2], [-0.1, 0.3], [0.2, -0.2]])
    d = rng.normal(scale=0.15, size=(T, m))
    Y = rng.normal(size=(T, m))
    mask = rng.random((T, m)) > 0.2
    mu, var = 0.35, 0.7
    out = compare_input_window(F, H, Q, R, Y, mask, arrival_covariance=P0,
                               transition_amplitude=b, observation_amplitude=d,
                               amplitude_mean=mu, amplitude_variance=var)

    # Build stacked output means and covariances conditional on a, then integrate a.
    A = np.zeros((T*m, 1))
    for t in range(T):
        response = d[t].copy()
        state_response = np.zeros(n)
        if t:
            for k in range(t):
                state_response = F @ state_response + b[k]
        response += H @ state_response
        A[t*m:(t+1)*m, 0] = response
    base = _dense_observation_covariance(F, H, Q, R, P0, mask)
    live = np.flatnonzero(mask.reshape(-1))
    a_live = A[live]
    cov_alt = base + var * (a_live @ a_live.T)
    y_live = Y.reshape(-1)[live]
    mean_alt = a_live[:, 0] * mu
    dense_alt = -0.5 * (len(live)*np.log(2*np.pi) + np.linalg.slogdet(cov_alt)[1]
                        + (y_live-mean_alt) @ np.linalg.solve(cov_alt, y_live-mean_alt))
    assert np.isclose(out.log_evidence_alternative, dense_alt, atol=1e-10, rtol=1e-10)


def test_positive_amplitude_evidence_and_mmse_match_quadrature():
    # Scalar observation with a~N(mu,var)|a>=0 and y|a~N(a,noise_var).
    y, noise_var, mu, var = 0.8, 0.25, -0.15, 0.6
    out = compare_input_window(np.eye(1), np.zeros((1, 1)), np.zeros((1, 1)),
                               np.array([[noise_var]]), np.array([[y]]),
                               transition_amplitude=np.empty((0, 1)),
                               observation_amplitude=np.ones((1, 1)),
                               amplitude_mean=mu, amplitude_variance=var,
                               positive_amplitude=True)
    prior_z = ndtr(mu / np.sqrt(var))

    def unnorm(a):
        prior = np.exp(-0.5*(a-mu)**2/var) / np.sqrt(2*np.pi*var) / prior_z
        like = np.exp(-0.5*(y-a)**2/noise_var) / np.sqrt(2*np.pi*noise_var)
        return prior*like

    z = quad(unnorm, 0, np.inf, epsabs=1e-13)[0]
    first = quad(lambda a: a*unnorm(a), 0, np.inf, epsabs=1e-13)[0] / z
    assert np.isclose(out.log_evidence_alternative, np.log(z), atol=1e-10)
    assert np.isclose(out.amplitude_mean, first, atol=1e-10)
    assert out.amplitude_variance > 0
    assert out.state_moment_matched


def test_masked_correlated_noise_is_selected_before_whitening():
    F, H, Q = np.eye(1), np.array([[1.0], [1.0]]), np.zeros((1, 1))
    R = np.array([[0.4, 0.2], [0.2, 0.5]])
    y = np.array([[0.7, 99.0]])
    result = filter_sequence(F, H, Q, R, y, [[True, False]],
                             arrival_mean=[0.0], arrival_covariance=[[0.3]])
    expected_s = 0.3 + 0.4
    expected = -0.5*(np.log(2*np.pi*expected_s) + 0.7**2/expected_s)
    assert np.isclose(result.log_evidence, expected)


def test_streaming_filter_carries_posterior_across_transition_change():
    mean0, cov0 = np.array([0.2, -0.1]), np.array([[0.7, 0.1], [0.1, 0.5]])
    stream = StreamingGaussianFilter(mean0, cov0)
    F1, Q1 = np.array([[0.9, 0.2], [0.0, 0.8]]), np.diag([0.03, 0.02])
    H, R = np.array([[1.0, -0.2]]), np.array([[0.25]])
    stream.update([0.4], H, R)
    stream.predict(F1, Q1)
    stream.update([np.nan], H, R)
    stream.predict(np.eye(2), np.zeros((2, 2)))  # clearance/mode boundary is not a reset
    stream.update([-0.3], H, R)
    batch = filter_sequence(np.stack([F1, np.eye(2)]), H, np.stack([Q1, np.zeros((2, 2))]),
                            R, [[0.4], [np.nan], [-0.3]], [[1], [0], [1]],
                            arrival_mean=mean0, arrival_covariance=cov0)
    assert np.allclose(stream.mean, batch.final_mean)
    assert np.allclose(stream.covariance, batch.final_covariance)
    assert np.isclose(stream.log_evidence, batch.log_evidence)


def test_positive_amplitude_prior_units_and_degenerate_case():
    # A nonnegative prior is normalized on its support, and a negative point mass is invalid.
    out = compare_input_window(np.eye(1), np.zeros((1, 1)), np.zeros((1, 1)),
                               np.eye(1), [[0.2]], transition_amplitude=np.empty((0, 1)),
                               observation_amplitude=[[1.0]], amplitude_mean=0.3,
                               amplitude_variance=0.0, positive_amplitude=True)
    assert np.isclose(out.amplitude_mean, 0.3)


def test_input_bank_matches_independent_scalar_filters_with_masks_offsets_and_varying_matrices():
    rng = np.random.default_rng(813)
    n, m, T, K = 34, 4, 6, 5
    F = np.stack([np.eye(n)*(.88+.01*t) for t in range(T-1)])
    F[:, :2, :2] += rng.normal(scale=.003, size=(T-1, 2, 2))
    H = rng.normal(scale=.12, size=(T, m, n))
    Q = np.stack([np.diag(np.linspace(.001, .018, n)) for _ in range(T-1)])
    R = np.stack([np.eye(m)*(.2+.01*t) + .025*(np.ones((m,m))-np.eye(m))
                  for t in range(T)])
    Y = rng.normal(size=(T,m))
    mask = rng.random((T,m)) > .3
    c = rng.normal(scale=.02, size=(T-1,n))
    offset = rng.normal(scale=.03, size=(T,m))
    B = rng.normal(scale=.04, size=(T-1,n,K))
    D = rng.normal(scale=.025, size=(T,m,K))
    means = np.linspace(-.2,.4,K)
    variances = np.linspace(.3,.9,K)
    P0 = np.diag(np.linspace(.3,.7,n))
    bank = compare_input_bank(F,H,Q,R,Y,B,D,mask,arrival_mean=np.zeros(n),
                              arrival_covariance=P0,transition_offset=c,
                              observation_offset=offset,amplitude_means=means,
                              amplitude_variances=variances)
    for k in range(K):
        one = compare_input_window(F,H,Q,R,Y,mask,arrival_mean=np.zeros(n),
                                   arrival_covariance=P0,transition_amplitude=B[:,:,k],
                                   observation_amplitude=D[:,:,k],transition_offset=c,
                                   observation_offset=offset,amplitude_mean=means[k],
                                   amplitude_variance=variances[k])
        assert np.isclose(bank.log_bayes_factors[k], one.log_bayes_factor,
                          atol=2e-10, rtol=2e-10)
        assert np.isclose(bank.amplitude_means[k], one.amplitude_mean, atol=2e-10)
        assert np.isclose(bank.amplitude_variances[k], one.amplitude_variance, atol=2e-10)
        state_mean, state_cov = bank.posterior_state(k)
        assert np.allclose(state_mean, one.state_mean, atol=2e-10, rtol=2e-10)
        assert np.allclose(state_cov, one.state_covariance, atol=2e-10, rtol=2e-10)


def test_input_bank_supports_observation_only_bank_and_positive_amplitudes():
    F, H, Q, R = np.eye(2), np.array([[1., .2]]), np.diag([.01,.02]), np.array([[.3]])
    Y = np.array([[.1],[.3],[-.2],[.8]])
    D = np.array([[[.4,-.3]], [[.2,.1]], [[-.1,.5]], [[.3,.2]]])
    out = compare_input_bank(F,H,Q,R,Y,observation_amplitudes=D,
                             amplitude_means=[.0,.25],amplitude_variances=[.4,.6],
                             positive_amplitude=True)
    for k in range(2):
        one = compare_input_window(F,H,Q,R,Y,observation_amplitude=D[:,:,k],
                                   amplitude_mean=[.0,.25][k],
                                   amplitude_variance=[.4,.6][k],positive_amplitude=True)
        assert np.isclose(out.log_bayes_factors[k],one.log_bayes_factor,atol=1e-10)
        assert np.isclose(out.amplitude_means[k],one.amplitude_mean,atol=1e-10)


def test_removal_bank_matches_full_joint_filter_for_correlated_static_amplitude():
    rng = np.random.default_rng(991)
    n, m, T = 34, 3, 6
    nw = n-1
    F = np.zeros((T-1,n,n))
    for t in range(T-1):
        F[t,:nw,:nw] = np.eye(nw)*(.91+.005*t)
        F[t,:3,:3] += rng.normal(scale=.002,size=(3,3))
        F[t,:nw,-1] = rng.normal(scale=.06,size=nw)
        F[t,-1,-1] = 1.0
    H = rng.normal(scale=.1,size=(T,m,n))
    Q = np.zeros((T-1,n,n))
    for t in range(T-1):
        Q[t,:nw,:nw] = np.diag(np.linspace(.002,.025,nw))
    R = np.stack([np.eye(m)*(.3+.02*t)+.02*(np.ones((m,m))-np.eye(m))
                  for t in range(T)])
    A = rng.normal(size=(n,n))
    P0 = A@A.T/(n*8)+np.eye(n)*.15
    mean0 = rng.normal(scale=.1,size=n)
    Y = rng.normal(size=(T,m))
    mask = rng.random((T,m))>.2
    c = rng.normal(scale=.01,size=(T-1,n)); c[:,-1]=0.
    obs_off = rng.normal(scale=.015,size=(T,m))
    endpoints = np.array([0,1,3,5])
    out = compare_removal_bank(F,H,Q,R,Y,endpoints,mask,arrival_mean=mean0,
                               arrival_covariance=P0,transition_offset=c,
                               observation_offset=obs_off)
    full_results=[]
    for tau in list(endpoints)+[T]:
        F_tau=F.copy(); H_tau=H.copy()
        if tau < T:
            F_tau[tau:,:nw,-1]=0.
            H_tau[tau:,:,-1]=0.
        full=filter_sequence(F_tau,H_tau,Q,R,Y,mask,arrival_mean=mean0,
                             arrival_covariance=P0,transition_offset=c,
                             observation_offset=obs_off)
        full_results.append(full)
    assert np.isclose(out.continuation_log_evidence,full_results[-1].log_evidence,
                      atol=2e-9,rtol=2e-9)
    mean_cont,cov_cont=out.continuation_posterior_augmented_state()
    assert np.allclose(mean_cont,full_results[-1].final_mean,atol=2e-9,rtol=2e-9)
    assert np.allclose(cov_cont,full_results[-1].final_covariance,atol=2e-9,rtol=2e-9)
    for k, full in enumerate(full_results[:-1]):
        logbf=full.log_evidence-out.continuation_log_evidence
        assert np.isclose(out.log_bayes_factors_vs_continuation[k],logbf,
                          atol=2e-9,rtol=2e-9)
        mean,cov=out.posterior_augmented_state(k)
        assert np.allclose(mean,full.final_mean,atol=2e-9,rtol=2e-9)
        assert np.allclose(cov,full.final_covariance,atol=2e-9,rtol=2e-9)
