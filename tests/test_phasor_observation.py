import numpy as np
import pytest

from models.phasor_observation import apply_complex_discrepancy
from models.phasor_error_coordinates import CURRENT_ANGLE_SCALE_DEG, CURRENT_MAG_SCALE_A


def _inputs():
    scale = np.tile([.0015, .0015, CURRENT_MAG_SCALE_A, CURRENT_ANGLE_SCALE_DEG], 8)
    base = np.linspace(40., 110., 8)
    mean = np.zeros(32)
    mean[2::4] = np.linspace(-.08, .12, 8)
    mean[3::4] = np.linspace(-700., 900., 8)
    delta = np.zeros(32)
    delta[0::4] = np.linspace(-.4, .6, 8)
    delta[1::4] = np.linspace(.2, -.3, 8)
    delta[2::4] = np.linspace(-.01, .03, 8)
    delta[3::4] = np.linspace(5., -8., 8)
    error = np.zeros(32)
    error[2::4] = np.linspace(-.025, .03, 8)
    error[3::4] = np.linspace(.02, -.015, 8)
    return mean, delta, error, base, scale


def test_physical_and_cartesian_error_jacobians_match_finite_differences():
    mean, delta, error, base, scale = _inputs()
    y, Jp, Je = apply_complex_discrepancy(mean, delta, error, base, scale, np.zeros(8, bool))
    eps = 2e-6
    for col in (0, 1, 2, 3, 7, 10, 15, 26, 31):
        d = np.zeros(32); d[col] = eps
        yp = apply_complex_discrepancy(mean, delta+d, error, base, scale, np.zeros(8, bool))[0]
        ym = apply_complex_discrepancy(mean, delta-d, error, base, scale, np.zeros(8, bool))[0]
        np.testing.assert_allclose((yp-ym)/(2*eps), Jp[:, col], rtol=2e-5, atol=2e-5)
        yp = apply_complex_discrepancy(mean, delta, error+d, base, scale, np.zeros(8, bool))[0]
        ym = apply_complex_discrepancy(mean, delta, error-d, base, scale, np.zeros(8, bool))[0]
        np.testing.assert_allclose((yp-ym)/(2*eps), Je[:, col], rtol=2e-5, atol=2e-5)
    assert np.isfinite(y).all() and np.isfinite(Jp).all() and np.isfinite(Je).all()


def test_voltage_is_additive_and_open_terminal_is_fixed_zero_readout():
    mean, delta, error, base, scale = _inputs()
    opened = np.zeros(8, bool); opened[3] = True
    y, Jp, Je = apply_complex_discrepancy(mean, delta, error, base, scale, opened)
    np.testing.assert_allclose(y[0::4], mean[0::4]+delta[0::4]+error[0::4])
    np.testing.assert_allclose(y[1::4], mean[1::4]+delta[1::4]+error[1::4])
    assert y[4*3+2] == pytest.approx(-base[3]/CURRENT_MAG_SCALE_A)
    assert y[4*3+3] == 0.
    np.testing.assert_array_equal(Jp[4*3+2:4*3+4], 0.)
    np.testing.assert_array_equal(Je[4*3+2:4*3+4], 0.)
    assert np.allclose(Jp[0::4, 0::4], np.eye(8))


def test_low_current_phase_derivative_scales_as_inverse_magnitude():
    scale = np.tile([1., 1., 5., .012], 8)
    base = np.full(8, 20.)
    mean = np.zeros(32); delta = np.zeros(32); error = np.zeros(32)
    base[0], base[1] = 5., 10.
    _, _, jac = apply_complex_discrepancy(mean, delta, error, base, scale, np.zeros(8, bool))
    slope5 = np.linalg.norm(jac[3, 2:4])
    slope10 = np.linalg.norm(jac[7, 6:8])
    assert slope5/slope10 == pytest.approx(2., rel=1e-12)
    assert np.isfinite(jac).all()


def test_phase_output_wraps_at_principal_angle_and_exact_zero_raises():
    mean, delta, error, base, scale = _inputs()
    j = 0
    mean[4*j+3] = 179.999/ CURRENT_ANGLE_SCALE_DEG
    delta[4*j+3] = 0.
    # Small Cartesian imaginary correction crosses the ±pi branch.
    error[4*j+3] = -.001
    y, _, _ = apply_complex_discrepancy(mean, delta, error, base, scale, np.zeros(8, bool))
    assert y[4*j+3] < 0.

    delta = np.zeros(32); error = np.zeros(32)
    delta[2] = -base[0]/CURRENT_MAG_SCALE_A-mean[2]
    with pytest.raises(ValueError, match="zero"):
        apply_complex_discrepancy(mean, delta, error, base, scale, np.zeros(8, bool))


def test_bad_inputs_and_nonphysical_current_are_rejected():
    args = list(_inputs())
    with pytest.raises(ValueError, match="shape"):
        apply_complex_discrepancy(args[0][:-1], *args[1:], np.zeros(8, bool))
    bad = args[3].copy(); bad[0] = 0.
    with pytest.raises(ValueError, match="positive"):
        apply_complex_discrepancy(args[0], args[1], args[2], bad, args[4], np.zeros(8, bool))
    with pytest.raises(ValueError, match="scales"):
        scale = args[4].copy(); scale[2] = 4.
        apply_complex_discrepancy(args[0], args[1], args[2], args[3], scale, np.zeros(8, bool))
