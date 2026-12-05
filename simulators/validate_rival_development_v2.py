"""Independently validate v2 physical plans, checkpoints, arrays and pair timing."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "simulators"))
import rival_development as base
import rival_development_v2 as gen


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def event(code, source, onset, end, **kw):
    return {"code": code, "source": source, "onset": onset, "end": end, **kw}


def main():
    plants = base.setup_runtime()
    import andes
    catalog = plants.andes_catalog(Path(andes.get_case("ieee39/ieee39_full.xlsx")))
    line_train = next(x for x in catalog["lines"] if {int(x["a"]), int(x["b"])} == {16, 17})
    line_cal = next(x for x in catalog["lines"] if str(x["idx"]) != str(line_train["idx"]))
    line_secondary = next(x for x in catalog["lines"] if str(x["idx"]) not in {str(line_train["idx"]), str(line_cal["idx"])})
    load = next(x for x in catalog["loads"] if int(x["bus"]) not in (32, 29))
    receipt = json.loads((gen.EVIDENCE / "results.json").read_text(encoding="utf-8"))
    protocol = json.loads((gen.EVIDENCE / "protocol.json").read_text(encoding="utf-8"))
    as_run_generator = gen.OUT / "generation_source_as_run.py"
    if protocol["generator_sha256"] != sha(as_run_generator):
        raise ValueError("as-run generator snapshot digest does not match protocol")
    if protocol.get("checkpoint_replay_generator_sha256") != sha(Path(__file__).with_name("rival_development_v2.py")):
        raise ValueError("checkpoint replay source digest does not match protocol")
    if receipt.get("protocol_sha256") != sha(gen.EVIDENCE / "protocol.json"):
        raise ValueError("protocol hash differs from final result receipt")
    audit_count = 0
    max_pre = {"train": 0.0, "cal": 0.0}
    row_counts = {}
    for split_code, split in enumerate(("train", "cal")):
        arr = np.load(gen.OUT / split / "pmu.npy", allow_pickle=False)
        rows = json.loads((gen.OUT / split / "design.json").read_text(encoding="utf-8"))
        if arr.shape != (18, 720, 8, 5) or arr.dtype != np.float32 or not np.isfinite(arr).all():
            raise ValueError(f"invalid {split} PMU array shape/dtype/values")
        expected_scales = (.94, .98) if split == "train" else (1.02, 1.06)
        primary_start = 180 if split == "train" else 165
        for row in rows:
            block, arm = int(row["block"]), row["arm"]
            family = f"{split}-b{block:02d}"
            seed_base = 821_000 + split_code * 30_000 + block * 700
            arm_index = gen.ARMS.index(arm)
            if row["parent"] != family or row["condition"] != {"load_scale": expected_scales[block]}:
                raise ValueError(f"planned family/operating point mismatch for {split}/{family}/{arm}")
            if row["seed"] != seed_base + arm_index or row["noise_seed"] != seed_base + 191:
                raise ValueError(f"planned seed mismatch for {split}/{family}/{arm}")
            end = 210
            if arm == "quiet":
                truth = []
            else:
                if block == 0:
                    primary = event(1, "BUS32", primary_start, end, bus=32, strength=1.0)
                else:
                    line = line_train if split == "train" else line_cal
                    primary = {"code": 2, "source": str(line["source"]), "line": str(line["idx"]),
                               "a": int(line["a"]), "b": int(line["b"]), "onset": primary_start,
                               "end": end, "duration": end-primary_start, "strength": 1.0}
                truth = [primary]
                onset = 300 if block == 0 else 315
                stop = onset + 30
                if arm.startswith("torque35_") or arm.startswith("torque36_"):
                    bus = 35 if arm.startswith("torque35_") else 36
                    amplitude = .089 if arm.endswith("_089") else .110
                    truth.append(event(3, f"BUS{bus}", onset, stop, bus=bus, duration=30, strength=amplitude))
                elif arm == "load_step":
                    truth.append(event(4, f"BUS{load['bus']}", onset, stop, idx=str(load["idx"]),
                                       duration=30, strength=.06))
                elif arm == "second_fault":
                    truth.append(event(1, "BUS29", onset, stop, bus=29, strength=1.0))
                elif arm == "second_opening":
                    truth.append({"code": 2, "source": str(line_secondary["source"]), "line": str(line_secondary["idx"]),
                                  "a": int(line_secondary["a"]), "b": int(line_secondary["b"]), "onset": onset,
                                  "end": stop, "duration": 30, "strength": 1.0})
            if row["truth"] != truth:
                raise ValueError(f"event truth mismatch for {split}/{family}/{arm}: {row['truth']} != {truth}")
            index = int(row["record_index"])
            if index < 0 or index >= len(rows) or not np.array_equal(arr[index], np.load(gen.OUT / "_checkpoint" / f"{family}-{arm}.npy", allow_pickle=False)):
                raise ValueError(f"checkpoint-to-array mismatch for {split}/{family}/{arm}")
            cp = json.loads((gen.OUT / "_checkpoint" / f"{family}-{arm}.json").read_text(encoding="utf-8"))
            for key in ("split", "block", "family", "arm", "truth", "condition", "seed", "noise_seed"):
                if cp.get(key) != row.get("parent" if key == "family" else key):
                    raise ValueError(f"checkpoint identity mismatch {key}: {split}/{family}/{arm}")
            audit = row["audit"]
            if (not audit["pflow"] or audit["tds_end_s"] != 24.0 or audit["report_samples"] != 720 or
                    not np.isclose(audit["load_scale"], expected_scales[block], atol=1e-10, rtol=0) or
                    not audit["faults_cleared"] or not audit["branches_reconnected"] or not audit["load_restored"]):
                raise ValueError(f"physical audit mismatch for {split}/{family}/{arm}")
            if audit["case_sha256"] != protocol["case_sha256"] or cp.get("audit") != audit:
                raise ValueError(f"audit case/source mismatch for {split}/{family}/{arm}")
            cp_array = gen.OUT / "_checkpoint" / f"{family}-{arm}.npy"
            if cp.get("record_sha256") != sha(cp_array):
                raise ValueError(f"checkpoint record hash mismatch for {split}/{family}/{arm}")
            audit_count += 1
        controls = {r["parent"]: arr[r["record_index"]] for r in rows if r["arm"] == "no_second"}
        for row in rows:
            if row["arm"] in ("quiet", "no_second"):
                continue
            onset = int(row["truth"][-1]["onset"])
            delta = float(np.max(np.abs(arr[row["record_index"], :onset] - controls[row["parent"]][:onset])))
            max_pre[split] = max(max_pre[split], delta)
            if delta > 1e-6:
                raise ValueError(f"pre-onset mismatch for {split}/{row['parent']}/{row['arm']}: {delta}")
        if sha(gen.OUT / split / "pmu.npy") != receipt["array_sha256"][f"{split}/pmu.npy"]:
            raise ValueError(f"array hash mismatch for {split}")
        if sha(gen.OUT / split / "design.json") != receipt["design_sha256"][f"{split}/design.json"]:
            raise ValueError(f"design hash mismatch for {split}")
        row_counts[split] = len(rows)
    if audit_count != 36 or receipt["maximum_abs_pre_second_onset_pair_difference"] != max_pre:
        raise ValueError("receipt does not match independently recomputed audit counts or paired deltas")
    if sha(gen.OUT / "pair_design.json") != receipt["pair_design_sha256"]:
        raise ValueError("pair design hash mismatch")
    pair_rows = json.loads((gen.OUT / "pair_design.json").read_text(encoding="utf-8"))
    expected_pair_rows = []
    for split in ("train", "cal"):
        rows = json.loads((gen.OUT / split / "design.json").read_text(encoding="utf-8"))
        for row in rows:
            expected_pair_rows.append({k: row[k] for k in ("split", "block", "parent", "arm", "record_index", "truth", "condition", "seed", "noise_seed")})
    if pair_rows != expected_pair_rows:
        raise ValueError("pair design differs from split design records")
    output = {"status": "verified", "records_checked": audit_count, "rows_by_split": row_counts,
              "pre_onset_max_abs_difference": max_pre, "array_sha256": receipt["array_sha256"],
              "design_sha256": receipt["design_sha256"], "pair_design_sha256": receipt["pair_design_sha256"],
              "generation_source_sha256": protocol["generator_sha256"],
              "checkpoint_source_sha256": sha(gen.OUT / "checkpoint_source_as_run.py"),
              "validator_sha256": sha(Path(__file__))}
    out = gen.EVIDENCE / "validation.json"
    out.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
