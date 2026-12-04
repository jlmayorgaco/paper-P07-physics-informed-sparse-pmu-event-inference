"""Small native ANDES contract tests; these are not event-accuracy metrics."""
from __future__ import annotations

import numpy as np
import pytest

from models.native_state_model import NativeStateModel


@pytest.fixture(scope="module")
def model():
    obj = NativeStateModel(load_scale=1.)
    yield obj
    obj.close()


def test_native_linearization_and_measurement_contract(model):
    result = model.linearize(1/30)
    n = len(model.state_vector())
    assert result["A"].shape == result["F"].shape == (n, n)
    assert result["B_torque"].shape == result["Gamma"].shape == (n, 10)
    assert result["H"].shape == (32, n)
    assert result["physical_mean"].shape == model.measurement().shape == (32,)
    assert result["mask"].shape == model.measurement_mask().shape == (32,)
    assert np.all(np.isfinite(result["F"]))
    assert np.all(np.isfinite(result["H"]))
    np.testing.assert_allclose(result["physical_mean"], 0., atol=1e-7)


def test_dense_folding_matches_native_eig_permutation(model):
    from andes.routines.eig import EIG
    from models.native_state_model import _dense
    dae = model.system.dae
    model._update_jacobians()
    eig = EIG(model.system, {"plot": 0})
    eig.x_name = np.asarray(dae.x_name)
    eig.x_tex_name = np.asarray(dae.x_tex_name)
    eig.find_zero_states()
    native = eig._fold_zstates(dae.fx, dae.fy, dae.gx, dae.gy,
                              np.asarray(dae.Tf, float).copy())
    dense, tf, zero, _ = model._folded_jacobians()
    for direct, reference in zip(dense, native[:4], strict=True):
        np.testing.assert_allclose(direct, _dense(reference), atol=1e-12, rtol=1e-12)
    np.testing.assert_array_equal(tf, native[4])
    np.testing.assert_array_equal(zero, eig.zstate_idx)


def test_observation_only_path_matches_full_flow_tangent(model):
    full = model.linearize()
    observation = model.observation_model()
    np.testing.assert_allclose(observation["H"], full["H"], atol=1e-11, rtol=1e-11)
    np.testing.assert_allclose(observation["physical_mean"], full["physical_mean"], atol=1e-12)
    snap = model.snapshot()
    model.set_state(model.state()+full["Gamma"][:, 0]*1e-3)
    assert np.max(abs(model.system.dae.g)) < 2.5e-8
    model.restore(snap)


def test_set_state_projects_native_constraints(model):
    baseline = model.snapshot()
    target = model.state_vector()
    model.set_state(target, project=True)
    dae = model.system.dae
    model._update_fg()
    assert np.linalg.norm(dae.g, ord=np.inf) < 2e-7
    assert np.linalg.norm(np.asarray(dae.f)[model._zero_x], ord=np.inf) < 2e-7
    np.testing.assert_allclose(model.state_vector(), target, atol=2e-8, rtol=0)
    model.restore(baseline)


def test_small_reduced_state_update_uses_native_chart_and_gauge(model):
    snap = model.snapshot()
    x0 = model.state_vector()
    lin = model.linearize(1/30)
    assert len(x0) == 150
    target = x0 + lin["Gamma"][:, 0] * 1e-3
    model.set_state(target, project=True)
    dae = model.system.dae
    model._update_fg()
    assert np.max(np.abs(dae.g)) < 2e-8
    assert np.max(np.abs(np.asarray(dae.f)[model._zero_x])) < 2e-8
    np.testing.assert_allclose(model.state_vector(), target, atol=3e-8, rtol=0)
    flow = np.asarray(dae.f)[model._nonzero_x] / np.asarray(dae.Tf)[model._nonzero_x]
    assert np.max(np.abs(model._constraint @ flow)) < 2e-7
    model.restore(snap)


def test_measurement_jacobian_matches_small_native_state_perturbation(model):
    snap = model.snapshot()
    lin = model.linearize(1/30)
    x0 = model.state_vector()
    # Select a differential coordinate with nontrivial measurement sensitivity.
    col = int(np.argmax(np.linalg.norm(lin["H"], axis=0)))
    eps = 2e-7
    xp = x0.copy()
    xp[col] += eps
    dae = model.system.dae
    dae.x[:] = model._map_reduced_to_full_x(xp)
    dae.y[:] += lin["y_sensitivity"][:, col] * eps
    model._update_fg()
    yp = model.measurement()
    model.restore(snap)
    pred = lin["H"][:, col] * eps
    observed = yp - lin["physical_mean"]
    mask = lin["mask"]
    assert np.max(np.abs(observed[mask] - pred[mask])) < 2e-3
    model.restore(snap)


def test_quiet_native_itm_continuity(model):
    snap = model.snapshot()
    x0 = model.state_vector()
    y0 = model.measurement()
    model.advance(.1, None)
    assert model.system.dae.t == pytest.approx(.1, abs=1e-10)
    assert np.max(np.abs(model.state_vector() - x0)) < 2e-5
    assert np.max(np.abs(model.measurement() - y0)) < 2e-4
    model.restore(snap)


def test_bad_inputs_fail_closed(model):
    with pytest.raises(ValueError):
        model.set_state(np.zeros(3))
    with pytest.raises(ValueError):
        model.advance(.01, np.zeros(9))


def test_torque_operator_matches_global_residual_finite_difference(model):
    """Catch confusion between internal equation order and global DAE rows."""
    snap = model.snapshot()
    model._torque[:] = 0.
    model._update_fg()
    baseline = model.system.dae.g.copy()
    for j in range(model.system.GENROU.n):
        model._torque[:] = 0.
        model._torque[j] = .001
        model._update_fg()
        derivative = (model.system.dae.g-baseline)/.001
        expected = np.zeros_like(derivative)
        expected[int(model.system.GENROU.tm.a[j])] = 1.
        np.testing.assert_allclose(derivative, expected, atol=1e-8, rtol=1e-8)
    model.restore(snap)


def test_native_fault_callback_changes_measurement_and_restores(model):
    snap = model.snapshot()
    before = model.measurement()
    model.apply_electrical(1, "BUS39", active=True)
    model.advance(.02)
    activated = model.measurement()
    assert np.max(np.abs(activated - before)) > 1e-3
    assert model._fault_active[model._fault_by_bus[39]]
    assert model.system.Fault.uf.v[model._fault_by_bus[39]] == 1.
    model.apply_electrical(1, "BUS39", active=False)
    model.advance(.02)
    model.restore(snap)
    assert not model._fault_active[model._fault_by_bus[39]]


def test_torque_input_persists_and_snapshot_restores(model):
    snap = model.snapshot()
    torque = np.zeros(10)
    torque[0] = .01
    model.set_torque(torque)
    assert np.max(np.abs(model.system.dae.g)) < 2e-8
    assert np.max(np.abs(np.asarray(model.system.dae.f)[model._zero_x])) < 2e-8
    model.advance(1/128, None)
    np.testing.assert_array_equal(model._torque, torque)
    saved = model.snapshot()
    model.clear_torque()
    np.testing.assert_array_equal(model._torque, np.zeros(10))
    model.restore(saved)
    np.testing.assert_array_equal(model._torque, torque)
    model.restore(snap)
