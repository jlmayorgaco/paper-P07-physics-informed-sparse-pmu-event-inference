import copy

import numpy as np

from models.dynamic_gaussian import StreamingGaussianFilter
from models.native_input_refinement import refine_input


class _FakePlant:
    def __init__(self):
        self.state_value = np.array([0.])
        self.native_amp_anchor = np.zeros(0)

    def snapshot(self):
        return {"state": self.state_value.copy(), "anchor": self.native_amp_anchor.copy()}

    def restore(self, state):
        self.state_value = state["state"].copy()
        self.native_amp_anchor = state["anchor"].copy()


class _FakeTracker:
    def __init__(self):
        self.plant = _FakePlant()
        self.np, self.nn, self.n = 1, 0, 1
        self.filter = StreamingGaussianFilter(np.array([0.]), np.array([[.2]]))
        self.filter.log_evidence = 0.
        self.filter.report_count = 0
        self.inputs = []
        self.Q = np.zeros((1, 1))
        self.rows = []
        self.index = -1
        self.input_anchor_overrides = {}
        self.pending_electrical = []
        self.pending_after_observation = []
        self.reports_seen = []
        self.readouts_seen = []
        self.applied_events = []
        self._native_amp_anchor = np.zeros(0)

    def _refresh_tangent(self):
        self._native_amp_anchor = np.array([
            self.input_anchor_overrides.get((x["code"], x["site"]),
                                             self.filter.mean[self.np+self.nn+j])
            for j, x in enumerate(self.inputs)], dtype=float)
        self.plant.native_amp_anchor = self._native_amp_anchor.copy()

    def flush(self):
        return None

    def queue_electrical(self, code, site, *, active=True, amplitude=0., after_observation=False):
        target = self.pending_after_observation if after_observation else self.pending_electrical
        target.append((int(code), site, bool(active), float(amplitude)))

    def step(self, report, *, current_readout=None):
        report = np.asarray(report, float)
        self.index += 1
        self.reports_seen.append((self.index, report.copy()))
        self.readouts_seen.append((self.index, copy.deepcopy(current_readout)))
        self.filter.report_count += 1
        if self.inputs:
            y = float(report[0, 0])
            i = self.np+self.nn
            mu, var = float(self.filter.mean[i]), float(self.filter.covariance[i, i])
            noise = .08
            innovation_var = var+noise
            innovation = y-mu
            self.filter.log_evidence += -.5*(np.log(2*np.pi*innovation_var)+innovation**2/innovation_var)
            gain = var/innovation_var
            self.filter.mean[i] = mu+gain*innovation
            self.filter.covariance[i, i] = var*(1-gain)
        self.rows.append({"index": self.index})
        for event in self.pending_electrical:
            self.applied_events.append((self.index, *event))
        self.pending_electrical.clear()
        for event in self.pending_after_observation:
            self.applied_events.append((self.index, *event))
        self.pending_after_observation.clear()
        return {"index": self.index}

    def snapshot(self):
        return {"plant": self.plant.snapshot(), "mean": self.filter.mean.copy(),
                "covariance": self.filter.covariance.copy(),
                "log_evidence": self.filter.log_evidence,
                "report_count": self.filter.report_count, "index": self.index,
                "n": self.n, "Q": self.Q.copy(), "inputs": copy.deepcopy(self.inputs),
                "rows": copy.deepcopy(self.rows),
                "input_anchor_overrides": copy.deepcopy(self.input_anchor_overrides),
                "native_amp_anchor": self._native_amp_anchor.copy(),
                "pending_electrical": copy.deepcopy(self.pending_electrical),
                "pending_after_observation": copy.deepcopy(self.pending_after_observation)}

    def restore(self, state):
        self.plant.restore(state["plant"])
        self.filter = StreamingGaussianFilter(state["mean"], state["covariance"])
        self.filter.log_evidence = float(state["log_evidence"])
        self.filter.report_count = int(state["report_count"])
        self.index, self.n = int(state["index"]), int(state["n"])
        self.Q, self.inputs = state["Q"].copy(), copy.deepcopy(state["inputs"])
        self.rows = copy.deepcopy(state["rows"])
        self.input_anchor_overrides = copy.deepcopy(state["input_anchor_overrides"])
        self._native_amp_anchor = state["native_amp_anchor"].copy()
        self.pending_electrical = copy.deepcopy(state["pending_electrical"])
        self.pending_after_observation = copy.deepcopy(state["pending_after_observation"])


