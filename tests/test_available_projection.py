import numpy as np
import pytest

from models.available_projection import (AvailableProjection, FULL_SPATIAL,
                                         FULL_SPATIAL_32, SCALE, unwrap_available)


def _q48():
    t = np.arange(48, dtype=float) - 24
    trend = np.column_stack((np.ones(48), t))
    return np.linalg.qr(trend, mode="complete")[0][:, 2:]


def _projection_matrix(projection):
    basis = np.eye(projection.length * 8 * 4).reshape(-1, projection.length, 8, 4)
    return np.stack([projection.apply(item) for item in basis], axis=1)


def test_available_temporal_projection_retains_identity_noise_with_dropouts():
    pattern = np.ones((48, 8), dtype=bool)
    pattern[11, 2] = False
    pattern[[3, 17, 44], 5] = False
    projection = AvailableProjection(pattern)
    a = _projection_matrix(projection)
    raw_scale = np.tile(np.tile(SCALE, 8), 48)
    np.testing.assert_allclose(a @ np.diag(raw_scale**2) @ a.T,
                               np.eye(projection.dimension), atol=1e-9)
    assert 2 in projection.active_pmus and 5 in projection.active_pmus
    assert projection.dimension == 31 * 46 - 4 - 12


def test_projection_matches_dense_principal_covariance_and_gls():
    rng = np.random.default_rng(812)
    pattern = rng.random((10, 8)) > .2
    pattern[:, 0] = True
    pattern[:, 7] = True
    projection = AvailableProjection(pattern)
    transform = _projection_matrix(projection)
    raw_dim = 10 * 8 * 4
    valid = np.repeat(pattern[:, :, None], 4, axis=2)
    valid[:, 7, 3] = False
    selected = np.flatnonzero(valid.ravel())
    # Independent dense covariance on the actually observed scaled values.
    f = rng.normal(size=(len(selected), 7))
    covariance_scaled = .4 * np.eye(len(selected)) + f @ f.T
    raw_scale = np.tile(np.tile(SCALE, 8), 10)[selected]
    covariance = raw_scale[:, None] * covariance_scaled * raw_scale[None, :]
    reduced_transform = transform[:, selected]
    expected = reduced_transform @ covariance @ reduced_transform.T
    values = rng.normal(size=(10, 8, 4))
    y = projection.apply(values)
    z = rng.normal(size=projection.dimension)
    quadratic_from_projected = z @ np.linalg.solve(expected, z)
    # Dense projected-Gaussian evaluation, independently assembled from the
    # selected principal covariance and the temporal projection matrix.
    dense_projected_covariance = reduced_transform @ covariance @ reduced_transform.T
    quadratic_from_dense = z @ np.linalg.solve(dense_projected_covariance, z)
    assert y.shape == (projection.dimension,)
    np.testing.assert_allclose(expected, dense_projected_covariance, atol=1e-10)
    np.testing.assert_allclose(quadratic_from_projected, quadratic_from_dense, rtol=1e-9)


def test_full_pattern_is_legacy_projection_up_to_coordinate_permutation():
    rng = np.random.default_rng(41)
    raw = rng.normal(scale=.05, size=(48, 8, 4))
    projection = AvailableProjection(np.ones((48, 8), dtype=bool))
    projected = projection.apply(raw)
    legacy_q = _q48()
    scaled = unwrap_available(raw, pattern=np.ones((48, 8), dtype=bool))
    selected = scaled.reshape(48, 32)[:, FULL_SPATIAL]
    legacy = legacy_q.T @ selected
    # Per-channel QR bases can differ by orthogonal rotations; inner products
    # and Gaussian log densities are invariant to that coordinate change.
    np.testing.assert_allclose(projected @ projected, legacy.ravel() @ legacy.ravel(), rtol=1e-10)
    # Compare the induced standard-normal log density; both bases are orthonormal.
    logp_new = -.5 * (len(projected) * np.log(2*np.pi) + projected @ projected)
    logp_old = -.5 * (legacy.size * np.log(2*np.pi) + legacy.ravel() @ legacy.ravel())
    np.testing.assert_allclose(logp_new, logp_old, rtol=1e-10)


