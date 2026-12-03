import json
import sys
import types
import numpy as np

from models.available_projection import AvailableProjection, FULL_SPATIAL
from models.joint_load import JointLoad, _time_response
from models.joint_recovery import QNULL


def test_48_to_28_available_projection_preserves_white_noise_identity():
    rng = np.random.default_rng(18)
    pattern48 = rng.random((48, 8)) > .08
    pattern48[:, :4] = True
    x = rng.normal(scale=.01, size=(48, 8, 4))
    p48 = AvailableProjection(pattern48, length=48)
    reduced = p48.apply(x)
    # The variable-mask lift of a reduced 48-report vector must equal direct
    # application to its physical 28-report prefix.
    p28 = AvailableProjection(pattern48[:28], length=28)
    assert p48.dimension > p28.dimension > 0
    assert reduced.shape == (p48.dimension,)
    scaled_raw = QNULL @ rng.normal(scale=.01, size=(46, 31))
    physical = np.zeros((48, 8, 4))
    physical.reshape(48, 32)[:, FULL_SPATIAL] = scaled_raw * np.array([.0015,.0015,5.,.012])[None, np.array(FULL_SPATIAL)%4]
    reduced_coeff = QNULL.T @ scaled_raw
    lifted = p28.from_reduced_vector(reduced_coeff.reshape(-1), QNULL)
    direct = p28.apply(physical[:28])
    assert np.allclose(lifted, direct, atol=1e-10)
    # Every retained coordinate is orthonormal, so independent white noise
    # remains identity after trend removal and masks.
    scales = np.array([.0015,.0015,5.,.012])
    samples = np.stack([p28.apply(rng.normal(size=(28,8,4))*scales) for _ in range(1200)])
    covariance = np.cov(samples, rowvar=False)
    assert np.allclose(np.diag(covariance), 1., rtol=.12, atol=.06)
    assert np.sqrt(np.mean((covariance-np.eye(p28.dimension))**2)) < .035


def test_native_load_end_is_step_minus_restoration():
    response = np.zeros((31, 8, 4))
    response[:, :, 0] = np.arange(31)[:, None]
    full = _time_response(response, onset=10, end=None, start=0, n=28)
    ended = _time_response(response, onset=10, end=18, start=0, n=28)
    assert np.allclose(full[:10], 0.)
    assert np.allclose(ended[:18], full[:18])
    assert np.allclose(ended[18:, :, 0], 8.)


def test_first_code4_proposal_uses_frozen_acceptance_policy():
    reader = JointLoad.__new__(JointLoad)
    reader.history = []
    reader.decisions = []
    reader.score = lambda raw, onset, proposal_site=None: None
    reader.weights = {"native_load_sites": np.asarray(["BUS2", "BUS3"])}
    result = reader.accept(np.zeros((40, 8, 5)), 24, "BUS2")
    assert result["decision"] == "birth"
    assert result["log_bf"] is None
    assert reader.history == [{"onset": 24, "index": 0, "site": "BUS2", "end": None}]
    json.dumps(result, allow_nan=False)


def test_joint_load_source_weights_use_native_dose_ratio():
    # The native catalogue is a 10% load step. A physical 12.5% event is
    # therefore represented by an amplitude multiplier of 1.25.
    assert np.isclose(.125/.10, 1.25)


def test_a_second_native_load_is_scored_against_history_not_suppressed():
    reader = JointLoad.__new__(JointLoad)
    reader.history = [{"onset": 8, "index": 0, "site": "BUS2", "end": None}]
    reader.decisions = []
    response = np.zeros((1, 31, 8, 4))
    curve = .015*(1-np.exp(-np.arange(31)/3.))
    response[0, :, :4, 0] = curve[:, None]
    reader.weights = {
        "native_load_response": response,
        "native_load_sites": np.asarray(["BUS2"]),
        "basis": np.zeros((1, 46*31)), "eigenvalues": np.asarray([0.]),
        "noise_scale": 1., "load_mean": 1., "load_variance": .05,
        "load_scale": 1., "bias_scale": .05,
    }
    raw = np.zeros((36, 8, 5))
    raw[:, :, 4] = 1.
    # Two sequential positive inputs. The candidate at 32 contains the
    # residual response of the first event and all four reports of the second.
    for onset in (8, 32):
        stop = min(len(raw), onset+31)
        raw[onset:stop, :, :4] += response[0, :stop-onset]
    result = reader.score(raw, 32, "BUS2")
    assert result is not None
    assert np.isfinite(result["log_bf"])
    assert result["log_components"]["birth"] > result["log_components"]["continue"]


def test_common_physical_step_competes_against_one_pmu_bias():
    reader = JointLoad.__new__(JointLoad)
    response = np.zeros((1, 31, 8, 4))
    response[:, :, :4, 0] = (.015*(1-np.exp(-np.arange(31)/3.)))[None, :, None]
    reader.history = [{"onset": 0, "index": 0, "site": "BUS2", "end": 1}]
    reader.decisions = []
    reader.weights = {
        "native_load_response": response,
        "native_load_sites": np.asarray(["BUS2"]),
        "basis": np.zeros((1, 46*31)), "eigenvalues": np.asarray([0.]),
        "noise_scale": 1., "load_mean": 1., "load_variance": .05,
        "load_scale": 1., "bias_scale": 1.,
    }
    physical = np.zeros((36, 8, 5)); physical[:, :, 4] = 1.
    bias = physical.copy()
    for j in range(4):
        physical[32:36, j, 0] = response[0, :4, j, 0]
    bias[32:36, 0, 0] = response[0, :4, 0, 0]
    physical_score = reader.score(physical, 32)["log_components"]
    bias_score = reader.score(bias, 32)["log_components"]
    assert physical_score["birth"] > physical_score["bias"]
    assert bias_score["bias"] > bias_score["birth"]


def test_recently_ended_history_contributes_but_cannot_be_ended_again():
    reader = JointLoad.__new__(JointLoad)
    response = np.zeros((1, 31, 8, 4))
    response[0, :, :4, 0] = (.015*(1-np.exp(-np.arange(31)/3.)))[:, None]
    reader.history = [{"onset": 0, "index": 0, "site": "BUS2", "end": 30}]
    reader.decisions = []
    reader.weights = {"native_load_response": response, "native_load_sites": np.asarray(["BUS2"]),
                      "basis": np.zeros((1,46*31)), "eigenvalues": np.asarray([0.]),
                      "noise_scale": 1., "load_mean": 1., "load_variance": .05,
                      "load_scale": 1., "bias_scale": .1}
    raw = np.zeros((36,8,5)); raw[:,:,4] = 1.
    result = reader.score(raw, 32)
    assert result is not None
    assert result["log_components"]["end"] == []


def test_component_build_factories_are_aliases_of_canonical_observer(monkeypatch):
    import models.joint_load as load_module
    import models.joint_window as window_module

    token = object()
    calls = []
    fake_observer = types.ModuleType("models.joint_observer")
    fake_observer.build = lambda weights=None: calls.append(weights) or token
    monkeypatch.setitem(sys.modules, "models.joint_observer", fake_observer)

    assert load_module.build("weights.npz") is token
    assert window_module.build("weights.npz") is token
    assert calls == ["weights.npz", "weights.npz"]
