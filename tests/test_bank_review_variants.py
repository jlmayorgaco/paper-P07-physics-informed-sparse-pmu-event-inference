"""Check that the scientific ablation removes projection alone."""
from types import ModuleType
import sys

import numpy as np

from models import bank_review_variants as variants
from cli import native_development as driver


def test_unprojected_signatures_preserve_mask_scales_detrend_and_onset_alternatives(tmp_path, monkeypatch):
    parent = ModuleType('bayes_v3')
    base = ModuleType('bayes_v3.torque_innovation')
    base.HERE, base.L, base.LEFT = tmp_path, 36, 12
    base.SD = np.array([.0015, .0015, 5., .012])
    t = np.arange(36.)
    q = np.linalg.qr(np.column_stack((np.ones(36), t)))[0]
    base.P = np.eye(36)-q@q.T
    response = np.random.default_rng(4).normal(size=(2, 170, 8, 4))
    np.savez(tmp_path/'torque_history.npz', response=response, sites=['BUS35', 'BUS36'])
    parent.torque_innovation = base
    monkeypatch.setitem(sys.modules, 'bayes_v3', parent)
    monkeypatch.setitem(sys.modules, 'bayes_v3.torque_innovation', base)
    variants.unprojected_operators.cache_clear()
    mask, sites, u, h, norm, off, offnorm = variants.unprojected_operators(255 ^ 2, True)
    assert not mask[1].any() and not mask[7, 3]
    assert mask.sum() == 27
    assert list(sites) == ['BUS35', 'BUS36']
    assert u.shape == (0, 36*27)
    step = np.zeros((2, 36, 27))
    step[:, 12:] = (response[:, :24, mask]/np.broadcast_to(base.SD, (8, 4))[mask])
    expected = np.einsum('ij,njc->nic', base.P, step).reshape(2, -1)
    np.testing.assert_allclose(h, expected)
    np.testing.assert_allclose(norm, (expected**2).sum(axis=1))
    assert off.shape == (24, 36*27)
    np.testing.assert_allclose(offnorm, (off**2).sum(axis=1))
    # Same ablation before/after a switch: no recovery projection in either.
    other = variants.unprojected_operators(255 ^ 2, False)
    np.testing.assert_array_equal(h, other[3])
    variants.unprojected_operators.cache_clear()


def test_source_guard_covers_nested_physics_and_simulator_code(tmp_path, monkeypatch):
    for name in ('models/physics/model.py', 'simulators/ieee39/plants.py',
                 'output/runtime/src/fast7_model.py', 'scripts/audit.py'):
        path = tmp_path/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('# scientific source\n', encoding='utf-8')
    monkeypatch.setattr(driver, 'ROOT', tmp_path)
    guarded = driver._source_paths(tmp_path/'output/runtime')
    assert tmp_path/'models/physics/model.py' in guarded
    assert tmp_path/'simulators/ieee39/plants.py' in guarded


def test_no_proposal_route_emits_nothing_even_with_available_data():
    assert variants.NoProposals().predict(np.zeros((100, 8, 5))) == []
