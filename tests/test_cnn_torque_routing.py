"""Prevent the CNN control from searching torque in an electrical-only bank."""
from contextlib import nullcontext
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from models import andes_controls as controls


@pytest.mark.parametrize('family', [1, 2, 3, 4])
def test_cnn_dispatch_preserves_time_and_selects_the_family_catalogue(monkeypatch, family):
    fake_torch = SimpleNamespace(float32=np.float32,
        tensor=lambda a, dtype=None: np.asarray(a, dtype=dtype), no_grad=nullcontext)
    monkeypatch.setitem(sys.modules, 'torch', fake_torch)
    logits = np.zeros((1, 4)); logits[0, family-1] = 10.
    reader = controls._Reader(dict(threshold=0., cnn=dict(means=[0., 0.], scales=[1., 1.],
                                  model=lambda *_args: logits)), 'cnnf')
    trigger = dict(code=1, source='BUS6', onset_est=80, detected=109, published=109)
    reader._front = SimpleNamespace(predict=lambda _prefix: [trigger])
    monkeypatch.setattr(controls, '_andescnn_features',
                        lambda *_args, **_kwargs: (np.ones((1, 2)), np.ones((1, 2))))
    calls = []
    def electrical(raw, pub, code):
        assert code in (1, 2, 4)
        calls.append(('electrical', pub, code))
        return 'ELECTRICAL_SITE', 86
    def mechanical(raw, pub):
        calls.append(('torque', pub))
        return 'BUS37', 87
    monkeypatch.setattr(controls, '_best_native_source', electrical)
    monkeypatch.setattr(controls, '_best_torque_source', mechanical)
    result = reader._predict_cnn(np.zeros((120, 8, 5), dtype=np.float32))
    assert len(result) == 1
    assert result[0]['code'] == family
    assert result[0]['detected'] == result[0]['published'] == 109
    assert result[0]['source'] == ('BUS37' if family == 3 else 'ELECTRICAL_SITE')
    assert calls == ([('torque', 109)] if family == 3 else [('electrical', 109, family)])


def test_torque_source_search_never_sees_reports_after_publication(monkeypatch):
    seen = []
    def source(prefix, onset):
        seen.append(len(prefix))
        assert len(prefix) == 110
        return 'BUS37', float(onset)
    monkeypatch.setattr(controls, '_torque_source', source)
    controls._best_torque_source(np.zeros((200, 8, 5)), 109)
    assert seen
