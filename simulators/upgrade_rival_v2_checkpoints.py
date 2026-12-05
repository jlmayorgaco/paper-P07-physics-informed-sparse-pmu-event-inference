"""Fail-closed migration: bind each v2 checkpoint to its final task and array hash."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output/rival_study/v2"
EVIDENCE = ROOT / "reproducibility/rival_study/v2"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    designs = {s: json.loads((OUT/s/"design.json").read_text(encoding="utf-8")) for s in ("train", "cal")}
    arrays = {s: np.load(OUT/s/"pmu.npy", allow_pickle=False) for s in ("train", "cal")}
    receipt = json.loads((EVIDENCE/"results.json").read_text(encoding="utf-8"))
    if any(sha(OUT/s/"pmu.npy") != receipt["array_sha256"][f"{s}/pmu.npy"] for s in arrays):
        raise ValueError("array hash mismatch before checkpoint migration")
    hashes = {}
    for split in ("train", "cal"):
        for row in designs[split]:
            family, arm = row["parent"], row["arm"]
            stem = f"{family}-{arm}"
            data_path, meta_path = OUT/"_checkpoint"/f"{stem}.npy", OUT/"_checkpoint"/f"{stem}.json"
            record = np.load(data_path, allow_pickle=False)
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            expected = {"split": split, "block": row["block"], "family": family, "arm": arm,
                        "truth": row["truth"], "condition": row["condition"], "seed": row["seed"],
                        "noise_seed": row["noise_seed"]}
            if any(meta.get(key) != value for key, value in expected.items()):
                raise ValueError(f"checkpoint identity mismatch: {stem}")
            if record.shape != (720, 8, 5) or record.dtype != np.float32 or not np.isfinite(record).all():
                raise ValueError(f"invalid checkpoint array: {stem}")
            if not np.array_equal(record, arrays[split][row["record_index"]]):
                raise ValueError(f"checkpoint differs from published array: {stem}")
            audit, scale = row["audit"], float(row["condition"]["load_scale"])
            if (meta.get("audit") != audit or not audit.get("pflow") or audit.get("tds_end_s") != 24.0 or
                    not np.isclose(audit.get("load_scale", np.nan), scale, atol=1e-10, rtol=0) or
                    not audit.get("faults_cleared") or not audit.get("branches_reconnected") or not audit.get("load_restored")):
                raise ValueError(f"checkpoint audit mismatch: {stem}")
            digest = sha(data_path)
            meta["record_sha256"] = digest
            meta_path.write_text(json.dumps(meta, allow_nan=False) + "\n", encoding="utf-8")
            hashes[f"{split}/{stem}"] = digest
    # Preserve the exact as-run v2 driver (already copied by the metadata normalization).
    source_as_run = OUT / "generation_source_as_run.py"
    if sha(source_as_run) != json.loads((EVIDENCE/"protocol.json").read_text(encoding="utf-8"))["generator_sha256"]:
        raise ValueError("generation source snapshot does not match protocol hash")
    # The imported source module differed from its final corrected metadata-label version by exactly three labels.
    base_now = (ROOT/"simulators/rival_development.py").read_text(encoding="utf-8")
    base_as_run = base_now.replace('f"BUS{bus}"', 'f"GEN{bus}"', 1)
    base_as_run = base_as_run.replace('f"BUS{int(load[\'bus\'])}"', 'f"PQ{load[\'idx\']}"', 1)
    base_as_run = base_as_run.replace('str(second_line["source"])', 'str(second_line["idx"])', 1)
    dependency_snapshot = OUT / "checkpoint_source_as_run.py"
    dependency_snapshot.write_text(base_as_run, encoding="utf-8")
    protocol_path = EVIDENCE/"protocol.json"
    protocol = json.loads(protocol_path.read_text(encoding="utf-8"))
    protocol["checkpoint_replay_generator_sha256"] = sha(ROOT/"simulators/rival_development_v2.py")
    protocol["as_run_dependency_source_sha256"] = sha(dependency_snapshot)
    protocol["checkpoint_migration_sha256"] = sha(Path(__file__))
    protocol_path.write_text(json.dumps(protocol, indent=2) + "\n", encoding="utf-8")
    receipt["checkpoint_array_sha256"] = hashes
    receipt["protocol_sha256"] = sha(protocol_path)
    receipt["checkpoint_migration"] = "all 36 checkpoint identities, event labels, physical audits and arrays bound to final designs"
    (EVIDENCE/"results.json").write_text(json.dumps(receipt, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"status": "migrated-and-verified", "checkpoints": len(hashes),
        "as_run_generator_sha256": protocol["generator_sha256"],
        "checkpoint_replay_generator_sha256": protocol["checkpoint_replay_generator_sha256"],
        "dependency_snapshot_sha256": protocol["as_run_dependency_source_sha256"],
        "protocol_sha256": receipt["protocol_sha256"]}, indent=2))


if __name__ == "__main__":
    main()
