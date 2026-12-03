import numpy as np
import pytest
from scipy.integrate import quad
from scipy.special import log_ndtr

from models.positive_gaussian import (PositiveGaussianCache,
                                      PositiveGaussianEvidence,
                                      log_evidence, posterior_mean)


def _quadrature(q, d, mean, variance):
    sd = np.sqrt(variance)
    norm = np.exp(log_ndtr(mean/sd))

    def density(a):
        z = (a-mean)/sd
        return np.exp(-.5*z*z)/(sd*np.sqrt(2*np.pi)*norm)

    evidence, _ = quad(lambda a: density(a)*np.exp(q*a-.5*d*a*a), 0, np.inf,
                       epsabs=1e-12, epsrel=1e-12)
    first, _ = quad(lambda a: a*density(a)*np.exp(q*a-.5*d*a*a), 0, np.inf,
                    epsabs=1e-12, epsrel=1e-12)
    return np.log(evidence), first/evidence


@pytest.mark.parametrize("q,d,mean,variance", [
    (.7, 1.3, -.4, .6), (-1.2, .8, .9, .3), (0., 0., .5, 2.),
    (.2, 0., -1.1, .7),
])
def test_evidence_and_mmse_match_numerical_quadrature(q, d, mean, variance):
    expected_logbf, expected_mean = _quadrature(q, d, mean, variance)
    np.testing.assert_allclose(log_evidence(q, d, mean, variance), expected_logbf,
                               rtol=2e-11, atol=2e-11)
    np.testing.assert_allclose(posterior_mean(q, d, mean, variance), expected_mean,
                               rtol=2e-11, atol=2e-11)


def test_zero_prior_mean_matches_half_normal_formula():
    q = np.array([-2.0, 0.0, 1.3])
    d = np.array([.5, 0., 2.1])
    tau = .8
    n = tau*tau*d
    z = tau*q/np.sqrt(1+n)
    expected_logbf = .5*tau*tau*q*q/(1+n)-.5*np.log1p(n)+np.log(2.)+log_ndtr(z)
    mu = tau*tau*q/(1+n)
    sd = tau/np.sqrt(1+n)
    expected_mean = mu+sd*np.exp(-.5*z*z-.5*np.log(2*np.pi)-log_ndtr(z))
    np.testing.assert_allclose(log_evidence(q, d, 0., tau*tau), expected_logbf,
                               rtol=1e-12, atol=1e-12)
    np.testing.assert_allclose(posterior_mean(q, d, 0., tau*tau), expected_mean,
                               rtol=1e-12, atol=1e-12)


def test_zero_variance_is_point_mass_at_nonnegative_mean_and_zero_d_is_finite():
    q = np.array([-3., 2.])
    d = np.array([0., 1.])
    mean = np.array([-4., 1.5])
    expected_amp = np.array([0., 1.5])
    np.testing.assert_array_equal(posterior_mean(q, d, mean, 0.), expected_amp)
    np.testing.assert_allclose(log_evidence(q, d, mean, 0.),
                               expected_amp*q-.5*d*expected_amp**2)
    assert log_evidence(0., 0., .4, .7) == pytest.approx(0.)
    assert posterior_mean(0., 0., .4, .7) > 0.


def test_negative_and_positive_extremes_remain_finite_and_nonnegative():
    q = np.array([-1e8, -1e4, 1e4])
    values = log_evidence(q, 1., -.5, .2)
    means = posterior_mean(q, 1., -.5, .2)
    assert np.isfinite(values).all()
    assert np.isfinite(means).all()
    assert (means >= 0).all()
    assert means[0] < 1e-7


def test_cached_q_d_evaluation_matches_dense_statistics():
    rng = np.random.default_rng(532)
    a = rng.normal(size=(9, 9))
    covariance = a@a.T+.2*np.eye(9)
    signatures = rng.normal(size=(9, 6))
    inverse_signatures = np.linalg.solve(covariance, signatures)
    residual = rng.normal(size=9)
    cache = PositiveGaussianCache(signatures, inverse_signatures)
    q, d = cache.sufficient_statistics(residual)
    np.testing.assert_allclose(q, signatures.T@np.linalg.solve(covariance, residual))
    np.testing.assert_allclose(d, np.einsum("ij,ij->j", signatures, inverse_signatures))
    cached_logbf, cached_mean = cache.evaluate(residual, .35, .8)
    direct = PositiveGaussianEvidence(.35, .8).evaluate(q, d)
    np.testing.assert_allclose(cached_logbf, direct[0])
    np.testing.assert_allclose(cached_mean, direct[1])


@pytest.mark.parametrize("bad", [-1., np.nan, np.inf])
def test_rejects_invalid_variance_or_geometry(bad):
    with pytest.raises(ValueError):
        log_evidence(0., 1., 0., bad)
    if bad < 0:
        with pytest.raises(ValueError):
            log_evidence(0., bad, 0., 1.)
