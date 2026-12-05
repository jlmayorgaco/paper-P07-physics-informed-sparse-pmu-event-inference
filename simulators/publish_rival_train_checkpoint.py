"""Publish TRAIN as soon as its 18 v2 physical checkpoints pass paired checks."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output/rival_study/v2"
ARMS = ("quiet", "no_second", "torque35_089", "torque35_110", "torque36_089", "torque36_110",
        "load_step", "second_fault", "second_opening")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    checkpoint = OUT / "_checkpoint"
    rows = []
    for block in range(2):
        family = f"train-b{block:02d}"
        seed_base = 821_000 + block * 700
        expected_condition = {"load_scale": .94 + .04 * block}
        for arm_index, arm in enumerate(ARMS):
            stem = f"train-b{block:02d}-{arm}"
            data_path, meta_path = checkpoint / f"{stem}.npy", checkpoint / f"{stem}.json"
            if not data_path.is_file() or not meta_path.is_file():
                raise FileNotFoundError(f"TRAIN checkpoint incomplete: {stem}")
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            record = np.load(data_path, allow_pickle=False)
            if meta.get("split") != "train" or meta.get("block") != block or meta.get("family") != family or meta.get("arm") != arm:
                raise ValueError(f"TRAIN checkpoint identity mismatch: {stem}")
            if meta.get("seed") != seed_base + arm_index or meta.get("noise_seed") != seed_base + 191:
                raise ValueError(f"TRAIN checkpoint seed mismatch: {stem}")
            if meta.get("condition") != expected_condition:
                raise ValueError(f"TRAIN checkpoint operating point mismatch: {stem}")
            audit = meta.get("audit", {})
            if (not audit.get("pflow") or audit.get("tds_end_s") != 24.0 or
                    not np.isclose(audit.get("load_scale", np.nan), expected_condition["load_scale"], atol=1e-10, rtol=0)):
                raise ValueError(f"TRAIN checkpoint physical audit failed: {stem}")
            if record.shape != (720, 8, 5) or record.dtype != np.float32 or not np.isfinite(record).all():
                raise ValueError(f"TRAIN checkpoint array invalid: {stem}")
            truth = meta.get("truth")
            if arm == "quiet" and truth != []:
                raise ValueError("quiet TRAIN arm unexpectedly contains events")
            if arm != "quiet" and not truth:
                raise ValueError(f"non-quiet TRAIN arm lacks primary event: {stem}")
            rows.append({**meta, "record": record})
    rows.sort(key=lambda x: (x["block"], ARMS.index(x["arm"])))
    controls = {r["family"]: r for r in rows if r["arm"] == "no_second"}
    differences = {}
    for row in rows:
        if row["arm"] in ("quiet", "no_second"):
            continue
        onset = int(row["truth"][-1]["onset"])
        delta = float(np.max(np.abs(row["record"][:onset] - controls[row["family"]]["record"][:onset])))
        differences[f"{row['family']}/{row['arm']}"] = delta
        if delta > 1e-6:
            raise AssertionError(f"pre-onset mismatch in TRAIN pair {row['family']}/{row['arm']}: {delta}")
    folder = OUT / "train"
    folder.mkdir(parents=True, exist_ok=True)
    array = np.stack([r["record"] for r in rows]).astype(np.float32)
    np.save(folder / "pmu.npy", array)
    design = [{"split": "train", "block": r["block"], "parent": r["family"], "arm": r["arm"],
               "record_index": i, "truth": r["truth"], "physical_truth": r["truth"],
               "condition": r["condition"], "seed": r["seed"], "noise_seed": r["noise_seed"], "audit": r["audit"]}
              for i, r in enumerate(rows)]
    (folder / "design.json").write_text(json.dumps(design, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    receipt = {"status": "train-ready", "records": len(rows), "families": 2,
        "shape": list(array.shape), "dtype": "float32", "operating_points": [.94, .98],
        "max_abs_pre_second_onset_difference": max(differences.values(), default=0.0),
        "pmu_sha256": sha(folder / "pmu.npy"), "design_sha256": sha(folder / "design.json"),
        "checkpoint_hashes": {f"{r['family']}/{r['arm']}": sha(checkpoint/f"{r['family']}-{r['arm']}.npy") for r in rows}}
    evidence = ROOT / "reproducibility/rival_study/v2"
    evidence.mkdir(parents=True, exist_ok=True)
    (evidence / "train_ready.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
