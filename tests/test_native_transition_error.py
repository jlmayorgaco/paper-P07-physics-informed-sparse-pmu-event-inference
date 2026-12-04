import numpy as np

from scripts.fit_native_transition_error import (
    equal_parent_uncentered_q,
    selected_source_indices,
    _segment_name,
)


def test_equal_parent_q_is_uncentered_and_parent_weighted():
    a = np.array([[2.0, 0.0], [2.0, 0.0]])
    b = np.array([[0.0, 1.0]])
    q = equal_parent_uncentered_q([a, b])
    expected = 0.5 * (a.T @ a / 2 + b.T @ b)
    np.testing.assert_allclose(q, expected)
    assert q[0, 0] == 2.0
    assert q[1, 1] == 0.5


def test_report_selection_has_true_lag_pairs_and_event_edges():
    selected = selected_source_indices(6, 20, [7, 8, 14, 15])
    assert selected.tolist() == [0, 5, 6, 7, 8, 11, 12, 14, 15, 17, 18]
    assert selected[-1] < 19


def test_transition_segments_follow_interval_action_convention():
    assert _segment_name(4, 5, 9) == "pre_event"
    assert _segment_name(5, 5, 9) == "event_active"
    assert _segment_name(8, 5, 9) == "event_active"
    assert _segment_name(9, 5, 9) == "post_clear"


def test_empty_or_inconsistent_parent_residuals_are_rejected():
    try:
        equal_parent_uncentered_q([])
    except ValueError:
        pass
    else:
        raise AssertionError("empty fit must fail")
    try:
        equal_parent_uncentered_q([np.ones((2, 3)), np.ones((2, 4))])
    except ValueError:
        pass
    else:
        raise AssertionError("inconsistent dimensions must fail")
