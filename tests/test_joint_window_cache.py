import numpy as np
import pytest

from models.available_projection import AvailableProjection
from models.joint_recovery import LowRankGaussian
from models.joint_window import (
    _WoodburyHistoryGaussian,
    _log_halfnormal_many,
    _log_halfnormal_many_cached,
)


@pytest.mark.parametrize("include_phase39, expected_channels", [(False, 31), (True, 32)])
def test_cached_geometry_and_history_update_matches_dense_48_report_reference(
        include_phase39, expected_channels):
    rng = np.random.default_rng(61203 + expected_channels)
    availability = np.ones((48, 8), dtype=bool)
    raw = np.zeros((48, 8, 5), dtype=np.float64)
    raw[:, :, 4] = availability
    projection = AvailableProjection(availability, excludephase39=not include_phase39)
    assert projection.dimension == 46*expected_channels
    dimension = projection.dimension

    # The V3 hypothesis bank has fixed source, current-load, pending E and
    # instrument-bias columns for this availability geometry.
    n_hypotheses = 10 + 4 + 1240 + 80
    signatures = rng.normal(scale=.01, size=(dimension, n_hypotheses))
    scales = rng.uniform(.15, 1.2, size=n_hypotheses)
    base = LowRankGaussian(rng.normal(scale=.02, size=(dimension, 7)), noise_variance=.8)
    base_inv_h = base.solve(signatures)
    base_norm_h = np.sum(signatures*base_inv_h, axis=0)
    residual = rng.normal(size=dimension)

    # The three cases cover the no-history covariance and one or two accepted
    # pulse signatures, as in the online reader.
    for history_count in (0, 1, 2):
        history = rng.normal(scale=.02, size=(dimension, history_count))
        cached = _WoodburyHistoryGaussian(base, history)
        dense_factors = np.column_stack((base.factors, history))
        dense = LowRankGaussian(dense_factors, noise_variance=base.noise_variance)
        fast_scores = _log_halfnormal_many_cached(
            residual, signatures, scales, cached, base_inv_h, base_norm_h)
        dense_scores = _log_halfnormal_many(residual, dense, signatures, scales)
        assert np.allclose(fast_scores[0], dense_scores[0], rtol=1e-9, atol=1e-9)
        assert np.allclose(fast_scores[1], dense_scores[1], rtol=1e-9, atol=1e-9)
        assert np.isclose(cached.logpdf(residual), dense.logpdf(residual), rtol=1e-9, atol=1e-9)


@pytest.mark.parametrize("include_phase39", [False, True])
def test_integrated_v3_score_matches_dense_reference_with_zero_one_two_pulses(
        include_phase39, monkeypatch):
    from collections import OrderedDict
    import models.joint_window as module
    from models.joint_recovery import LENGTH
    from models.joint_window import JointTorque

    rng = np.random.default_rng(7031 + int(include_phase39))
    features = 32 if include_phase39 else 31
    d = (LENGTH-2)*features
    reader = object.__new__(JointTorque)
    reader.weights = {
        "pending_electrical_rivals": True,
        "include_current_phase39": include_phase39,
        "basis": rng.normal(scale=.005, size=(5, d)),
        "eigenvalues": np.asarray([.4, .25, .15, .1, .05]),
        "noise_scale": .8,
        "native_response": rng.normal(scale=.001, size=(10, 31, 8, 4)),
        "native_sites": np.asarray([f"BUS{i}" for i in range(10)]),
        "load_signatures": rng.normal(scale=.005, size=(4, d)),
        "pulse_mean": 1., "pulse_variance": .2,
        "pulse_scale": .7, "load_scale": .6, "bias_scale": .3,
        "bias_log_voltage": .015, "bias_current_A": 25.,
    }
    reader.geometry = OrderedDict()
    reader.pulses = []
    n_pending = 1240
    reader._pending_electrical_bank = {
        "reduced": rng.normal(scale=.003, size=(n_pending, 46*features)),
        "logweights": np.full(n_pending, -np.log(n_pending)),
        "identities": [(code, f"SITE{j%20}", j%2, 1+(j%3), -1 if j%2 else 1)
                       for j in range(n_pending)
                       for code in (1, 2, 4)][:n_pending],
    }
    window = rng.normal(scale=.005, size=(48, 8, 5))
    window[:, :, 4] = 1.
    # PMU 39 current phase is precisely the extra coordinate in the 32-channel case.
    projection = AvailableProjection(window[:, :, 4] > .5, excludephase39=not include_phase39)
    assert projection.dimension == 46*features

    class DenseHistoryGaussian:
        def __init__(self, base, history_factors):
            self.base = base
            self.history_factors = history_factors
            self.dense = LowRankGaussian(np.column_stack((base.factors, history_factors)),
                                         noise_variance=base.noise_variance)
        def solve(self, value): return self.dense.solve(value)
        def logpdf(self, value): return self.dense.logpdf(value)

    def dense_many(residual, signatures, scales, covariance, _base_inv, _base_norm):
        return _log_halfnormal_many(residual, covariance.dense, signatures, scales)

    for history_count in (0, 1, 2):
        reader.pulses = [
            {"onset": 3+9*i, "site": f"BUS{i}", "site_index": i,
             "end": None, "scale": 1.}
            for i in range(history_count)]
        fast = reader._score(window, window_start=0)
        with monkeypatch.context() as patch:
            patch.setattr(module, "_WoodburyHistoryGaussian", DenseHistoryGaussian)
            patch.setattr(module, "_log_halfnormal_many_cached", dense_many)
            dense = reader._score(window, window_start=0)
        assert fast is not None and dense is not None
        assert fast[0] == dense[0]
        assert np.allclose(fast[1:4], dense[1:4], rtol=1e-9, atol=1e-9)
        assert np.allclose(fast[5:], dense[5:], rtol=1e-9, atol=1e-9)
        assert len(fast[4]) == len(dense[4]) == history_count
        for actual, reference in zip(fast[4], dense[4], strict=True):
            assert actual[0] == reference[0]
            assert np.allclose(actual[1:], reference[1:], rtol=1e-9, atol=1e-9)
