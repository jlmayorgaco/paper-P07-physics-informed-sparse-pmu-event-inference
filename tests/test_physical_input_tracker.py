"""Integration contracts for the joint physical-input tracker on a fake plant."""
from __future__ import annotations

import numpy as np
import pytest
from scipy.linalg import block_diag

from models.dynamic_gaussian import StreamingGaussianFilter
from models.physical_input_tracker import PhysicalInputTracker


class _Network:
    class _GENROU:
        bus = type("Bus", (), {"v": np.array([35, 36])})()
        n = 2
    GENROU = _GENROU()


class _FakeAugmentedPlant:
    def __init__(self):
        self.system = _Network()
        self.load_buses = (5, 6)
        self.dt = 1/30
        self.x = np.array([.1, -.2])
        self._base_i = np.zeros(8)
        self.torque = np.zeros(2)
        self.loads = np.zeros(2)
        self.mode = False
        self.set_inputs_calls = []
        self.set_state_calls = 0
        self.lin_calls = 0
        self._Dload = np.zeros((32, 2))
        self._Dload[0, 0], self._Dload[1, 1] = 2., -3.

    def state(self):
        return self.x.copy()

    def set_state(self, value):
        self.set_state_calls += 1
        self.x = np.asarray(value, float).copy()

    def measurement_mask(self):
        return np.ones(32, dtype=bool)

    def measurement(self):
        return self._measurement_matrix()@self.x+self._Dload@self.loads

    def load_amplitudes(self):
        return self.loads.copy()

    def _measurement_matrix(self):
        H = np.zeros((32, 2))
        H[0, 0], H[1, 1] = 1., .5
        return H

    def linearize(self):
        self.lin_calls += 1
        A = np.diag([.9, .8])
        H = self._measurement_matrix()
        gamma = np.array([[.3, -.1], [.2, .4]])
        gamma_load = np.array([[.5, -.2], [-.3, .6]])
        if self.mode:
            gamma_load = gamma_load*2
        return {"F": A, "Gamma": gamma, "Gamma_load": gamma_load,
                "D_load": self._Dload.copy(), "H": H,
                "physical_mean": self.measurement(), "mask": self.measurement_mask()}

    observation_model = linearize

    def advance(self, dt):
        lin = self.linearize()
        self.x = (lin["F"]@self.x + lin["Gamma"]@self.torque
                  + lin["Gamma_load"]@self.loads)

    def set_physical_inputs(self, torque, loads, *, project=True):
        self.torque = np.asarray(torque, float).copy()
        self.loads = np.asarray(loads, float).copy()
        self.set_inputs_calls.append((self.torque.copy(), self.loads.copy(), project))

    def apply_electrical(self, code, site, *, active=True, amplitude=0.):
        self.mode = bool(active)

    def snapshot(self):
        return {"x": self.x.copy(), "torque": self.torque.copy(),
                "loads": self.loads.copy(), "mode": self.mode}

    def restore(self, state):
        self.x = state["x"].copy()
        self.torque = state["torque"].copy()
        self.loads = state["loads"].copy()
        self.mode = bool(state["mode"])


def _noise():
    H = np.zeros((32, 1)); H[2, 0] = .1
    R = np.eye(32)*.4
    return {"scale": np.ones(32), "F": np.array([[.7]]), "H": H,
            "Q": np.array([[.01]]), "P": np.array([[.2]]), "R": R}


def _tracker():
    return PhysicalInputTracker(_FakeAugmentedPlant(), _noise(), np.zeros(8),
                                batch_size=3, initial_variance=.1)


def _add_inputs(tracker, labels, amplitudes):
    old = tracker.filter
    tracker.inputs = [dict(code=c, site=s, onset=0, unit=.1) for c, s in labels]
    tracker.n += len(labels)
    tracker.Q = block_diag(tracker.Q, np.zeros((len(labels), len(labels))))
    tracker.filter = StreamingGaussianFilter(np.r_[old.mean, amplitudes],
        block_diag(old.covariance, np.eye(len(labels))*.01))
    tracker._refresh_tangent()


def _report(value=0.):
    r = np.zeros((8, 5)); r[:, 4] = 1.; r[0, 0] = value
    return r


def test_input_maps_distinguish_torque_load_and_instrument_bias():
    tracker = _tracker()
    _add_inputs(tracker, [(3, 35), (4, 6), (7, 10)], np.array([2., 1.5, .4]))
    lin = tracker._batch_lin
    B, D = tracker._input_maps(lin)
    np.testing.assert_allclose(B[:, 0], lin["Gamma"][:, 0]*.1)
    np.testing.assert_allclose(B[:, 1], lin["Gamma_load"][:, 1])
    np.testing.assert_allclose(D[:, 1], lin["D_load"][:, 1])
    assert D[12, 2] == pytest.approx(.015/tracker.scale[12])
    assert D[14, 2] == pytest.approx(25./tracker.scale[14])
    assert np.count_nonzero(D[:, 0]) == 0


