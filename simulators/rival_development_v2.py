"""Corrected matched physical-rival development generation (version 2)."""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
import hashlib
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "simulators"))
import rival_development as base

OUT = ROOT / "output/rival_study/v2"
EVIDENCE = ROOT / "reproducibility/rival_study/v2"
ARMS = ("quiet", "no_second", "torque35_089", "torque35_110", "torque36_089", "torque36_110",
        "load_step", "second_fault", "second_opening")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checkpoint_paths(split, block, arm):
    key = f"{split}-b{block:02d}-{arm}"
    folder = OUT / "_checkpoint"
    return folder / f"{key}.npy", folder / f"{key}.json"


def save_checkpoint(result):
    array_path, meta_path = checkpoint_paths(result["split"], result["block"], result["arm"])
    array_path.parent.mkdir(parents=True, exist_ok=True)
    np.save(array_path, result["record"])
    meta = {k: v for k, v in result.items() if k != "record"}
    meta["record_sha256"] = sha(array_path)
    meta_path.write_text(json.dumps(meta, allow_nan=False) + "\n", encoding="utf-8")


def load_checkpoint(task):
    split, block, family, arm, primary, second_line, load, condition, seed, noise_seed, onset, strength = task
    array_path, meta_path = checkpoint_paths(split, block, arm)
    if not array_path.exists() and not meta_path.exists():
        return None
    if not array_path.is_file() or not meta_path.is_file():
        raise ValueError(f"incomplete checkpoint pair: {split}/{family}/{arm}")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    record = np.load(array_path, allow_pickle=False)
    second = None
    if arm.startswith("torque35_") or arm.startswith("torque36_"):
        bus = 35 if arm.startswith("torque35_") else 36
        second = {"code": 3, "source": f"BUS{bus}", "bus": bus, "onset": onset, "end": onset + 30,
                  "duration": 30, "strength": strength}
    elif arm == "load_step":
        second = {"code": 4, "source": f"BUS{int(load['bus'])}", "idx": str(load["idx"]), "onset": onset,
                  "end": onset + 30, "duration": 30, "strength": .06}
    elif arm == "second_fault":
        second = {"code": 1, "source": "BUS29", "bus": 29, "onset": onset, "end": onset + 30, "strength": 1.0}
    elif arm == "second_opening":
        second = {"code": 2, "source": str(second_line["source"]), "line": str(second_line["idx"]),
                  "a": int(second_line["a"]), "b": int(second_line["b"]), "onset": onset,
                  "end": onset + 30, "duration": 30, "strength": 1.0}
    expected = {"split": split, "block": block, "family": family, "arm": arm,
                "truth": ([] if arm == "quiet" else [dict(primary)]) + ([second] if second else []),
                "condition": condition, "seed": seed, "noise_seed": noise_seed}
    if any(meta.get(key) != value for key, value in expected.items()):
        raise ValueError(f"checkpoint identity mismatch: {split}/{family}/{arm}")
    if meta.get("record_sha256") != sha(array_path):
        raise ValueError(f"checkpoint array hash missing/mismatch: {split}/{family}/{arm}")
    if record.shape != (720, 8, 5) or record.dtype != np.float32 or not np.isfinite(record).all():
        raise ValueError(f"checkpoint array shape/type/value mismatch: {split}/{family}/{arm}")
    audit = meta.get("audit", {})
    import andes
    import importlib.metadata
    case_path = Path(andes.get_case("ieee39/ieee39_full.xlsx"))
    case_sha = hashlib.sha256(case_path.read_bytes()).hexdigest()
    if (not audit.get("pflow") or audit.get("tds_end_s") != 24.0 or audit.get("report_samples") != 720 or
            not np.isclose(audit.get("load_scale", np.nan), float(condition["load_scale"]), atol=1e-10, rtol=0) or
            audit.get("case_sha256") != case_sha or audit.get("andes_version") != importlib.metadata.version("andes") or
            not np.isclose(audit.get("integrator_step_s", np.nan), 1/128, atol=1e-12, rtol=0) or
            audit.get("event_count") != sum(int(e["code"]) in (1, 2, 3, 4) for e in expected["truth"]) or
            not audit.get("faults_cleared") or not audit.get("branches_reconnected") or not audit.get("load_restored")):
        raise ValueError(f"checkpoint physical audit failed: {split}/{family}/{arm}")
    return {**meta, "record": record}


