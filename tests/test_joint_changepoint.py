"""Structural and causal checks for the joint changepoint candidate.

These tests use synthetic arrays and do not report model performance.
"""
import numpy as np
import pytest

from models.joint_changepoint import JointChangePoint
from models.joint_recovery import LowRankGaussian
from models.available_projection import AvailableProjection
from models.joint_window import JointTorque, _WoodburyHistoryGaussian
from models.positive_gaussian import log_evidence, posterior_mean
from models.joint_recovery import QNULL


def test_onset_grid_is_last_24_positions_of_shared_48_window():
    onsets = JointChangePoint._onset_grid(100)
    np.testing.assert_array_equal(onsets, np.arange(124, 148))
    assert len(onsets) == 24


def test_latest_window_only_contract_is_explicit():
    reader = JointChangePoint.__new__(JointChangePoint)
    reader.weights_path = None
    reader.weights = {}
    reader.pulses = []
    reader.biases = []
    reader.cursor = 0
    reader._last_prefix = None
    reader.last_alarm = -1
    reader.latest_window_only = True
    reader.geometry = {}
    reader._signature_helper = None
    assert reader.latest_window_only is True


def test_source_ranking_marginalizes_onset_before_selecting_source():
    # Source A has one high-likelihood onset; source B has consistent support
    # across the aperture. This guards against max-onset/source early selection.
    evidence = np.full((24, 2), -4.0)
    evidence[0, 0] = 4.0
    evidence[1:, 1] = 1.0
    marginals = JointChangePoint._source_marginals(evidence)
    assert int(np.argmax(marginals)) == 1
    assert marginals.shape == (2,)


def test_source_marginal_rejects_malformed_candidate_matrix():
    with pytest.raises(ValueError, match="onset-by-source"):
        JointChangePoint._source_marginals(np.empty((0, 3)))


def test_map_label_odds_compare_against_each_other_source_label():
    labels = {("torque", "BUS31"): -1.0, ("torque", "BUS39"): -1.1,
              ("bias", 2): -1.2, ("continue", ""): -2.0}
    chosen, odds, posterior = JointChangePoint._map_label(labels)
    assert chosen == ("torque", "BUS31")
    assert odds == pytest.approx(-1.-np.logaddexp.reduce([-1.1, -1.2, -2.0]))
    assert 0 < posterior < 1


def test_end_grid_never_proposes_an_endpoint_before_birth():
    assert JointChangePoint._end_grid(np.arange(24, 48), 39, 45) == list(range(39, 46))
    assert JointChangePoint._end_grid(np.arange(24, 48), 49, 50) == []


@pytest.mark.parametrize("family,code,relative", [("torque", 3, 35), ("bias", 7, 46), ("torque", 3, 45)])
def test_published_and_remembered_birth_times_use_absolute_report_coordinates(monkeypatch, family, code, relative):
    class Mask:
        @staticmethod
        def apply(raw): return np.zeros(3)
    reader = JointChangePoint.__new__(JointChangePoint)
    reader.weights = {"pulse_mean": 1., "pulse_variance": .01,
                      "bias_mean": 1., "bias_variance": .01,
                      "load_mean": 1., "load_variance": .01, "threshold": 0.}
    reader.pulses, reader.biases = [], []
    reader.last_alarm = -1
    geom = {"mask": Mask(), "live_pmus": (7,), "torque_ids": [("BUS31", relative if code == 3 else 45)],
            "bias_ids": [(7, 46, None)], "load_ids": [("BUS2", 47, 1)]}
    monkeypatch.setattr(reader, "_geometry", lambda pattern: geom)
    cov = _WoodburyHistoryGaussian(LowRankGaussian(np.empty((3, 0)), 1.))
    monkeypatch.setattr(reader, "_history", lambda y, start, g: (y, cov, [], [], [], [], [], []))
    monkeypatch.setattr(reader, "_cached_stats", lambda r, cov, g, name, **kwargs:
                        (np.array([100. if name == family else -100.]), np.array([1.])))
    raw = np.zeros((260, 8, 5)); raw[:, :, 4] = 1.
    event = reader._score(raw)
    expected = 260-48+relative
    if code == 3 and 259-expected < 10:
        assert event is None
        assert reader.pulses == []
        return
    assert event["code"] == code
    assert event["onset_est"] == expected
    assert event["published"] == 259
    remembered = reader.pulses if code == 3 else reader.biases
    assert remembered[0]["onset"] == expected


