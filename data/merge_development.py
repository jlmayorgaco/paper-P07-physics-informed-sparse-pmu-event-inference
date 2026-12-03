"""Merge successful development campaign folders without losing parent identity.

Usage::

    from data.merge_development import merge
    merge([".../campaign_a/train", ".../campaign_b/train"],
          ".../development_merged/train")

Each call merges exactly one split (all sources must be TRAIN or all CAL).
Rows from each origin get a namespaced parent ID; overlays keep their shared
parent. Exact physical simulations are identified by seed, noise_seed,
physical_truth, and condition, then rejected if repeated across origins.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile

import numpy as np

SHAPE = (720, 8, 5)


def _canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _hash_obj(value) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _write_json(path: Path, value) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(value, f, indent=2, sort_keys=True, allow_nan=False)
        f.write("\n")


def _origin_plan(source: Path, design: list[dict], manifest: dict) -> tuple[int, int, int, list[str]]:
    """Return planned/succeeded/failed physical-parent counts and failure IDs."""
    succeeded_ids = {str(row["parent"]) for row in design}
    failed_rows = manifest.get("failures", [])
    failed_ids = sorted({str(f.get("parent")) for f in failed_rows if f.get("parent") is not None})
    failed = int(manifest.get("failed_parents", len(failed_ids)))
    if failed != len(failed_ids):
        raise ValueError(f"origin {source} does not enumerate every failed parent ID")
    full_path = source / "design_full.json"
    if full_path.is_file():
        planned_rows = json.loads(full_path.read_text(encoding="utf-8"))
        planned_ids = {str(row["parent"]) for row in planned_rows}
        planned = len(planned_ids)
        if not succeeded_ids.issubset(planned_ids):
            raise ValueError(f"successful parents missing from design_full.json: {source}")
    else:
        planned = int(manifest.get("planned_parents", len(succeeded_ids) + failed))
    succeeded = len(succeeded_ids)
    if planned != succeeded + failed:
        raise ValueError(f"origin parent accounting mismatch at {source}: planned={planned}, succeeded={succeeded}, failed={failed}")
    return planned, succeeded, failed, failed_ids


def _load_origin(folder: str | Path):
    source = Path(folder).expanduser().resolve()
    paths = {name: source / name for name in ("pmu.npy", "source_pmu.npy", "design.json")}
    missing = [str(path) for path in paths.values() if not path.is_file()]
    if missing:
        raise FileNotFoundError(f"origin folder is incomplete: {missing}")
    manifest_path = source / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"origin manifest missing: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    split = str(manifest.get("split", ""))
    if split not in ("train", "cal"):
        raise ValueError(f"refusing non-development origin split {split!r}: {source}")
    # Reject blind and other non-training data before reading its design or arrays.
    design = json.loads(paths["design.json"].read_text(encoding="utf-8"))
    split_values = {str(row.get("split", "")) for row in design}
    if split not in ("train", "cal") or split_values != {split}:
        raise ValueError(f"only one non-blind train or cal split is accepted; folder={source}, split={split_values}")
    arrays = {name: np.load(path, mmap_mode="r", allow_pickle=False)
              for name, path in paths.items() if name.endswith(".npy")}
    data, raw = arrays["pmu.npy"], arrays["source_pmu.npy"]
    if data.ndim != 4 or data.shape[1:] != SHAPE or raw.shape != data.shape or len(design) != len(data):
        raise ValueError(f"origin arrays/design are not aligned [N,720,8,5]: {source}")
    if not np.isfinite(data).all() or not np.isfinite(raw).all():
        raise ValueError(f"origin contains nonfinite PMU values: {source}")
    for key, filename in (("pmu_sha256", "pmu.npy"), ("source_pmu_sha256", "source_pmu.npy"),
                          ("design_sha256", "design.json")):
        expected = manifest.get(key)
        if expected is not None and expected != _sha(paths[filename]):
            raise ValueError(f"origin checksum mismatch for {filename}: {source}")
    # Validate repeated views are grouped around one physical source trajectory.
    groups: dict[str, list[int]] = {}
    for i, row in enumerate(design):
        parent = str(row.get("parent", ""))
        if not parent:
            raise ValueError(f"empty parent ID in {source} row {i}")
        groups.setdefault(parent, []).append(i)
    profiles = {}
    for parent, indexes in groups.items():
        first = design[indexes[0]]
        keys = ("seed", "noise_seed", "physical_truth", "condition")
        if any(key not in first for key in keys):
            raise ValueError(f"parent {parent} lacks physical identity fields {keys}")
        profile = {key: first[key] for key in keys}
        for i in indexes[1:]:
            row = design[i]
            if any(_canonical(row.get(key)) != _canonical(profile[key]) for key in keys):
                raise ValueError(f"rows for parent {parent} disagree on physical identity at {source}")
            if not np.array_equal(raw[i], raw[indexes[0]]):
                raise ValueError(f"rows for parent {parent} do not share the same source_pmu trajectory at {source}")
        profiles[parent] = {**profile, "physical_sha256": _hash_obj(profile)}
    planned, succeeded, failed, failed_ids = _origin_plan(source, design, manifest)
    return {"source": source, "paths": paths, "data": data, "raw": raw, "design": design,
            "manifest": manifest, "manifest_path": manifest_path, "split": split,
            "groups": groups, "profiles": profiles,
            "planned": planned, "succeeded": succeeded, "failed": failed, "failed_ids": failed_ids}


def merge(sources: list[str | Path], destination: str | Path) -> dict:
    """Merge campaign datasets from one split into a new, sealed folder.

    Input folders must be completed TRAIN-only or CAL-only campaign outputs.
    No arrays or metadata in the source folders are edited.  The destination
    contains `pmu.npy`, `source_pmu.npy`, `design.json`, and `manifest.json` and
    can be passed directly to `data.complete_integrity.complete`.
    """
    if not sources:
        raise ValueError("sources must contain at least one completed development folder")
    origins = [_load_origin(src) for src in sources]
    split_values = {o["split"] for o in origins}
    if len(split_values) != 1:
        raise ValueError(f"merge sources must all be the same split, got {sorted(split_values)}")
    split = next(iter(split_values))
    source_paths = [o["source"] for o in origins]
    if len(source_paths) != len(set(source_paths)):
        raise ValueError("the same source folder was supplied more than once")
    dest = Path(destination).expanduser().resolve()
    if dest.exists():
        raise FileExistsError(f"preserving existing merge destination: {dest}")
    if any(src == dest or src in dest.parents for src in source_paths):
        raise ValueError("destination must be a separate folder, not nested inside an input origin")

    # Detect exact physical-realization duplicates by physical identity, before
    # namespacing. Multiple views within one source parent are expected.
    physical_seen: dict[str, tuple[str, str]] = {}
    seed_seen: dict[tuple[str, str], tuple[str, str]] = {}
    for origin_index, origin in enumerate(origins):
        for parent, profile in origin["profiles"].items():
            digest = profile["physical_sha256"]
            prior = physical_seen.get(digest)
            origin_key = f"origin{origin_index}"
            if prior is not None:
                raise ValueError(f"duplicate physical simulation across origins: {prior[1]} and {origin['source']} parent {parent}")
            physical_seen[digest] = (origin_key, f"{origin['source']} parent {parent}")
            # Within one split, exact reuse of either seed stream across distinct
            # parents would invalidate the intended independent-parent profile.
            for seed_name in ("seed", "noise_seed"):
                value = str(profile[seed_name])
                key = (seed_name, value)
                if key in seed_seen:
                    prior_origin, prior_parent = seed_seen[key]
                    raise ValueError(f"duplicate {seed_name} across parents/origins: {prior_parent} and {parent}")
                seed_seen[key] = (origin_key, f"{origin['source']} parent {parent}")

    merged_data, merged_raw, merged_rows, parent_profiles, origin_records = [], [], [], [], []
    for origin_index, origin in enumerate(origins):
        source = origin["source"]
        source_digest = _hash_obj({"manifest": _sha(origin["manifest_path"]),
                                   "pmu": _sha(origin["paths"]["pmu.npy"]),
                                   "source_pmu": _sha(origin["paths"]["source_pmu.npy"]),
                                   "design": _sha(origin["paths"]["design.json"])})
        origin_id = f"o{origin_index:02d}-{source_digest[:12]}"
        parent_ids = {}
        for parent, profile in origin["profiles"].items():
            parent_ids[parent] = f"{origin_id}::{parent}"
            parent_profiles.append({"origin_id": origin_id, "origin_folder": str(source),
                                    "parent": parent_ids[parent], "origin_parent": parent,
                                    "seed": profile["seed"], "noise_seed": profile["noise_seed"],
                                    "physical_sha256": profile["physical_sha256"]})
        copied = []
        for row in origin["design"]:
            item = dict(row)
            parent = str(row["parent"])
            item["origin_parent"] = parent
            item["origin_id"] = origin_id
            item["origin_campaign_uid"] = origin["manifest"].get("campaign_uid")
            item["parent"] = parent_ids[parent]
            copied.append(item)
        merged_data.append(np.asarray(origin["data"], dtype=np.float32))
        merged_raw.append(np.asarray(origin["raw"], dtype=np.float32))
        merged_rows.extend(copied)
        origin_records.append({
            "origin_id": origin_id, "folder": str(source), "campaign_uid": origin["manifest"].get("campaign_uid"),
            "manifest_sha256": _sha(origin["manifest_path"]),
            "input_sha256": {name: _sha(path) for name, path in origin["paths"].items()},
            "planned_physical_parents": origin["planned"],
            "succeeded_physical_parents": origin["succeeded"],
            "failed_physical_parents": origin["failed"],
            "records_failed": int(origin["manifest"].get("records_failed", 0)),
            "failure_entries": len(origin["manifest"].get("failures", [])),
            "failed_parent_ids": origin["failed_ids"],
            "rows": len(origin["design"]),
        })

    data_out = np.concatenate(merged_data, axis=0)
    raw_out = np.concatenate(merged_raw, axis=0)
    if len(data_out) != len(merged_rows) or not np.isfinite(data_out).all() or not np.isfinite(raw_out).all():
        raise RuntimeError("merged records/design count or finiteness check failed")
    split_parent_ids = {str(row["parent"]) for row in merged_rows}
    if len(split_parent_ids) != sum(len(o["profiles"]) for o in origins):
        raise RuntimeError("namespaced parent grouping is not one-to-one")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        raise FileExistsError(f"preserving existing merge destination: {dest}")
    with tempfile.TemporaryDirectory(prefix=f".{dest.name}.", dir=dest.parent) as temporary:
        stage = Path(temporary)
        np.save(stage / "pmu.npy", data_out, allow_pickle=False)
        np.save(stage / "source_pmu.npy", raw_out, allow_pickle=False)
        with (stage / "design.json").open("x", encoding="utf-8", newline="\n") as f:
            json.dump(merged_rows, f, indent=2, sort_keys=True, allow_nan=False)
            f.write("\n")
        manifest = {
            "schema": 1, "status": "development_only_merged_campaign",
            "split": split, "records_succeeded": len(merged_rows),
            "failed_parents": sum(o["failed_physical_parents"] for o in origin_records),
            "records_failed": sum(o["records_failed"] for o in origin_records),
            "failures": [{"origin_id": o["origin_id"], "parent": parent}
                         for o in origin_records for parent in o["failed_parent_ids"]],
            "planned_physical_parents": sum(o["planned_physical_parents"] for o in origin_records),
            "succeeded_physical_parents": len(split_parent_ids),
            "origin_count": len(origins), "origins": origin_records,
            "parent_physical_profiles": parent_profiles,
            "independent_parent_rule": "one namespaced parent per unique physical simulation; overlay views retain that parent",
            "cross_split_check": "manifest exposes seed/noise_seed profiles; compare train and cal manifests and require disjoint sets",
            "no_test_inputs": True,
        }
        manifest["pmu_sha256"] = _sha(stage / "pmu.npy")
        manifest["source_pmu_sha256"] = _sha(stage / "source_pmu.npy")
        manifest["design_sha256"] = _sha(stage / "design.json")
        manifest["output_sha256"] = {key: manifest[key] for key in ("pmu_sha256", "source_pmu_sha256", "design_sha256")}
        with (stage / "manifest.json").open("x", encoding="utf-8", newline="\n") as f:
            json.dump(manifest, f, indent=2, sort_keys=True, allow_nan=False)
            f.write("\n")
        stage.rename(dest)
    return manifest


def verify_train_cal_disjoint(train_manifest: str | Path | dict,
                              cal_manifest: str | Path | dict) -> dict:
    """Assert merged TRAIN/CAL artifacts have disjoint parent and seed profiles."""
    def read(value):
        if isinstance(value, dict):
            return value
        return json.loads(Path(value).read_text(encoding="utf-8"))

    train, cal = read(train_manifest), read(cal_manifest)
    if train.get("split") != "train" or cal.get("split") != "cal":
        raise ValueError("expected a merged train manifest followed by a merged cal manifest")
    tr_profiles = train.get("parent_physical_profiles", [])
    ca_profiles = cal.get("parent_physical_profiles", [])
    for key in ("seed", "noise_seed", "physical_sha256", "parent"):
        tr_values = {str(row[key]) for row in tr_profiles}
        ca_values = {str(row[key]) for row in ca_profiles}
        overlap = tr_values & ca_values
        if overlap:
            raise ValueError(f"TRAIN/CAL {key} profiles overlap: {sorted(overlap)[:8]}")
    return {"train_parents": len(tr_profiles), "cal_parents": len(ca_profiles),
            "disjoint": True, "checked_fields": ["seed", "noise_seed", "physical_sha256", "parent"]}
