import numpy as np
import pytest

from models.operating_point import current_mean_covariance, estimate_load_scale


def _noise_model():
    # Stable diagonal AR(1) current channels, plus unused latent coordinates.
    f = np.zeros((19, 19))
    f[:9, :9] = np.diag(np.linspace(.15, .72, 9))
    q = np.zeros_like(f)
    p = np.zeros_like(f)
    p[:9, :9] = np.diag(np.linspace(.8, 1.4, 9))
    q[:9, :9] = p[:9, :9] - f[:9, :9] @ p[:9, :9] @ f[:9, :9].T
    h = np.zeros((32, 19))
    h[np.arange(2, 32, 4), :8] = np.eye(8)
    r = np.eye(32) * .02
    scale = np.ones(32)
    scale[2::4] = 5.0
    return {"F": f, "Q": q, "H": h, "P": p, "R": r, "scale": scale}


def test_mean_covariance_includes_temporal_correlation_and_physical_scale():
    model = _noise_model()
    actual = current_mean_covariance(model, reports=24)
    fi, pi = model["F"][:9, :9], model["P"][:9, :9]
    hi = model["H"][2::4, :9]
    ri = model["R"][np.ix_(np.arange(2, 32, 4), np.arange(2, 32, 4))]
    gamma0 = hi @ pi @ hi.T + ri
    expected = 24 * gamma0
    power = fi.copy()
    for k in range(1, 24):
        gk = hi @ power @ pi @ hi.T
        expected += (24-k) * (gk+gk.T)
        power = power @ fi
    expected = expected / 24**2 * 25.
    np.testing.assert_allclose(actual, expected, rtol=1e-12, atol=1e-12)
    iid = gamma0 * 25. / 24
    assert np.trace(actual) > np.trace(iid)


def test_estimator_recovers_interpolated_gamma_without_condition_input():
    gamma = np.array([.94, .96, .98, 1., 1.02, 1.04, 1.06])
    center = np.array([11., 12., 13., 14., 15., 16., 17., 18.])
    shape = np.arange(1., 9.)
    bank = {"gamma": gamma,
            "current_magnitude_A": 35. + gamma[:, None] * shape[None, :] + .07 * gamma[:, None]**2 * shape[None, :]**2,
            "current_center_A": center}
    truth = 1.033
    from scipy.interpolate import CubicSpline
    current = CubicSpline(gamma, bank["current_magnitude_A"], axis=0,
                          bc_type="natural")(truth)
    samples = np.tile(current + center, (24, 1))
    result = estimate_load_scale(samples, bank, _noise_model())
    assert result["gamma"] == pytest.approx(truth, abs=1e-6)
    assert result["conditional_variance"] > 0
    assert result["uses_condition_load_scale"] is False
    assert result["reports_used"] == 24


def test_estimator_rejects_noncausal_window_shape():
    bank = {"gamma": np.linspace(.94, 1.06, 7),
            "current_magnitude_A": np.ones((7, 8)), "current_center_A": np.zeros(8)}
    with pytest.raises(ValueError, match=r"\[24,8\]"):
        estimate_load_scale(np.ones((25, 8)), bank, _noise_model())