def test_shifted_load_signature_starts_at_candidate_onset():
    response = np.ones((6, 8, 4))
    raw = JointChangePoint._load_raw_signature(response, onset=31, sign=-1)
    assert raw.shape == (48, 8, 4)
    assert not raw[:31].any()
    assert np.all(raw[31:37] == -1.)
    # Native step response is clamped at its final report, as at runtime.
    assert np.all(raw[37:] == -1.)


def test_history_uses_training_means_not_birth_posterior_amplitude():
    class Mask:
        @staticmethod
        def apply(values):
            return np.asarray(values).reshape(-1)

    class SignatureHelper:
        @staticmethod
        def _pulse_signature(*args):
            return np.ones(48*8*4)

    reader = JointChangePoint.__new__(JointChangePoint)
    reader.weights = {"native_response": np.zeros((1, 211, 8, 4)),
                      "native_sites": np.asarray(["BUS2"]),
                      "native_load_response": np.zeros((1, 31, 8, 4)),
                      "native_load_sites": np.asarray(["BUS2"]),
                      "pulse_mean": .6, "pulse_variance": .2,
                      "bias_mean": .8, "bias_variance": .3,
                      "load_mean": 1.0, "load_variance": .1}
    reader.pulses = [{"site": "BUS2", "onset": 10, "end": None, "scale": 9.}]
    reader.biases = [{"pmu_index": 0, "onset": 11, "end": None, "scale": 7.}]
    reader.load_history = []
    reader._signature_helper = SignatureHelper()
    geom = {"mask": Mask(), "base": LowRankGaussian(np.empty((48*8*4, 0)), 1.)}
    result = reader._history(np.zeros(48*8*4), 0, geom)
    residual, cov = result[:2]
    torque_sig = np.ones(48*8*4)
    bias_raw = np.zeros((48, 8, 4))
    bias_raw[11:, 0, 0] = .015
    bias_raw[11:, 0, 2] = 25.
    bias_sig = bias_raw.reshape(-1)
    np.testing.assert_allclose(residual, -.6*torque_sig-.8*bias_sig)
    expected_factors = np.column_stack((np.sqrt(.2)*torque_sig, np.sqrt(.3)*bias_sig))
    np.testing.assert_allclose(cov.history_factors, expected_factors)


def _load_history_reader(history):
    class Mask:
        @staticmethod
        def apply(values):
            return np.asarray(values).reshape(-1)

    class SignatureHelper:
        @staticmethod
        def _pulse_signature(*args):
            return np.zeros(48*8*4)

    response = np.arange(1., 32.)[:, None, None]*np.ones((1, 8, 4))
    reader = JointChangePoint.__new__(JointChangePoint)
    reader.weights = {"native_response": np.zeros((1, 211, 8, 4)),
                      "native_sites": np.asarray(["BUS31"]),
                      "native_load_response": response[None],
                      "native_load_sites": np.asarray(["BUS2"]),
                      "pulse_mean": .9, "pulse_variance": .2,
                      "bias_mean": 1.1, "bias_variance": .3,
                      "load_mean": .7, "load_variance": .25}
    reader.pulses = []
    reader.biases = []
    reader.load_history = []
    reader._signature_helper = SignatureHelper()
    reader.set_load_history(history)
    geom = {"mask": Mask(), "base": LowRankGaussian(np.empty((48*8*4, 0)), 1.)}
    return reader, geom


def test_accepted_load_histories_superpose_with_train_mean_and_variance():
    history = [{"index": 0, "site": "BUS2", "onset": 5, "end": None, "amplitude": 8.},
               {"index": 0, "site": "BUS2", "onset": 12, "end": None, "amplitude": .1}]
    reader, geom = _load_history_reader(history)
    result = reader._history(np.zeros(48*8*4), 0, geom)
    residual, cov, _, _, _, _, items, signatures = result
    assert len(items) == 2
    np.testing.assert_allclose(residual, -.7*(signatures[0]+signatures[1]))
    np.testing.assert_allclose(cov.history_factors,
                               np.column_stack([.5*signatures[0], .5*signatures[1]]))


