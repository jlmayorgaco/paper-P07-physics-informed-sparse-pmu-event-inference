import numpy as np
from scipy.stats import multivariate_normal

from models.joint_recovery import (LENGTH, QNULL, LowRankGaussian,
                                   conditional_model, feature_indices,
                                   observation_mask, project, N_FULL_CHANNELS,
                                   native_amplitude_ratio, _fit_covariance,
                                   _contiguous_null_peaks, _calibration_event_matches,
                                   _bias_amplitude_moments, load_weights)


def test_low_rank_gaussian_matches_independent_dense_calculation():
    rng = np.random.default_rng(31)
    f = rng.normal(size=(15, 4)) * .3
    y = rng.normal(size=15)
    rho = .37
    model = LowRankGaussian(f, noise_variance=rho)
    dense = rho*np.eye(15) + f @ f.T
    assert np.isclose(model.logpdf(y), multivariate_normal.logpdf(y, cov=dense), atol=1e-10)
    assert np.allclose(model.solve(y), np.linalg.solve(dense, y), atol=1e-10)


def test_projected_white_noise_identity_and_mask_before_reduction():
    rng = np.random.default_rng(32)
    raw = np.zeros((LENGTH, 8, 5))
    raw[:, :, 4] = 1
    raw[:, 0, 4] = 0
    _, mask = observation_mask(raw)
    draws = np.stack([project(rng.normal(size=(LENGTH, 8, 4)), mask) for _ in range(350)])
    flat = draws.reshape(-1, mask.sum())
    assert np.allclose(np.cov(flat, rowvar=False), np.eye(mask.sum()), atol=.045)
    # Principal selection from a correlated full covariance, in the exact
    # time-major coordinate map used by the masked likelihood.
    d = QNULL.shape[1]*N_FULL_CHANNELS
    g = rng.normal(size=(d, 8))
    full = np.eye(d) + g @ g.T
    ix = feature_indices(mask)
    reduced = full[np.ix_(ix, ix)]
    assert np.allclose(reduced, np.eye(len(ix)) + g[ix] @ g[ix].T)
    assert np.linalg.eigvalsh(reduced).min() > 0


def test_active_pulse_memory_is_a_proper_covariance_component():
    mask = np.ones((8, 4), dtype=bool)
    mask[-1, 3] = False
    d = len(feature_indices(mask))
    weights = {"basis": np.zeros((1, QNULL.shape[1]*N_FULL_CHANNELS)), "eigenvalues": np.array([0.]),
               "pulse_variance": .4, "noise_scale": 1.}
    h = np.linspace(-1, 1, d)
    model = conditional_model(weights, mask, [h])
    explicit = np.eye(d) + .4*np.outer(h, h)
    x = np.sin(np.arange(d))
    assert np.isclose(model.logpdf(x), multivariate_normal.logpdf(x, cov=explicit), atol=1e-9)
    pulse = {"site": "BUS30", "onset": 100, "end": None, "amplitude_prior": (.8, .4)}
    memory = [pulse]
    pulse["end"] = 130
    assert memory == [pulse] and memory[0]["end"] == 130


def test_truth_strength_is_relative_to_native_bank_dose():
    # build_native_bank applies +0.10 pu shaft torque and a +10% load step.
    assert native_amplitude_ratio(3, .10) == 1.0
    assert native_amplitude_ratio(3, .05) == .5
    assert native_amplitude_ratio(4, .10) == 1.0


def test_bias_amplitude_moments_preserve_overlay_units_and_count_views():
    rms, mean, variance, count = _bias_amplitude_moments([.5, 1.5])
    assert np.isclose(rms, np.sqrt(1.25))
    assert np.isclose(mean, 1.)
    assert np.isclose(variance, .5)  # ddof=1 sample variance
    assert count == 2
    # Empty TRAIN overlays use the exact historical unit half-normal moments.
    tau, mu, var, count = _bias_amplitude_moments([])
    assert tau == 1. and count == 0
    assert np.isclose(mu, np.sqrt(2/np.pi))
    assert np.isclose(var, 1-2/np.pi)


def test_legacy_weight_loading_falls_back_to_halfnormal_moments(tmp_path):
    path = tmp_path / "legacy.npz"
    np.savez(path, basis=np.zeros((1, 10)), eigenvalues=np.zeros(1),
        native_response=np.zeros((1, 31, 8, 4)), native_sites=np.array(["site"]),
        native_load_response=np.zeros((1, 31, 8, 4)), native_load_sites=np.array(["load"]),
        load_mean=1., load_variance=.2, native_load_dose=.1,
        load_signatures=np.zeros((1, 5)), pulse_mean=1., pulse_variance=.2,
        pulse_scale=1., load_scale=1., native_torque_dose=.1, native_load_fraction=.1,
        bias_scale=.7, bias_log_voltage=.015, bias_current_A=25., threshold=np.inf,
        noise_scale=1.)
    weights = load_weights(path)
    assert np.isclose(float(weights["bias_mean"]), .7*np.sqrt(2/np.pi))
    assert np.isclose(float(weights["bias_variance"]), .49*(1-2/np.pi))
    assert int(weights["bias_strength_count"]) == 0


