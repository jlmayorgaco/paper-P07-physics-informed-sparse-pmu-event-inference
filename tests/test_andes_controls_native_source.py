import sys
import types

import numpy as np

from models import andes_controls as controls


class _Observer:
    # Deliberately has no class-3 templates, matching a masked-out torque site.
    codes = np.array([1, 2])
    sites = np.array(["BUS1", "LINE1-2"])


def _install_mock_native_module(monkeypatch):
    package = types.ModuleType("bayes_v3")
    package.__path__ = []
    electrical = types.ModuleType("bayes_v3.electrical")
    electrical.ElectricalObserver = _Observer
    electrical.PRE = 24
    electrical.POST = 4
    electrical.PROJECT = np.eye(32)
    electrical.SCALE = np.ones(4)
    electrical.coordinates = lambda window: np.zeros((32,))
    package.electrical = electrical
    monkeypatch.setitem(sys.modules, "bayes_v3", package)
    monkeypatch.setitem(sys.modules, "bayes_v3.electrical", electrical)
    monkeypatch.setattr(controls, "_runtime_check", lambda module: None)
    monkeypatch.setattr(controls, "_NATIVE_OBSERVER", None)


def test_native_source_uses_tuple_contract_for_incomplete_window(monkeypatch):
    _install_mock_native_module(monkeypatch)
    raw = np.zeros((20, 8, 5), dtype=np.float32)
    assert controls._native_source(raw, onset=18, code=3) == ("", float("-inf"))


def test_native_source_keeps_family_usable_when_live_mask_has_no_template(monkeypatch):
    _install_mock_native_module(monkeypatch)
    raw = np.zeros((40, 8, 5), dtype=np.float32)  # every PMU unavailable
    source, score = controls._native_source(raw, onset=24, code=3)
    assert source == "" and score == float("-inf")

    # The source search tolerates an unresolved site and returns its causal
    # fallback onset; the caller can preserve the already selected family.
    monkeypatch.setattr(controls, "_native_source", lambda *args: ("", float("-inf")))
    assert controls._best_native_source(raw, pub=39, code=3) == ("", 9)
