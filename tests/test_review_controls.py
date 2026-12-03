import json

import numpy as np
import pytest

from models import review_controls as rc


def _split(path, parents):
    path.mkdir()
    np.save(path / "pmu.npy", np.zeros((len(parents), 720, 8, 5), np.float32))
    (path / "design.json").write_text(json.dumps([
        {"parent": p, "truth": []} for p in parents
    ]), encoding="utf-8")


def test_reads_record_shape_and_groups_augmented_views_by_parent(tmp_path):
    train = tmp_path / "train"
    _split(train, ["physical-a", "physical-a", "physical-b"])
    _, rows, parents = rc._read(train)
    assert len(rows) == 3
    assert parents == {"physical-a", "physical-b"}


def test_rejects_bad_record_shape(tmp_path):
    folder = tmp_path / "bad"
    folder.mkdir()
    np.save(folder / "pmu.npy", np.zeros((1, 719, 8, 5), np.float32))
    (folder / "design.json").write_text('[{"parent":"p"}]', encoding="utf-8")
    with pytest.raises(ValueError, match="expected records"):
        rc._read(folder)


def test_train_refuses_parent_leakage_before_fitting(tmp_path):
    train, cal = tmp_path / "train", tmp_path / "cal"
    _split(train, ["shared", "train-only"])
    _split(cal, ["shared", "cal-only"])
    with pytest.raises(ValueError, match="parent leakage"):
        rc.train(train, cal, tmp_path / "weights")


def test_causal_spectral_feature_shape_and_prefix_invariance():
    rng = np.random.default_rng(12)
    record = rng.normal(size=(120, 8, 5)).astype(np.float32)
    record[:, :, 4] = 1
    before = rc._spectral_features(record[:90], [90])
    extended = np.concatenate((record[:90], rng.normal(size=(30, 8, 5)).astype(np.float32)))
    after = rc._spectral_features(extended, [90])
    assert before.shape == (1, 69)
    np.testing.assert_array_equal(before, after)


def _reader_family(code):
    class Family:
        classes_ = np.arange(8)
        def predict_proba(self, x):
            p = np.full((1, 8), .001)
            p[0, code] = .993
            return p
    return Family()

def test_reader_uses_five_decision_trigger_and_suppresses_duplicates(monkeypatch):
    class PMU:
        def predict(self, x):
            return np.array(["PMU5"])

    monkeypatch.setattr(rc, "_electrical_features", lambda x, ends: np.zeros((len(ends), 1), np.float32))
    monkeypatch.setattr(rc, "_rank_physical_source", lambda raw, pub, code: ("BUS42", pub - 20))
    reader = rc.Reader({"kind": "trees", "family": _reader_family(1), "pmu": PMU(), "threshold": .5})
    x = np.zeros((120, 8, 5), np.float32)
    first = reader.predict(x[:100])
    assert len(first) == 1
    assert first[0]["code"] == 1
    assert first[0]["source"] == "BUS42"  # outside any learned PMU identity classes
    assert reader.predict(x) == first


def test_mixed_code_six_keeps_physical_source_and_pmu_separate(monkeypatch):
    class PMU:
        def predict(self, x):
            return np.array(["PMU5"])

    monkeypatch.setattr(rc, "_electrical_features", lambda x, ends: np.zeros((len(ends), 1), np.float32))
    monkeypatch.setattr(rc, "_rank_physical_source", lambda raw, pub, code: ("BUS37", pub - 20))
    reader = rc.Reader({"kind": "trees", "family": _reader_family(6), "pmu": PMU(), "threshold": .5})
    alarm = reader.predict(np.zeros((100, 8, 5), np.float32))[0]
    assert alarm["code"] == 6
    assert alarm["source"] == "BUS37"
    assert alarm["pmu"] == "PMU5"


def test_target_uses_causal_recent_onset_not_event_end():
    e = {"code": 3, "onset": 90, "end": 900}
    assert rc._target([e], 91) == 3
    assert rc._target([e], 135) == 3
    assert rc._target([e], 136) == 0
    assert rc._target([e, {"code": 1, "onset": 100, "end": 101}], 101) == -1
    mixed6 = [{"code": 3, "onset": 90, "end": 120, "source": "BUS37"},
              {"code": 6, "onset": 100, "end": 130, "source": "BUS37", "pmu": "PMU5"}]
    assert rc._target(mixed6, 105) == 6
