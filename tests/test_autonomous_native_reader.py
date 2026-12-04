from __future__ import annotations

import numpy as np
import pytest

from models import autonomous_native_reader as reader_module
from models.autonomous_native_reader import AutonomousNativeReader


def _reader_params(folder):
    np.savez(folder/'noise_fit.npz', F=np.eye(1), H=np.zeros((32, 1)),
             Q=np.eye(1), P=np.eye(1), R=np.eye(32))


def test_reader_warmup_defaults_on_and_can_be_disabled(tmp_path, monkeypatch):
    _reader_params(tmp_path)
    monkeypatch.setattr(reader_module, 'load_operating_point_bank',
                        lambda _path: {'current_center_A': np.zeros(8)})
    calls = []

    def warmup_spy(self):
        calls.append(self)
        self.nominal_warmup_seconds = .25

    monkeypatch.setattr(AutonomousNativeReader, '_warmup_nominal_model', warmup_spy)
    default = AutonomousNativeReader(fitted_inputs=tmp_path, input_priors=tmp_path/'prior.npz')
    disabled = AutonomousNativeReader(fitted_inputs=tmp_path, input_priors=tmp_path/'prior.npz',
                                      warmup=False)

    assert default.warmup_enabled is True
    assert default.nominal_warmup_seconds == .25
    assert disabled.warmup_enabled is False
    assert disabled.nominal_warmup_seconds == 0.
    assert calls == [default]


def test_nominal_warmup_constructs_linearizes_and_closes_one_discarded_model(monkeypatch):
    calls = []

    class FakeSampledModel:
        def __init__(self, *, load_scale):
            calls.append(('construct', load_scale))

        def linearize(self):
            calls.append(('linearize',))
            return {'A': np.eye(1)}

        def close(self):
            calls.append(('close',))

    monkeypatch.setattr(reader_module, 'SampledNativeModel', FakeSampledModel)
    reader = object.__new__(AutonomousNativeReader)
    reader.nominal_warmup_seconds = 0.
    reader._warmup_nominal_model()

    assert calls == [('construct', 1.), ('linearize',), ('close',)]
    assert reader.nominal_warmup_seconds >= 0.


def test_prior_file_alone_cannot_enable_a_rejected_experimental_policy(tmp_path, monkeypatch):
    _reader_params(tmp_path)
    monkeypatch.setattr(reader_module, 'load_operating_point_bank',
                        lambda _path: {'current_center_A': np.zeros(8)})
    with pytest.raises(ValueError, match='explicit topology-end policy'):
        AutonomousNativeReader(fitted_inputs=tmp_path, topology_end_prior=tmp_path/'prior.npz',
                               warmup=False)
