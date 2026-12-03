#!/usr/bin/env python3
"""Audit published primary-panel statistics by operating block.

This script reads only committed score/declaration artifacts. It does not
generate trajectories, fit readers, or resample bootstrap cohorts.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import statistics
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
PLANTS = ("reduced", "andes")
READERS = ("v2", "trees")
# Aggregate macro-F1 is nonlinear in pooled confusion counts. A mean of
# block macro-F1 values has a different estimand, so do not attach that
# mean's standard error to the article's panel macro-F1.
METRICS = ("detection_rate", "family_rate", "exact_rate")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def macro_f1(confusion: list[list[int]]) -> float:
    """Macro-F1 over classes 1..7; row 0 is unmatched alarms, col 0 misses."""
    scores = []
    for cls in range(1, 8):
        tp = confusion[cls][cls]
        fp = sum(confusion[row][cls] for row in range(8) if row != cls)
        fn = sum(confusion[cls][col] for col in range(8) if col != cls)
        denom = 2 * tp + fp + fn
        scores.append((2 * tp / denom) if denom else 0.0)
    return sum(scores) / len(scores)


def sample_mcse(values: list[float]) -> dict[str, float]:
    mean = statistics.mean(values)
    sd = statistics.stdev(values) if len(values) > 1 else 0.0
    return {"mean": mean, "sd_across_blocks": sd, "mcse_sd_over_sqrt_n": sd / math.sqrt(len(values))}


def empty_block(block_id: int, events_per_block: int) -> dict[str, Any]:
    return {
        "block": block_id,
        "event_slots": events_per_block,
        "matched": 0,
        "family_correct": 0,
        "joint_exact": 0,
        "extras": 0,
        "misses": 0,
        "quiet_extras": 0,
        "confusion": [[0 for _ in range(8)] for _ in range(8)],
    }


def from_csv(path: Path) -> dict[str, dict[int, dict[str, Any]]]:
    rows = list(csv.DictReader(path.open("r", encoding="utf-8-sig", newline="")))
    if not rows:
        raise ValueError(f"empty declaration ledger: {path}")
    block_ids = sorted({int(row["block"]) for row in rows})
    record_events = {(row["reader"], row["record"]): row["event"] for row in rows
                     if row["event"] != "extra"}
    quiet_records = {(reader, record) for (reader, record), event in record_events.items()
                     if event == "quiet"}
    event_counts: dict[tuple[str, int], int] = defaultdict(int)
    for row in rows:
        if row["event"] in ("1", "2"):
            event_counts[(row["reader"], int(row["block"]))] += 1
    output: dict[str, dict[int, dict[str, Any]]] = {}
    for reader in READERS:
        block_data = {b: empty_block(b, event_counts[(reader, b)]) for b in block_ids}
        for row in rows:
            if row["reader"] != reader:
                continue
            block = block_data[int(row["block"])]
            status = row["status"]
            if status == "matched":
                true_cls = int(row["true_class"])
                declared = int(row["declared_class"])
                block["matched"] += 1
                block["family_correct"] += int(row["class_correct"] or 0)
                block["joint_exact"] += int(row["joint_exact"] or 0)
                block["confusion"][true_cls][declared] += 1
            elif status in ("unresolved", "unresolved_late_candidate"):
                true_cls = int(row["true_class"])
                block["misses"] += 1
                block["confusion"][true_cls][0] += 1
            elif status == "extra":
                declared = int(row["declared_class"])
                block["extras"] += 1
                block["confusion"][0][declared] += 1
                if (reader, row["record"]) in quiet_records:
                    block["quiet_extras"] += 1
        for block in block_data.values():
            n = block["event_slots"]
            if len(block_data) != 30 or n != 17:
                raise ValueError(f"{reader}: expected 30 blocks with 17 events each")
            if block["matched"] + block["misses"] != n:
                raise ValueError(f"{reader}/block {block['block']}: events not accounted for")
            block["detection_rate"] = block["matched"] / n if n else 0.0
            block["family_rate"] = block["family_correct"] / n if n else 0.0
            block["exact_rate"] = block["joint_exact"] / n if n else 0.0
            block["macro_f1"] = macro_f1(block["confusion"])
        output[reader] = block_data
    return output


def from_archive(path: Path) -> tuple[dict[str, dict[int, dict[str, Any]]], dict[str, Any]]:
    """Read per-block counts/confusion from archived scores.json, without extraction."""
    with zipfile.ZipFile(path) as archive:
        payload = json.loads(archive.read("scores.json"))
    output: dict[str, dict[int, dict[str, Any]]] = {}
    for plant in PLANTS:
        output[plant] = {}
        for reader in READERS:
            entry = payload["scores"][plant]["readers"][reader]
            counts = entry["block_counts"]
            confusions = entry["block_confusion"]
            if len(counts) != 30 or len(confusions) != 30:
                raise ValueError(f"expected 30 archived blocks for {plant}/{reader}")
            for block_id, (count, confusion) in enumerate(zip(counts, confusions)):
                # Archive schema: [event slots, matched, family-correct,
                # joint-exact, extras]. The matrices retain class errors/misses.
                n, matched, family, exact, extras = map(int, count)
                misses = n - matched
                output[plant][block_id] = {
                    "block": block_id,
                    "event_slots": n,
                    "matched": matched,
                    "family_correct": family,
                    "joint_exact": exact,
                    "extras": extras,
                    "misses": misses,
                    "quiet_extras": None,
                    "confusion": confusion,
                    "detection_rate": matched / n if n else 0.0,
                    "family_rate": family / n if n else 0.0,
                    "exact_rate": exact / n if n else 0.0,
                    "macro_f1": macro_f1(confusion),
                }
    return output, payload


def summarize_blocks(blocks: dict[int, dict[str, Any]]) -> dict[str, Any]:
    ordered = [blocks[index] for index in sorted(blocks)]
    summary: dict[str, Any] = {"n_blocks": len(ordered), "event_slots": sum(x["event_slots"] for x in ordered)}
    for metric in METRICS:
        vals = [float(row[metric]) for row in ordered]
        summary[metric] = sample_mcse(vals)
    for count in ("matched", "family_correct", "joint_exact", "extras", "misses"):
        vals = [float(row[count]) for row in ordered]
        summary[count] = sample_mcse(vals)
    quiet = [row["quiet_extras"] for row in ordered]
    summary["quiet_extras_total"] = sum(quiet) if all(v is not None for v in quiet) else None
    confusion = [[sum(row["confusion"][i][j] for row in ordered) for j in range(8)] for i in range(8)]
    summary["aggregate_confusion"] = confusion
    summary["aggregate_macro_f1"] = macro_f1(confusion)
    summary["aggregate_extras_by_declared_class_1_to_7"] = confusion[0][1:]
    summary["aggregate_misses"] = sum(confusion[i][0] for i in range(1, 8))
    return summary


def paired_summary(v2: dict[int, dict[str, Any]], trees: dict[int, dict[str, Any]]) -> dict[str, Any]:
    if sorted(v2) != sorted(trees):
        raise ValueError("paired reader ledgers do not have matching blocks")
    result = {"contrast": "v2 minus trees", "n_paired_blocks": len(v2)}
    for metric in METRICS:
        diffs = [float(v2[b][metric]) - float(trees[b][metric]) for b in sorted(v2)]
        result[metric] = sample_mcse(diffs)
    for count in ("extras", "misses"):
        diffs = [float(v2[b][count]) - float(trees[b][count]) for b in sorted(v2)]
        result[count] = sample_mcse(diffs)
    return result


def audit_plant(plant: str, blocks: dict[str, dict[int, dict[str, Any]]], scores_path: Path) -> dict[str, Any]:
    score_data = json.loads(scores_path.read_text(encoding="utf-8"))
    output: dict[str, Any] = {"n_blocks": len(blocks["v2"]), "readers": {}, "paired_v2_minus_trees": {}}
    for reader in READERS:
        block_data = blocks[reader]
        summary = summarize_blocks(block_data)
        published = score_data[reader]
        observed_confusion = summary["aggregate_confusion"]
        if observed_confusion != published["confusion"]:
            raise ValueError(f"{plant}/{reader}: reconstructed confusion matrix differs from published JSON")
        checks = {
            "matched_equals_published_detected": sum(x["matched"] for x in block_data.values()) == published["detected"],
            "family_correct_equals_published": sum(x["family_correct"] for x in block_data.values()) == published["family"],
            "joint_exact_equals_published": sum(x["joint_exact"] for x in block_data.values()) == published["joint"],
            "extras_equals_published": sum(x["extras"] for x in block_data.values()) == published["extras"],
            "misses_equal_510_minus_detected": summary["aggregate_misses"] == 510 - published["detected"],
            "aggregate_macro_f1_matches_published": math.isclose(summary["aggregate_macro_f1"], published["macro_f1"], rel_tol=0.0, abs_tol=1e-12),
        }
        if not all(checks.values()):
            raise ValueError(f"{plant}/{reader}: aggregate validation failed: {checks}")
        summary["validation"] = checks
        output["readers"][reader] = {"summary": summary, "blocks": [block_data[b] for b in sorted(block_data)]}
    output["paired_v2_minus_trees"] = paired_summary(blocks["v2"], blocks["trees"])
    output["figure5_v2_confusion"] = {
        "orientation": "rows: extras, then true class 1..7; columns: miss, then declared class 1..7",
        "matrix": output["readers"]["v2"]["summary"]["aggregate_confusion"],
        "extras_total": sum(output["readers"]["v2"]["summary"]["aggregate_confusion"][0]),
        "extras_by_declared_class_1_to_7": output["readers"]["v2"]["summary"]["aggregate_extras_by_declared_class_1_to_7"],
        "misses_total": output["readers"]["v2"]["summary"]["aggregate_misses"],
        "quiet_extras_total": output["readers"]["v2"]["summary"]["quiet_extras_total"],
    }
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="optional primary_evidence.zip; used when public declaration CSV ledgers are absent")
    parser.add_argument("--output", type=Path, default=ROOT / "tables/generated/primary_statistics_audit.json")
    args = parser.parse_args()

    csv_paths = {plant: ROOT / f"tables/generated/v2_primary_{plant}_declarations.csv" for plant in PLANTS}
    score_paths = {plant: ROOT / f"tables/generated/v2_primary_{plant}_scores.json" for plant in PLANTS}
    csv_available = all(path.exists() for path in csv_paths.values())
    source_hashes: dict[str, Any] = {"public_score_json": {plant: sha256_file(path) for plant, path in score_paths.items()}}

    if csv_available:
        source_type = "public_declaration_ledgers"
        all_blocks = {plant: from_csv(path) for plant, path in csv_paths.items()}
        source_hashes["public_declaration_csv"] = {plant: sha256_file(path) for plant, path in csv_paths.items()}
        source_hashes["public_paired_summary_json"] = {
            plant: sha256_file(ROOT / f"tables/generated/v2_primary_{plant}_paired.json")
            for plant in PLANTS
        }
        replication_path = ROOT / "tables/generated/v2_primary_replication.json"
        if replication_path.exists():
            source_hashes["replication_summary_json"] = sha256_file(replication_path)
        source_hashes["archive"] = None
    else:
        archive_path = args.archive or ROOT / "output/bayes_v2/primary_evidence.zip"
        if not archive_path.exists():
            parser.error("public declaration CSVs are missing; pass --archive PATH to primary_evidence.zip")
        archived, archive_scores = from_archive(archive_path)
        source_type = "archived_scores_json_block_counts_and_confusion"
        all_blocks = archived
        source_hashes["archive"] = {"path": str(archive_path.resolve()), "sha256": sha256_file(archive_path), "member": "scores.json"}
        # Derive a score-shaped view from the archive for aggregate verification.
        for plant in PLANTS:
            score_paths[plant] = None  # type: ignore[assignment]
        source_hashes["archive_score_payload_sha256"] = hashlib.sha256(json.dumps(archive_scores["scores"], sort_keys=True).encode()).hexdigest()

    plants_out: dict[str, Any] = {}
    if csv_available:
        for plant in PLANTS:
            plants_out[plant] = audit_plant(plant, all_blocks[plant], score_paths[plant])
            for reader in READERS:
                summary = plants_out[plant]["readers"][reader]["summary"]
                summary.pop("aggregate_confusion", None)
                summary.pop("aggregate_extras_by_declared_class_1_to_7", None)
                plants_out[plant]["readers"][reader].pop("blocks", None)
    else:
        for plant in PLANTS:
            plant_result: dict[str, Any] = {"n_blocks": 30, "readers": {}, "paired_v2_minus_trees": {}}
            for reader in READERS:
                summary = summarize_blocks(all_blocks[plant][reader])
                summary.pop("aggregate_confusion", None)
                summary.pop("aggregate_extras_by_declared_class_1_to_7", None)
                plant_result["readers"][reader] = {"summary": summary}
            plant_result["paired_v2_minus_trees"] = paired_summary(all_blocks[plant]["v2"], all_blocks[plant]["trees"])
            conf = plant_result["readers"]["v2"]["summary"]
            plant_result["figure5_v2_confusion"] = {
                "orientation": "rows: extras, then true class 1..7; columns: miss, then declared class 1..7",
                "matrix": conf["aggregate_confusion"],
                "extras_total": conf["extras"]["mean"] * 30,
                "extras_by_declared_class_1_to_7": conf["aggregate_extras_by_declared_class_1_to_7"],
                "misses_total": conf["aggregate_misses"],
                "quiet_extras_total": None,
            }
            plants_out[plant] = plant_result

    result = {
        "schema": 1,
        "study": "v2 primary two-plant panels; committed predictions only",
        "method": "reconstruct 8x8 confusion and metrics by whole operating block; MCSE = sample SD across 30 block-level values / sqrt(30)",
        "independent_unit": "operating block; paired reader contrasts retain the same block",
        "n_blocks": 30,
        "event_slots_per_plant": 510,
        "streams_per_plant": 555,
        "quiet_streams_per_plant": 165,
        "bootstrap_is_simulation_count": False,
        "bootstrap_note": "Any 12,000 bootstrap replicates in associated protocols are resamples of these observed blocks, not new simulation runs; no bootstrap was executed by this audit.",
        "source_type": source_type,
        "sources": source_hashes,
        "plants": plants_out,
        "limitations": [
            "MCSEs describe finite replication under the specified block generator; they do not validate other plants, field operation, or selection among tested policies.",
            "No event/report-level independence is assumed; the 510 event slots are nested within 30 blocks.",
            "The CSV path reproduces quiet-stream extras and full confusion; the archive fallback reports quiet-stream extras as null because archived aggregate block confusion does not identify quiet-record linkage.",
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(args.output.resolve()), "source_type": source_type, "plants": {
        p: {"v2": {k: plants_out[p]["readers"]["v2"]["summary"][k] for k in (*METRICS, "extras", "misses")},
            "v2_minus_trees": plants_out[p]["paired_v2_minus_trees"],
            "figure5": plants_out[p]["figure5_v2_confusion"]}
        for p in PLANTS}}, indent=2))


if __name__ == "__main__":
    main()
