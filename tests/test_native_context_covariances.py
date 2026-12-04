import numpy as np

from scripts.fit_native_context_covariances import (
    context_masks,
    equal_parent_uncentered_q,
)


def test_context_masks_follow_preregistered_physical_mode_mapping():
    codes = np.array([1, 2, 3, 4, 1, 2, 3, 4])
    segments = np.array(["pre_event", "event_active", "post_clear", "pre_event",
                         "event_active", "post_clear", "event_active", "post_clear"])
    selected = context_masks(codes, segments)
    assert np.flatnonzero(selected["normal"]).tolist() == [0, 2, 3, 6, 7]
    assert np.flatnonzero(selected["fault_active"]).tolist() == [4]
    assert np.flatnonzero(selected["line_active"]).tolist() == [1]
    assert np.flatnonzero(selected["fault_recovery"]).tolist() == []
    assert np.flatnonzero(selected["line_recovery"]).tolist() == [5]


def test_parent_weighting_prevents_long_parent_from_dominating():
    # Parent A has many more reports, but each parent's second moment gets one vote.
    many = np.tile(np.array([[2.0, 0.0]]), (100, 1))
    one = np.array([[0.0, 4.0]])
    q = equal_parent_uncentered_q([many, one])
    np.testing.assert_allclose(q, np.diag([2.0, 8.0]))
    pooled_report_covariance = np.vstack([many, one]).T @ np.vstack([many, one]) / 101
    assert not np.allclose(q, pooled_report_covariance)


def test_uncentered_second_moment_keeps_nonzero_mean_energy():
    residual = np.array([[1.0], [3.0]])
    assert equal_parent_uncentered_q([residual])[0, 0] == 5.0


def test_empty_or_malformed_context_fails_closed():
    for arrays in ([], [np.empty((0, 2))], [np.ones((2, 2)), np.ones((1, 3))]):
        try:
            equal_parent_uncentered_q(arrays)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid context covariance input must be rejected")
