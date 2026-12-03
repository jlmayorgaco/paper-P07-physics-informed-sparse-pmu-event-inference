import hashlib
import json

import numpy as np
import pytest

from data.complete_integrity import (CLASSES, PMUS, _new_row,
                                     _replace_mixed_physical_labels, complete)
from simulators.review_campaign import _apply_overlay


def _source(folder, split="train", *, torque=True):
    folder.mkdir(parents=True)
    rows = []
    raw = []

    def record(seed):
        rng = np.random.default_rng(seed)
        x = rng.normal(0, .02, (720, 8, 5)).astype(np.float32)
        x[..., 2] += 100
        x[..., 4] = 1
        return x

    for i, label in enumerate(("quiet-a", "quiet-b")):
        parent = f"{split}-{label}"
        base = record(i + 10)
        raw.append(base)
        rows.append({"split": split, "block": 0, "parent": parent, "arm": "quiet",
                     "truth": [], "physical_truth": [], "condition": {"case": "synthetic"}})
        for code in (5, 7):
            if i != 0:
                continue
            event = {"code": code, "source": "PMU2", "pmu": "PMU2", "onset": 120,
                     "end": 165, "strength": 1.0}
            overlay = {"code": code, "channel": 0, "onset": 120, "end": 165,
                       "amplitude": 1.0 if code == 7 else None}
            rows.append({"split": split, "block": 0, "parent": parent, "arm": f"overlay_{code}",
                         "truth": [event], "physical_truth": [], "overlay": overlay,
                         "condition": {"case": "synthetic"}})
            raw.append(base)

    if torque:
        base = record(99)
        physical = {"code": 3, "source": "BUS37", "onset": 210, "end": 270,
                    "duration": 60, "strength": 1.0}
        raw.append(base)
        torque_parent = f"{split}-torque-a"
        rows.append({"split": split, "block": 0, "parent": torque_parent, "arm": "physical",
                     "truth": [physical], "physical_truth": [physical],
                     "condition": {"case": "synthetic"}})
        ev6 = {"code": 6, "source": "BUS37", "pmu": "PMU2", "onset": 207, "end": 270,
               "strength": 1.0}
        overlay6 = {"code": 6, "channel": 0, "onset": 207, "end": 270, "amplitude": None}
        mixed = [physical, ev6]
        rows.append({"split": split, "block": 0, "parent": torque_parent, "arm": "overlay_6",
                     "truth": mixed, "physical_truth": [physical], "overlay": overlay6,
                     "condition": {"case": "synthetic"}})
        raw.append(base)

    source = np.stack(raw)
    # Existing pmu rows are valid source plus any recorded base overlays.
    observed = source.copy()
    for i, row in enumerate(rows):
        if row.get("overlay"):
            observed[i] = _apply_overlay(source[i], row["overlay"])
    np.save(folder / "pmu.npy", observed, allow_pickle=False)
    np.save(folder / "source_pmu.npy", source, allow_pickle=False)
    (folder / "design.json").write_text(json.dumps(rows), encoding="utf-8")
    return source, observed, rows


def _hashes(folder):
    return {name: hashlib.sha256((folder / name).read_bytes()).hexdigest()
            for name in ("pmu.npy", "source_pmu.npy", "design.json")}


def test_complete_adds_only_missing_pairs_from_same_parent_clean_source(tmp_path):
    source_dir, dest = tmp_path / "train", tmp_path / "development_balanced" / "train"
    source, original, rows = _source(source_dir)
    before_hashes = _hashes(source_dir)
    manifest = complete(source_dir, dest)

    out = np.load(dest / "pmu.npy", allow_pickle=False)
    raw_out = np.load(dest / "source_pmu.npy", allow_pickle=False)
    design = json.loads((dest / "design.json").read_text(encoding="utf-8"))
    n = len(rows)
    np.testing.assert_array_equal(out[:n], original)
    np.testing.assert_array_equal(raw_out[:n], source)
    assert _hashes(source_dir) == before_hashes
    assert len(out) == n + 21
    assert len({r["parent"] for r in design}) == len({r["parent"] for r in rows})
    assert manifest["independent_new_parents"] == 0
    assert manifest["added_views"] == 21

    for i in range(n, len(design)):
        row = design[i]
        source_i = row["integrity_completion"]["source_row_id"]
        overlay = row["overlay"]
        expected = _apply_overlay(source[source_i], overlay)
        np.testing.assert_array_equal(out[i], expected)
        np.testing.assert_array_equal(raw_out[i], source[source_i])
        assert row["parent"] == row["integrity_completion"]["origin_parent"]
        assert row["integrity_completion"]["independent_parent_added"] is False

    for code in CLASSES:
        found = {e["pmu"] for row in design for e in row["truth"] if e["code"] == code}
        assert found == {f"PMU{x}" for x in PMUS}
    assert manifest["class_pmu_coverage_after"] == {str(c): [f"PMU{x}" for x in PMUS] for c in CLASSES}


