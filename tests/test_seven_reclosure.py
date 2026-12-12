from math import log

import numpy as np
import pytest

from models.seven_reclosure import project


class FixedExpert:
    def __init__(self, sites, release=204):
        self.sites = sites
        self.release = release
        self.n = 0

    def read(self, report, thresholds):
        self.n += 1
        return dict(release=self.release, scores={"forecast_blend": 0.4},
                    sites={"forecast_blend": self.sites})


def two_histories():
    torque = dict(code=3, i=36, j=36, onset=350, end=380)
    line = dict(code=2, i=16, j=17, onset=180, end=204)
    pair = dict(calls=[line, torque], conditional_log_probability=log(.7))
    isolated = dict(calls=[torque], conditional_log_probability=log(.3))
    return dict(histories=[pair, isolated], winner=0, count_probability=[0., .3, .7],
                mixed_tensor={})


def test_two_buses_retain_history_mass_without_counting_two_torques():
    report = np.ones((720, 8, 5))
    expert = FixedExpert([35, 36])
    result = project(report, two_histories(), expert, {})
    assert result["used"] and expert.n == 1
    assert result["calls"][1]["i"] == 35 and result["calls"][1]["source_set"] == [35, 36]
    assert result["count_probability"] == [0., .3, .7]
    assert result["lower"].get("35,35,3", 0.) == 0.
    assert result["lower"]["36,36,3"] == pytest.approx(.3)
    assert result["upper"]["36,36,3"] == pytest.approx(1.)
    assert result["upper"]["35,35,3"] == pytest.approx(.7)
    assert result["upper"]["16,17,2"] == result["lower"]["16,17,2"]


@pytest.mark.parametrize("condition", ["other_line", "no_report", "wrong_clock", "mixed", "short_record"])
def test_outside_domain_keeps_dynamic_source(condition):
    report = np.ones((720, 8, 5))
    expert = FixedExpert([35], release=222 if condition == "wrong_clock" else 204)
    v2 = two_histories()
    calls = v2["histories"][0]["calls"]
    if condition == "other_line":
        calls[0].update(i=6, j=7)
    if condition == "no_report":
        report[390, 1, 4] = 0
    if condition == "mixed":
        calls[1].update(code=6, pmu=19)
    if condition == "short_record":
        report = report[:490]
    result = project(report, v2, expert, {})
    assert not result["used"] and result["calls"][1]["i"] == 36
    assert result["lower"] == result["upper"]
