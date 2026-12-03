"""Add only missing PMU integrity pairs from saved, non-blind parent records.

This is deterministic augmentation: it performs no simulation and must write
to a new destination.  Added views reuse parent IDs so they do not increase the
independent-parent count.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile

import numpy as np

PMUS = (2, 5, 6, 10, 19, 22, 29, 39)
CLASSES = (5, 6, 7)
SHAPE = (720, 8, 5)


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _write_json(path: Path, value) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(value, f, indent=2, sort_keys=True, allow_nan=False)
        f.write("\n")


def _pmu_label(event: dict) -> str | None:
    raw = str(event.get("pmu", event.get("source", ""))).upper()
    if raw.startswith("PMU") and raw[3:].isdigit() and int(raw[3:]) in PMUS:
        return f"PMU{int(raw[3:])}"
    return None


def _coverage(rows: list[dict]) -> dict[str, list[str]]:
    pairs = {code: set() for code in CLASSES}
    for row in rows:
        for event in row.get("truth", []):
            code = int(event.get("code", -1))
            pmu = _pmu_label(event)
            if code in pairs and pmu:
                pairs[code].add(pmu)
    return {str(code): sorted(pairs[code], key=lambda x: PMUS.index(int(x[3:]))) for code in CLASSES}


def _pairs(coverage: dict[str, list[str]]) -> list[tuple[int, str]]:
    return [(code, f"PMU{pmu}") for code in CLASSES for pmu in PMUS
            if f"PMU{pmu}" not in set(coverage[str(code)])]


def _overlay(source: np.ndarray, code: int, pmu: str, *, onset: int, end: int) -> tuple[np.ndarray, dict]:
    from simulators.review_campaign import _apply_overlay
    channel = PMUS.index(int(pmu[3:]))
    spec = {"code": int(code), "channel": channel, "onset": int(onset), "end": int(end),
            "amplitude": 1.0 if code == 7 else None}
    return _apply_overlay(source, spec), spec


def _validate_source(source: Path):
    required = [source / name for name in ("pmu.npy", "source_pmu.npy", "design.json")]
    missing = [str(p) for p in required if not p.is_file()]
    if missing:
        raise FileNotFoundError(f"source folder is incomplete: {missing}")
    data = np.load(required[0], mmap_mode="r", allow_pickle=False)
    raw = np.load(required[1], mmap_mode="r", allow_pickle=False)
    rows = json.loads(required[2].read_text(encoding="utf-8"))
    if data.ndim != 4 or data.shape[1:] != SHAPE or raw.shape != data.shape or len(rows) != len(data):
        raise ValueError("campaign inputs must align as finite [N,720,8,5] arrays and design rows")
    if not np.isfinite(data).all() or not np.isfinite(raw).all():
        raise ValueError("campaign measurement arrays must be finite")
    splits = {str(r.get("split", "")) for r in rows}
    if len(splits) != 1 or not splits.issubset({"train", "cal"}):
        raise ValueError(f"only a single non-blind train/cal split is accepted; got {sorted(splits)}")
    parents = [str(r.get("parent", "")) for r in rows]
    if not all(parents):
        raise ValueError("every source row must preserve a nonempty physical parent ID")
    for row in rows:
        for event in row.get("truth", []):
            code = int(event.get("code", -1))
            if code not in CLASSES:
                continue
            pmu = _pmu_label(event)
            if pmu is None or "pmu" not in event:
                raise ValueError(f"class {code} event lacks a valid separate PMU identity")
            if code in (5, 7) and str(event.get("source", "")).upper() != pmu:
                raise ValueError(f"class {code} source must be its instrument PMU identity")
            if code == 6:
                physical = row.get("physical_truth", [])
                if (not physical or int(physical[0].get("code", -1)) != 3
                        or str(event.get("source", "")) != str(physical[0].get("source", ""))
                        or str(event.get("source", "")).upper() == pmu):
                    raise ValueError("class 6 must keep physical code-3 source separate from PMU identity")
    # Verify campaign manifests when present; never extend tampered inputs.
    manifest_path = source / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
    if manifest:
        for key, filename in (("pmu_sha256", "pmu.npy"), ("source_pmu_sha256", "source_pmu.npy"),
                              ("design_sha256", "design.json")):
            expected = manifest.get(key)
            if expected is not None and expected != _sha(source / filename):
                raise ValueError(f"campaign source checksum mismatch for {filename}")
        if manifest.get("split") not in (None, next(iter(splits))):
            raise ValueError("campaign manifest split disagrees with design")
    return data, raw, rows, manifest


def _choose(rows: list[dict], code: int) -> list[tuple[int, dict]]:
    if code in (5, 7):
        candidates = [(i, r) for i, r in enumerate(rows) if r.get("arm") == "quiet" and not r.get("truth")]
    else:
        candidates = [(i, r) for i, r in enumerate(rows)
                      if r.get("arm") == "physical"
                      and len(r.get("truth", [])) == 1
                      and int(r["truth"][0].get("code", -1)) == 3
                      and len(r.get("physical_truth", [])) == 1
                      and int(r["physical_truth"][0].get("code", -1)) == 3]
    candidates.sort(key=lambda pair: (str(pair[1].get("parent")), pair[0]))
    if not candidates:
        qualifier = "quiet" if code in (5, 7) else "pure torque-code-3"
        raise ValueError(f"cannot add missing class {code} PMU pair: no suitable {qualifier} parent")
    return candidates


def _same_physical_event(left: dict, right: dict) -> bool:
    """Exact identity for a physical code-3 label copied into an overlay view."""
    if int(left.get("code", -1)) != 3 or int(right.get("code", -1)) != 3:
        return False
    keys = ("source", "onset", "end")
    return all(str(left.get(key)) == str(right.get(key)) for key in keys)


def _replace_mixed_physical_labels(rows: list[dict]) -> list[dict]:
    """Remove only duplicate physical labels replaced by code-6 mixed labels.

    The physical event remains fully available in ``physical_truth``. Distinct
    physical events in a mixed record stay in ``truth``; only an exact copied
    code-3 event associated with a code-6 event is removed.
    """
    corrections = []
    for index, row in enumerate(rows):
        truth = list(row.get("truth", []))
        mixed = [event for event in truth if int(event.get("code", -1)) == 6]
        if not mixed:
            continue
        physical = [event for event in row.get("physical_truth", [])
                    if int(event.get("code", -1)) == 3]
        remove = set()
        for mixed_event in mixed:
            candidates = [p for p in physical
                          if str(p.get("source", "")) == str(mixed_event.get("source", ""))
                          and int(p.get("end", -1)) == int(mixed_event.get("end", -2))]
            matching_truth = [i for i, event in enumerate(truth)
                              if int(event.get("code", -1)) == 3
                              and any(_same_physical_event(event, p) for p in candidates)]
            if len(matching_truth) > 1:
                raise ValueError(f"ambiguous duplicate physical truth labels in mixed row {index}")
            remove.update(matching_truth)
        if remove:
            row["truth"] = [event for i, event in enumerate(truth) if i not in remove]
            corrections.append({"row": index, "parent": str(row.get("parent", "")),
                                "labels_removed": len(remove),
                                "removed_events": [truth[i] for i in sorted(remove)]})
    return corrections


def _new_row(base: dict, code: int, pmu: str, overlay: dict, event: dict, *, physical_truth: list[dict], index: int) -> dict:
    row = dict(base)
    # A mixed code-6 label replaces its associated code-3 label in `truth`;
    # the physical event remains separately recorded in `physical_truth`.
    row["truth"] = [event] if code == 6 else [dict(e) for e in physical_truth] + [event]
    row["physical_truth"] = [dict(e) for e in physical_truth]
    row["arm"] = f"overlay_{code}"
    row["overlay"] = overlay
    row["integrity_completion"] = {
        "origin_parent": str(base["parent"]), "source_row_id": int(index),
        "independent_parent_added": False, "basis": "saved clean source_pmu.npy; deterministic overlay",
    }
    row["completion_id"] = f"{base['parent']}|code{code}|{pmu}"
    return row


def complete(source_folder: str | Path, destination: str | Path) -> dict:
    """Extend one completed TRAIN or CAL folder to all 24 class-PMU pairs.

    The destination is created atomically and must not exist.  Original rows
    remain first and byte-equivalent in the output array; additions reuse
    existing quiet parents for codes 5/7 and pure torque parents for code 6.
    """
    source = Path(source_folder).expanduser().resolve()
    dest = Path(destination).expanduser().resolve()
    if source == dest or source in dest.parents:
        raise ValueError("destination must be a separate sibling/output folder, not inside source")
    if dest.exists():
        raise FileExistsError(f"preserving existing destination: {dest}")
    data, raw, rows, source_manifest = _validate_source(source)
    corrected_mixed_rows = _replace_mixed_physical_labels(rows)
    before = _coverage(rows)
    missing = _pairs(before)
    candidates = {c: _choose(rows, c) for c, _ in missing}

    additions, addition_raw, addition_rows = [], [], []
    for code, pmu in missing:
        j = PMUS.index(int(pmu[3:]))
        eligible = candidates[code]
        source_index, base = eligible[j % len(eligible)]
        physical_truth = [dict(e) for e in base.get("physical_truth", [])] if code == 6 else []
        if code in (5, 7):
            onset, duration = 120 + ((53 * j) % 300), 45
            end = onset + duration
            source_event = None
        else:
            physical = physical_truth[0]
            p_onset = int(physical["onset"])
            p_end = int(physical.get("end", p_onset + int(physical.get("duration", 0))))
            # Align to the 3-report publication cadence and start two reports
            # before the aligned physical onset; retain the whole torque pulse.
            onset = max(0, ((p_onset - 2) // 3) * 3)
            end = max(onset + 45, p_end)
            if end > SHAPE[0] or p_end <= p_onset:
                raise ValueError(f"invalid torque timing at source row {source_index}")
            duration = end - onset
            source_event = physical
        measured, overlay = _overlay(raw[source_index], code, pmu, onset=onset, end=end)
        event = {"code": code, "source": str(source_event["source"]) if source_event else pmu,
                 "pmu": pmu, "onset": onset, "end": end, "strength": 1.0}
        if code == 7:
            event["amplitude"] = 1.0
        added = _new_row(base, code, pmu, overlay, event, physical_truth=physical_truth, index=source_index)
        additions.append(measured.astype(np.float32, copy=False))
        addition_raw.append(np.asarray(raw[source_index], dtype=np.float32))
        addition_rows.append(added)

    all_data = (np.concatenate((np.asarray(data, dtype=np.float32), np.stack(additions)), axis=0)
                if additions else np.array(data, dtype=np.float32, copy=True))
    all_raw = (np.concatenate((np.asarray(raw, dtype=np.float32), np.stack(addition_raw)), axis=0)
               if addition_raw else np.array(raw, dtype=np.float32, copy=True))
    all_rows = rows + addition_rows
    after = _coverage(all_rows)
    required = {str(c): [f"PMU{p}" for p in PMUS] for c in CLASSES}
    if after != required:
        raise RuntimeError(f"completion did not achieve exact class-PMU coverage: {after}")
    if all_rows[:len(rows)] != rows or not np.array_equal(all_data[:len(data)], data):
        raise RuntimeError("source records were altered while extending integrity pairs")

    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        raise FileExistsError(f"preserving existing destination: {dest}")
    with tempfile.TemporaryDirectory(prefix=f".{dest.name}.", dir=dest.parent) as tmp:
        stage = Path(tmp)
        np.save(stage / "pmu.npy", all_data, allow_pickle=False)
        np.save(stage / "source_pmu.npy", all_raw, allow_pickle=False)
        _write_json(stage / "design.json", all_rows)
        manifest = {
            "schema": 1, "status": "development_only_deterministic_parent_augmentation",
            "source_folder": str(source), "source_split": next(iter({str(r["split"]) for r in rows})),
            "origin_sha256": {name: _sha(source / name) for name in ("pmu.npy", "source_pmu.npy", "design.json")},
            "source_manifest_sha256": _sha(source / "manifest.json") if (source / "manifest.json").is_file() else None,
            "origin_failure_stats": {"failed_parents": int(source_manifest.get("failed_parents", 0)),
                                     "records_failed": int(source_manifest.get("records_failed", 0)),
                                     "failure_entries": len(source_manifest.get("failures", []))},
            "original_records": len(rows), "records_after": len(all_rows), "added_views": len(addition_rows),
            "corrected_mixed_truth_rows": corrected_mixed_rows,
            "duplicate_physical_labels_removed": sum(r["labels_removed"] for r in corrected_mixed_rows),
            "label_rule": "code-6 mixed truth replaces its associated exact code-3 event; full physical event remains in physical_truth",
            "original_parent_count": len({str(r["parent"]) for r in rows}),
            "extended_original_parents": sorted({str(r["parent"]) for r in addition_rows}),
            "extended_original_parent_count": len({str(r["parent"]) for r in addition_rows}),
            "independent_new_parents": 0,
            "added_pairs": [{"code": c, "pmu": p, "parent": str(r["parent"]),
                             "source_row_id": r["integrity_completion"]["source_row_id"],
                             "onset": r["overlay"]["onset"], "end": r["overlay"]["end"]}
                            for (c, p), r in zip(missing, addition_rows)],
            "class_pmu_coverage_before": before, "class_pmu_coverage_after": after,
            "schedule": {"integrity_5_7": "onset=120+53*j mod 300; duration=45; class-7 bias amplitude=1",
                         "integrity_6": "torque onset aligned down to cadence then minus two reports; end covers torque and at least 45 reports"},
            "method": "copy source_pmu parent record and call simulators.review_campaign._apply_overlay",
            "no_simulations_run": True,
        }
        manifest["output_sha256"] = {name: _sha(stage / name) for name in ("pmu.npy", "source_pmu.npy", "design.json")}
        _write_json(stage / "manifest.json", manifest)
        stage.rename(dest)
    return manifest
