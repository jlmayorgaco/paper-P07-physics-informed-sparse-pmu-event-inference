"""Sequential FIFO replay for the frozen recovery-return successor pair.

Reuses the switch-pair freeze, FIFO telemetry, event scorer, and paired
comparison helpers while dispatching ``switch_pair`` as prior and
``recovery_return`` as candidate. This script never opens held labels before
both complete prediction ledgers are sealed.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
import json
import multiprocessing
import os
from pathlib import Path
import sys
import threading
import time

for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[name] = "1"

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import switch_pair_replay as shared

HELD = ROOT / "output/recovery_return/held"
FIT = ROOT / "output/recovery_return/fit"
RECEIPT = ROOT / "reproducibility/recovery_return/panel_receipt.json"
REPLAY = ROOT / "output/recovery_return/replay"
EVIDENCE = ROOT / "reproducibility/recovery_return/comparison.json"


def build_model(method: str):
    if method == "prior":
        from models.switch_pair import build
        return build()
    if method == "candidate":
        from models.recovery_return import build
        return build()
    raise ValueError(method)


def predict_one(method: str, index: int, pmu_path: Path, reports: int,
                output: Path, lane: int, runtime: Path):
    import psutil
    process = psutil.Process()
    if lane not in process.cpu_affinity():
        raise RuntimeError(f"fixed CPU lane {lane} is unavailable")
    process.cpu_affinity([lane])
    start_utc = datetime.now(timezone.utc).isoformat()
    started = time.perf_counter()
    row = {"record": index, "method": method, "lane": lane,
           "pid": os.getpid(), "started_utc": start_utc,
           "status": "complete", "alarms": []}
    try:
        from reproducibility import bootstrap
        bootstrap.activate(runtime)
        data = np.load(pmu_path, mmap_mode="r", allow_pickle=False)
        model = build_model(method)
        from reproducibility.fifo_replay import ReplayFailure, replay_fifo
        try:
            replay = replay_fifo(model, np.asarray(data[index, :reports]), index, rate_hz=30.)
        except ReplayFailure as exc:
            replay = exc.partial
            row["status"] = "failed"
            row["failure"] = f"{type(exc).__name__}: {exc}"
        row.update(replay)
        row["alarms"] = replay.get("alarms", [])
        row["compute_seconds"] = sum(float(call["call_duration_seconds"])
                                      for call in replay.get("calls", []))
        row["max_backlog_reports"] = replay.get("max_backlog_reports", 0)
    except Exception as exc:
        row["status"] = "failed"
        row["failure"] = f"{type(exc).__name__}: {exc}"
    row["finished_utc"] = datetime.now(timezone.utc).isoformat()
    row["worker_wall_seconds"] = time.perf_counter() - started
    shared.write_new(output, shared.clean(row))


def lane_task(method: str, indices: list[int], pmu_path: Path, reports: int,
              folder: Path, lane: int, runtime: Path, files: dict[str, str]):
    import psutil
    process = psutil.Process()
    if lane not in process.cpu_affinity():
        raise RuntimeError(f"fixed CPU lane {lane} is unavailable")
    process.cpu_affinity([lane])
    shared.verify_frozen_files(files)
    for index in indices:
        predict_one(method, index, pmu_path, reports,
                    folder / f"{index:04d}.json", lane, runtime)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--held", type=Path, default=HELD)
    parser.add_argument("--fit", type=Path, default=FIT)
    parser.add_argument("--freeze", type=Path, default=None)
    parser.add_argument("--panel-receipt", type=Path, default=RECEIPT)
    parser.add_argument("--output", type=Path, default=REPLAY)
    parser.add_argument("--evidence", type=Path, default=EVIDENCE)
    parser.add_argument("--reports", type=int, default=None, help="diagnostic prefix; default uses all reports")
    parser.add_argument("--rows", default="all", help="diagnostic indices; default uses all records")
    args = parser.parse_args()
    args.held, args.fit = args.held.resolve(), args.fit.resolve()
    args.output, args.evidence = args.output.resolve(), args.evidence.resolve()
    freeze_path = args.freeze.resolve() if args.freeze else args.fit / "freeze.json"
    if args.output.exists() or args.evidence.exists():
        raise FileExistsError("preserving earlier recovery-return replay/evidence")

    runtime = ROOT / "output/reproducibility/runtime"
    freeze, panel = shared.verify_freeze(freeze_path, args.held, args.panel_receipt.resolve())
    files = {str(k).replace("\\", "/"): v for k, v in freeze["files"].items()}
    required = {"models/recovery_return.py", "cli/recovery_return_replay.py",
                "scripts/verify_recovery_return.py", "output/recovery_return/fit/policy.json"}
    if not required.issubset(files):
        raise ValueError(f"recovery-return freeze omits required paths: {sorted(required-set(files))}")
    data = np.load(args.held / "pmu.npy", mmap_mode="r", allow_pickle=False)
    reports = data.shape[1] if args.reports is None else int(args.reports)
    if not 24 <= reports <= data.shape[1]:
        raise ValueError("reports must include startup and remain within the held record")
    rows = list(range(len(data))) if args.rows == "all" else [int(x) for x in args.rows.split(",")]
    if not rows or len(rows) != len(set(rows)) or any(i < 0 or i >= len(data) for i in rows):
        raise ValueError("selected held indices must be distinct and valid")
    import psutil
    available = set(psutil.Process().cpu_affinity())
    if not set(shared.LANES).issubset(available):
        raise RuntimeError(f"fixed CPU lanes {shared.LANES} unavailable: {sorted(available)}")

    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / "passes").mkdir()
    manifest = {"study": "recovery_return_held", "methods": ["prior", "candidate"],
        "model_mapping": {"prior": "models.switch_pair.build()",
                          "candidate": "models.recovery_return.build()"},
        "sequential_passes": True, "held_panel": str(args.held),
        "panel_receipt": panel, "freeze_path": freeze_path.relative_to(ROOT).as_posix(),
        "freeze_sha256": shared.sha(freeze_path), "frozen_file_count": len(files),
        "reports": reports, "full_record_reports": data.shape[1], "rate_hz": 30,
        "deadline_seconds": 1.5, "delivery": "FIFO one report per call",
        "startup_convention": "native causal prefix, construction outside call clock, first report at t=0",
        "fixed_cpu_lanes": list(shared.LANES), "rows": rows,
        "diagnostic_subset": len(rows) != len(data) or reports != data.shape[1],
        "truth_blind_prediction": True, "started_utc": datetime.now(timezone.utc).isoformat()}
    shared.write_new(args.output / "manifest.json", manifest)
    all_ledgers, timings = {}, {}
    for method in shared.METHODS:
        shared.verify_frozen_files(files)
        folder = args.output / "passes" / method
        folder.mkdir()
        by_lane = {lane: [record for pos, record in enumerate(rows) if pos % 4 == slot]
                   for slot, lane in enumerate(shared.LANES)}
        pass_started = time.perf_counter()
        host_path = args.output / "logs" / f"host_{method}.jsonl"
        stop = threading.Event()
        sampler = threading.Thread(target=shared.host_load_sampler, args=(host_path, stop), daemon=True)
        sampler.start()
        try:
            with ProcessPoolExecutor(max_workers=4,
                    mp_context=multiprocessing.get_context("spawn")) as pool:
                futures = [pool.submit(lane_task, method, indices, args.held / "pmu.npy",
                    reports, folder, lane, runtime, files)
                    for lane, indices in by_lane.items() if indices]
                for future in futures:
                    future.result()
        finally:
            stop.set()
            sampler.join()
        pass_seconds = time.perf_counter() - pass_started
        row_files = sorted(folder.glob("[0-9][0-9][0-9][0-9].json"))
        hashes = {path.name: shared.sha(path) for path in row_files}
        if len(hashes) != len(rows):
            raise RuntimeError(f"{method} pass has missing rows")
        shared.verify_frozen_files(files)
        seal = {"method": method, "rows_sha256": hashes, "frozen_files_verified": True,
                "pmu_sha256": panel["pmu_sha256"], "truth_design_sha256": panel["design_sha256"],
                "eligible_for_blind_claim": False}
        shared.write_new(folder / "prediction_seal.json", seal)
        log_dir = args.output / "logs"
        log_dir.mkdir(exist_ok=True)
        with (log_dir / f"{method}.jsonl").open("x", encoding="utf-8") as stream:
            for path in row_files:
                row = json.loads(path.read_text(encoding="utf-8"))
                stream.write(json.dumps({k: row.get(k) for k in
                    ("record", "lane", "pid", "status", "started_utc", "finished_utc",
                     "worker_wall_seconds", "compute_seconds", "max_backlog_reports", "failure")}) + "\n")
        all_ledgers[method] = [json.loads((folder / f"{i:04d}.json").read_text(encoding="utf-8")) for i in rows]
        host = [json.loads(line) for line in host_path.read_text(encoding="utf-8").splitlines()]
        timings[method] = {"pass_wall_seconds": pass_seconds,
            "complete_records": sum(x["status"] == "complete" for x in all_ledgers[method]),
            "failed_records": sum(x["status"] != "complete" for x in all_ledgers[method]),
            "sum_compute_seconds": sum(float(x.get("compute_seconds", 0.)) for x in all_ledgers[method]),
            "host_samples": len(host), "mean_system_cpu_percent": float(np.mean([x["system_cpu_percent"] for x in host])) if host else None,
            "max_system_cpu_percent": max((x["system_cpu_percent"] for x in host), default=None),
            "minimum_available_memory_bytes": min((x["available_memory_bytes"] for x in host), default=None),
            "host_load_log": f"output/recovery_return/replay/logs/host_{method}.jsonl"}

    shared.verify_frozen_files(files)
    for method in shared.METHODS:
        folder = args.output / "passes" / method
        seal = json.loads((folder / "prediction_seal.json").read_text(encoding="utf-8"))
        if any(shared.sha(folder / name) != digest for name, digest in seal["rows_sha256"].items()):
            raise RuntimeError(f"prediction ledger seal failed: {method}")
    if shared.sha(args.held / "pmu.npy") != panel["pmu_sha256"] or shared.sha(args.held / "design.json") != panel["design_sha256"]:
        raise RuntimeError("held input changed before label scoring")
    label_seal = {"design_sha256": panel["design_sha256"],
        "prediction_seals": {m: shared.sha(args.output / "passes" / m / "prediction_seal.json") for m in shared.METHODS},
        "opened_after_both_prediction_seals": True}
    shared.write_new(args.output / "label_seal.json", label_seal)
    from reproducibility import bootstrap
    bootstrap.activate(runtime)
    raw_design = json.loads((args.held / "design.json").read_text(encoding="utf-8"))
    design = [dict(row, block=int(row.get("global_block_index", row.get("block", -1)))) for row in raw_design]
    if len(design) != len(data) or any(row["block"] < 0 for row in design):
        raise ValueError("held design rows or block ids are inconsistent")
    comparison = shared.compare_records([design[i] for i in rows], all_ledgers)
    failures = {m: [{"record": x["record"], "failure": x.get("failure"),
        "started_utc": x.get("started_utc"), "finished_utc": x.get("finished_utc")}
        for x in all_ledgers[m] if x["status"] != "complete"] for m in shared.METHODS}
    result = {"schema": 1, "study": "recovery_return_held", "development_or_held_validation": True,
        "eligible_for_blind_claim": False, "manifest": manifest, "pass_timing": timings,
        "paired_comparison": comparison, "failures": failures,
        "all_predictions_sealed_before_truth": True,
        "auditable_logs": {m: f"output/recovery_return/replay/logs/{m}.jsonl" for m in shared.METHODS},
        "finished_utc": datetime.now(timezone.utc).isoformat()}
    shared.write_new(args.output / "comparison.json", shared.clean(result))
    args.evidence.parent.mkdir(parents=True, exist_ok=True)
    shared.write_new(args.evidence, shared.clean(result))
    if shared.sha(args.held / "pmu.npy") != panel["pmu_sha256"] or shared.sha(args.held / "design.json") != panel["design_sha256"]:
        raise RuntimeError("held data changed during scoring")
    shared.verify_frozen_files(files)
    print(json.dumps({"pass_timing": timings, "paired_counts": comparison["paired_counts"],
                      "extra_count_differences": comparison["extra_count_differences"],
                      "failures": {m: len(failures[m]) for m in shared.METHODS}}, sort_keys=True))


if __name__ == "__main__":
    main()