def main():
    plants = base.setup_runtime()
    import andes
    case = Path(andes.get_case("ieee39/ieee39_full.xlsx"))
    catalog = plants.andes_catalog(case)
    line_train = next(x for x in catalog["lines"] if {int(x["a"]), int(x["b"])} == {16, 17})
    line_cal = next(x for x in catalog["lines"] if str(x["idx"]) != str(line_train["idx"]))
    line_secondary = next(x for x in catalog["lines"] if str(x["idx"]) not in {str(line_train["idx"]), str(line_cal["idx"])})
    load = next(x for x in catalog["loads"] if int(x["bus"]) not in (32, 29))
    tasks, metadata = [], []
    for split_code, split in enumerate(("train", "cal")):
        for block in range(2):
            seed_base = 821_000 + split_code * 30_000 + block * 700
            primary_kind = "fault" if block == 0 else "line"
            fault_bus = 32
            primary_start = 180 if split == "train" else 165
            primary_end = 210
            selected_line = line_train if split == "train" else line_cal
            primary = ({"code": 1, "source": f"BUS{fault_bus}", "bus": fault_bus, "onset": primary_start, "end": primary_end, "strength": 1.0}
                       if primary_kind == "fault" else
                       {"code": 2, "source": str(selected_line["source"]), "line": str(selected_line["idx"]),
                        "a": int(selected_line["a"]), "b": int(selected_line["b"]),
                        "onset": primary_start, "end": primary_end, "duration": primary_end-primary_start, "strength": 1.0})
            # Four split/block-specific equilibrium operating points; TRAIN and CAL ranges do not overlap.
            condition = {"load_scale": (0.94 + 0.04 * block) if split == "train" else (1.02 + 0.04 * block)}
            family = f"{split}-b{block:02d}"
            noise_seed = seed_base + 191
            second_onset = 300 if block == 0 else 315
            second_end = second_onset + 30
            family_arms = [
                ("quiet", None, 0.0), ("no_second", None, 0.0),
                ("torque35_089", 35, .089), ("torque35_110", 35, .110),
                ("torque36_089", 36, .089), ("torque36_110", 36, .110),
                ("load_step", None, .06), ("second_fault", None, 1.0), ("second_opening", None, 1.0),
            ]
            for arm_index, (arm, site, strength) in enumerate(family_arms):
                second_line = dict(line_secondary)
                task_primary = dict(primary)
                # _simulate uses the selected line/LOAD catalog rows for supported rival classes.
                if arm == "second_opening":
                    second_line = dict(line_secondary)
                else:
                    second_line = dict(line_secondary)
                task = (split, block, family, arm, task_primary, second_line, dict(load), condition,
                        seed_base + arm_index, noise_seed, second_onset, strength)
                tasks.append(task)
                second_truth = []
                if arm.startswith("torque35") or arm.startswith("torque36"):
                    bus = int(site)
                    second_truth = [{"code": 3, "source": f"BUS{bus}", "bus": bus,
                                     "onset": second_onset, "end": second_end, "duration": 30, "strength": strength}]
                elif arm == "load_step":
                    second_truth = [{"code": 4, "source": f"BUS{load['bus']}", "idx": str(load["idx"]), "bus": int(load["bus"]),
                                     "onset": second_onset, "end": second_end, "duration": 30, "strength": strength}]
                elif arm == "second_fault":
                    second_truth = [{"code": 1, "source": "BUS29", "bus": 29,
                                     "onset": second_onset, "end": second_end, "strength": 1.0}]
                elif arm == "second_opening":
                    second_truth = [{"code": 2, "source": str(line_secondary["source"]), "line": str(line_secondary["idx"]),
                                     "a": int(line_secondary["a"]), "b": int(line_secondary["b"]),
                                     "onset": second_onset, "end": second_end, "duration": 30, "strength": 1.0}]
                truth = ([] if arm == "quiet" else [task_primary]) + second_truth
                metadata.append({"split": split, "block": block, "parent": family, "arm": arm,
                    "truth": truth, "primary_kind": None if arm == "quiet" else primary_kind,
                    "condition": condition, "seed": seed_base + arm_index, "noise_seed": noise_seed,
                    "second_onset_reports": None if not second_truth else second_onset,
                    "secondary_strength_pu_or_fraction": None if not second_truth else strength})
    EVIDENCE.mkdir(parents=True, exist_ok=True); OUT.mkdir(parents=True, exist_ok=True)
    protocol = {"study": "Corrected NEW development matched ANDES physical rival generation, v2",
        "plant": "Native ANDES 2.0.0 bundled IEEE-39 full model; bayes_v2.plants.simulate_andes_record",
        "case_sha256": sha(case), "generator_sha256": sha(Path(__file__)),
        "prior_attempt": "v1 is superseded: its seed parity selected line histories only; preserved in output/rival_study and reproducibility/rival_study",
        "pmus": list(base.PMUS), "sample_rate_hz": 30, "reports": 720,
        "timeline_reports": {"primary_train": [180, 210], "primary_cal": [165, 210],
                             "secondary_by_block": {"0": [300, 330], "1": [315, 345]}, "quiet": [0, 720]},
        "primary_histories": {"train_b00": {"kind": "cleared_fault", "source": "BUS32"},
                              "train_b01": {"kind": "reconnected_line_opening", "source": str(line_train["source"])},
                              "cal_b00": {"kind": "cleared_fault", "source": "BUS32", "distinct_duration": [165, 210]},
                              "cal_b01": {"kind": "reconnected_line_opening", "source": str(line_cal["source"])}},
        "arms": list(ARMS), "torque_amplitudes_pu_by_site": {"35": [0.089, 0.110], "36": [0.089, 0.110]},
        "secondary_rivals": ["reversible +6% PQ load increment", "BUS29 cleared fault", "reconnected secondary line opening"],
        "design": "2 independent blocks each TRAIN and diagnostic CAL; unique operating points (TRAIN 0.94/0.98, CAL 1.02/1.06 total PQ scaling); one fault and one line prehistory in each split; CAL uses BUS32 fault at reports 165:210 vs TRAIN 180:210 and a different line asset; each family independently simulated per arm with same prehistory, equilibrium and noise seed",
        "prior_failed_condition": "BUS34 fault at load_scale 1.02 did not integrate (t=7.1043s); retained in reproducibility/rival_study/v2/failed_conditions.json; it was not relabeled or treated as a success",
        "measurements": {"shape": [720, 8, 5], "channels": ["log_voltage_magnitude", "voltage_angle_rad", "current_magnitude_A", "current_angle_deg", "availability"],
                         "pmus": list(base.PMUS), "noise": "native calibrated ANDES generator noise; matched random seed within each family"},
        "parallelism": {"workers": 2, "BLAS_threads": 1},
        "claims": "Development-only physical generation; no estimator performance or scientific conclusion is evaluated."}
    (EVIDENCE / "protocol.json").write_text(json.dumps(protocol, indent=2) + "\n", encoding="utf-8")
    if "--preflight-only" in sys.argv:
        task = next(task for task in tasks if task[0] == "cal" and task[1] == 0 and task[3] == "no_second")
        cached = load_checkpoint(task)
        result = cached if cached is not None else base._simulate(task)
        save_checkpoint(result)
        preflight = {"status": "passed", "split": "cal", "block": 0, "arm": "no_second",
                     "primary_truth": result["truth"], "condition": result["condition"],
                     "audit": result["audit"], "array_sha256": sha(checkpoint_paths("cal", 0, "no_second")[0]),
                     "purpose": "one CAL fault-history integration preflight before full run; exact case/load/event later reused via checkpoint"}
        (EVIDENCE / "preflight.json").write_text(json.dumps(preflight, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(json.dumps({k: v for k, v in preflight.items() if k != "audit"}, indent=2))
        return
    results = [cached for task in tasks if (cached := load_checkpoint(task)) is not None]
    missing = [task for task in tasks if load_checkpoint(task) is None]
    with ProcessPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(base._simulate, task) for task in missing]
        for future in as_completed(futures):
            result = future.result()
            save_checkpoint(result)
            results.append(result)
            print(f"completed {len(results)}/{len(tasks)} {results[-1]['split']} {results[-1]['family']} {results[-1]['arm']}", flush=True)
    results.sort(key=lambda r: (r["split"], r["block"], ARMS.index(r["arm"])))
    # Assert physical onset alignment by comparing all same-family measurements before the second event.
    max_pre_delta = {}
    for split in ("train", "cal"):
        selected = [r for r in results if r["split"] == split]
        array = np.stack([r["record"] for r in selected]).astype(np.float32)
        design = []
        controls = {}
        for i, row in enumerate(selected):
            if row["arm"] == "no_second":
                controls[row["family"]] = i
            design.append({"split": split, "block": row["block"], "parent": row["family"], "arm": row["arm"],
                "record_index": i, "truth": row["truth"], "physical_truth": row["truth"],
                "condition": row["condition"], "seed": row["seed"], "noise_seed": row["noise_seed"], "audit": row["audit"]})
        deviations = {}
        for i, row in enumerate(selected):
            if row["arm"] in ("quiet", "no_second"):
                continue
            onset = int(row["truth"][-1]["onset"])
            reference = array[controls[row["family"]], :onset]
            delta = float(np.max(np.abs(array[i, :onset] - reference)))
            deviations[row["arm"] + "/" + row["family"]] = delta
            if delta > 1e-6:
                raise AssertionError(f"matched arms differ before second onset: {row['family']}/{row['arm']} max={delta}")
        max_pre_delta[split] = max(deviations.values(), default=0.0)
        folder = OUT / split; folder.mkdir(parents=True, exist_ok=True)
        np.save(folder / "pmu.npy", array)
        (folder / "design.json").write_text(json.dumps(design, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    # Pair metadata is separable from estimator inputs and explicitly marks record indices by split.
    pair_rows = []
    for split in ("train", "cal"):
        design = json.loads((OUT / split / "design.json").read_text(encoding="utf-8"))
        for row in design:
            pair_rows.append({k: row[k] for k in ("split", "block", "parent", "arm", "record_index", "truth", "condition", "seed", "noise_seed")})
    (OUT / "pair_design.json").write_text(json.dumps(pair_rows, indent=2) + "\n", encoding="utf-8")
    receipt = {"status": "complete", "records": len(results), "families": 4, "train_records": 18, "cal_records": 18,
        "record_shape": [720, 8, 5], "record_dtype": "float32", "primary_histories_by_split": {"train": ["fault", "line"], "cal": ["fault", "line"]},
        "operating_points": {"train": [.94, .98], "cal": [1.02, 1.06]},
        "maximum_abs_pre_second_onset_pair_difference": max_pre_delta,
        "array_sha256": {f"{s}/pmu.npy": sha(OUT/s/"pmu.npy") for s in ("train", "cal")},
        "design_sha256": {f"{s}/design.json": sha(OUT/s/"design.json") for s in ("train", "cal")},
        "pair_design_sha256": sha(OUT/"pair_design.json"),
        "arm_counts": {a: sum(r["arm"] == a for r in results) for a in ARMS},
        "physical_audits": [r["audit"] for r in results], "protocol_sha256": sha(EVIDENCE/"protocol.json")}
    (EVIDENCE / "results.json").write_text(json.dumps(receipt, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in receipt.items() if k != "physical_audits"}, indent=2))


if __name__ == "__main__":
    main()
