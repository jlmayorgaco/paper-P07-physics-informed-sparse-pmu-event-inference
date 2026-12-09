import numpy as np

from cli.forensic_tensor import project


def test_multi_event_tensor_is_a_union_and_preserves_the_joint_count():
    fault = dict(code=1, source="BUS12", onset=5, end=15)
    load = dict(code=4, source="BUS12", onset=20, end=30)
    line = dict(code=2, source="LINE16-17", a=17, b=16, onset=25, end=35)
    bank = dict(missing_streams=[], histories=[
        dict(events=[], moving=np.log(.3)), dict(events=[fault, load, line], moving=np.log(.7))])
    t = project(bank, 5, 26)
    p = t["probability"]
    np.testing.assert_allclose(p[11, 11, [0, 1, 4]], [.3, .7, .7])
    np.testing.assert_allclose(p[15, 16, 2], .7)
    assert np.isnan(p[16, 15, 2]) and np.isnan(p[11, 11, 5])
    np.testing.assert_allclose(t["count_probability"], [.3, 0., 0., .7])
    np.testing.assert_allclose(project(bank, 5, 20)["count_probability"], [.3, .7])


def test_mixed_episode_has_two_assets_and_one_onset():
    torque = dict(code=3, source="BUS35", onset=100, end=130)
    gap = dict(code=5, source="PMU19", pmu="PMU19", onset=103, end=138)
    bank = dict(missing_streams=[gap], histories=[
        dict(events=[], moving=np.log(.2)), dict(events=[torque], moving=np.log(.8))])
    t = project(bank, 100, 104)
    np.testing.assert_allclose(t["count_probability"], [0., 1.])
    np.testing.assert_allclose(t["probability"][34, 34, 6], .8)
    np.testing.assert_allclose(t["mixed_probability"][34, 4], .8)
    np.testing.assert_allclose(t["probability"][18, 18, 5], .2)
    assert np.isnan(t["probability"][18, 34, 2])
