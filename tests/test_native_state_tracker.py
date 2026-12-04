"""Contract tests for NativeStateTracker using a tiny causal linear plant."""

import numpy as np
from scipy.special import log_ndtr

from models.dynamic_gaussian import filter_sequence
from models.native_state_tracker import NativeStateTracker


class _FakeGenrou:
    bus = type("Bus", (), {"v": np.array([35])})()


class _FakeSystem:
    GENROU = _FakeGenrou()


class _LinearPlant:
    """One-state plant with state-dependent torque tangent and a mode switch."""
    def __init__(self):
        self.x = np.array([0.1])
        self._base_i = np.zeros(8)
        self.system = _FakeSystem()
        self.dt = 1.0
        self.mode = False
        self.torque = np.zeros(1)

    def state(self):
        return self.x.copy()

    def set_state(self, x):
        self.x = np.asarray(x, float).copy()

    def measurement_mask(self):
        return np.ones(32, dtype=bool)

    def _A(self):
        return 0.55 if self.mode else 0.85

    def _gamma(self):
        return 0.5+1.2*self.x[0]

    def linearize(self):
        H = np.zeros((32, 1))
        H[0, 0] = 1.0
        physical = np.zeros(32)
        physical[0] = self.x[0]
        return {"F": np.array([[self._A()]]), "Gamma": np.array([[self._gamma()]]),
                "H": H, "physical_mean": physical}

    def advance(self, dt):
        self.x[0] = self._A()*self.x[0]+self.torque[0]*self._gamma()

    def set_torque(self, torque):
        self.torque = np.asarray(torque, float).copy()

    def apply_electrical(self, code, site, *, active=True, amplitude=0.):
        self.mode = bool(active)


def _noise():
    scale = np.ones(32)
    H = np.zeros((32, 1)); H[0, 0] = .4
    R = np.eye(32)
    R[0, 0] = .08
    R[2, 2] = .4
    return {"scale": scale, "F": np.array([[.65]]), "H": H,
            "Q": np.array([[.03]]), "P": np.array([[.2]]), "R": R}


def _tracker(*, window=48):
    return NativeStateTracker(_LinearPlant(), _noise(), np.zeros(8),
                              initial_variance=.5, physical_process_variance=.02,
                              window=window)


def _report(vmag, *, bias=False):
    report = np.zeros((8, 5), dtype=float)
    report[:, 4] = 1.
    report[0, 0] = float(vmag)
    if bias:
        report[0, 0] += .015
        report[0, 2] += 25.
    return report


def _full_augmented_birth(rows, base_Q, base_R, amplitude_mean=1., amplitude_var=.09):
    T = len(rows)
    n = len(rows[0]["prior_mean"])
    B = np.zeros((T-1, n))
    for t in range(T-1):
        B[t, 0] = rows[t]["Gamma"][0, 0]*.1
    F = np.asarray([r["F"] for r in rows[1:]])
    H = np.asarray([r["H"] for r in rows])
    c = np.asarray([r["c"] for r in rows[1:]])
    d = np.asarray([r["d"] for r in rows])
    Faug = np.zeros((T-1, n+1, n+1))
    Faug[:, :n, :n] = F
    Faug[:, :n, n] = B
    Faug[:, n, n] = 1.
    Haug = np.zeros((T, 32, n+1)); Haug[:, :, :n] = H
    Qaug = np.zeros((T-1, n+1, n+1)); Qaug[:, :n, :n] = base_Q
    caug = np.zeros((T-1, n+1)); caug[:, :n] = c
    P0 = rows[0]["prior_cov"]
    Paug = np.zeros((n+1, n+1)); Paug[:n, :n] = P0; Paug[n, n] = amplitude_var
    meanaug = np.r_[rows[0]["prior_mean"], amplitude_mean]
    alt = filter_sequence(Faug, Haug, Qaug, base_R,
                          np.asarray([r["Y"] for r in rows]),
                          np.asarray([r["mask"] for r in rows]),
                          arrival_mean=meanaug, arrival_covariance=Paug,
                          transition_offset=caug, observation_offset=d)
    return alt


def test_outgoing_state_dependent_gamma_and_birth_evidence_match_full_augmented_kf():
    tracker = _tracker()
    reports = [_report(.55), _report(.9), _report(.25), _report(.7)]
    rows = [tracker.step(r) for r in reports]
    # Gamma must be from the corrected current state, i.e. the tangent used for
    # the next transition, not the pre-update linearization.
    for row in rows:
        expected = .5+1.2*row["state"][0]
        assert np.isclose(row["Gamma"][0, 0], expected, atol=1e-12)

    labels, bank = tracker.compare_births([0], include_bias=False)
    assert labels == [(3, 35, 0)]
    rows_now = list(tracker.rows)
    augmented = _full_augmented_birth(rows_now, tracker.Q, tracker.R)
    null = filter_sequence(np.asarray([r["F"] for r in rows_now[1:]]),
                           np.asarray([r["H"] for r in rows_now]), tracker.Q, tracker.R,
                           np.asarray([r["Y"] for r in rows_now]),
                           np.asarray([r["mask"] for r in rows_now]),
                           arrival_mean=rows_now[0]["prior_mean"],
                           arrival_covariance=rows_now[0]["prior_cov"],
                           transition_offset=np.asarray([r["c"] for r in rows_now[1:]]),
                           observation_offset=np.asarray([r["d"] for r in rows_now]))
    log_positive_prior = log_ndtr(1./.3)
    log_positive_post = log_ndtr(augmented.final_mean[-1]/np.sqrt(augmented.final_covariance[-1,-1]))
    expected_bf = augmented.log_evidence-null.log_evidence+log_positive_post-log_positive_prior
    assert np.isclose(bank.log_bayes_factors[0], expected_bf, atol=2e-10, rtol=2e-10)


