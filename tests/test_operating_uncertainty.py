import numpy as np
import pytest

from models.operating_uncertainty import from_operating_point_bank


def _bank():
    gamma = np.linspace(.85, 1.15, 7)
    x = np.column_stack([gamma**2, 2*gamma + 1, np.sin(gamma)])
    x220 = np.zeros((7, 220))
    x220[:, :3] = x
    cur = np.column_stack([3*gamma + j for j in range(8)])
    return {"gamma": gamma, "base_dae_x220": x220,
            "current_magnitude_A": cur, "x_names": np.array([f"x{i}" for i in range(220)])}


def _estimate(gamma=1.0, variance=.04):
    return {"gamma": gamma, "conditional_variance": variance,
            "at_grid_boundary": False}


def test_augmented_arrival_encodes_gamma_once_and_has_correct_cross_covariance():
    nuisance = from_operating_point_bank(_bank(), _estimate(), [0, 1, 2], [1, 1, 1, 1])
    m, p = nuisance.augment_arrival(np.zeros(3), np.diag([.1, .2, .3]))
    v = nuisance.physical_state_sensitivity
    assert m.shape == (4,)
    np.testing.assert_allclose(p[:3, :3], np.diag([.1, .2, .3]) + .04*np.outer(v, v))
    np.testing.assert_allclose(p[:3, 3], .04*v)
    assert p[3, 3] == pytest.approx(.04)
    # The marginal contribution of gamma to any linearized state projection
    # must be exactly var(gamma)*(a'v)^2, with no second rank-one addition.
    a = np.array([.3, -.2, 1.1])
    assert a @ (p[:3, :3]-np.diag([.1, .2, .3])) @ a == pytest.approx(.04*(a@v)**2)


def test_measurement_loading_matches_baseline_slope_without_state_double_count():
    nuisance = from_operating_point_bank(_bank(), _estimate(), [0, 1, 2], [1, 1, 1, 1])
    H = np.zeros((32, 3))
    H[2, 0], H[6, 1] = .4, -.7
    direct = nuisance.observation_loading(H)
    # Relative voltage/angle and relative current angle baselines are invariant;
    # current magnitude keeps its absolute-A slope in feature-scaled units.
    np.testing.assert_allclose(direct[np.arange(32) % 4 != 2], 0.)
    current_channels = np.arange(2, 32, 4)
    expected = nuisance.current_magnitude_sensitivity_A
    # Only subtract H v from outputs that have a gamma-dependent baseline.
    np.testing.assert_allclose(direct[current_channels],
                               nuisance.baseline_observation_sensitivity[current_channels]
                               - H[current_channels] @ nuisance.physical_state_sensitivity)


def test_equilibrium_loading_preserves_tangent_fixed_point():
    nuisance = from_operating_point_bank(_bank(), _estimate(), [0, 1, 2], [1, 1, 1, 1])
    F = np.diag([.8, .5, .9])
    b = nuisance.equilibrium_transition_loading(F)
    np.testing.assert_allclose(F @ nuisance.physical_state_sensitivity + b,
                               nuisance.physical_state_sensitivity)


def test_boundary_and_bad_covariance_are_rejected():
    with pytest.raises(ValueError, match="boundary"):
        from_operating_point_bank(_bank(), {**_estimate(), "at_grid_boundary": True},
                                  [0, 1, 2], [1, 1, 1, 1])
    nuisance = from_operating_point_bank(_bank(), _estimate(), [0, 1, 2], [1, 1, 1, 1])
    with pytest.raises(ValueError, match="positive semidefinite"):
        nuisance.augment_arrival(np.zeros(3), np.diag([1., 1., -1.]))


def test_bank_state_order_guard():
    with pytest.raises(ValueError, match="ordering"):
        from_operating_point_bank(_bank(), _estimate(), [0, 1, 2], [1, 1, 1, 1],
                                  expected_x_names=[f"z{i}" for i in range(220)])
