import numpy as np

from models.phasor_error_coordinates import (
    DIM, average_transformed_noise, polar_current_error_to_cartesian,
    polar_to_cartesian_jacobians, polar_to_cartesian_residuals,
)


def test_exact_polar_to_cartesian_roundtrip_matches_complex_difference():
    a_obs = np.array([120.0, 0.12, 980.0])
    phi_obs_deg = np.array([43.0, -171.0, 179.0])
    a_pred = np.array([115.0, 0.08, 975.0])
    phi_pred_deg = np.array([41.5, 155.0, -179.0])
    r_mag = (a_obs-a_pred)/5.0
    r_angle = (phi_obs_deg-phi_pred_deg)/.012
    got = polar_current_error_to_cartesian(a_obs, phi_obs_deg, r_mag, r_angle)
    expected_complex = (a_obs*np.exp(1j*np.deg2rad(phi_obs_deg)) -
                        a_pred*np.exp(1j*np.deg2rad(phi_pred_deg)))/5.0
    assert np.allclose(got[:, 0]+1j*got[:, 1], expected_complex, atol=1e-12)
    assert np.all(np.isfinite(got))


def test_low_magnitude_transform_is_finite_and_open_placeholder_is_masked():
    raw = np.zeros((3, 8, 5), float)
    raw[:, :, 4] = 1.
    raw[:, :, 2] = .1
    raw[:, :, 3] = 37.
    polar = np.zeros((3, DIM), float)
    polar[:, 2::4] = .01
    polar[:, 3::4] = 1000.
    opened = np.zeros((3, 8), bool)
    opened[1, 2] = True
    out, mask, predicted = polar_to_cartesian_residuals(raw, polar, np.zeros(8),
                                                        open_placeholder=opened)
    assert np.isfinite(out).all() and np.isfinite(predicted).all()
    assert not mask[1, 10:12].any()
    assert np.all(out[1, 10:12] == 0.)
    assert mask[0, 10:12].all()
    assert abs(predicted[0, 0]) > 0.


def test_prediction_point_jacobian_matches_finite_difference():
    amp, phi = 13.7, -0.83
    pred = np.zeros((1, 8), complex)
    pred[0, 0] = amp*np.exp(1j*phi)
    jac = polar_to_cartesian_jacobians(pred)[0, 2:4, 2:4]
    h = 1e-6
    # Normalized polar residual coordinates: one unit is 5 A or .012 degrees.
    def f(dmag, dphi):
        a = amp + 5*dmag
        p = phi + np.deg2rad(.012*dphi)
        return np.array([a*np.cos(p), a*np.sin(p)])/5.
    base = f(0., 0.)
    fd = np.column_stack(((f(h, 0.)-base)/h, (f(0., h)-base)/h))
    assert np.allclose(jac, fd, rtol=1e-7, atol=1e-7)


def test_time_varying_noise_pushforward_preserves_identity_and_real_lag_pairs():
    rng = np.random.default_rng(13)
    d = DIM
    p, n = 3, 5
    c0 = np.eye(d)*.3
    c1 = np.eye(d)*.04
    j = np.broadcast_to(np.eye(d), (p, n, d, d)).copy()
    t = np.array([[0, 1, 5, 6, -1], [0, 2, 3, 4, -1], [7, 8, 9, 12, -1]])
    mask = np.broadcast_to((t >= 0)[..., None], (p, n, d)).copy()
    mask[0, 1, 10:12] = False
    out0, out1, info = average_transformed_noise(c0, c1, j, t, mask)
    assert np.allclose(out0, c0)
    assert np.allclose(out1, c1)
    assert info["adjacent_report_pairs"] == 6


def test_transformed_covariance_is_symmetric_and_psd():
    p, n, d = 2, 4, DIM
    c0 = np.eye(d)
    c1 = np.zeros((d, d))
    pred = np.ones((p, n, 8), complex)*(50*np.exp(1j*.7))
    jac = np.stack([polar_to_cartesian_jacobians(pred[i]) for i in range(p)])
    t = np.tile(np.arange(n), (p, 1))
    out0, _, _ = average_transformed_noise(c0, c1, jac, t)
    assert np.allclose(out0, out0.T, atol=1e-12)
    assert np.linalg.eigvalsh(out0).min() >= -1e-12
