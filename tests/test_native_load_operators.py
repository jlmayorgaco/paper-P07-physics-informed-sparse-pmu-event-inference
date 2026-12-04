"""Check electrical load derivatives against independently perturbed native DAE."""
import numpy as np
import pytest

from models.augmented_native_model import AugmentedNativeModel


@pytest.fixture(scope='module')
def plant():
    value = AugmentedNativeModel(load_scale=1.04)
    yield value
    value.close()


def test_load_residual_operator_uses_global_bus_equations(plant):
    origin = plant.snapshot()
    s = plant.system
    plant._update_fg()
    g0 = s.dae.g.copy()
    analytic = plant.load_residual_operator()
    eps = 1e-5
    for j in range(s.PQ.n):
        s.PQ.Ppf.v[:] = origin['load_p']; s.PQ.Qpf.v[:] = origin['load_q']
        s.PQ.Ppf.v[j] += eps*plant.load_unit*plant._p0[j]
        s.PQ.Qpf.v[j] += eps*plant.load_unit*plant._q0[j]
        plant._update_fg()
        np.testing.assert_allclose((s.dae.g-g0)/eps, analytic[:, j], rtol=2e-5, atol=2e-8)
    plant.restore(origin)


def test_algebraic_and_dynamic_load_operators_predict_native_perturbations(plant):
    origin = plant.snapshot()
    lin = plant.linearize()
    h0 = plant.measurement().copy()
    # A 1e-4 relative PQ change stays local while its state increment remains
    # above ANDES' 1e-6 Newton stopping tolerance (load_unit is 0.1).
    eps = 1e-3
    plant.advance(plant.dt)
    x_null = plant.state().copy()
    for bus in (3, 31, 39):
        j = plant.load_buses.index(bus)
        plant.restore(origin)
        load = np.zeros(len(plant.load_buses)); load[j] = eps
        plant.set_load_amplitudes(load)
        dh = (plant.measurement()-h0)/eps
        relative = np.linalg.norm(dh-lin['D_load'][:, j])/np.linalg.norm(lin['D_load'][:, j])
        assert relative < .01
        plant.advance(plant.dt)
        dx = (plant.state()-x_null)/eps
        relative = np.linalg.norm(dx-lin['Gamma_load'][:, j])/np.linalg.norm(lin['Gamma_load'][:, j])
        assert relative < .03
    plant.restore(origin)


def test_open_terminal_uses_the_same_recorded_coordinates_as_continuation(plant):
    origin = plant.snapshot()
    j = 0
    line = plant._terminal_lines[j]
    site = plant.system.Line.idx.v[line]
    plant.apply_electrical(2, site, active=True)
    plant.set_state(plant.state())
    measurement = plant.measurement()
    assert plant.measurement_mask().all()
    assert measurement[4*j+2] == pytest.approx(-abs(plant._base_i[j])/5.)
    assert measurement[4*j+3] == 0.
    plant.restore(origin)
