"""Export TRAIN-only geometric end hazards from unique physical trajectories."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from models.native_end_prior import geometric_mle_hazard


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _event_signature(event: dict) -> tuple:
    return (int(event["code"]), str(event.get("source", "")),
            int(event["onset"]), int(event["end"]), int(event["duration"]))


def unique_train_durations(rows: list[dict]) -> tuple[dict[str, list[int]], dict]:
    """Collect one physical fault/line event per source trajectory, ignoring views."""
    groups: dict[str, list[dict]] = {}
    for i, row in enumerate(rows):
        if row.get("split") != "train":
            raise ValueError(f"design row {i} is not marked split=train")
        local_parent = row.get("origin_parent")
        origin = row.get("origin_campaign_uid")
        parent = (f"{origin}::{local_parent}" if origin and local_parent
                  else local_parent or row.get("parent"))
        if not parent:
            raise ValueError(f"design row {i} lacks physical parent identity")
        groups.setdefault(str(parent), []).append(row)

    durations = {"fault": [], "line": []}
    event_parent_keys: set[tuple] = set()
    repeated_views = sum(len(group) - 1 for group in groups.values())
    for parent, views in groups.items():
        view_truth = []
        for row in views:
            entries = []
            for event in row.get("physical_truth", []):
                code = int(event.get("code", -1))
                if code not in (1, 2):
                    continue
                onset, end, duration = (int(event[k]) for k in ("onset", "end", "duration"))
                if duration < 1 or end - onset != duration:
                    raise ValueError(f"inconsistent positive duration for {parent}: {event}")
                signature = _event_signature(event)
                entries.append(signature)
            view_truth.append(tuple(sorted(entries)))
        if any(sig != view_truth[0] for sig in view_truth[1:]):
            raise ValueError(f"integrity views disagree on physical fault/line truth for {parent}")
        for sig in view_truth[0]:
            key = (parent, *sig)
            if key in event_parent_keys:
                continue
            event_parent_keys.add(key)
            code, _, _, _, duration = sig
            durations["fault" if code == 1 else "line"].append(duration)
    audit = {"design_rows": len(rows), "unique_physical_parents": len(groups),
             "repeated_integrity_views_ignored": repeated_views,
             "parents_with_fault_or_line_event": len({k[0] for k in event_parent_keys}),
             "unique_physical_events": len(event_parent_keys)}
    return durations, audit


def export(train_dir: Path, output_dir: Path) -> dict:
    train_dir, output_dir = train_dir.resolve(), output_dir.resolve()
    if train_dir.name.lower() != "train":
        raise ValueError("source directory must be a TRAIN split folder")
    design_path, manifest_path = train_dir / "design.json", train_dir / "manifest.json"
    if not design_path.is_file() or not manifest_path.is_file():
        raise FileNotFoundError("TRAIN source requires design.json and manifest.json")
    design = json.loads(design_path.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    declared_split = manifest.get("split", manifest.get("source_split"))
    if declared_split != "train":
        raise ValueError(f"source manifest split is {declared_split!r}, expected 'train'")
    if not isinstance(design, list):
        raise ValueError("TRAIN design.json must be a list of design rows")
    durations, audit = unique_train_durations(design)
    if not durations["fault"] or not durations["line"]:
        raise ValueError("TRAIN source needs positive-duration fault and line events")
    if (output_dir / "end_prior.npz").exists() or (output_dir / "end_prior.json").exists():
        raise FileExistsError(f"refusing to overwrite end-prior outputs in {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)

    family_data = {}
    hazards = []
    counts = []
    for family, code in (("fault", 1), ("line", 2)):
        values = np.asarray(durations[family], dtype=np.int64)
        hazard = geometric_mle_hazard(values)  # positive-integer geometric MLE
        hazards.append(hazard)
        counts.append(int(len(values)))
        family_data[family] = {"code": code, "event_count": int(len(values)),
            "hazard_per_report": hazard, "mean_duration_reports": float(np.mean(values)),
            "duration_support_reports": [int(values.min()), int(values.max())],
            "durations_reports": [int(v) for v in sorted(values.tolist())]}

    npz_path = output_dir / "end_prior.npz"
    np.savez_compressed(npz_path, family_codes=np.asarray([1, 2], dtype=np.int8),
                        hazards=np.asarray(hazards, dtype=np.float64),
                        event_counts=np.asarray(counts, dtype=np.int64),
                        fault_durations=np.asarray(durations["fault"], dtype=np.int64),
                        line_durations=np.asarray(durations["line"], dtype=np.int64))
    receipt = {"schema": "p07_native_end_prior_v1", "status": "complete",
        "purpose": "TRAIN-only geometric MLE prior for physical fault/line end hazards",
        "method": "one duration per unique physical event; h=1/mean(D), D=end-onset positive integer reports",
        "end_policy": "memoryless soft hazard; no maximum duration and no forced closure",
        "calibration_or_blind_read": False, "simulation_performed": False,
        "source": {"train_dir": str(train_dir.relative_to(ROOT)),
                   "design_sha256": sha256(design_path), "manifest_sha256": sha256(manifest_path),
                   "split": "train", "source_manifest_sha256_field": manifest.get("design_sha256")},
        "trajectory_audit": audit, "families": family_data,
        "npz_sha256": sha256(npz_path)}
    json_path = output_dir / "end_prior.json"
    json_path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    return receipt


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--train-dir", type=Path,
        default=ROOT / "output/review_campaign_20261203/development_balanced/train")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "output/native_end_prior_20261204")
    args = parser.parse_args()
    result = export(args.train_dir, args.output_dir)
    print(json.dumps({"output_dir": str(args.output_dir),
                      "trajectory_audit": result["trajectory_audit"],
                      "families": {k: {"event_count": v["event_count"],
                                       "hazard_per_report": v["hazard_per_report"],
                                       "duration_support_reports": v["duration_support_reports"]}
                                   for k, v in result["families"].items()},
                      "npz_sha256": result["npz_sha256"]}, indent=2))


if __name__ == "__main__":
    main()
