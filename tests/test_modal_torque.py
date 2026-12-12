"""Check the two-history likelihood with explicit small Gaussian systems."""
import numpy as np
from scipy.special import logsumexp

from models import modal_torque as modal


def test_simultaneous_background_elimination_and_mixture_against_dense_covariance():
    rng = np.random.default_rng(2468)
    B = rng.normal(size=(20, 5))
    signatures = rng.normal(size=(7, 20))
    r = rng.normal(size=(2, 20))
    u, v, energy = modal.integrate(r@signatures.T, np.sum(signatures**2, axis=1),
                                   np.sum(r**2, axis=1), B.T@B, r@B, signatures@B)
    cov = np.eye(20) + B@B.T
    def ll(x):
        return -.5*x@np.linalg.solve(cov,x)
    expected = [logsumexp([ll(x-s) for x in r])-logsumexp([ll(x) for x in r]) for s in signatures]
    np.testing.assert_allclose(modal.mixed_scores(u[0]-v/2, u[1]-v/2, energy),expected,atol=1e-10)


def test_switch_prior_does_not_double_count_equal_alternatives():
    score = np.array([-1024., 19., 1e4])
    np.testing.assert_allclose(modal.mixed_scores(score, score, [5000., 40000.]),score)


def test_absent_coordinates_and_reference_phase_are_null_directions():
    active = np.ones(32,dtype=bool)
    active[24:28] = False
    W = modal.precision(np.eye(32),active)
    assert not W[~active].any() and not W[:,~active].any()
    q = np.tile([0.,1.,0.,180/np.pi],8)/modal.CHANNEL_SCALE
    np.testing.assert_allclose(W@q,0.,atol=1e-10)
