"""Small linear contract tests for the batched native observer."""
from __future__ import annotations

import numpy as np
from scipy.linalg import block_diag

from models.dynamic_gaussian import StreamingGaussianFilter
from models.native_state_tracker import NativeStateTracker
from models.batched_native_tracker import BatchedNativeTracker


class _Genrou:
    bus = type("Bus", (), {"v": np.array([35])})()


class _System:
    GENROU = _Genrou()


class _AffinePlant:
    def __init__(self):
        self.x = np.array([.2])
        self._base_i = np.zeros(8)
        self.system = _System()
        self.dt = 1.
        self.mode = False
        self.set_calls = 0
        self.lin_calls = 0

    def state(self):
        return self.x.copy()

    def set_state(self, x):
        self.set_calls += 1
        self.x = np.asarray(x, float).copy()

    def measurement_mask(self):
        return np.ones(32, dtype=bool)

    def measurement(self):
        out = np.zeros(32)
        out[0] = self.x[0]
        return out

    def linearize(self):
        self.lin_calls += 1
        F = .55 if self.mode else .85
        H = np.zeros((32, 1))
        H[0, 0] = 1.
        gamma = .7 if self.mode else .5
        return {"F": np.array([[F]]), "Gamma": np.array([[gamma]]),
                "H": H, "physical_mean": self.measurement()}

    def advance(self, dt):
        F = .55 if self.mode else .85
        self.x[0] = F*self.x[0]

    def set_torque(self, torque):
        pass

    def apply_electrical(self, code, site, *, active=True, amplitude=0.):
        self.mode = bool(active)


class _TorquePlant(_AffinePlant):
    def __init__(self):
        super().__init__()
        self.torque = np.zeros(1)

    def advance(self, dt):
        F = .55 if self.mode else .85
        self.x[0] = F*self.x[0]+.4*self.torque[0]

    def set_torque(self, torque):
        self.torque = np.asarray(torque, float).copy()

    def linearize(self):
        result = super().linearize()
        result["Gamma"] = np.array([[.4]])
        return result


def _noise():
    H = np.zeros((32, 1))
    H[0, 0] = .4
    R = np.eye(32)*.5
    R[0, 0] = .08
    return {"scale": np.ones(32), "F": np.array([[.65]]), "H": H,
            "Q": np.array([[.03]]), "P": np.array([[.2]]), "R": R}


def _report(value, *, missing=False):
    report = np.zeros((8, 5))
    report[:, 4] = 1.
    report[0, 0] = value
    if missing:
        report[0, 4] = 0.
    return report


def _tracker(cls, batch_size=1):
    plant = _AffinePlant()
    kwargs = dict(initial_variance=.5, physical_process_variance=.02)
    if cls is BatchedNativeTracker:
        tracker = cls(plant, _noise(), np.zeros(8), batch_size=batch_size, **kwargs)
    else:
        tracker = cls(plant, _noise(), np.zeros(8), **kwargs)
    return tracker


def _known_static_bias(tracker):
    """Add a fixed accepted class-7 amplitude to the affine state."""
    old_n = tracker.n
    tracker.filter = StreamingGaussianFilter(
        np.r_[tracker.filter.mean, 1.],
        block_diag(tracker.filter.covariance, np.zeros((1, 1))))
    tracker.inputs.append(dict(code=7, site=2, onset=0, unit=1.))
    tracker.n += 1
    tracker.Q = block_diag(tracker.Q, np.zeros((1, 1)))
    assert len(tracker.filter.mean) == old_n+1
    if isinstance(tracker, BatchedNativeTracker):
        tracker._batch_lin = tracker.plant.linearize()
        tracker.previous_linearization = tracker._batch_lin
        tracker._native_amp_anchor = tracker.filter.mean[tracker.np+tracker.nn:].copy()


def test_batched_linear_filter_matches_reportwise_with_missing_mode_switch_and_static_input():
    sequential = _tracker(NativeStateTracker)
    batched = _tracker(BatchedNativeTracker, batch_size=3)
    _known_static_bias(sequential)
    _known_static_bias(batched)
    reports = [_report(.5), _report(.7, missing=True), _report(.2),
               _report(.4), _report(.8), _report(.3, missing=True)]
    for i, report in enumerate(reports):
        if i == 3:
            sequential.queue_electrical(1, "BUS2", active=True)
            batched.queue_electrical(1, "BUS2", active=True)
        sequential.step(report)
        batched.step(report)
        np.testing.assert_allclose(batched.filter.mean, sequential.filter.mean,
                                   atol=2e-10, rtol=2e-10)
        np.testing.assert_allclose(batched.filter.covariance, sequential.filter.covariance,
                                   atol=2e-10, rtol=2e-10)
    assert batched.plant.lin_calls < sequential.plant.lin_calls
    assert batched.plant.set_calls < sequential.plant.set_calls


def test_pending_after_observation_flushes_and_changes_next_transition():
    tracker = _tracker(BatchedNativeTracker, batch_size=4)
    tracker.step(_report(.3))
    tracker.queue_electrical(1, "BUS2", after_observation=True)
    row = tracker.step(_report(.5))
    assert row["F"][0, 0] == .85
    assert tracker.previous_linearization["F"][0, 0] == .55
    third = tracker.step(_report(.2))
    assert third["F"][0, 0] == .55
    np.testing.assert_array_equal(row["Gamma_in"], [[.5]])
    np.testing.assert_array_equal(row["Gamma"], [[.7]])


def test_flush_preserves_filter_moments_and_projects_posterior_mean():
    tracker = _tracker(BatchedNativeTracker, batch_size=5)
    tracker.step(_report(.3))
    tracker.step(_report(.9))
    mean, cov = tracker.filter.mean.copy(), tracker.filter.covariance.copy()
    tracker.flush()
    np.testing.assert_array_equal(tracker.filter.mean, mean)
    np.testing.assert_array_equal(tracker.filter.covariance, cov)
    np.testing.assert_allclose(tracker.plant.state(), mean[:tracker.np], atol=1e-12)


def test_batch_offset_preserves_updated_input_amplitude_against_native_anchor():
    plant = _TorquePlant()
    tracker = BatchedNativeTracker(plant, _noise(), np.zeros(8), batch_size=4,
                                   initial_variance=1e-10, physical_process_variance=0.)
    tracker.inputs.append(dict(code=3, site=35, onset=0, unit=.1))
    tracker.n += 1
    tracker.Q = block_diag(tracker.Q, np.zeros((1, 1)))
    tracker.filter = StreamingGaussianFilter(
        np.r_[tracker.filter.mean, .2],
        block_diag(tracker.filter.covariance, np.zeros((1, 1))))
    tracker._refresh_tangent()
    tracker.step(_report(.2))
    # The native plant continues to hold 0.2 during this epoch. The Gaussian
    # input mean changes to 2.0 before the second transition.
    tracker.filter.mean[-1] = 2.
    row = tracker.step(_report(.25))
    expected = .85*.2+(.4*.1)*2.
    assert np.isclose(row["prior_mean"][0], expected, atol=2e-7)