def test_schedule_prefix_masks_and_mixed_code6_physical_site(tmp_path):
    source_dir, dest = tmp_path / "cal", tmp_path / "balanced-cal"
    source, _, rows = _source(source_dir, split="cal")
    manifest = complete(source_dir, dest)
    design = json.loads((dest / "design.json").read_text(encoding="utf-8"))
    out = np.load(dest / "pmu.npy", allow_pickle=False)
    added = design[len(rows):]

    for row in added:
        code = int(row["overlay"]["code"])
        pmu = row["truth"][-1]["pmu"]
        j = PMUS.index(int(pmu[3:]))
        if code in (5, 7):
            assert row["overlay"]["onset"] == 120 + ((53 * j) % 300)
            assert row["overlay"]["end"] - row["overlay"]["onset"] == 45
            assert row["overlay"]["amplitude"] == (1.0 if code == 7 else None)
        elif code == 6:
            physical = row["physical_truth"][0]
            assert physical["code"] == 3
            assert [int(e["code"]) for e in row["truth"]] == [6]
            assert row["truth"][-1]["source"] == physical["source"] == "BUS37"
            assert row["truth"][-1]["pmu"] == pmu
            assert row["truth"][-1]["source"] != pmu
            assert row["overlay"]["onset"] % 3 == 0
            assert row["overlay"]["onset"] <= physical["onset"] - 2
            assert row["overlay"]["end"] >= physical["end"]
        onset, end, ch = row["overlay"]["onset"], row["overlay"]["end"], row["overlay"]["channel"]
        source_i = row["integrity_completion"]["source_row_id"]
        if code in (5, 6):
            assert np.all(out[len(rows) + added.index(row), :onset] == source[source_i, :onset])
            assert np.all(out[len(rows) + added.index(row), onset:end, ch] == 0)
            assert np.all(out[len(rows) + added.index(row), :, [k for k in range(8) if k != ch]] ==
                          source[source_i, :, [k for k in range(8) if k != ch]])
        else:
            dst = out[len(rows) + added.index(row)]
            assert np.allclose(dst[onset:end, ch, 0], source[source_i, onset:end, ch, 0] + .015)
            assert np.allclose(dst[onset:end, ch, 2], source[source_i, onset:end, ch, 2] + 25)
            np.testing.assert_array_equal(dst[:onset], source[source_i, :onset])
    assert manifest["no_simulations_run"] is True


def test_mixed_code6_replaces_only_its_matching_code3_truth_event():
    replaced = {"code": 3, "source": "BUS37", "onset": 210, "end": 270,
                "duration": 60, "strength": .8}
    distinct = {"code": 3, "source": "BUS36", "onset": 390, "end": 450,
                "duration": 60, "strength": .9}
    other_class = {"code": 4, "source": "BUS15", "onset": 500, "end": 550}
    mixed = {"code": 6, "source": "BUS37", "pmu": "PMU2", "onset": 207,
             "end": 270, "strength": .8}
    rows = [{"parent": "cal-parent-multiple-events",
             "truth": [replaced.copy(), distinct.copy(), other_class.copy(), mixed.copy()],
             "physical_truth": [replaced.copy(), distinct.copy()]}]

    corrections = _replace_mixed_physical_labels(rows)

    assert len(corrections) == 1
    assert corrections[0]["labels_removed"] == 1
    assert rows[0]["truth"] == [distinct, other_class, mixed]
    assert rows[0]["physical_truth"] == [replaced, distinct]


def test_new_code6_view_replaces_physical_truth_label_but_keeps_metadata():
    physical = {"code": 3, "source": "BUS37", "onset": 210, "end": 270,
                "duration": 60, "strength": .8}
    event = {"code": 6, "source": "BUS37", "pmu": "PMU2", "onset": 207,
             "end": 270, "strength": .8}
    row = _new_row({"parent": "p", "truth": [physical], "arm": "physical"},
                   6, "PMU2", {"code": 6}, event,
                   physical_truth=[physical], index=0)
    assert row["truth"] == [event]
    assert row["physical_truth"] == [physical]


def test_complete_refuses_blind_and_preserves_existing_destination(tmp_path):
    blind = tmp_path / "blind"
    _source(blind, split="blind")
    with pytest.raises(ValueError, match="non-blind train/cal"):
        complete(blind, tmp_path / "balanced")

    train = tmp_path / "train"
    _source(train)
    dest = tmp_path / "already-there"
    dest.mkdir()
    marker = dest / "keep.txt"
    marker.write_text("preserve")
    with pytest.raises(FileExistsError, match="preserving existing destination"):
        complete(train, dest)
    assert marker.read_text() == "preserve"


def test_completed_train_and_cal_remain_parent_disjoint(tmp_path):
    train_source, cal_source = tmp_path / "train", tmp_path / "cal"
    _source(train_source, split="train")
    _source(cal_source, split="cal")
    train_dest, cal_dest = tmp_path / "balanced" / "train", tmp_path / "balanced" / "cal"
    complete(train_source, train_dest)
    complete(cal_source, cal_dest)
    tr = {r["parent"] for r in json.loads((train_dest / "design.json").read_text())}
    ca = {r["parent"] for r in json.loads((cal_dest / "design.json").read_text())}
    assert tr.isdisjoint(ca)


def test_missing_torque_source_fails_without_output(tmp_path):
    source = tmp_path / "quiet-only"
    _source(source, torque=False)
    dest = tmp_path / "balanced"
    with pytest.raises(ValueError, match="pure torque-code-3 parent"):
        complete(source, dest)
    assert not dest.exists()


def test_rejects_code6_source_that_confuses_site_with_pmu(tmp_path):
    source = tmp_path / "train"
    _source(source)
    design_path = source / "design.json"
    rows = json.loads(design_path.read_text())
    mixed = next(row for row in rows if row["arm"] == "overlay_6")
    mixed["truth"][-1]["source"] = mixed["truth"][-1]["pmu"]
    design_path.write_text(json.dumps(rows))
    with pytest.raises(ValueError, match="physical code-3 source separate"):
        complete(source, tmp_path / "balanced")


def test_full_coverage_is_a_sealed_noop_without_new_views(tmp_path):
    source = tmp_path / "train"
    _source(source)
    first, second = tmp_path / "balanced", tmp_path / "already_balanced"
    complete(source, first)
    before = _hashes(first)
    result = complete(first, second)
    assert result["added_views"] == 0
    assert result["independent_new_parents"] == 0
    assert result["original_records"] == result["records_after"]
    assert _hashes(first) == before
    assert _hashes(second) == before
