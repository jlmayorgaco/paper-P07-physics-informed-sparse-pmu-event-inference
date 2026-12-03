import hashlib
import json

import numpy as np
import pytest

from data.merge_development import merge, verify_train_cal_disjoint
from data.complete_integrity import complete
from simulators.review_campaign import _apply_overlay


def _write_origin(folder, *, split="train", offset=0, duplicate_physics=False, failed=0):
    folder.mkdir(parents=True)
    rows, raw = [], []
    for kind, parent in (("torque", "shared-torque"), ("quiet", "shared-quiet")):
        seed = offset + (11 if kind == "torque" else 22)
        noise_seed = offset + (111 if kind == "torque" else 222)
        if duplicate_physics:
            seed = 21 if kind == "torque" else 32
            noise_seed = 121 if kind == "torque" else 232
        rng = np.random.default_rng(seed)
        x = rng.normal(0, .01, (720, 8, 5)).astype(np.float32)
        x[..., 2] += 100
        x[..., 4] = 1
        physical = ([{"code": 3, "source": f"BUS{37 + (offset % 2)}", "onset": 210,
                      "end": 270, "duration": 60, "strength": 1.0}] if kind == "torque" else [])
        condition = {"load_scale": .97 if kind == "torque" else 1.03}
        base = {"split": split, "block": 0, "parent": parent, "arm": "physical" if kind == "torque" else "quiet",
                "truth": physical, "physical_truth": physical, "condition": condition,
                "seed": seed, "noise_seed": noise_seed}
        rows.append(base); raw.append(x)
        if kind == "torque":
            ev6 = {"code": 6, "source": physical[0]["source"], "pmu": "PMU2", "onset": 207,
                   "end": 270, "strength": 1.0}
            ov6 = {"code": 6, "channel": 0, "onset": 207, "end": 270, "amplitude": None}
            rows.append({**base, "arm": "overlay_6", "truth": [physical[0], ev6],
                         "physical_truth": physical, "overlay": ov6})
            raw.append(x)
        else:
            for code in (5, 7):
                event = {"code": code, "source": "PMU2", "pmu": "PMU2", "onset": 120,
                         "end": 165, "strength": 1.0}
                overlay = {"code": code, "channel": 0, "onset": 120, "end": 165,
                           "amplitude": 1.0 if code == 7 else None}
                rows.append({**base, "arm": f"overlay_{code}", "truth": [event],
                             "overlay": overlay})
                raw.append(x)

    arr_raw = np.stack(raw)
    arr = arr_raw.copy()
    for i, row in enumerate(rows):
        if row.get("overlay"):
            arr[i] = _apply_overlay(arr_raw[i], row["overlay"])
    np.save(folder / "pmu.npy", arr, allow_pickle=False)
    np.save(folder / "source_pmu.npy", arr_raw, allow_pickle=False)
    (folder / "design.json").write_text(json.dumps(rows), encoding="utf-8")
    failed_ids = [f"{split}-failed-{j}" for j in range(failed)]
    full = list(rows)
    for j, parent in enumerate(failed_ids):
        full.append({"split": split, "parent": parent, "seed": offset + 1000 + j,
                     "noise_seed": offset + 2000 + j, "physical_truth": [], "condition": {"load_scale": 1.0}})
    (folder / "design_full.json").write_text(json.dumps(full), encoding="utf-8")
    manifest = {"split": split, "campaign_uid": f"uid-{split}-{offset}",
                "failed_parents": failed, "records_failed": 2 * failed,
                "failures": [{"parent": p} for p in failed_ids]}
    for key, name in (("pmu_sha256", "pmu.npy"), ("source_pmu_sha256", "source_pmu.npy"),
                      ("design_sha256", "design.json")):
        manifest[key] = hashlib.sha256((folder / name).read_bytes()).hexdigest()
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return rows, arr, arr_raw


def _hash_inputs(folder):
    return {name: hashlib.sha256((folder / name).read_bytes()).hexdigest()
            for name in ("pmu.npy", "source_pmu.npy", "design.json", "manifest.json", "design_full.json")}


