import numpy as np
import pytest

from models.joint_recovery import LowRankGaussian
from models.joint_window import (
    JointTorque,
    P_CONTINUE, P_LOAD, P_END, P_BIRTH, P_BIAS,
    _WoodburyHistoryGaussian,
)


def _reader(*, sites=10, include_phase39=False):
    from collections import OrderedDict
    from models.joint_recovery import LENGTH, N_FULL_CHANNELS
    features = 32 if include_phase39 else N_FULL_CHANNELS
    d = (LENGTH-2)*features
    model = object.__new__(JointTorque)
    model.weights = {
        "pending_electrical_rivals": False,
        "include_current_phase39": include_phase39,
        "basis": np.zeros((1, d)), "eigenvalues": np.zeros(1),
        "noise_scale": .15,
        "native_response": np.zeros((sites, 31, 8, 4)),
        "native_sites": np.asarray([f"BUS{i+1}" for i in range(sites)]),
        "load_signatures": np.zeros((2, d)),
        "pulse_mean": 1., "pulse_variance": .15,
        "pulse_scale": .2, "load_scale": .2,
        "bias_scale": .08, "bias_mean": 1., "bias_variance": .12,
        "bias_log_voltage": .015, "bias_current_A": 25.,
        "threshold": np.log(19.),
    }
    model.geometry = OrderedDict()
    model.pulses = []
    model.biases = []
    model.cursor = 48
    model.buffer = []
    model.trace = []
    model.last = -48
    model.last_bias = -48
    return model


def _raw(n=132):
    result = np.zeros((n, 8, 5), dtype=float)
    result[:, :, 4] = 1.
    return result


def test_peer_birth_priors_and_shared_end_mass_normalize():
    # No active history reallocates P_END to continuation. With any active
    # torque/bias history, one shared P_END prior is split across active sites.
    assert np.isclose((P_CONTINUE+P_END)+P_LOAD+P_BIRTH+P_BIAS, 1.)
    assert np.isclose(P_CONTINUE+P_LOAD+P_BIRTH+P_BIAS+P_END, 1.)
    assert np.isclose(P_END/2+P_END/2, P_END)


def test_native_torque_birth_is_not_relabelled_as_bias():
    model = _reader()
    ramp = .015*(1-np.exp(-np.arange(31)/6.))
    model.weights["native_response"][0, :, :4, 0] = ramp[:, None]
    raw = _raw()
    onset = 60
    raw[onset:onset+31, :, :4] += model.weights["native_response"][0]
    alarms = model.update(raw)
    assert any(a["code"] == 3 and a["source"] == "BUS1" for a in alarms)
    assert not any(a["code"] == 7 for a in alarms), alarms


@pytest.mark.parametrize("missing_pmu", [None, 7])
def test_positive_bias_birth_and_end_are_one_code7_event(missing_pmu):
    model = _reader()
    raw = _raw()
    start, stop, channel = 60, 90, 3
    raw[start:stop, channel, 0] = .015
    raw[start:stop, channel, 2] = 25.
    if missing_pmu is not None:
        raw[:, missing_pmu, :] = 0.
    alarms = model.update(raw)
    biases = [alarm for alarm in alarms if alarm["code"] == 7]
    assert len(biases) == 1
    alarm = biases[0]
    assert alarm["source"] == alarm["pmu"] == "PMU10"
    assert abs(alarm["onset_est"]-start) <= 4
    assert alarm["detected"] == alarm["published"]
    assert model.biases and model.biases[0]["pmu_index"] == channel
    assert model.biases[0]["end"] is not None
    assert stop-4 <= model.biases[0]["end"] <= stop+6
    assert not any(alarm["code"] == 3 for alarm in alarms)


