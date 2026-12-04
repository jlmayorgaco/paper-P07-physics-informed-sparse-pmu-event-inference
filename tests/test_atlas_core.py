import numpy as np
from scipy.integrate import quad
from scipy.stats import multivariate_normal, norm

from models.atlas_core import (
    electrical_power,
    secant_stiffness,
    parity_project,
    marginalize_arrival,
    gaussian_logpdf,
    gaussian_amplitude_log_evidence,
)


def test_norton_schur_current_matches_full_bus_elimination():
    rng = np.random.default_rng(20261204)
    a = rng.normal(size=(6, 6))
    network = a.T @ a + np.eye(6) * (2 + .4j)
    connection = np.eye(6)[:, [1, 4]]
    generators = np.diag([.2 - 2.1j, .3 - 1.7j])
    admittance = network + connection @ generators @ connection.T
    emf = np.array([1.1 * np.exp(.4j), .9 * np.exp(-.7j)])
    voltage = np.linalg.solve(admittance, connection @ generators @ emf)
    terminal_current = generators @ (emf - connection.T @ voltage)
    schur = generators - generators @ connection.T @ np.linalg.solve(
        admittance, connection @ generators)
    np.testing.assert_allclose(schur @ emf, terminal_current, rtol=1e-13, atol=1e-13)


def test_polar_parity_needs_readout_jacobian_and_is_only_local():
    rng = np.random.default_rng(91728)
    a = rng.normal(size=(6, 2)) + 1j * rng.normal(size=(6, 2))
    source = np.array([1.2 + .3j, -.4 + .7j])
    direction = np.array([.3 - .2j, -.1 + .4j])
    z = a @ source
    real_map = np.block([[a.real, -a.imag], [a.imag, a.real]])
    denominator = np.abs(z) ** 2
    readout_jacobian = np.block([
        [np.diag(z.real / denominator), np.diag(z.imag / denominator)],
        [np.diag(-z.imag / denominator), np.diag(z.real / denominator)],
    ])
    local_map = readout_jacobian @ real_map
    local_projector = np.eye(12) - local_map @ np.linalg.pinv(local_map)
    wrong_projector = np.eye(12) - real_map @ np.linalg.pinv(real_map)

    def polar_change(step):
        relative = np.log((a @ (source + step * direction)) / z)
        return np.r_[relative.real, relative.imag]

    first = np.linalg.norm(local_projector @ polar_change(1e-4))
    second = np.linalg.norm(local_projector @ polar_change(2e-4))
    assert 3.5 < second / first < 4.5  # second-order local remainder
    assert np.linalg.norm(wrong_projector @ polar_change(1e-4)) > 100 * first
    assert np.linalg.norm(local_projector @ polar_change(.15)) > 1e-5
    complex_projector = np.eye(6) - a @ np.linalg.pinv(a)
    np.testing.assert_allclose(complex_projector @ (a @ direction), 0, atol=1e-14)


def test_unconstrained_source_parity_is_blind_to_generator_bus_shunt():
    rng = np.random.default_rng(624)
    seed = rng.normal(size=(6, 6))
    network = seed.T @ seed + np.eye(6) * (2 + .3j)
    connection = np.eye(6)[:, [1, 4]]
    generators = np.diag([.2 - 2j, .3 - 1.7j])
    admittance = network + connection @ generators @ connection.T
    source = generators @ np.array([1.1 + .2j, .8 - .3j])
    source_map = np.linalg.solve(admittance, connection)
    projector = np.eye(6) - source_map @ np.linalg.pinv(source_map)
    before = source_map @ source
    bus = connection[:, 0]
    after = np.linalg.solve(admittance + (5 - .2j) * np.outer(bus, bus),
                            connection @ source)
    assert np.linalg.norm(after - before) > .01
    np.testing.assert_allclose(projector @ after, 0, atol=1e-13)


def test_complex_secant_is_exact_for_large_angle_change_and_diagonal_is_invariant():
    rng = np.random.default_rng(917)
    n = 5
    emf = rng.uniform(.4, 1.8, n)
    coupling = rng.normal(size=(n, n)) + 1j * rng.normal(size=(n, n))
    d0 = rng.uniform(-2.5, 2.5, n)
    d1 = d0 + rng.uniform(-2.8, 2.8, n)
    s = secant_stiffness(emf, coupling, d0, d1)
    np.testing.assert_allclose(
        electrical_power(emf, coupling, d1) - electrical_power(emf, coupling, d0),
        s @ (d1 - d0), rtol=2e-13, atol=2e-13,
    )
    # The diagonal self-admittance can be changed without changing any Pe.
    diagonal_only = np.diag(np.diag(coupling))
    np.testing.assert_allclose(electrical_power(emf, diagonal_only, d0),
                               electrical_power(emf, diagonal_only, d1), atol=1e-14)
    np.testing.assert_allclose(secant_stiffness(emf, diagonal_only, d0, d1), 0., atol=1e-14)


def test_secant_tends_to_the_jacobian_with_correct_complex_signs():
    emf = np.array([1.2, .7, 1.6])
    coupling = np.array([[.2 + .1j, 1.3 - .8j, -.4 + .3j],
                         [.6 + 1.1j, -.1 + .5j, .8 - .2j],
                         [-.3 - .7j, .2 + .9j, .4 - .6j]])
    delta = np.array([.3, -1.1, 2.0])
    eps = 1e-7
    jac_secant = secant_stiffness(emf, coupling, delta, delta + eps * np.array([1., -2., .5]))
    direction = np.array([1., -2., .5])
    finite_difference = (electrical_power(emf, coupling, delta + eps * direction)
                         - electrical_power(emf, coupling, delta)) / eps
    np.testing.assert_allclose(jac_secant @ direction, finite_difference, rtol=2e-7, atol=2e-7)