def test_physical_whitening_ledoit_wolf_returns_positive_excess_and_rho():
    rng = np.random.default_rng(41)
    physical = rng.normal(size=(40, 18))*.15
    x = rng.normal(size=(70, 18)) + rng.normal(size=(70, 2)) @ rng.normal(size=(2, 18))*.4
    basis, eigenvalues, shrinkage, rho = _fit_covariance(x, physical, rank=5)
    assert basis.shape[1] == 18
    assert 0 <= shrinkage <= 1
    assert rho > 0 and np.all(eigenvalues > 0)
    approx = rho*np.eye(18) + basis.T @ (eigenvalues[:, None]*basis)
    assert np.linalg.eigvalsh(approx).min() > 0


def test_calibration_null_peaks_do_not_bridge_vetoed_windows():
    stream = [(10, 1.), (12, 2.), (14, 1000.), None,
              (18, 2000.), (20, 3.), (22, 1.),
              (30, 1.), (32, 10.), (34, 2.)]
    assert _contiguous_null_peaks(stream, torque_onsets=()) == [(32, 10.)]


def test_calibration_event_gate_uses_detection_and_publication_not_early_onset_estimate():
    truth = [{"code": 3, "source": "BUS31", "onset": 100}]
    alarms = [{"code": 3, "source": "BUS31", "onset_est": 79,
               "detected": 104, "published": 104}]
    matched, unused = _calibration_event_matches(truth, alarms)
    assert matched[0][1] == alarms[0]
    assert unused == set()
    too_early = [{"code": 3, "source": "BUS31", "onset_est": 79,
                  "detected": 99, "published": 99}]
    assert _calibration_event_matches(truth, too_early)[0][0][1] is None
    late_publication = [{"code": 3, "source": "BUS31", "onset_est": 110,
                         "detected": 145, "published": 146}]
    assert _calibration_event_matches(truth, late_publication)[0][0][1] is None


def _physical_cluster_manual(groups, physical):
    g = len(groups)
    covariances = [x.T @ x/len(x) for x in groups]
    s = sum(covariances)/g
    target = np.eye(s.shape[0]) + physical.T@physical/len(physical)
    beta = (sum(np.sum(c*c) for c in covariances)-g*np.sum(s*s))/(g*(g-1))
    distance = np.sum((s-target)**2)
    lam = np.clip(beta/distance, 0., 1.) if distance > 0 else 0.
    residual = (1-lam)*s + lam*(physical.T@physical/len(physical))
    return float(lam), target, residual


def test_parent_cluster_shrinkage_matches_dense_formula_and_fixed_floor():
    rng = np.random.default_rng(47)
    d = 8
    groups = [rng.normal(size=(n, d))*scale for n, scale in ((2, .4), (4, 1.1), (3, .7), (2, 1.5))]
    physical = rng.normal(size=(13, d))*.25
    x = np.concatenate(groups)
    basis, values, shrinkage, rho, diagnostics = _fit_covariance(
        x, physical, rank=3, groups=groups, covariance_kind="physical_cluster",
        return_diagnostics=True)
    expected_lambda, target, residual = _physical_cluster_manual(groups, physical)
    np.testing.assert_allclose(shrinkage, expected_lambda, atol=1e-12)
    np.testing.assert_allclose(rho, max(expected_lambda, 1e-8), atol=1e-12)
    eig, vec = np.linalg.eigh(residual)
    order = np.argsort(eig)[::-1][:3]
    keep = eig[order] > 1e-10
    np.testing.assert_allclose(values, eig[order][keep], rtol=1e-10, atol=1e-10)
    np.testing.assert_allclose(basis, vec[:, order[keep]].T, rtol=1e-10, atol=1e-10)
    represented = rho*np.eye(d) + basis.T@(values[:, None]*basis)
    assert np.linalg.eigvalsh(represented).min() > 0
    assert diagnostics["floor_is_target_weight"] is True
    assert diagnostics["residual_trace_omitted"] >= 0
    assert np.trace(target)/d > rho
    assert not np.isclose(rho, np.trace(target)/d)


def test_parent_window_replication_does_not_change_equal_parent_shrinkage():
    rng = np.random.default_rng(48)
    d = 6
    g1, g2, g3 = [rng.normal(size=(3, d))*s for s in (.3, .8, 1.4)]
    physical = rng.normal(size=(10, d))*.2
    groups_a = [g1, g2, g3]
    groups_b = [np.concatenate([g1, g1]), g2, g3]
    x_a, x_b = np.concatenate(groups_a), np.concatenate(groups_b)
    a = _fit_covariance(x_a, physical, rank=3, groups=groups_a,
                        covariance_kind="physical_cluster", return_diagnostics=True)
    b = _fit_covariance(x_b, physical, rank=3, groups=groups_b,
                        covariance_kind="physical_cluster", return_diagnostics=True)
    np.testing.assert_allclose(a[2], b[2], rtol=1e-12, atol=1e-12)
    np.testing.assert_allclose(a[3], b[3], rtol=1e-12, atol=1e-12)
    np.testing.assert_allclose(a[0], b[0], rtol=1e-10, atol=1e-10)
    np.testing.assert_allclose(a[1], b[1], rtol=1e-10, atol=1e-10)
    assert a[4]["parents"] == b[4]["parents"] == 3