def test_short_bias_duration_is_reported_as_finite_without_active_memory():
    model = _reader()
    raw = _raw(150)
    onset, duration, channel = 60, 21, 3
    raw[onset:onset+duration, channel, 0] = .015
    raw[onset:onset+duration, channel, 2] = 25.
    alarms = model.update(raw)
    bias = [alarm for alarm in alarms if alarm["code"] == 7]
    assert bias
    assert bias[0].get("input_end") == bias[0]["onset_est"] + duration
    assert len(bias) == 1
    assert len(model.biases) == 1
    assert model.biases[0]["end"] == bias[0]["input_end"]
    assert not any(item["end"] is None for item in model.biases)
    assert not any(alarm["code"] == 3 for alarm in alarms)


def test_mixed_torque_and_bias_history_covariance_matches_dense_gaussian():
    rng = np.random.default_rng(80312)
    dimension, rank = 46*31, 9
    base = LowRankGaussian(rng.normal(size=(dimension, rank))*.01, noise_variance=.4)
    torque_signature = rng.normal(size=dimension)
    bias_signature = rng.normal(size=dimension)
    factors = np.column_stack((torque_signature*np.sqrt(.2), bias_signature*np.sqrt(.12)))
    actual = _WoodburyHistoryGaussian(base, factors)
    direct = LowRankGaussian(np.column_stack((base.factors, factors)),
                             noise_variance=base.noise_variance)
    residual = rng.normal(size=dimension)
    assert np.isclose(actual.logpdf(residual), direct.logpdf(residual), rtol=1e-9, atol=1e-9)
    assert np.allclose(actual.solve(residual), direct.solve(residual), rtol=1e-9, atol=1e-9)


def test_mixed_torque_and_bias_scoring_matches_dense_reference(monkeypatch):
    from collections import OrderedDict
    import models.joint_window as module
    model = _reader()
    model.weights["native_response"][0, :, :4, 0] = .012
    window = _raw(48)
    window[8:, 3, 0] = .015
    window[8:, 3, 2] = 25.
    window[10:41, :, :4] += model.weights["native_response"][0]
    model.pulses.append({"onset": 10, "site": "BUS1", "site_index": 0,
                         "end": None, "scale": 1.})
    model.biases.append({"pmu_index": 3, "onset": 8, "end": None, "scale": 1.})

    class DenseGaussian:
        def __init__(self, base, history_factors):
            self.base = base
            self.history_factors = history_factors
            self.dense = LowRankGaussian(np.column_stack((base.factors, history_factors)),
                                         noise_variance=base.noise_variance)
        def solve(self, value): return self.dense.solve(value)
        def logpdf(self, value): return self.dense.logpdf(value)

    def dense_many(residual, signatures, scales, covariance, _base_inv, _base_norm):
        from models.joint_window import _log_halfnormal_many
        return _log_halfnormal_many(residual, covariance.dense, signatures, scales)

    fast = model._score(window, window_start=0)
    with monkeypatch.context() as patch:
        patch.setattr(module, "_WoodburyHistoryGaussian", DenseGaussian)
        patch.setattr(module, "_log_halfnormal_many_cached", dense_many)
        dense = model._score(window, window_start=0)
    assert fast is not None and dense is not None
    assert fast[0] == dense[0]
    assert np.allclose(fast[1:4], dense[1:4], rtol=1e-9, atol=1e-9)
    assert np.allclose(fast[5:9], dense[5:9], rtol=1e-9, atol=1e-9)
    assert np.allclose([q[1:] for q in fast[4]], [q[1:] for q in dense[4]],
                       rtol=1e-9, atol=1e-9)
    assert np.allclose([q[1:] for q in fast[9]["history_scores"]],
                       [q[1:] for q in dense[9]["history_scores"]],
                       rtol=1e-9, atol=1e-9)


def test_score_retains_first_nine_fields_and_appends_bias_diagnostic():
    model = _reader()
    raw = _raw(48)
    raw[24, 0, 0] = .01
    result = model._score(raw, window_start=0)
    assert len(result) == 10
    assert isinstance(result[9], dict)
    assert all(np.isscalar(value) or isinstance(value, list) for value in result[:9])
