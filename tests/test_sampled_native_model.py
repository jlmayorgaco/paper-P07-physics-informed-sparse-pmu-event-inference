"""Checks for ITM-matched frozen-linearization operators on the native plant."""
import numpy as np
import pytest

from models.augmented_native_model import AugmentedNativeModel
from models.sampled_native_model import SampledNativeModel


@pytest.fixture(scope="module")
def plants():
    reference = AugmentedNativeModel(load_scale=1.04)
    sampled = SampledNativeModel(load_scale=1.04)
    try:
        yield reference, sampled
    finally:
        reference.close()
        sampled.close()


def _restore_pair(plants, snapshots):
    for model, snapshot in zip(plants, snapshots, strict=True):
        model.restore(snapshot)


def _assert_continuous_tangents_match(reference, sampled, dt):
    old = reference.linearize(dt)
    new = sampled.linearize(dt)
    for key in ("A", "B_torque", "B_load", "H", "D_load"):
        np.testing.assert_allclose(new[key], old[key], rtol=2e-8, atol=2e-10, err_msg=key)
    np.testing.assert_allclose(new["D_torque"], old["measurement_input_sensitivity"],
                               rtol=2e-8, atol=2e-10, err_msg="D_torque")


def _repeated_trapezoid(A, B, dt, maximum):
    count = int(np.ceil(dt/maximum))
    h = dt/count
    eye = np.eye(A.shape[0])
    fs = np.linalg.solve(eye-h*A/2, eye+h*A/2)
    bs = np.linalg.solve(eye-h*A/2, h*B)
    f, g = eye.copy(), np.zeros_like(B)
    for _ in range(count):
        g = fs@g+bs
        f = fs@f
    return f, g


def test_equilibrium_tangents_and_sampled_operators(plants):
    reference, sampled = plants
    snapshots = [p.snapshot() for p in plants]
    try:
        _assert_continuous_tangents_match(reference, sampled, 1/30)
        lin = sampled.linearize(1/30)
        F, G = _repeated_trapezoid(lin["A"], np.column_stack((lin["B_torque"], lin["B_load"])),
                                   1/30, 1/128)
        np.testing.assert_allclose(lin["F"], F, rtol=2e-12, atol=2e-13)
        np.testing.assert_allclose(np.column_stack((lin["Gamma_torque"], lin["Gamma_load"])),
                                   G, rtol=2e-12, atol=2e-13)
        assert lin["sampled_discretization"]["substeps"] == 5
    finally:
        _restore_pair(plants, snapshots)


def test_non_equilibrium_native_tangents_match_original(plants):
    reference, sampled = plants
    snapshots = [p.snapshot() for p in plants]
    try:
        torque = np.zeros(reference.system.GENROU.n)
        torque[0] = 2e-3
        for p in plants:
            p.set_torque(torque)
            p.advance(1/30)
        _assert_continuous_tangents_match(reference, sampled, 1/30)
    finally:
        _restore_pair(plants, snapshots)


def test_one_report_combined_torque_and_load_finite_difference(plants):
    reference, sampled = plants
    snapshot = sampled.snapshot()
    ref_snapshot = reference.snapshot()
    try:
        dt = 1/30
        lin = sampled.linearize(dt)
        ref_lin = reference.linearize(dt)
        zero_torque = np.zeros(sampled.system.GENROU.n)
        zero_load = np.zeros(sampled.system.PQ.n)
        sampled.set_physical_inputs(zero_torque, zero_load, project=False)
        sampled.advance(dt)
        state_null = sampled.state().copy()

        sampled.restore(snapshot)
        eps = 2e-4
        torque = zero_torque.copy()
        load = zero_load.copy()
        torque[0] = eps
        load[3] = eps
        sampled.set_physical_inputs(torque, load, project=False)
        sampled.advance(dt)
        observed = (sampled.state()-state_null)/eps
        predicted = lin["Gamma_torque"][:, 0] + lin["Gamma_load"][:, 3]
        old_predicted = ref_lin["Gamma"][:, 0] + ref_lin["Gamma_load"][:, 3]
        relative = np.linalg.norm(observed-predicted)/max(np.linalg.norm(predicted), 1e-12)
        old_relative = np.linalg.norm(observed-old_predicted)/max(np.linalg.norm(old_predicted), 1e-12)
        assert np.isfinite(relative) and np.isfinite(old_relative)
        assert relative < old_relative
    finally:
        sampled.restore(snapshot)
        reference.restore(ref_snapshot)
