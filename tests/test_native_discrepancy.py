import numpy as np

from models.native_discrepancy import (
    NativeDiscrepancy,
    fit_native_discrepancy,
    known_noise_covariances,
)
from scripts.fit_native_discrepancy import (
    _measurement_residual,
    _prediction_to_model,
    _raw_to_model,
    select_balanced_training_parents,
)


def _noise_model(d=3):
    F = np.diag([.5, .2])
    P = np.eye(2)
    H = np.arange(1, d * 2 + 1, dtype=float).reshape(d, 2) / 10
    R = np.eye(d) * .03
    return {"F": F, "P": P, "H": H, "R": R}


def test_known_noise_covariance_matches_state_space_formula():
    noise = _noise_model()
    c0, c1 = known_noise_covariances(noise)
    assert np.allclose(c0, noise["H"] @ noise["P"] @ noise["H"].T + noise["R"])
    assert np.allclose(c1, noise["H"] @ noise["F"] @ noise["P"] @ noise["H"].T)


def test_fit_does_not_count_known_sensor_noise_twice():
    rng = np.random.default_rng(1937)
    nparent, nt, d = 12, 400, 3
    c0 = np.diag([.3, .2, .1])
    c1 = np.zeros((d, d))
    L = np.linalg.cholesky(c0)
    x = np.stack([rng.normal(size=(nt, d)) @ L.T for _ in range(nparent)])
    fit = fit_native_discrepancy(x, c0, c1)
    assert np.linalg.norm(fit.stationary_covariance) < .15
    assert np.linalg.norm(fit.process_covariance) < .15
    assert fit.diagnostics["sensor_noise_double_counted"] is False


def test_fit_estimates_stable_colored_discrepancy_and_augment_keeps_R():
    rng = np.random.default_rng(812)
    nparent, nt, d = 20, 500, 2
    sensor = np.eye(d) * .015
    A = np.diag([.62, .35])
    Q = np.diag([.12, .05])
    x = np.zeros((nparent, nt, d))
    for p in range(nparent):
        e = np.zeros((nt, d))
        for t in range(1, nt):
            e[t] = A @ e[t-1] + rng.multivariate_normal(np.zeros(d), Q)
        x[p] = e + rng.multivariate_normal(np.zeros(d), sensor, size=nt)
    fit = fit_native_discrepancy(x, sensor, np.zeros_like(sensor))
    assert max(abs(np.linalg.eigvals(fit.transition))) < 1
    assert np.min(np.linalg.eigvalsh(fit.stationary_covariance)) > -1e-10
    assert np.min(np.linalg.eigvalsh(fit.process_covariance)) > -1e-10
    R = np.eye(d) * .04
    augmented = fit.augment(np.eye(4), np.ones((d, 4)), np.eye(4) * .1, R)
    assert augmented["F"].shape == (4 + d, 4 + d)
    assert augmented["H"].shape == (d, 4 + d)
    assert np.array_equal(augmented["R"], R)
    assert np.allclose(augmented["measurement_offset"], fit.mean)


def test_save_load_roundtrip(tmp_path):
    d = 2
    model = NativeDiscrepancy(np.array([.1, -.2]), np.eye(d) * .3,
                              np.eye(d) * .4, np.eye(d) * .7,
                              np.eye(d) * .02, {"case": "synthetic"})
    path = tmp_path / "model.npz"
    model.save(path)
    restored = NativeDiscrepancy.load(path)
    assert np.allclose(restored.mean, model.mean)
    assert np.allclose(restored.transition, model.transition)
    assert np.allclose(restored.process_covariance, model.process_covariance)


def test_parent_weighting_is_not_row_weighting():
    # A longer parent must not dominate the global mean just because it has
    # more reports; every parent contributes one mean vector.
    short = np.zeros((2, 5, 1))
    short[1] = 2.
    noise = np.zeros((1, 1))
    fit = fit_native_discrepancy(short, noise, noise)
    assert np.allclose(fit.mean, [1.])


