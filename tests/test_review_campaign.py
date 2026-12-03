import numpy as np
import pytest

from simulators.review_campaign import (_allow_partial_population, _apply_overlay, _modify_system,
                                        _population_denominators, apply_observer, build_design,
                                        render_observer_variants)


class _FakePlants:
    def draw_andes_block(self, catalog, rng, block, *, reserved):
        assert reserved is False
        events = []
        for code in (1, 2, 3, 4):
            for repeat in range(4):
                events.append([{"code": code, "source": f"asset-{code}-{repeat}", "onset": 100 + code,
                                "end": 150 + code, "duration": 50, "strength": .1}])
        return {"physical": events}


def test_build_design_reproducible_labels_and_split_identity():
    first = build_design({}, seed=17, split="train", blocks=1, parents_per_block=20,
                         plants_module=_FakePlants())
    second = build_design({}, seed=17, split="train", blocks=1, parents_per_block=20,
                          plants_module=_FakePlants())
    assert first == second
    assert {e["code"] for r in first for e in r["truth"]} >= set(range(1, 8))
    assert any(r["truth"] == [] for r in first)
    assert all("parent" in r and "condition" in r and "stress" in r for r in first)
    assert {r["split"] for r in first} == {"train"}
    class6 = next(r for r in first if r["arm"] == "overlay_6")
    physical = class6["physical_truth"][0]
    event6 = next(e for e in class6["truth"] if e["code"] == 6)
    assert event6["source"] == physical["source"]
    assert event6["pmu"] == f"PMU{event6['pmu'][3:]}"
    assert physical["code"] == 3
    quiet = next(r for r in first if r["arm"] == "quiet")
    assert all(r["parent"] == quiet["parent"] for r in first if r["arm"] in ("overlay_5", "overlay_7"))


def test_observer_changes_complex_voltage_and_current_with_declared_tve():
    raw = np.zeros((720, 8, 5), dtype=np.float32)
    raw[..., 2] = 100.0
    raw[..., 4] = 1.0
    out, audit = apply_observer(raw, np.random.default_rng(9), tve_rms=.012,
                                angular_noise_rms_rad=.002, correlation=.5, filter_alpha=.7)
    assert out.shape == raw.shape
    assert not np.array_equal(out[..., :4], raw[..., :4])
    assert np.isclose(audit["voltage_noise_rms_observed_prefilter"], .012, rtol=.1)
    assert audit["target_additional_voltage_error_rms_prefilter"] == .012
    assert audit["standards_compliance_claimed"] is False
    raw[10:20, 0, 4] = 0
    masked, _ = apply_observer(raw, np.random.default_rng(10))
    assert np.all(masked[10:20, 0] == 0)


def test_observer_prefix_does_not_depend_on_future_measurements():
    raw = np.zeros((720, 8, 5), dtype=np.float32)
    raw[..., 2], raw[..., 4] = 100, 1
    changed = raw.copy()
    changed[250:, :, 0] = .4
    changed[250:, :, 3] = 80
    a, _ = apply_observer(raw, np.random.default_rng(61), tve_rms=.01,
                          angular_noise_rms_rad=.002, filter_alpha=.7)
    b, _ = apply_observer(changed, np.random.default_rng(61), tve_rms=.01,
                          angular_noise_rms_rad=.002, filter_alpha=.7)
    np.testing.assert_array_equal(a[:250], b[:250])


def test_compact7_design_has_seven_streams_and_all_classes():
    rows = build_design({}, seed=17, split="development_check", blocks=1, parents_per_block=1,
                        plants_module=_FakePlants(), layout="compact7")
    assert len(rows) == 7
    assert {e["code"] for row in rows for e in row["truth"]} == set(range(1, 8))
    assert sum(row["arm"] == "physical" for row in rows) == 3
    assert sum(row["arm"] == "quiet" for row in rows) == 1