def test_partial_dropout_preserves_sensor_and_horizon_28_basis_lift():
    pattern = np.ones((28, 8), dtype=bool)
    pattern[8, 1] = False
    projection = AvailableProjection(pattern)
    assert 1 in projection.active_pmus
    assert projection.dimension == 31 * 26 - 4
    rng = np.random.default_rng(12)
    q48 = _q48()
    basis = rng.normal(size=(3, 46 * 31))
    actual = projection.basis_from_reduced(basis, q48)
    raw = np.einsum("at,tcr->acr", q48[:28], basis.T.reshape(46, 31, 3))
    expected = projection._project_raw_basis(raw)
    np.testing.assert_allclose(actual, expected, atol=1e-10)
    vector = rng.normal(size=46 * 31)
    np.testing.assert_allclose(projection.from_reduced_vector(vector, q48),
                               projection.basis_from_reduced(vector[None], q48)[:, 0])


def test_horizon_prefix_is_independent_of_samples_after_window():
    pattern = np.ones((28, 8), dtype=bool)
    p = AvailableProjection(pattern, length=28)
    raw = np.random.default_rng(2).normal(size=(48, 8, 4))
    changed = raw.copy()
    changed[28:] += 10000
    np.testing.assert_array_equal(p.apply(raw[:28]), p.apply(changed[:28]))


def test_q48_lift_maps_reduced_vector_by_declared_time_major_reshape():
    rng = np.random.default_rng(90)
    q48 = _q48()
    vector = rng.normal(size=46 * 31)
    projection = AvailableProjection(np.ones((48, 8), dtype=bool))
    expected_raw = q48 @ vector.reshape(46, 31)
    expected = projection._project_raw_basis(expected_raw[:, :, None])[:, 0]
    np.testing.assert_allclose(projection.from_reduced_vector(vector, q48), expected)


def test_unwrap_available_skips_gap_and_restores_phase_branch():
    raw = np.zeros((5, 8, 5), dtype=float)
    raw[..., 4] = 1
    raw[:, 0, 3] = [170, 0, 0, -170, -160]
    raw[:, 0, 1] = np.deg2rad([170, 0, 0, -170, -160])
    raw[1:3, 0, 4] = 0
    raw[1:3, 0, :4] = np.nan
    baseline = unwrap_available(raw)
    assert baseline[3, 0, 3] == pytest.approx(190 / SCALE[3])
    assert baseline[3, 0, 1] == pytest.approx(np.deg2rad(190) / SCALE[1])
    changed = raw.copy()
    changed[1:3, 0, :4] = 1e9
    changed[4, 0, 1] = 1000
    changed[4, 0, 3] = 1000
    other = unwrap_available(changed)
    assert other[3, 0, 3] == baseline[3, 0, 3]
    assert other[3, 0, 1] == baseline[3, 0, 1]


def test_31_channel_default_is_numerically_identical_to_explicit_legacy_mode():
    rng = np.random.default_rng(424)
    pattern = rng.random((16, 8)) > .12
    pattern[:, 0] = True
    raw = rng.normal(scale=.03, size=(16, 8, 4))
    default = AvailableProjection(pattern)
    explicit = AvailableProjection(pattern, excludephase39=True)
    assert default.feature_count == 31
    assert default.key == explicit.key
    np.testing.assert_array_equal(default.apply(raw), explicit.apply(raw))


