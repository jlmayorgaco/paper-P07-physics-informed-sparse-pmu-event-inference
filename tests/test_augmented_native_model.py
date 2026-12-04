"""Regression tests for physical native branch switching and replay restore."""
from __future__ import annotations

import numpy as np
import pytest

from models.augmented_native_model import AugmentedNativeModel
from models.native_state_model import NativeStateModel


@pytest.fixture(scope="module")
def plant():
    obj = AugmentedNativeModel(load_scale=1.04)
    yield obj
    obj.close()


def _line34(plant):
    rows = [i for i, (u, v) in enumerate(zip(plant.system.Line.bus1.v,
                                               plant.system.Line.bus2.v))
            if {int(u), int(v)} == {3, 4}]
    assert len(rows) == 1
    return rows[0], str(plant.system.Line.idx.v[rows[0]])


def test_line34_open_changes_effective_status_and_phasor_output(plant):
    plant_snapshot = plant.snapshot()
    line_row, _ = _line34(plant)
    assert plant.system.Line.ue.v[line_row] == 1.
    before = plant.measurement().copy()

    plant.apply_electrical(2, "LINE3-4", active=True)
    assert plant.system.Line.u.v[line_row] == 0.
    assert plant.system.Line.ue.v[line_row] == 0.
    plant.advance(1/128)
    after = plant.measurement().copy()
    assert np.max(np.abs(after-before)) > 1e-6

    plant.restore(plant_snapshot)
    assert plant.system.Line.u.v[line_row] == 1.
    assert plant.system.Line.ue.v[line_row] == 1.
    np.testing.assert_allclose(plant.measurement(), before, rtol=0, atol=2e-8)


def test_line34_reclose_and_project_recovers_the_original_native_base(plant):
    line_row, _ = _line34(plant)
    base_state = plant.state_vector()
    base_measurement = plant.measurement().copy()
    plant.apply_electrical(2, "LINE3-4", active=True)
    assert plant.system.Line.ue.v[line_row] == 0.

    plant.apply_electrical(2, "LINE3-4", active=False)
    assert plant.system.Line.u.v[line_row] == 1.
    assert plant.system.Line.ue.v[line_row] == 1.
    plant.set_state(base_state, project=True)
    np.testing.assert_allclose(plant.measurement(), base_measurement,
                               rtol=0, atol=2e-8)
    assert np.max(np.abs(plant.state_vector()-base_state)) < 2e-8


def test_generator_transformer_island_metadata_and_residuals_follow_restore(plant):
    closed = plant.snapshot()
    s = plant.system
    bus = s.Bus.idx2uid(30)
    try:
        plant.apply_electrical(2, 'LINE2-30', active=True)
        assert s.Bus.n_islanded_buses == 1
        assert list(s.Bus.islanded_buses) == [bus]
        plant._update_fg()
        assert s.dae.g[s.Bus.a.a[bus]] == 0.
        assert s.dae.g[s.Bus.v.a[bus]] == 0.
        opened = plant.snapshot()
        plant.restore(closed)
        assert s.Bus.n_islanded_buses == 0
        assert list(s.Bus.islanded_buses) == []
        plant.restore(opened)
        assert s.Bus.n_islanded_buses == 1
        assert list(s.Bus.islanded_buses) == [bus]
        assert s.dae.g[s.Bus.a.a[bus]] == 0.
        assert s.dae.g[s.Bus.v.a[bus]] == 0.
    finally:
        plant.restore(closed)


def test_restore_rewinds_antiwindup_memory_before_residual_update(plant):
    snapshot = plant.snapshot()
    s = plant.system
    limiter = next(item for item in s.antiwindups
                   if item.owner.class_name == "IEEEX1" and item.name == "LA_lim")
    x_index = int(limiter.state.a[0])
    baseline_x = float(snapshot["x"][x_index])
    upper = float(limiter.upper.v[0])
    zu_ref = limiter.zu

    # Reproduce the sticky limiter memory left by a prior Newton branch. The
    # parent restore rewinds x/y but, without the augmented checkpoint, its
    # residual refresh sees this old latch at niter > niter_lock and clamps x.
    s.TDS.niter = 7
    limiter.zu[0] = 1.
    limiter.zu0[0] = 1.
    NativeStateModel.restore(plant, snapshot)
    assert s.TDS.niter == 7
    assert s.dae.x[x_index] == pytest.approx(upper)
    assert abs(float(s.dae.x[x_index])-baseline_x) > 1.

    plant.restore(snapshot)
    assert limiter.zu is zu_ref
    assert s.TDS.niter == snapshot["augmented_runtime_state"]["tds"]["niter"]
    saved_limiter = next(row[2] for row in snapshot["augmented_runtime_state"]["discrete"]
                         if row[0] == "IEEEX1" and row[1] == "LA_lim")
    np.testing.assert_array_equal(limiter.zu, saved_limiter["zu"])
    np.testing.assert_allclose(s.dae.x, snapshot["x"], rtol=0, atol=2e-10)
    np.testing.assert_allclose(s.dae.y, snapshot["y"], rtol=0, atol=2e-10)