def test_ended_load_is_retained_and_has_application_removal_tail():
    reader, geom = _load_history_reader([
        {"index": 0, "site": "BUS2", "onset": 0, "end": 10, "amplitude": 100.}])
    result = reader._history(np.zeros(48*8*4), 15, geom)
    _, _, _, _, _, _, items, signatures = result
    assert len(items) == 1  # within the 31-report native restoration tail
    assert np.linalg.norm(signatures[0]) > 0.


def test_load_history_ignores_posterior_amplitude_and_copies_input():
    entry = {"index": 0, "site": "BUS2", "onset": 5, "end": None, "amplitude": .2}
    reader, geom = _load_history_reader([entry])
    entry["end"] = 6
    first = reader._history(np.zeros(48*8*4), 0, geom)
    reader.set_load_history([{**reader.load_history[0], "amplitude": 9999.}])
    second = reader._history(np.zeros(48*8*4), 0, geom)
    assert first[6][0].get("end") is None
    np.testing.assert_allclose(first[0], second[0])
    np.testing.assert_allclose(first[1].history_factors, second[1].history_factors)


def test_cached_base_solves_match_dense_history_woodbury_algebra():
    rng = np.random.default_rng(22)
    dim, rank, nh = 13, 4, 2
    base = LowRankGaussian(rng.normal(size=(dim, rank)), noise_variance=.7)
    history = rng.normal(size=(dim, nh))*.2
    cov = _WoodburyHistoryGaussian(base, history)
    signatures = rng.normal(size=(dim, 5))
    geom = {"slices": {"torque": slice(0, 5)}, "all_h": signatures,
            "base_inv_h": base.solve(signatures),
            "base_norm_h": np.einsum("ij,ij->j", signatures, base.solve(signatures))}
    residual = rng.normal(size=dim)
    got_lbf, got_amp = JointChangePoint._cached_stats(
        residual, cov, geom, "torque", mean=.9, variance=.15)
    dense = (.7*np.eye(dim) + base.factors@base.factors.T + history@history.T)
    inv = np.linalg.inv(dense)
    q = signatures.T@inv@residual
    d = np.einsum("ij,ij->j", signatures, inv@signatures)
    np.testing.assert_allclose(got_lbf, log_evidence(q, d, .9, .15), rtol=1e-11, atol=1e-11)
    np.testing.assert_allclose(got_amp, posterior_mean(q, d, .9, .15), rtol=1e-11, atol=1e-11)


@pytest.mark.parametrize("mask_mode", ["full", "gapped", "outage"])
def test_canonical_batch_projection_matches_direct_available_projection(mask_mode):
    rng = np.random.default_rng(831)
    raw = rng.normal(scale=.002, size=(7, 48, 8, 4))
    time = np.arange(48)
    # Smooth wrapped angles exercise unwrap-before-scaling in both paths.
    raw[:, :, :, 1] = np.linspace(-.4, 4*np.pi, 48)[None, :, None]
    raw[:, :, :, 3] = np.rad2deg(np.linspace(-.6, 4*np.pi, 48))[None, :, None]
    raw *= np.linspace(.7, 1.3, 7)[:, None, None, None]
    pattern = np.ones((48, 8), dtype=bool)
    if mask_mode == "gapped":
        pattern[::3, 1::2] = False
    elif mask_mode == "outage":
        pattern[12:25, 2] = False
        pattern[30:37, 5] = False
        pattern[::4, 6] = False
    projection = AvailableProjection(pattern, excludephase39=False)
    reduced = JointChangePoint._canonicalize_raw_signatures(raw)
    batched = JointChangePoint._project_canonical_bank(projection, raw, reduced)
    direct = np.column_stack([projection.apply(item) for item in raw])
    np.testing.assert_allclose(batched, direct, rtol=1e-9, atol=1e-9)