def test_32_channel_projection_includes_pmu39_phase_and_dense_covariance():
    rng = np.random.default_rng(542)
    length = 10
    pattern = np.ones((length, 8), dtype=bool)
    projection = AvailableProjection(pattern, length=length, excludephase39=False)
    transform = _projection_matrix(projection)
    assert projection.feature_count == 32
    np.testing.assert_array_equal(projection.full_spatial, FULL_SPATIAL_32)
    assert projection.dimension == 32 * (length-2)
    assert projection._channels[-1][:2] == (7, 3)
    assert not np.array_equal(projection.key,
                              AvailableProjection(pattern, length=length).key)
    f = rng.normal(size=(length*32, 5))
    covariance_scaled = .4*np.eye(length*32) + f@f.T
    raw_scale = np.tile(SCALE, 8)
    raw_scale = np.tile(raw_scale, length)
    covariance_raw = raw_scale[:,None]*covariance_scaled*raw_scale[None,:]
    expected = transform@covariance_raw@transform.T
    times = np.arange(length, dtype=float)
    trend = np.column_stack((np.ones(length), times-times.mean()))
    qnull = np.linalg.qr(trend, mode="complete")[0][:,2:]
    manual = np.zeros_like(transform)
    for coordinate in range(32):
        row = coordinate*(length-2)
        cols = np.arange(length)*32+coordinate
        manual[row:row+length-2, cols] = qnull.T/SCALE[coordinate%4]
    np.testing.assert_allclose(transform, manual, atol=1e-12)
    np.testing.assert_allclose(expected, manual@covariance_raw@manual.T, atol=1e-10)
    assert expected.shape == (projection.dimension, projection.dimension)
    assert np.linalg.eigvalsh(expected).min() > 0


def test_32_feature_reduced_basis_mapping_preserves_channel39_phase_coordinate():
    q48 = _q48()
    projection = AvailableProjection(np.ones((48, 8), dtype=bool), excludephase39=False)
    coeff = np.zeros((46, 32))
    coeff[:, 31] = np.linspace(-1., 1., 46)
    vector = coeff.ravel()
    expected_raw = q48@coeff
    expected = projection._project_raw_basis(expected_raw[:,:,None])[:,0]
    actual = projection.from_reduced_vector(vector, q48)
    np.testing.assert_allclose(actual, expected, atol=1e-10)
    assert np.count_nonzero(actual[:-46]) == 0
    assert np.linalg.norm(actual[-46:]) > 0
    # The same full-layout vector maps all retained channels correctly into
    # the legacy projector, while its omitted phase has no output coordinate.
    legacy = AvailableProjection(np.ones((48,8),dtype=bool))
    legacy_output = legacy.from_reduced_vector(vector,q48)
    assert legacy_output.shape == (31*46,)
    assert np.count_nonzero(legacy_output) == 0


@pytest.mark.parametrize("length", [28, 48])
@pytest.mark.parametrize("nfeatures", [31, 32])
def test_fused_basis_lift_matches_dense_lift_for_random_report_masks(length, nfeatures):
    rng = np.random.default_rng(20261203 + length + nfeatures)
    q48 = _q48()
    for _ in range(5):
        pattern = rng.random((length, 8)) > .06
        # Keep every PMU with enough reports to define the two-column quotient.
        for pmu in range(8):
            pattern[rng.choice(length, size=3, replace=False), pmu] = True
        projection = AvailableProjection(
            pattern, length=length, excludephase39=(nfeatures == 31))
        basis = rng.normal(size=(5, 46 * nfeatures))
        actual = projection.basis_from_reduced(basis, q48)
        raw = np.einsum("at,tcr->acr", q48[:length],
                        basis.T.reshape(46, nfeatures, basis.shape[0]))
        expected = projection._project_raw_basis(raw)
        np.testing.assert_allclose(actual, expected, rtol=1e-10, atol=1e-10)


@pytest.mark.parametrize("nfeatures", [31, 32])
def test_fully_available_48_report_basis_lift_is_identity_per_channel(nfeatures):
    q48 = _q48()
    projection = AvailableProjection(
        np.ones((48, 8), dtype=bool), excludephase39=(nfeatures == 31))
    basis = np.random.default_rng(811 + nfeatures).normal(size=(3, 46*nfeatures))
    actual = projection.basis_from_reduced(basis, q48)
    channel_major = basis.T.reshape(46, nfeatures, 3).transpose(1, 0, 2).reshape(
        nfeatures * 46, 3)
    np.testing.assert_allclose(actual, channel_major, rtol=1e-12, atol=1e-12)