def test_observation_model_reuses_exact_projection_for_load_output_map(plant, monkeypatch):
    snapshot = plant.snapshot()
    base = NativeStateModel.observation_model(plant)
    expected = plant._load_sensitivity(base, flow=False)

    calls = {"folded": 0, "projection": 0}
    folded = NativeStateModel._folded_jacobians
    projection = NativeStateModel._projection_tangent

    def count_folded(self):
        calls["folded"] += 1
        return folded(self)

    def count_projection(self, Gx, Gz):
        calls["projection"] += 1
        return projection(self, Gx, Gz)

    monkeypatch.setattr(NativeStateModel, "_folded_jacobians", count_folded)
    monkeypatch.setattr(NativeStateModel, "_projection_tangent", count_projection)
    try:
        actual = plant.observation_model()
        np.testing.assert_allclose(actual["H"], expected["H"], rtol=0, atol=1e-12)
        np.testing.assert_allclose(actual["D_load"], expected["D_load"], rtol=0, atol=1e-12)
        assert calls == {"folded": 1, "projection": 1}
    finally:
        plant.restore(snapshot)


def _assert_nested_checkpoint_equal(left, right):
    if isinstance(left, np.ndarray):
        np.testing.assert_array_equal(left, right)
    elif isinstance(left, dict):
        assert left.keys() == right.keys()
        for key in left:
            _assert_nested_checkpoint_equal(left[key], right[key])
    elif isinstance(left, (tuple, list)):
        assert len(left) == len(right)
        for a, b in zip(left, right, strict=True):
            _assert_nested_checkpoint_equal(a, b)
    else:
        assert left == right


def test_counterfactual_restore_is_order_independent_for_fault_after_line(plant):
    base = plant.snapshot()
    s = plant.system
    limiter_row = next(row for row in base["augmented_runtime_state"]["discrete"]
                       if row[0] == "IEEEX1" and row[1] == "LA_lim")
    assert {"zu0", "zl0", "x_set"}.issubset(limiter_row[2])

    def run_fault_branch():
        plant.apply_electrical(1, 1, active=True)
        for _ in range(3):
            plant.advance(1/30)
        return plant.snapshot(), plant.measurement().copy()

    def assert_plan_covers_late_arrays():
        for _, _, item, names in plant._discrete_checkpoint_plan:
            planned = set(names)
            for name, value in vars(item).items():
                if isinstance(value, np.ndarray) and value.dtype.kind != "O":
                    assert name in planned, f"late discrete array omitted from plan: {item.name}.{name}"
            assert "x_set" in planned

    try:
        fault_first, measurement_first = run_fault_branch()
        assert_plan_covers_late_arrays()

        # Interpose a different topology counterfactual, then restore the same
        # post-setup checkpoint and replay the original fault branch.
        plant.restore(base)
        plant.apply_electrical(2, "LINE23-24", active=True)
        for _ in range(2):
            plant.advance(1/30)
        plant.restore(base)

        fault_after_line, measurement_after_line = run_fault_branch()
        np.testing.assert_allclose(fault_after_line["x"], fault_first["x"],
                                   rtol=0, atol=2e-10)
        np.testing.assert_allclose(fault_after_line["y"], fault_first["y"],
                                   rtol=0, atol=2e-10)
        np.testing.assert_allclose(measurement_after_line, measurement_first,
                                   rtol=0, atol=2e-10)
        _assert_nested_checkpoint_equal(fault_after_line["augmented_runtime_state"],
                                        fault_first["augmented_runtime_state"])
    finally:
        plant.restore(base)
