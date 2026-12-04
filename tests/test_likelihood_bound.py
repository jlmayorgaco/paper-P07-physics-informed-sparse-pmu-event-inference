import numpy as np
import pytest

from models.likelihood_bound import bounds, candidate_upper_logmass, within_pruning_budget


def _logpdf(x, mean, cov):
    sign, ld = np.linalg.slogdet(cov)
    assert sign > 0
    delta = x - mean
    return -.5 * (len(x)*np.log(2*np.pi) + ld + delta @ np.linalg.solve(cov, delta))


def test_bound_dominates_random_predictive_gaussians_with_masking():
    rng = np.random.default_rng(41)
    a = rng.normal(size=(7, 7))
    R = a @ a.T + np.eye(7)*.08
    mask = rng.random((5, 7)) > .35
    b = bounds(mask, R)
    for t, keep in enumerate(mask):
        ids = np.flatnonzero(keep)
        if not len(ids):
            assert b[t] == 0.
            continue
        c = rng.normal(size=(len(ids), 4))
        S = R[np.ix_(ids, ids)] + c @ c.T
        for _ in range(20):
            value = _logpdf(rng.normal(size=len(ids)), rng.normal(size=len(ids)), S)
            assert value <= b[t] + 1e-11


def test_subsets_use_principal_covariance_and_empty_mask_is_zero():
    R = np.array([[2., .7, .2], [.7, 1.5, .4], [.2, .4, .9]])
    got = bounds(np.array([[1, 0, 1], [0, 0, 0]], dtype=bool), R)
    expected = -.5*(2*np.log(2*np.pi) + np.linalg.slogdet(R[np.ix_([0, 2], [0, 2])])[1])
    np.testing.assert_allclose(got, [expected, 0.])


def test_ill_conditioned_spd_covariance_is_handled_without_jitter():
    Q, _ = np.linalg.qr(np.arange(1., 17.).reshape(4, 4) + np.eye(4))
    R = Q @ np.diag([1e-10, 1e-6, .01, 3.]) @ Q.T
    result = bounds(np.ones((2, 2, 2), dtype=bool), R)
    assert np.isfinite(result).all()
    assert result[0] == pytest.approx(-.5*(4*np.log(2*np.pi)+np.linalg.slogdet(R)[1]))


def test_candidate_mass_bound_and_shared_epsilon_rule():
    ll_ratio = candidate_upper_logmass(-10., np.array([-2., -3.]), np.log(.2), -12.)
    assert ll_ratio == pytest.approx(np.log(.2)-10.-5.+12.)
    assert within_pruning_budget(ll_ratio, .01)
    assert not within_pruning_budget(-1., .01)
    assert within_pruning_budget(np.log(.001), .01, candidate_count=10)
    assert not within_pruning_budget(np.log(.002), .01, candidate_count=10)


@pytest.mark.parametrize("bad", [np.array([[1., 2.], [0., 1.]]),
                                  np.array([[1., 0.], [0., 0.]]),
                                  np.array([[1., np.nan], [np.nan, 1.]])])
def test_invalid_covariance_rejected(bad):
    with pytest.raises(ValueError):
        bounds(np.ones((1, 2), dtype=bool), bad)


def test_nonfinite_candidate_inputs_rejected():
    with pytest.raises(ValueError):
        candidate_upper_logmass(-np.inf, [], 0., 0.)
    with pytest.raises(ValueError):
        bounds(np.array([[1, 2]]), np.eye(2))