@pytest.mark.parametrize("onset,end", [(24, 44), (40, 47), (-5, 10), (-5, -2), (46, None)])
def test_canonical_finite_bias_raw_matches_existing_helper(onset, end):
    class RawMask:
        @staticmethod
        def apply(values):
            return np.asarray(values).reshape(-1)

    raw = JointChangePoint._bias_raw_signature(3, onset, end)
    expected = JointTorque._bias_signature(3, onset, end, 0, RawMask()).reshape(48, 8, 4)
    np.testing.assert_array_equal(raw, expected)


def test_precomputed_native_torque_and_load_bank_matches_direct_for_masks():
    rng = np.random.default_rng(831621)
    torque = rng.normal(scale=.002, size=(2, 211, 8, 4))
    load = rng.normal(scale=.002, size=(2, 31, 8, 4))
    for bank in (torque, load):
        bank[:, :, :, 1] = np.cumsum(rng.normal(scale=.025, size=bank[:, :, :, 1].shape), axis=1)
        bank[:, :, :, 3] = np.rad2deg(np.cumsum(
            rng.normal(scale=.025, size=bank[:, :, :, 3].shape), axis=1))
    weights = {"native_response": torque, "native_sites": np.asarray(["BUS31", "BUS39"]),
               "native_load_response": load, "native_load_sites": np.asarray(["BUS3", "BUS4"])}
    bank = JointChangePoint._build_canonical_templates(weights)
    selected = list(range(*bank["boundaries"]["torque"])) + list(
        range(*bank["boundaries"]["load"]))
    raw = bank["raw"][selected]
    reduced = bank["reduced"][selected]
    for mode in ("full", "gapped", "outage"):
        pattern = np.ones((48, 8), dtype=bool)
        if mode == "gapped":
            pattern[::3, 1::2] = False
        elif mode == "outage":
            pattern[12:25, 2] = False
            pattern[30:37, 5] = False
            pattern[::4, 6] = False
        projection = AvailableProjection(pattern, excludephase39=False)
        batched = JointChangePoint._project_canonical_bank(projection, raw, reduced)
        direct = np.column_stack([projection.apply(candidate) for candidate in raw])
        np.testing.assert_allclose(batched, direct, rtol=1e-9, atol=1e-9)


def test_prefix_updates_score_only_new_latest_prefix(monkeypatch):
    reader = JointChangePoint.__new__(JointChangePoint)
    reader.weights_path = None
    reader.weights = {}
    reader.pulses = []
    reader.biases = []
    reader.cursor = 0
    reader.last_alarm = -1
    reader.geometry = {}
    reader._signature_helper = None
    reader._last_prefix = None
    calls = []

    def score(prefix):
        calls.append(len(prefix))
        return {"code": 3, "source": "BUS31", "onset_est": len(prefix)-2}

    monkeypatch.setattr(reader, "_score", score)
    monkeypatch.setattr(reader, "_load", lambda: None)
    short = np.zeros((47, 8, 5), dtype=float)
    assert reader.update(short) == []
    full = np.zeros((48, 8, 5), dtype=float)
    first = reader.update(full)
    assert len(first) == 1
    assert reader.update(full) == []
    assert calls == [48]


def test_transition_in_candidate_onset_aperture_suppresses_birth(monkeypatch):
    reader = JointChangePoint.__new__(JointChangePoint)
    reader.weights_path = None
    reader.weights = {}
    reader.pulses = []
    reader.biases = []
    reader.cursor = 0
    reader.last_alarm = -1
    reader.geometry = {}
    reader._signature_helper = None
    reader._last_prefix = None
    reader._canonical_templates = None
    monkeypatch.setattr(reader, "_score", lambda prefix: pytest.fail("transition must gate scoring"))
    prefix = np.zeros((48, 8, 5), dtype=float)
    assert reader.update(prefix, transitions=((24, 1, "BUS31", False),)) == []


def test_invalid_input_shape_is_rejected():
    reader = JointChangePoint.__new__(JointChangePoint)
    reader.cursor = 0
    reader._last_prefix = None
    with pytest.raises(ValueError, match="T x 8 x 5"):
        reader.update(np.zeros((48, 7, 5)))