def test_parity_is_invariant_to_column_parameterization_but_not_claimed_for_columns():
    rng = np.random.default_rng(13)
    a = rng.normal(size=(7, 2))
    parameter_change = np.array([[2., -1.], [.5, 3.]])
    a_changed = a @ parameter_change
    y = rng.normal(size=(4, 7))
    r = np.diag(np.linspace(.7, 1.9, 7))
    residual_a, p_a = parity_project(a, y, r)
    residual_changed, p_changed = parity_project(a_changed, y, r)
    np.testing.assert_allclose(p_a, p_changed, atol=2e-14)
    np.testing.assert_allclose(residual_a, residual_changed, atol=2e-14)
    # Individual signatures do change under a changed parameterization.
    assert not np.allclose(a[:, 0], a_changed[:, 0])


def test_masked_complex_parity_uses_only_selected_rows_and_covariance_block():
    a = np.array([[1+1j], [2-1j], [1j], [3+0j]])
    y = np.array([2+1j, 3-2j, 100-40j, -2+5j])
    cov = np.array([[2., .2, .1, 0.], [.2, 1.5, .3, .1],
                    [.1, .3, 1.8, .2], [0., .1, .2, 1.1]])
    mask = np.array([True, True, False, True])
    res, proj = parity_project(a, y, cov, mask)
    explicit_res, explicit_proj = parity_project(a[mask], y[mask], cov[np.ix_(mask, mask)])
    np.testing.assert_allclose(res, explicit_res, atol=1e-13)
    np.testing.assert_allclose(proj, explicit_proj, atol=1e-13)


def test_full_row_rank_operator_has_zero_parity_residual():
    a = np.array([[1., 0., 0.], [0., 1., 0.], [2., -1., 1.]])
    y = np.array([3., -4., 10.])
    covariance = np.array([[2., .3, .1], [.3, 1.4, .2], [.1, .2, 3.]])
    residual, projector = parity_project(a, y, covariance)
    np.testing.assert_allclose(residual, 0., atol=2e-14)
    np.testing.assert_allclose(projector, 0., atol=2e-14)


def test_arrival_marginal_covariance_matches_direct_integral_and_normalized_density():
    # Scalar case permits an independent numerical integration over the latent arrival state.
    y, noise_var, obs_gain, arrival_mean, arrival_var = 1.35, .42, -1.3, .25, .8
    mean, covariance = marginalize_arrival(np.array([y]), np.array([[noise_var]]),
                                            np.array([[obs_gain]]), np.array([[arrival_var]]),
                                            np.array([arrival_mean]))
    marginal_density = norm.pdf(y, loc=mean[0], scale=np.sqrt(covariance[0, 0]))
    integrand = lambda x: norm.pdf(y, loc=obs_gain*x, scale=np.sqrt(noise_var)) * norm.pdf(
        x, loc=arrival_mean, scale=np.sqrt(arrival_var))
    integrated, _ = quad(integrand, -10, 10, epsabs=1e-13)
    np.testing.assert_allclose(marginal_density, integrated, rtol=2e-12)
    np.testing.assert_allclose(np.exp(gaussian_logpdf(np.array([y]), mean, covariance)),
                               marginal_density, rtol=2e-14)


def test_gaussian_amplitude_evidence_equals_prior_integral_with_normalization():
    y = np.array([.8, -.35, 1.1])
    h = np.array([1.2, -.4, .7])
    cov = np.array([[1., .2, .1], [.2, .8, -.1], [.1, -.1, 1.4]])
    mu, variance = -.3, .65
    evidence = gaussian_amplitude_log_evidence(y, cov, h, mu, variance)
    direct_cov = cov + variance * np.outer(h, h)
    direct = multivariate_normal.logpdf(y, mean=mu*h, cov=direct_cov)
    np.testing.assert_allclose(evidence, direct, rtol=2e-14, atol=2e-14)
    integrand = lambda amp: np.exp(multivariate_normal.logpdf(y, mean=amp*h, cov=cov)
                                   + norm.logpdf(amp, loc=mu, scale=np.sqrt(variance)))
    integrated, _ = quad(integrand, -12, 12, epsabs=1e-13)
    np.testing.assert_allclose(np.exp(evidence), integrated, rtol=2e-12)


def test_complex_mean_with_real_typed_observation_matches_realified_density():
    value = np.array([.4, -.3])
    mean = np.array([1j, .4+.2j])
    covariance = np.array([[2., .2], [.2, 1.]])
    real_cov = np.block([[covariance, np.zeros((2, 2))],
                         [np.zeros((2, 2)), covariance]]) / 2
    expected = multivariate_normal.logpdf(np.r_[value, [0., 0.]],
        mean=np.r_[mean.real, mean.imag], cov=real_cov)
    np.testing.assert_allclose(gaussian_logpdf(value, mean, covariance), expected)


def test_gaussian_density_rejects_nonhermitian_covariance():
    import pytest
    with pytest.raises(ValueError, match="Hermitian"):
        gaussian_logpdf(np.zeros(2), np.zeros(2), np.array([[1., .5], [0., 1.]]))
