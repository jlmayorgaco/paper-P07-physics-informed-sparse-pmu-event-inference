"""Canonicalize event source labels to ANDES workbook asset names, preserving PMU arrays."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "simulators"))
import rival_development as base
import rival_development_v2 as gen


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    plants = base.setup_runtime()
    import andes
    catalog = plants.andes_catalog(Path(andes.get_case("ieee39/ieee39_full.xlsx")))
    line_sources = {str(x["idx"]): str(x["source"]) for x in catalog["lines"]}
    load_sources = {str(x["idx"]): f"BUS{int(x['bus'])}" for x in catalog["loads"]}
    source_file = Path(__file__).with_name("rival_development_v2.py")
    snapshot = gen.OUT / "generation_source_as_run.py"
    if not snapshot.exists():
        shutil.copyfile(source_file, snapshot)
    protocol_path, results_path = gen.EVIDENCE / "protocol.json", gen.EVIDENCE / "results.json"
    protocol = json.loads(protocol_path.read_text(encoding="utf-8"))
    results = json.loads(results_path.read_text(encoding="utf-8"))
    if protocol["generator_sha256"] != sha(snapshot) or protocol["generator_sha256"] != sha(source_file):
        raise ValueError("as-run source does not match the recorded generator digest")
    receipt_backup, protocol_backup = gen.EVIDENCE / "results_prelabel.json", gen.EVIDENCE / "protocol_prelabel.json"
    if not receipt_backup.exists():
        shutil.copyfile(results_path, receipt_backup)
    if not protocol_backup.exists():
        shutil.copyfile(protocol_path, protocol_backup)
    old_array_hashes = {f"{s}/pmu.npy": sha(gen.OUT / s / "pmu.npy") for s in ("train", "cal")}
    if old_array_hashes != results["array_sha256"]:
        raise ValueError("raw PMU array hashes differ from the original receipt")
    changed = []

    def normalize_truth(truth, key):
        updated = []
        for i, event in enumerate(truth):
            event = dict(event)
            old = event.get("source")
            code = int(event["code"])
            if code == 3:
                event["source"] = f"BUS{int(event['bus'])}"
            elif code == 4:
                event["source"] = load_sources[str(event["idx"])]
            elif code == 2:
                event["source"] = line_sources[str(event["line"])]
            if old != event.get("source"):
                changed.append({"record": key, "event_index": i, "code": code,
                                "old_source": old, "catalog_source": event["source"]})
            updated.append(event)
        return updated

    for split in ("train", "cal"):
        folder = gen.OUT / split
        designs = json.loads((folder / "design.json").read_text(encoding="utf-8"))
        for row in designs:
            key = f"{split}/{row['parent']}/{row['arm']}"
            row["truth"] = normalize_truth(row["truth"], key)
            if "physical_truth" in row:
                row["physical_truth"] = normalize_truth(row["physical_truth"], key + "/physical_truth")
            checkpoint = gen.OUT / "_checkpoint" / f"{row['parent']}-{row['arm']}.json"
            meta = json.loads(checkpoint.read_text(encoding="utf-8"))
            meta["truth"] = normalize_truth(meta["truth"], key + "/checkpoint")
            checkpoint.write_text(json.dumps(meta, allow_nan=False) + "\n", encoding="utf-8")
        (folder / "design.json").write_text(json.dumps(designs, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    pair_path = gen.OUT / "pair_design.json"
    pairs = json.loads(pair_path.read_text(encoding="utf-8"))
    for row in pairs:
        row["truth"] = normalize_truth(row["truth"], f"pair/{row['split']}/{row['parent']}/{row['arm']}")
    pair_path.write_text(json.dumps(pairs, indent=2) + "\n", encoding="utf-8")
    if old_array_hashes != {f"{s}/pmu.npy": sha(gen.OUT / s / "pmu.npy") for s in ("train", "cal")}:
        raise AssertionError("metadata normalization changed PMU arrays")
    relabel = {"status": "complete", "scope": "metadata labels only; no trajectory or PMU array was changed",
        "catalog": "ANDES bundled IEEE-39 full-model workbook via andes_catalog",
        "source_mapping": {"torque": "BUS{generator_bus}", "demand_step": "BUS{load_bus}", "line_opening": "catalog Line.source (physical endpoint pair)"},
        "changed_labels": changed, "changed_label_count": len(changed), "generator_as_run_sha256": sha(snapshot),
        "normalizer_sha256": sha(Path(__file__)), "array_sha256_unchanged": old_array_hashes,
        "old_design_sha256": results["design_sha256"], "old_pair_design_sha256": results["pair_design_sha256"]}
    (gen.EVIDENCE / "metadata_normalization.json").write_text(json.dumps(relabel, indent=2) + "\n", encoding="utf-8")
    protocol["metadata_normalization"] = {"script_sha256": sha(Path(__file__)),
        "event_sources": "canonical bus labels BUSn and catalog branch endpoint labels LINEa-b; array bytes preserved",
        "receipt": "metadata_normalization.json"}
    protocol_path.write_text(json.dumps(protocol, indent=2) + "\n", encoding="utf-8")
    results["design_sha256"] = {f"{s}/design.json": sha(gen.OUT / s / "design.json") for s in ("train", "cal")}
    results["pair_design_sha256"] = sha(pair_path)
    results["protocol_sha256"] = sha(protocol_path)
    results["metadata_normalization"] = {"changed_labels": len(changed), "normalizer_sha256": sha(Path(__file__)),
                                          "array_sha256_unchanged": old_array_hashes}
    results_path.write_text(json.dumps(results, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    train_receipt = json.loads((gen.EVIDENCE / "train_ready.json").read_text(encoding="utf-8"))
    train_receipt["design_sha256"] = sha(gen.OUT / "train" / "design.json")
    (gen.EVIDENCE / "train_ready.json").write_text(json.dumps(train_receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "complete", "changed_labels": len(changed),
        "array_sha256_unchanged": old_array_hashes, "design_sha256": results["design_sha256"],
        "pair_design_sha256": results["pair_design_sha256"]}, indent=2))


if __name__ == "__main__":
    main()