def test_phase_residual_uses_short_circular_difference():
    observed = np.zeros(32)
    predicted = np.zeros(32)
    # Voltage angle feature uses radians before its .0015 scaling.
    observed[1], predicted[1] = np.deg2rad(179.) / .0015, np.deg2rad(-179.) / .0015
    # Current angle feature uses degrees before its .012 scaling.
    observed[3], predicted[3] = 179. / .012, -179. / .012
    residual = _measurement_residual(observed, predicted)
    assert np.isclose(residual[1] * .0015, np.deg2rad(-2.), atol=1e-12)
    assert np.isclose(residual[3] * .012, -2., atol=1e-12)


def test_current_angle_measurements_remain_degrees_before_scaling():
    raw = np.zeros((720, 8, 5), dtype=float)
    raw[:, :, 4] = 1.
    raw[:, :, 3] = 90.
    observed, _ = _raw_to_model(raw, np.zeros(8), np.ones(8, dtype=complex))
    assert np.allclose(observed[:, 3::4], 90. / .012)
    predicted = np.zeros((720, 32), dtype=float)
    predicted[:, 0::4] = 2.5
    predicted[:, 2::4] = -3.25
    predicted[:, 3::4] = 90. / .012
    roundtrip = _prediction_to_model(predicted)
    assert np.allclose(roundtrip[:, 0::4], predicted[:, 0::4])
    assert np.allclose(roundtrip[:, 2::4], predicted[:, 2::4])
    assert np.allclose(roundtrip[:, 3::4], 90. / .012)


def test_balanced_parent_selection_is_unique_and_fixed_by_code_and_block():
    rows = []
    for block in (0, 5, 10, 15):
        for code in (1, 2, 3, 4):
            rows.append({"split": "train", "arm": "physical", "block": block,
                         "parent": f"parent-{block}-{code}",
                         "physical_truth": [{"code": code, "source": f"s{code}"}]})
    selected = select_balanced_training_parents(rows)
    assert len(selected) == 16
    assert len({x["row"]["parent"] for x in selected}) == 16
    assert [(x["row"]["physical_truth"][0]["code"], x["row"]["block"])
            for x in selected] == [(code, block) for code in (1, 2, 3, 4)
                                   for block in (0, 5, 10, 15)]


def test_irregular_report_stride_does_not_create_fake_lag_one_pairs():
    rng = np.random.default_rng(91)
    x = rng.normal(size=(4, 8, 2))
    t = np.array([[0, 1, 7, 8, -1, -1, -1, -1],
                  [0, 1, 4, 5, -1, -1, -1, -1],
                  [2, 3, 9, 10, -1, -1, -1, -1],
                  [1, 2, 8, 9, -1, -1, -1, -1]])
    mask = np.broadcast_to((t >= 0)[:, :, None], x.shape)
    fit = fit_native_discrepancy(x, np.zeros((2, 2)), np.zeros((2, 2)),
                                 masks=mask, time_indices=t)
    # Two true adjacent pairs per parent; the large stride gaps are excluded.
    assert fit.diagnostics["true_consecutive_lag1_pairs"] == 8


def test_one_step_sampling_adds_real_adjacent_pairs_around_each_stride_anchor():
    from scripts.fit_native_discrepancy import one_step_source_indices, lag_pair_segment_coverage

    sources = one_step_source_indices(stride=6, sample_count=20)
    targets = [k + 1 for k in sources]
    assert 5 in sources and 6 in sources
    assert 6 in targets and 7 in targets
    assert all(0 <= k < 19 for k in sources)
    assert sum(b - a == 1 for a, b in zip(targets, targets[1:])) == 3
    assert sources == sorted(set(sources))
    assert lag_pair_segment_coverage([4, 5, 6, 7, 11, 12], onset=6, end=10) == {
        "pre_event": 2, "event_active": 1, "post_clear": 1}
