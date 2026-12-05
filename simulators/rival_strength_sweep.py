"""Append crossed torque amplitudes to the paired ANDES rival development set."""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
import hashlib
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import rival_development as base


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    plants = base.setup_runtime()
    import andes
    catalog = plants.andes_catalog(Path(andes.get_case("ieee39/ieee39_full.xlsx")))
    arrays, designs, views = {}, {}, {}
    tasks = []
    pair_path = base.OUT / "pair_design.json"
    pairs = json.loads(pair_path.read_text(encoding="utf-8"))
    for split_code, split in enumerate(("train", "cal")):
        directory = base.OUT / split
        arrays[split] = np.load(directory / "pmu.npy")
        designs[split] = json.loads((directory / "design.json").read_text(encoding="utf-8"))
        views[split] = np.load(directory / "pmu_views.npy")
        for j in (0, 1):
            block = 0
            while block < 2:
                family = f"{split}-b{block:02d}-f{j:02d}"
                old = next((r for r in pairs if r["parent"] == family and r["arm"] == "no_second"), None)
                if old is None:
                    block += 1
                    continue
                seed_base = 610_000 + split_code * 100_000 + block * 1000
                primary_kind, primary, second_line, load = base.event_specs(plants, seed_base)
                for arm_index, (arm, strength, onset) in enumerate((("torque35_110", .110, 300 + 15*j),
                                                                    ("torque36_089", .089, 300 + 15*j))):
                    seed = seed_base + 5000 + j * 100 + arm_index
                    tasks.append((split, block, family, arm, primary, second_line, load, old["condition"],
                                  seed, old["noise_seed"], onset, strength))
                block += 1
    results = []
    with ProcessPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(base._simulate, task) for task in tasks]
        for fut in as_completed(futures):
            results.append(fut.result())
            print(f"completed cross-strength {len(results)}/{len(tasks)}", flush=True)
    results.sort(key=lambda r: (r["split"], r["block"], r["family"], r["arm"]))
    for split in ("train", "cal"):
        additions = [r for r in results if r["split"] == split]
        new_records = np.stack([r["record"] for r in additions]).astype(np.float32)
        arrays[split] = np.concatenate([arrays[split], new_records], axis=0)
        for offset, row in enumerate(additions):
            index = len(designs[split])
            designs[split].append({"split": split, "block": row["block"], "parent": row["family"],
                "arm": row["arm"], "record_index": index, "truth": row["truth"], "physical_truth": row["truth"],
                "condition": row["condition"], "seed": row["seed"], "noise_seed": row["noise_seed"], "audit": row["audit"]})
            views[split] = np.concatenate([views[split], base._views(row["record"], row["noise_seed"] + 33)[None, ...]], axis=0)
        np.save(base.OUT / split / "pmu.npy", arrays[split])
        np.save(base.OUT / split / "pmu_views.npy", views[split])
        (base.OUT / split / "design.json").write_text(json.dumps(designs[split], indent=2, allow_nan=False) + "\n", encoding="utf-8")
    for r in results:
        pairs.append({"split": r["split"], "block": r["block"], "parent": r["family"], "arm": r["arm"],
            "truth": r["truth"][:1], "primary_kind": "fault" if int(r["truth"][0]["code"]) == 1 else "line",
            "condition": r["condition"], "seed": r["seed"], "noise_seed": r["noise_seed"],
            "second_onset_reports": int(r["truth"][1]["onset"]),
            "secondary_strength_pu_or_fraction": float(r["truth"][1]["strength"])})
    pair_path.write_text(json.dumps(pairs, indent=2) + "\n", encoding="utf-8")
    protocol_path = base.EVIDENCE / "protocol.json"
    protocol = json.loads(protocol_path.read_text(encoding="utf-8"))
    protocol["arms"].extend(["torque35_110", "torque36_089"])
    protocol["crossed_amplitude_design"] = {"bus35": [0.089, 0.110], "bus36": [0.089, 0.110],
        "note": "both sites receive both physical torque amplitudes in every split; matched no-second controls are reused within their same family, at identical prehistory/condition/noise seed"}
    protocol["generator_sha256"] = sha(Path(__file__).with_name("rival_development.py"))
    protocol["strength_sweep_sha256"] = sha(Path(__file__))
    protocol_path.write_text(json.dumps(protocol, indent=2) + "\n", encoding="utf-8")
    receipt = {"status": "complete", "records": sum(len(v) for v in arrays.values()), "families": 8,
        "train_records": len(arrays["train"]), "cal_records": len(arrays["cal"]),
        "record_shape": list(arrays["train"].shape[1:]), "record_dtype": "float32",
        "array_sha256": {f"{s}/pmu.npy": sha(base.OUT/s/"pmu.npy") for s in ("train", "cal")},
        "view_sha256": {f"{s}/pmu_views.npy": sha(base.OUT/s/"pmu_views.npy") for s in ("train", "cal")},
        "pair_design_sha256": sha(pair_path),
        "arm_counts": {a: sum(r["arm"] == a for r in pairs) for a in base.ARMS + ("torque35_110", "torque36_089")},
        "crossed_torque_strengths_pu": {"35": [0.089, 0.110], "36": [0.089, 0.110]},
        "physical_receipts": [r["audit"] for r in results], "protocol_sha256": sha(protocol_path)}
    (base.EVIDENCE / "results.json").write_text(json.dumps(receipt, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in receipt.items() if k != "physical_receipts"}, indent=2))


if __name__ == "__main__":
    main()
