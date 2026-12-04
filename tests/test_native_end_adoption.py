"""Internal mode-end decisions preserve causal evidence and input rivals."""
from types import SimpleNamespace
import numpy as np
import pytest

from models.autonomous_native_reader import AutonomousNativeReader
from models.cached_gaussian import CachedGaussianFilter
from models import native_topology_end


def reader_fixture(monkeypatch, bf, birth_mass=-10.):
    reader = object.__new__(AutonomousNativeReader)
    reader.topology_end_hazards = {1: .03, 2: .025}
    reader.topology_end_policy = 'instant'
    reader.topology_end_diagnostics = []
    reader.proposer = SimpleNamespace(active={(2, 'LINE_A'): {'onset': 30}}, last_transition=30)
    reader._mode_closure_seeds = {(2, 'LINE_A'): {'x': np.zeros(1), 'y': np.zeros(1)}}
    reader.controls, reader.checkpoints, reader.input_checkpoints = {}, {20: 'old'}, {20: 'old'}
    reader.decoder = SimpleNamespace(
        hypothesis_masses=lambda: ({('continue',): np.log(.75), ('birth', 3, 35): birth_mass}, {}),
        _reset_epoch=lambda: None, latest_birth='old', _latest_row='old', _latest_end_results=['old'])
    restored, contexts, refreshed = [], [], []
    plant = SimpleNamespace(restore=lambda state: restored.append(state),
        set_state=lambda state: restored.append(('state', state.tolist())),
        apply_electrical=lambda code, site, active: restored.append(('topology', code, site, active)))
    filt = CachedGaussianFilter(np.zeros(2), np.eye(2))
    filt.log_evidence, filt.report_count = -123., 56
    reader.tracker = SimpleNamespace(filter=filt, plant=plant, index=56, rows=[1], np=1,
        _electrical_process_context=lambda *args: contexts.append(args),
        _refresh_tangent=lambda: refreshed.append(True))
    result = dict(log_bayes_factor_closed_vs_open=bf,
        native_report_prior_snapshot='open-native-prior',
        posterior_mean=np.array([.1, -.2]), posterior_covariance=np.eye(2)*.3)
    def compare(*_args, **kwargs):
        assert kwargs['readout_only'] is True
        return result
    monkeypatch.setattr(native_topology_end, 'compare_instant_end', compare)
    return reader, restored, contexts, refreshed


def test_neutral_end_likelihood_does_not_override_persistence(monkeypatch):
    reader, restored, _, _ = reader_fixture(monkeypatch, bf=0.)
    assert not reader._try_topology_end({'index': 56})
    assert restored == []
    assert reader.tracker.filter.log_evidence == -123.


def test_end_adoption_replaces_report_update_without_counting_it_twice(monkeypatch):
    reader, restored, contexts, refreshed = reader_fixture(monkeypatch, bf=20.)
    assert reader._try_topology_end({'index': 56})
    assert restored == ['open-native-prior', ('state', [.1]), ('topology', 2, 'LINE_A', False)]
    assert reader.tracker.filter.log_evidence == pytest.approx(-103.)
    assert reader.tracker.filter.report_count == 56
    np.testing.assert_array_equal(reader.tracker.filter.mean, [.1, -.2])
    assert contexts == [(2, False)] and refreshed == [True]
    assert reader.proposer.active == {}
    assert reader.checkpoints == {} and reader.input_checkpoints == {}
    assert reader.decoder.latest_birth is None
    assert reader.controls[55][0]['closing'] is True


def test_a_better_new_input_hypothesis_blocks_topology_end(monkeypatch):
    reader, restored, _, _ = reader_fixture(monkeypatch, bf=20., birth_mass=30.)
    assert not reader._try_topology_end({'index': 56})
    assert restored == []
    assert reader.proposer.active