def test_observation_input_map_needs_no_load_flow_operator():
    tracker = _tracker()
    _add_inputs(tracker, [(4, 6), (7, 10)], np.array([1.5, .4]))
    observation = dict(tracker._batch_lin)
    observation.pop("Gamma_load")
    D = tracker.observation_input_map(observation)
    np.testing.assert_allclose(D[:, 0], observation["D_load"][:, 1])
    assert D[12, 1] == pytest.approx(.015/tracker.scale[12])
    assert D[14, 1] == pytest.approx(25./tracker.scale[14])


def test_sync_and_observation_offset_do_not_double_count_native_load():
    tracker = _tracker()
    _add_inputs(tracker, [(3, 35), (4, 6), (7, 10)], np.array([2., 1.5, .4]))
    torque, loads, project = tracker.plant.set_inputs_calls[-1]
    np.testing.assert_allclose(torque, [.2, 0.])
    np.testing.assert_allclose(loads, [0., 1.5])
    assert project is False
    _, D = tracker._input_maps(tracker._batch_lin)
    # Move the inferred load mean while the native nonlinear base still holds
    # 1.5. Only the .25 posterior correction contributes through D_load.
    tracker.filter.mean[-2] = 1.75
    offset = tracker._observation_offset(D)
    expected = D[:, 1]*.25 + D[:, 2]*.4
    np.testing.assert_allclose(offset, expected)


def test_mode_switch_updates_load_tangent_for_outgoing_report():
    tracker = _tracker()
    tracker.step(_report())
    tracker.queue_electrical(1, "BUS5", after_observation=True)
    row = tracker.step(_report())
    assert row["Gamma_load_in"][0, 0] == pytest.approx(.5)
    assert tracker._batch_lin["Gamma_load"][0, 0] == pytest.approx(1.)
    assert row["D_load_current"][0, 0] == pytest.approx(2.)


def test_snapshot_restore_recovers_native_and_filter_state():
    tracker = _tracker()
    tracker.step(_report(.1))
    tracker.step(_report(.2))
    state = tracker.snapshot()
    expected_mean = tracker.filter.mean.copy()
    expected_native = tracker.plant.snapshot()
    tracker.step(_report(.9))
    tracker.restore(state)
    np.testing.assert_array_equal(tracker.filter.mean, expected_mean)
    np.testing.assert_array_equal(tracker.plant.x, expected_native["x"])
    assert tracker.index == state["index"]
    assert len(tracker.rows) == len(state["rows"])


def test_snapshot_rows_are_isolated_from_later_mutation():
    tracker = _tracker()
    row = tracker.step(_report(.1))
    state = tracker.snapshot()
    row["mask"][0] = False
    tracker.restore(state)
    # A checkpoint must be independent of later mutations to returned rows.
    assert bool(tracker.rows[-1]["mask"][0])


def test_train_process_covariance_is_added_once_and_survives_input_changes():
    noise = _noise()
    physical = np.array([[.04, .012], [.012, .03]])
    noise['physical_Q'] = physical
    tracker = PhysicalInputTracker(_FakeAugmentedPlant(), noise, np.zeros(8), batch_size=2)
    np.testing.assert_array_equal(tracker.Q[:2, :2], physical)
    np.testing.assert_array_equal(tracker.Q[2:, 2:], noise['Q'])
    saved = tracker.snapshot()
    tracker.step(_report(.1))
    tracker.restore(saved)
    np.testing.assert_array_equal(tracker.Q[:2, :2], physical)
    assert not np.shares_memory(tracker.Q[:2, :2], physical)


@pytest.mark.parametrize('bad', [np.eye(3), np.array([[1., 0.], [0., -.2]])])
def test_physical_covariance_dimension_and_psd_are_checked(bad):
    noise = _noise()
    noise['physical_Q'] = bad
    with pytest.raises(ValueError):
        PhysicalInputTracker(_FakeAugmentedPlant(), noise, np.zeros(8), batch_size=2)


def test_context_process_noise_follows_known_actions_without_rewriting_old_rows():
    noise = _noise()
    keys = ('normal', 'fault_active', 'line_active', 'fault_recovery', 'line_recovery')
    noise['physical_Q_contexts'] = {key: np.eye(2)*(j+1)*.01 for j, key in enumerate(keys)}
    tracker = PhysicalInputTracker(_FakeAugmentedPlant(), noise, np.zeros(8), batch_size=2)
    row = tracker.step(_report())
    old_Q = row['Q'].copy()
    tracker.apply_mode_now(2, 'LINE1-2', active=True)
    assert tracker.process_context == 'line_active'
    np.testing.assert_array_equal(tracker.Q[:2, :2], noise['physical_Q_contexts']['line_active'])
    np.testing.assert_array_equal(row['Q'], old_Q)
    checkpoint = tracker.snapshot()
    tracker.apply_mode_now(2, 'LINE1-2', active=False)
    assert tracker.process_context == 'line_recovery'
    tracker.restore(checkpoint)
    assert tracker.process_context == 'line_active'
    np.testing.assert_array_equal(tracker.Q[:2, :2], noise['physical_Q_contexts']['line_active'])
