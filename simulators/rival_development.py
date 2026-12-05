"""Matched same-prehistory physical-rival study on the native IEEE-39 ANDES plant.

Development only. Large arrays are written under ignored ``output/rival_study``;
the compact protocol and result receipt live in ``reproducibility/rival_study``.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import hashlib
import importlib
import importlib.metadata
import json
import os
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "output/reproducibility/runtime"
OUT = ROOT / "output/rival_study"
EVIDENCE = ROOT / "reproducibility/rival_study"
PMUS = (2, 5, 6, 10, 19, 22, 29, 39)
REPORTS, RATE = 720, 30
PRIMARY = (180, 210)
SECONDARY = (300, 330)
ARMS = ("no_second", "torque35", "torque36", "load_step", "second_fault", "second_opening")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def setup_runtime():
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(RUNTIME / "src"))
    boot = importlib.import_module("reproducibility.bootstrap")
    boot.activate(RUNTIME)
    return importlib.import_module("bayes_v2.plants")


def event_specs(plants, seed: int):
    import andes
    catalog = plants.andes_catalog(Path(andes.get_case("ieee39/ieee39_full.xlsx")))
    rng = np.random.default_rng(seed)
    lines = catalog["lines"]
    loads = catalog["loads"]
    # Fixed, non-reserved assets; the matched arms within a family retain them.
    line = next(x for x in lines if {int(x["a"]), int(x["b"])} == {16, 17})
    second_line = next(x for x in lines if str(x["idx"]) != str(line["idx"]))
    load = loads[int(rng.integers(len(loads)))]
    primary_kind = "fault" if seed % 2 else "line"
    if primary_kind == "fault":
        primary = {"code": 1, "source": "BUS32", "bus": 32, "onset": PRIMARY[0], "end": PRIMARY[1], "strength": 1.0}
    else:
        primary = {"code": 2, "source": str(line["idx"]), "line": str(line["idx"]), "a": int(line["a"]), "b": int(line["b"]),
                   "onset": PRIMARY[0], "end": PRIMARY[1], "duration": PRIMARY[1]-PRIMARY[0], "strength": 1.0}
    return primary_kind, primary, second_line, load


def _simulate(task):
    # Spawn-safe worker; the selected portable runtime is authenticated by bootstrap.
    os.environ["OPENBLAS_NUM_THREADS"] = os.environ["OMP_NUM_THREADS"] = "1"
    plants = setup_runtime()
    split, block, family, arm, primary, second_line, load, condition, seed, noise_seed, onset, strength = task
    second = None
    if arm.startswith("torque35") or arm.startswith("torque36"):
        bus = 35 if arm.startswith("torque35") else 36
        second = {"code": 3, "source": f"BUS{bus}", "bus": bus, "onset": onset, "end": onset+30,
                  "duration": 30, "strength": strength}
    elif arm == "load_step":
        second = {"code": 4, "source": f"BUS{int(load['bus'])}", "idx": str(load["idx"]), "onset": onset,
                  "end": onset+30, "duration": 30, "strength": .06}
    elif arm == "second_fault":
        second = {"code": 1, "source": "BUS29", "bus": 29, "onset": onset, "end": onset+30, "strength": 1.0}
    elif arm == "second_opening":
        second = {"code": 2, "source": str(second_line["source"]), "line": str(second_line["idx"]),
                  "a": int(second_line["a"]), "b": int(second_line["b"]), "onset": onset,
                  "end": onset+30, "duration": 30, "strength": 1.0}
    truth = ([] if arm == "quiet" else [dict(primary)]) + ([second] if second else [])
    record, audit = plants.simulate_andes_record(truth, condition, seed=seed, noise_seed=noise_seed)
    return {"split": split, "block": block, "family": family, "arm": arm, "truth": truth,
            "condition": condition, "seed": seed, "noise_seed": noise_seed,
            "audit": audit, "record": record}


def _views(x: np.ndarray, seed: int) -> np.ndarray:
    """Return clean-noise native view plus deterministic dropout, bias, mixed views."""
    rng = np.random.default_rng(seed)
    out = np.repeat(x[None, ...], 4, axis=0).astype(np.float32)
    # Loss: one PMU absent for a contiguous randomly placed interval.
    ch = int(rng.integers(8)); start = int(rng.integers(240, 481)); end = min(720, start + int(rng.integers(30, 91)))
    out[1, start:end, ch, :] = 0.0
    # Bias: small persistent shifts on one voltage-angle and current-magnitude channel.
    out[2, :, ch, 1] += np.float32(rng.choice([-1, 1]) * .01)
    out[2, :, (ch + 3) % 8, 2] += np.float32(rng.choice([-1, 1]) * 2.0)
    # Mixed: independent PMU dropout plus a different mild angle bias.
    ch2 = (ch + 4) % 8; s2 = int(rng.integers(300, 541)); e2 = min(720, s2 + 45)
    out[3, s2:e2, ch2, :] = 0.0
    out[3, :, ch, 1] += np.float32(.005)
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--workers", type=int, default=2)
    p.add_argument("--blocks-per-split", type=int, default=2)
    args = p.parse_args()
    if not 1 <= args.workers <= 2:
        raise ValueError("at most two physical processes are permitted")
    plants = setup_runtime()
    import andes
    case = Path(andes.get_case("ieee39/ieee39_full.xlsx"))
    catalog = plants.andes_catalog(case)
    tasks, pair_rows = [], []
    for split_code, split in enumerate(("train", "cal")):
        for block in range(args.blocks_per_split):
            seed_base = 610_000 + split_code * 100_000 + block * 1000
            primary_kind, primary, second_line, load = event_specs(plants, seed_base)
            condition = {"load_scale": .96 + .04 * ((block + split_code) % 3)}
            # Four independent paired families per split span both secondary onsets and amplitudes;
            # 35 and 36 are both represented in every split and in every operating block.
            for j, (site, onset, amp) in enumerate(((35, 300, .089), (36, 315, .110))):
                family = f"{split}-b{block:02d}-f{j:02d}"
                noise_seed = seed_base + 700 + j
                family_arms = ["no_second", "torque35", "torque36", "load_step", "second_fault", "second_opening"]
                # Pair arms are fully simulated using same prehistory, equilibrium and measurement-noise draw.
                for arm_index, arm in enumerate(family_arms):
                    target_site = 35 if arm == "torque35" else 36 if arm == "torque36" else site
                    target_onset = onset if arm == "torque35" else min(345, onset + 15) if arm == "torque36" else onset
                    target_amp = amp if arm in ("torque35", "torque36") else .06
                    arm_seed = seed_base + j * 100 + arm_index
                    tasks.append((split, block, family, arm, primary, second_line, load, condition,
                                  arm_seed, noise_seed, target_onset, target_amp))
                    pair_rows.append({"split": split, "block": block, "parent": family, "arm": arm,
                                      "truth": [primary], "primary_kind": primary_kind,
                                      "condition": condition, "seed": arm_seed, "noise_seed": noise_seed,
                                      "second_onset_reports": None if arm == "no_second" else target_onset,
                                      "secondary_strength_pu_or_fraction": None if arm == "no_second" else target_amp})
    OUT.mkdir(parents=True, exist_ok=True); EVIDENCE.mkdir(parents=True, exist_ok=True)
    # Persist the protocol before expensive DAE integration so an interrupted run remains auditable.
    protocol = {"study": "NEW development matched ANDES physical rival generation",
        "plant": "native ANDES 2.0.0 bundled IEEE-39 full model, 100 MVA; bayes_v2.plants.simulate_andes_record",
        "case_sha256": sha(case), "generator_sha256": sha(Path(__file__)), "runtime": str(RUNTIME),
        "pmus": list(PMUS), "sample_rate_hz": RATE, "reports": REPORTS,
        "timeline": {"primary_reports": list(PRIMARY), "secondary_reports": [300, 360],
                     "seconds": "report index / 30 Hz; 24 s total"},
        "arms": list(ARMS), "prehistory": "same bus-32 cleared fault or same reconnected line opening per family, same operating point/load scale, independent DAE run per arm",
        "design": "2 independent blocks in each TRAIN and diagnostic CAL; both torque buses 35/36 represented in every split; no blind arm or stream",
        "views": {"axis": ["record", "view", "report", "pmu", "channel"], "view_names": ["native_noise", "dropout", "bias", "mixed"],
                  "channels": ["log_voltage_magnitude", "voltage_angle_rad", "current_magnitude_A", "current_angle_deg", "availability"],
                  "limitations": "derived dropout/bias/mixed overlays; no extra physical integration"},
        "parallelism": {"max_workers": args.workers, "BLAS_threads": 1},
        "not_claimed": "No classification or estimator performance is evaluated by this generation study."}
    (EVIDENCE / "protocol.json").write_text(json.dumps(protocol, indent=2) + "\n", encoding="utf-8")
    results = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(_simulate, task) for task in tasks]
        for fut in as_completed(futures):
            results.append(fut.result())
            print(f"completed {len(results)}/{len(tasks)} {results[-1]['split']} {results[-1]['family']} {results[-1]['arm']}", flush=True)
    results.sort(key=lambda r: (r["split"], r["block"], r["family"], ARMS.index(r["arm"])))
    for split in ("train", "cal"):
        selected = [r for r in results if r["split"] == split]
        # Reader-compatible array and design file; each arm is an independent physical trajectory.
        arr = np.stack([r["record"] for r in selected]).astype(np.float32)
        target = OUT / split; target.mkdir(parents=True, exist_ok=True)
        np.save(target / "pmu.npy", arr)
        design = []
        for i, row in enumerate(selected):
            design.append({"split": split, "block": row["block"], "parent": row["family"],
                           "arm": row["arm"], "record_index": i, "truth": row["truth"],
                           "physical_truth": row["truth"], "condition": row["condition"],
                           "seed": row["seed"], "noise_seed": row["noise_seed"], "audit": row["audit"]})
        (target / "design.json").write_text(json.dumps(design, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        np.save(target / "pmu_views.npy", np.stack([_views(r["record"], r["noise_seed"] + 33) for r in selected]).astype(np.float32))
    pair_path = OUT / "pair_design.json"
    pair_path.write_text(json.dumps(pair_rows, indent=2) + "\n", encoding="utf-8")
    results_path = EVIDENCE / "results.json"
    receipt = {"status": "complete", "records": len(results), "families": len({r['family'] for r in results}),
               "train_records": sum(r["split"] == "train" for r in results), "cal_records": sum(r["split"] == "cal" for r in results),
               "record_shape": list(results[0]["record"].shape), "record_dtype": "float32",
               "array_sha256": {f"{s}/pmu.npy": sha(OUT/s/"pmu.npy") for s in ("train", "cal")},
               "pair_design_sha256": sha(pair_path), "arm_counts": {a: sum(r["arm"] == a for r in results) for a in ARMS},
               "physical_receipts": [r["audit"] for r in results], "protocol_sha256": sha(EVIDENCE/"protocol.json")}
    results_path.write_text(json.dumps(receipt, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in receipt.items() if k != "physical_receipts"}, indent=2))


if __name__ == "__main__":
    main()