def _tracker_with_checkpoint(onset=2):
    tracker = _FakeTracker()
    for i in range(onset):
        tracker.step(np.zeros((8, 5)))
    return tracker, tracker.snapshot()


def _raw(values):
    data = np.zeros((len(values), 8, 5), float)
    data[:, :, 4] = 1.
    data[:, 0, 0] = values
    return data


def test_refinement_reuses_same_prior_and_does_not_accumulate_evidence():
    tracker, checkpoint = _tracker_with_checkpoint(onset=2)
    raw = _raw([0., 0., .1, .8, .9, .85])
    result = refine_input(tracker, checkpoint, raw, (3, 31, 2), .8, .2,
                          initial_anchor=.8469, max_iterations=2, tolerance=0.)
    passes = result["diagnostics"]["passes"]
    assert len(passes) == 2
    assert np.isclose(passes[0]["native_anchor"], .8469)
    assert passes[1]["native_anchor"] >= 0.
    assert all(np.isclose(p["input_prior_mean_after_birth"], .8) for p in passes)
    assert all(np.isclose(p["input_prior_variance_after_birth"], .2) for p in passes)
    assert passes[0]["gaussian_posterior_mean"] == passes[1]["gaussian_posterior_mean"]
    assert passes[0]["log_evidence_increment_untruncated"] == passes[1]["log_evidence_increment_untruncated"]
    assert result["diagnostics"]["prior_mean_each_pass"] == .8
    assert result["diagnostics"]["prior_variance_each_pass"] == .2
    assert result["snapshot"]["log_evidence"] != checkpoint["log_evidence"]


def test_refinement_uses_only_prefix_and_restores_callers_state_and_overrides():
    tracker, checkpoint = _tracker_with_checkpoint(onset=2)
    tracker.input_anchor_overrides[(7, 39)] = .25
    tracker._refresh_tangent()
    before = tracker.snapshot()
    raw = _raw([0., 0., .2, .4, .6, .8, 999.])
    result = refine_input(tracker, checkpoint, raw[:6], (4, 31, 2), .5, .3,
                          initial_anchor=.4, max_iterations=2)
    assert result["diagnostics"]["final_report_index"] == 5
    assert result["diagnostics"]["reports_replayed_per_pass"] == 4
    assert tracker.index == before["index"]
    assert tracker.filter.report_count == before["report_count"]
    assert np.array_equal(tracker.filter.mean, before["mean"])
    assert np.array_equal(tracker.filter.covariance, before["covariance"])
    assert tracker.input_anchor_overrides == before["input_anchor_overrides"]
    assert tracker.inputs == before["inputs"]


def test_refinement_replays_after_observation_controls_and_target_readout():
    tracker, checkpoint = _tracker_with_checkpoint(onset=2)
    raw = _raw([0., 0., .3, .6, .7])
    controls = {2: {"current_readout": ("LINE6-7", False),
                    "electrical": [{"code": 2, "site": "LINE6-7", "active": True}]}}
    result = refine_input(tracker, checkpoint, raw, (3, 31, 2), .7, .15,
                          initial_anchor=.8, controls=controls)
    assert tracker.index == checkpoint["index"]  # caller restored
    assert result["diagnostics"]["final_report_index"] == 4
    candidate = result["snapshot"]
    assert candidate["inputs"][-1]["code"] == 3
    assert candidate["plant"]["anchor"][0] == result["amplitude"]
    assert len(tracker.applied_events) == 2
    assert all(x[0] == 2 and x[2] == "LINE6-7" for x in tracker.applied_events)


def test_positive_posterior_moment_match_is_finite_for_negative_gaussian_mean():
    tracker, checkpoint = _tracker_with_checkpoint(onset=1)
    raw = _raw([0., -2., -2., -2.])
    result = refine_input(tracker, checkpoint, raw, (4, 31, 1), .2, .05,
                          initial_anchor=.1, max_iterations=1)
    assert result["amplitude"] >= 0.
    assert result["variance"] >= 0.
    assert np.isfinite(result["log_evidence_increment"])
    assert np.isfinite(result["diagnostics"]["final_positive_log_normalizer_correction"])
