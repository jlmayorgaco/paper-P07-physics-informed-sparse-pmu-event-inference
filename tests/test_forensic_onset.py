import numpy as np

from models.forensic_onset import neighborhood, profile_curve


def test_short_template_can_win_after_last_start_of_long_template():
    short = np.full(115, -np.inf)
    short[109] = 7.
    long = np.zeros(30)
    curves = {(3, "BUS36"): long, (4, "BUS27"): short}
    assert neighborhood(curves, None, 25, 8, 2) == (109, [(7., 109, (4, "BUS27"))])
    assert neighborhood({(4, "BUS27"): short}, 108, 25, 8, 2) is None
    assert neighborhood({}, None, 25, 8, 2) is None


def test_profile_equals_local_affine_least_squares_on_eligible_channels():
    rng = np.random.default_rng(82)
    r = rng.normal(size=(85, 3))
    shape = rng.normal(size=(23, 3))
    ok = np.ones_like(r, dtype=bool)
    ok[37, 1] = False
    before, index = 5, 39
    y = r[index-before:index-before+len(shape)][:, [0, 2]]
    s = shape[:, [0, 2]]
    trend = np.column_stack((np.ones(len(s)), np.arange(len(s))))
    y = y - trend @ np.linalg.lstsq(trend, y, rcond=None)[0]
    s = s - trend @ np.linalg.lstsq(trend, s, rcond=None)[0]
    expected = .5 * max(0., np.sum(s*y))**2 / np.sum(s*s)
    scores = profile_curve(r, ok, shape, before, 12)
    np.testing.assert_allclose(scores[index], expected, atol=1e-12)
    assert np.isneginf(scores[:17]).all()
    assert np.isneginf(scores[85-23+5+1:]).all()
    assert np.isneginf(profile_curve(r, ok & False, shape, before, 12)).all()
    assert np.isneginf(profile_curve(r, ok, np.tile(shape, (4, 1)), before, 12)).all()


def test_report_resolution_timing_survives_affine_drift_and_missing_channel():
    rng = np.random.default_rng(102)
    shape = rng.normal(size=(40, 3))
    r = np.arange(150)[:, None]*np.array([[1., -2., .4]]) + 100.
    r[64:104] += shape
    observed = np.ones_like(r, dtype=bool)
    observed[:, 2] = False
    r[:, 2] = 30000.
    values = profile_curve(r, observed, shape, before=9, first=12)
    assert np.argmax(values) == 73


def test_marginals_distinguish_mixed_sites_and_count_the_composite_once():
    from cli.forensic_onset import decision_marginals

    mixed = dict(code=6, source="BUS35", pmu="PMU19", onset=100)
    calls = [[mixed], [dict(mixed, pmu="PMU5")], []]
    summary = decision_marginals(calls, {0: np.log(.6), 1: np.log(.3)}, .10, 0)
    assert summary["count"]["0"][1] >= .1
    assert summary["count"]["1"][0] <= .9
    row = summary["diagnoses"][0]
    assert row["class_and_time"][0] <= .9 <= row["class_and_time"][1]
    assert row["class_time_all_sites"][0] <= .6 <= row["class_time_all_sites"][1]