def test_scoring_uses_only_the_available_prefix():
    prefix = [_report(.4), _report(.9), _report(.2)]
    left, right = _tracker(), _tracker()
    for report in prefix:
        left.step(report)
        right.step(report.copy())
    labels_l, score_l = left.compare_births([0, 1], include_bias=False)
    labels_r, score_r = right.compare_births([0, 1], include_bias=False)
    assert labels_l == labels_r
    assert np.allclose(score_l.log_bayes_factors, score_r.log_bayes_factors)
    # Divergent future reports cannot retroactively affect an already emitted score.
    left.step(_report(1.2))
    right.step(_report(-.3))
    assert np.allclose(score_l.log_bayes_factors, score_r.log_bayes_factors)


def test_masked_pmu_channels_are_removed_before_tracker_innovation():
    tracker = _tracker()
    report = _report(.8)
    report[0, 4] = 0.0
    row = tracker.step(report)
    assert row["observed"] == 28
    assert np.all(np.isfinite(row["Y"]))
    # The only informative fake-plant channel is on the missing PMU, so the
    # state remains at its arrival mean despite the other 28 live coordinates.
    prior = row["prior_mean"]
    expected = tracker.filter.mean.copy()
    assert np.all(np.isfinite(expected))
    assert np.allclose(prior, expected)


def test_queued_electrical_mode_uses_old_transition_then_new_local_tangent():
    tracker = _tracker()
    first = tracker.step(_report(.4))
    posterior_before = tracker.filter.covariance.copy()
    tracker.queue_electrical(1, "BUS2", active=True)
    second = tracker.step(_report(.8))
    # Queue is applied after the preceding physical interval has completed.
    assert np.isclose(second["F"][0, 0], .85)
    assert np.isclose(tracker.previous_linearization["F"][0, 0], .55)
    assert not np.allclose(tracker.filter.covariance, posterior_before)
    third = tracker.step(_report(.1))
    assert np.isclose(third["F"][0, 0], .55)


def test_switch_after_sample_uses_old_measurement_and_new_outgoing_transition():
    class JumpPlant(_LinearPlant):
        def linearize(self):
            result = super().linearize()
            result["physical_mean"][0] += 3. if self.mode else 0.
            return result
    late = NativeStateTracker(JumpPlant(), _noise(), np.zeros(8), initial_variance=.5)
    early = NativeStateTracker(JumpPlant(), _noise(), np.zeros(8), initial_variance=.5)
    late.step(_report(.3)); early.step(_report(.3))
    late.queue_electrical(1, "BUS2", after_observation=True)
    early.queue_electrical(1, "BUS2")
    sampled_old = late.step(_report(.4))
    sampled_new = early.step(_report(.4))
    assert sampled_old["d"][0] == 0.
    assert sampled_new["d"][0] == 3.
    assert late.previous_linearization["F"][0, 0] == .55
    assert early.previous_linearization["F"][0, 0] == .55


def test_bias_birth_and_end_preserve_correlated_state_without_reset():
    tracker = _tracker()
    for value in (.3, .75, .1):
        tracker.step(_report(value))
    labels, bank = tracker.compare_births([2], include_bias=True)
    bias_index = labels.index((7, 2, 2))
    prior_state_mean, prior_state_cov = bank.posterior_state(bias_index)
    amp = bank.amplitude_means[bias_index]
    amp_var = bank.amplitude_variances[bias_index]
    cross = bank.final_sensitivities[:, bias_index]*amp_var
    expected_cov = np.block([[prior_state_cov, cross[:, None]],
                             [cross[None, :], np.array([[amp_var]])]])
    tracker.commit_birth(labels[bias_index], bank, bias_index)
    assert len(tracker.inputs) == 1 and tracker.inputs[0]["code"] == 7
    assert np.allclose(tracker.filter.mean, np.r_[prior_state_mean, amp])
    assert np.allclose(tracker.filter.covariance, expected_cov)

    tracker.step(_report(.5, bias=True))
    tracker.step(_report(.7, bias=True))
    end_result, inverse_order = tracker.compare_ends(0, [tracker.index])
    full_mean, full_cov = end_result.posterior_augmented_state(0)
    expected_mean = full_mean[inverse_order]
    expected_cov = full_cov[np.ix_(inverse_order, inverse_order)]
    keep = np.delete(np.arange(len(expected_mean)), tracker.np+tracker.nn)
    tracker.commit_end(0, end_result, 0, inverse_order)
    assert tracker.inputs == []
    assert np.allclose(tracker.filter.mean, expected_mean[keep])
    assert np.allclose(tracker.filter.covariance, expected_cov[np.ix_(keep, keep)])
    assert tracker.filter.covariance[0, 0] > 0.