def test_merge_namespaces_parents_preserves_overlay_groups_and_failure_counts(tmp_path):
    a, b = tmp_path / "origin-a" / "train", tmp_path / "origin-b" / "train"
    rows_a, data_a, raw_a = _write_origin(a, offset=10, failed=1)
    rows_b, data_b, raw_b = _write_origin(b, offset=20, failed=2)
    before = _hash_inputs(a), _hash_inputs(b)
    dest = tmp_path / "merged" / "train"
    manifest = merge([a, b], dest)

    data = np.load(dest / "pmu.npy", allow_pickle=False)
    raw = np.load(dest / "source_pmu.npy", allow_pickle=False)
    design = json.loads((dest / "design.json").read_text(encoding="utf-8"))
    assert len(data) == len(rows_a) + len(rows_b)
    np.testing.assert_array_equal(data[:len(rows_a)], data_a)
    np.testing.assert_array_equal(data[len(rows_a):], data_b)
    np.testing.assert_array_equal(raw[:len(rows_a)], raw_a)
    np.testing.assert_array_equal(raw[len(rows_a):], raw_b)
    assert (before[0], before[1]) == (_hash_inputs(a), _hash_inputs(b))

    origin_a, origin_b = design[0]["origin_id"], design[len(rows_a)]["origin_id"]
    assert origin_a != origin_b
    pa = {r["parent"] for r in design if r["origin_id"] == origin_a}
    pb = {r["parent"] for r in design if r["origin_id"] == origin_b}
    assert pa.isdisjoint(pb)
    for origin_id in (origin_a, origin_b):
        by_origin = [r for r in design if r["origin_id"] == origin_id]
        torque = next(r for r in by_origin if r["arm"] == "physical")
        overlay6 = next(r for r in by_origin if r["arm"] == "overlay_6")
        assert torque["parent"] == overlay6["parent"]
        assert torque["parent"].startswith(origin_id + "::")

    assert manifest["split"] == "train"
    assert manifest["planned_physical_parents"] == 7
    assert manifest["succeeded_physical_parents"] == 4
    assert manifest["failed_parents"] == 3
    assert manifest["records_failed"] == 6
    assert len(manifest["origins"]) == 2
    assert manifest["no_test_inputs"] is True
    assert manifest["pmu_sha256"] == manifest["output_sha256"]["pmu_sha256"]
    assert manifest["design_sha256"] == manifest["output_sha256"]["design_sha256"]
    # The merged schema is a direct input to the subsequent balance step.
    balanced = tmp_path / "development_balanced" / "train"
    completed = complete(dest, balanced)
    assert completed["class_pmu_coverage_after"] == {
        str(code): [f"PMU{x}" for x in (2, 5, 6, 10, 19, 22, 29, 39)] for code in (5, 6, 7)
    }


def test_merge_rejects_exact_physics_duplicate_across_origins(tmp_path):
    a, b = tmp_path / "a" / "train", tmp_path / "b" / "train"
    _write_origin(a, offset=10)
    _write_origin(b, offset=20, duplicate_physics=True)
    with pytest.raises(ValueError, match="duplicate physical simulation across origins"):
        merge([a, b], tmp_path / "merged")


def test_merge_rejects_mixed_split_or_blind_origins(tmp_path):
    tr, ca, blind = tmp_path / "tr" / "train", tmp_path / "ca" / "cal", tmp_path / "blind" / "blind"
    _write_origin(tr, split="train", offset=1)
    _write_origin(ca, split="cal", offset=31)
    _write_origin(blind, split="blind", offset=51)
    with pytest.raises(ValueError, match="same split"):
        merge([tr, ca], tmp_path / "mix")
    with pytest.raises(ValueError, match="refusing non-development origin split"):
        merge([blind], tmp_path / "blind-merge")


def test_merge_preserves_existing_destination(tmp_path):
    origin = tmp_path / "source" / "train"
    _write_origin(origin, offset=20)
    dest = tmp_path / "exists"
    dest.mkdir()
    marker = dest / "keep.txt"
    marker.write_text("keep")
    with pytest.raises(FileExistsError, match="preserving existing merge destination"):
        merge([origin], dest)
    assert marker.read_text() == "keep"


def test_verify_train_cal_profiles_requires_disjoint_seeds(tmp_path):
    tr = tmp_path / "train" / "source"
    ca = tmp_path / "cal" / "source"
    _write_origin(tr, split="train", offset=10)
    _write_origin(ca, split="cal", offset=50)
    tr_manifest = merge([tr], tmp_path / "merged" / "train")
    ca_manifest = merge([ca], tmp_path / "merged" / "cal")
    result = verify_train_cal_disjoint(tr_manifest, ca_manifest)
    assert result["disjoint"] is True
    assert result["train_parents"] == result["cal_parents"] == 2

    overlap = json.loads(json.dumps(ca_manifest))
    overlap["parent_physical_profiles"][0]["seed"] = tr_manifest["parent_physical_profiles"][0]["seed"]
    with pytest.raises(ValueError, match="TRAIN/CAL seed profiles overlap"):
        verify_train_cal_disjoint(tr_manifest, overlap)