def test_observer_variants_reuse_source_and_preserve_labels(tmp_path):
    raw = np.zeros((2, 720, 8, 5), dtype=np.float32)
    raw[..., 2], raw[..., 4] = 100, 1
    rows = [{"split": "development_check", "block": 0, "parent": "p", "arm": "physical", "truth": [], "physical_truth": []},
            {"split": "development_check", "block": 0, "parent": "p", "arm": "overlay_7", "truth": [{"code": 7}], "physical_truth": [],
             "overlay": {"code": 7, "channel": 2, "onset": 10, "end": 20, "amplitude": 1.0}}]
    result = render_observer_variants(raw, rows, {"nominal": None, "noisy": {"tve_rms": .01}},
                                      output=tmp_path, seed=42)
    nominal = np.load(tmp_path / "nominal" / "pmu.npy")
    noisy = np.load(tmp_path / "noisy" / "pmu.npy")
    assert nominal.shape == noisy.shape == raw.shape
    assert result["noisy"]["scope"].startswith("post-measurement")
    assert np.allclose(nominal[1, 10:20, 2, 0], .015)
    assert np.all(nominal[1, 10:20, 2, 2] == 125)


def test_partial_train_cal_denominators_keep_failed_class_truth_no_scores():
    succeeded = [{"parent": "p_ok", "truth": [{"code": 1, "source": "BUS1"}]}]
    failed_rows = [
        {"parent": "p_fail", "truth": [{"code": 2, "source": "LINE1-2"}]},
        {"parent": "p_fail", "truth": [{"code": 6, "source": "BUS32", "pmu": "PMU5"}]},
    ]
    planned = succeeded + failed_rows
    counts = _population_denominators(planned, succeeded,
                                      [{"parent": "p_fail", "design_rows": failed_rows}])
    assert counts["planned"] == {"records": 3, "parents": 2}
    assert counts["succeeded"] == {"records": 1, "parents": 1}
    assert counts["failed"] == {"records": 2, "parents": 1}
    assert counts["events_by_class"]["2"] == {"planned": 1, "succeeded": 0, "failed": 1}
    assert counts["events_by_class"]["6"] == {"planned": 1, "succeeded": 0, "failed": 1}
    assert _allow_partial_population("train") and _allow_partial_population("cal")
    assert not _allow_partial_population("development_check")
    assert not _allow_partial_population("blind")
    assert not any("score" in key.lower() for key in counts)


def test_overlay_alters_only_selected_sensor_interval():
    raw = np.ones((720, 8, 5), dtype=np.float32)
    overlay = {"code": 7, "onset": 4, "end": 9, "channel": 3, "amplitude": 1.0}
    out = _apply_overlay(raw, overlay)
    np.testing.assert_array_equal(out[:4], raw[:4])
    np.testing.assert_array_equal(out[:, [0, 1, 2, 4, 5, 6, 7]], raw[:, [0, 1, 2, 4, 5, 6, 7]])
    assert np.all(out[4:9, 3, 0] > raw[4:9, 3, 0])
    assert np.all(out[4:9, 3, 2] > raw[4:9, 3, 2])


def test_stress_modifies_only_parameters_that_exist():
    class Param:
        def __init__(self, vals): self.v = np.array(vals, dtype=float)
    class Model:
        def __init__(self, **params):
            self.params = list(params)
            for key, vals in params.items(): setattr(self, key, Param(vals))
    class PQ:
        class Config:
            p2p = p2i = p2z = q2q = q2i = q2z = 0.0
        config = Config()
    class System:
        GENROU = Model(H=[3., 4.])
        TGOV1N = Model(T1=[.2], R=[.05])
        IEEEX1 = Model(TA=[.1], KA=[10.])
        class TDS:
            @staticmethod
            def init(): return True
    s = System()
    s.PQ = PQ()
    audit = _modify_system(s, {"inertia_scale": 1.2, "governor_exciter_time_scale": .8,
                               "governor_exciter_gain_scale": 1.1,
                               "zip_constant_impedance_fraction": .3})
    assert np.allclose(s.GENROU.H.v, [3.6, 4.8])
    assert np.allclose(s.TGOV1N.T1.v, [.16])
    assert np.allclose(s.TGOV1N.R.v, [.055])
    assert np.allclose(s.IEEEX1.TA.v, [.08])
    assert np.allclose(s.IEEEX1.KA.v, [11.])
    assert s.PQ.config.p2z == .3
    assert len(audit["modified"]) >= 6
