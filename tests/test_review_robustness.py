import copy

import numpy as np
import pytest

from cli import review_robustness as robustness
from simulators.review_campaign import apply_observer, render_observer_variants


def _row(parent="p0", *, overlay=None):
    truth = [{"code": 7, "source": 2, "pmu": 5, "onset": 300, "end": 350}]
    return {
        "parent": parent, "split": "blind", "block": 0, "arm": "overlay" if overlay else "physical",
        "truth": truth, "physical_truth": [{"code": 3, "source": 2, "onset": 300, "end": 350}],
        "condition": {"load_scale": 1.0}, "seed": 123, "noise_seed": 456,
        "stress": copy.deepcopy(robustness.NOMINAL_STRESS), "overlay": overlay,
    }


def test_parameter_regimes_change_only_one_stress_factor_and_preserve_input():
    original = [_row()]
    pristine = copy.deepcopy(original)
    expected = {
        "inertia_080": ("inertia_scale", 0.8),
        "inertia_120": ("inertia_scale", 1.2),
        "control_times_080": ("governor_exciter_time_scale", 0.8),
        "control_gains_120": ("governor_exciter_gain_scale", 1.2),
        "load_z030": ("zip_constant_impedance_fraction", 0.3),
    }
    for name, (factor, value) in expected.items():
        changed = robustness.apply_parameter_regime(original, name)
        robustness._assert_only_stress_changed(original, changed)
        assert changed[0]["stress"][factor] == value
        assert sum(changed[0]["stress"][key] != robustness.NOMINAL_STRESS[key]
                   for key in robustness.NOMINAL_STRESS) == 1
        assert changed[0]["truth"] == original[0]["truth"]
        assert changed[0]["physical_truth"] == original[0]["physical_truth"]
        assert changed[0]["seed"] == original[0]["seed"]
        assert changed[0]["noise_seed"] == original[0]["noise_seed"]
        assert changed[0]["condition"] == original[0]["condition"]
    assert original == pristine


def test_variant_seed_uses_only_freeze_draw_and_variant_name():
    seed = robustness._draw_variant_seed("freeze", "draw", "noise_1p0")
    assert seed == robustness._draw_variant_seed("freeze", "draw", "noise_1p0")
    assert seed != robustness._draw_variant_seed("freeze", "draw", "noise_0p1")
    # No outcome parameter is accepted by this deterministic seed interface.
    assert robustness._draw_variant_seed.__code__.co_argcount == 3


def test_observer_future_samples_do_not_change_prefix():
    rng_a = np.random.default_rng(84)
    rng_b = np.random.default_rng(84)
    raw = np.ones((720, 8, 5), dtype=np.float32)
    raw[..., 4] = 1
    changed_future = raw.copy()
    changed_future[400:] *= 1.7
    changed_future[400:, :, 4] = 1
    a, _ = apply_observer(raw, rng_a, tve_rms=0.01, angular_noise_rms_rad=0.002,
                          correlation=0.65, filter_alpha=0.65)
    b, _ = apply_observer(changed_future, rng_b, tve_rms=0.01, angular_noise_rms_rad=0.002,
                          correlation=0.65, filter_alpha=0.65)
    np.testing.assert_array_equal(a[:400], b[:400])


def test_measurement_renderer_preserves_truth_parent_and_source(tmp_path):
    source = np.ones((2, 720, 8, 5), dtype=np.float32)
    source[..., 4] = 1.0
    source[1] = source[0]
    rows = [_row("shared"), _row("shared", overlay={"code": 6, "channel": 4,
                                                       "onset": 320, "end": 340})]
    original = copy.deepcopy(rows)
    result = render_observer_variants(source, rows, {"noise_0p1": robustness.MEASUREMENT_VARIANTS["noise_0p1"]},
                                      output=tmp_path, seed=99)
    assert result["noise_0p1"]["records"] == 2
    assert rows == original
    np.testing.assert_array_equal(source[0], source[1])
    written = np.load(tmp_path / "noise_0p1" / "pmu.npy", allow_pickle=False)
    assert written.shape == source.shape
    out_rows = __import__("json").loads((tmp_path / "noise_0p1" / "design.json").read_text())
    for before, after in zip(rows, out_rows):
        for key in ("truth", "physical_truth", "parent", "condition", "seed", "noise_seed", "overlay"):
            assert after[key] == before[key]


def test_presets_are_explicit_and_never_claim_pmu_standard_compliance():
    assert robustness.MEASUREMENT_VARIANTS["noise_0p1"]["tve_rms"] == 0.001
    assert robustness.MEASUREMENT_VARIANTS["noise_1p0"]["tve_rms"] == 0.01
    assert robustness.MEASUREMENT_VARIANTS["filter_only"]["filter_alpha"] == 0.65
    assert all(config["angular_noise_rms_rad"] == 0 for config in robustness.MEASUREMENT_VARIANTS.values())


def test_unknown_or_non_nominal_parameter_source_fails_closed():
    with pytest.raises(ValueError):
        robustness.apply_parameter_regime([_row()], "all_factors_at_once")
    row = _row()
    row["stress"]["inertia_scale"] = 0.9
    with pytest.raises(ValueError, match="not nominal"):
        robustness.apply_parameter_regime([row], "inertia_080")
