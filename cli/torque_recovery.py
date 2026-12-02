"""Prepare and evaluate the paired conditional-torque recovery study."""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import datetime, timezone
import gc
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import secrets
import sys
import time

for _key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[_key] = "1"

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from reproducibility import bootstrap
from cli import andes7 as common

METHODS = ("current", "candidate")
PROTOCOL = ROOT / "reproducibility/torque_recovery_protocol.json"
WEIGHTS = ROOT / "models/weights/conditional_torque.npz"
RUN = ROOT / "output/torque_recovery"
N_RECORDS = 555


def _manifest(runtime: Path, run: Path) -> dict:
    import andes

    weight_files = [WEIGHTS]
    if not WEIGHTS.is_file():
        raise FileNotFoundError(f"Candidate parameters are required: {WEIGHTS}")
    files = [Path(__file__).resolve(), Path(common.__file__).resolve(), PROTOCOL,
             ROOT / "models/__init__.py", ROOT / "simulators/blind_panel.py",
             ROOT / "simulators/__init__.py", ROOT / "reproducibility/bootstrap.py",
             ROOT / "reproducibility/physics_sources.json", ROOT / "data/prepare_development.py",
             ROOT / "models/conditional_torque.py", ROOT / "models/fit_conditional_torque.py",
             ROOT / "reproducibility/calibrate_torque.py"]
    mirror = common.load(ROOT / "reproducibility/physics_sources.json")
    for public, entry in mirror.items():
        if common.digest(ROOT / public) != entry["sha256"] or common.digest(runtime / entry["runtime_path"]) != entry["sha256"]:
            raise ValueError(f"Public source differs from authenticated runtime: {public}")
        files.append(ROOT / public)
    dev = run / "development"
    dev_files = [dev / split / name for split in ("train", "cal")
                 for name in ("pmu.npy", "design.json")]
    dev_files.append(dev / "provenance.json")
    return {
        "project_sha256": common.digests(ROOT, files),
        "weights_sha256": {WEIGHTS.name: common.digest(WEIGHTS)},
        "runtime_sha256": common.digests(runtime, common.runtime_files(runtime)),
        "development_sha256": common.digests(dev, dev_files),
        "case_sha256": common.digest(andes.get_case("ieee39/ieee39_full.xlsx")),
        "software": {name: importlib.metadata.version(name) for name in
                     ("andes", "numpy", "scipy", "torch", "scikit-learn", "psutil")},
        "python": platform.python_version(),
    }


def prepare(runtime: Path, run: Path) -> None:
    if (run / "freeze.json").exists() or (run / "draw.json").exists():
        raise FileExistsError("Use a fresh run directory before freeze")
    from data.prepare_development import prepare_packaged
    prepare_packaged(run / "development", runtime)


def freeze(runtime: Path, run: Path) -> str:
    if (run / "draw.json").exists() or (run / "blind").exists():
        raise FileExistsError("Freeze must precede the evaluation draw")
    material = _manifest(runtime, run)
    development = material["development_sha256"]
    for split in ("train", "cal"):
        for name, suffix in (("pmu", "npy"), ("design", "json")):
            if not (run / "development" / split / f"{name}.{suffix}").is_file():
                raise FileNotFoundError(f"Missing {split} {name} development artifact")
    # Guard against augmented siblings crossing the operating-point split.
    train, cal = [common.load(run / "development" / split / "design.json") for split in ("train", "cal")]
    if {row["parent"] for row in train} & {row["parent"] for row in cal}:
        raise ValueError("A development parent crosses the train/calibration boundary")
    closure = hashlib.sha256(common.canonical(material)).hexdigest()
    common.save(run / "freeze.json", {"closure_sha256": closure, "material": material})
    return closure


def _closure(runtime: Path, run: Path) -> str:
    frozen = common.load(run / "freeze.json")
    material = _manifest(runtime, run)
    if material != frozen["material"]:
        raise ValueError("Source, parameters, runtime or development data differ from freeze")
    closure = hashlib.sha256(common.canonical(material)).hexdigest()
    if closure != frozen["closure_sha256"]:
        raise ValueError("Invalid freeze digest")
    return closure


def generate(runtime: Path, run: Path) -> None:
    from simulators.blind_panel import generate as simulate
    closure = _closure(runtime, run)
    seed = common.issue_draw(run, closure)
    simulate(runtime, run / "blind", seed, closure, common.load(PROTOCOL)["solver_workers"])


def _reader(name: str):
    if name == "current":
        from bayes_v3.model import build
        return build()
    if name == "candidate":
        from models.conditional_torque import build
        return build()
    raise ValueError(f"Unknown reader: {name}")


def _replay_one(task: tuple) -> None:
    runtime, run, method, core, record, identity = task
    import numpy as np
    import psutil

    process = psutil.Process()
    if core not in process.cpu_affinity():
        raise ValueError(f"Required logical CPU {core} is unavailable")
    process.cpu_affinity([core])
    bootstrap.activate(runtime)
    from fast7_trial_replay import replay_one

    output = run / "predictions" / method / f"{record:04}.json"
    if output.exists():
        common.check_row(common.load(output), identity, record)
        return
    common.clear_record_caches()
    samples = np.load(run / "blind/pmu.npy", mmap_mode="r", allow_pickle=False)
    started = time.perf_counter()
    reader = _reader(method)
    startup = time.perf_counter() - started
    # Truth is intentionally absent. replay_one supplies only an owned live prefix.
    trial = replay_one(reader, samples[record], [], record, rate_hz=30)
    alarms = [{key: value for key, value in alarm.items()
               if key not in ("truth_onset_posthoc", "wall_latency_from_truth_onset_seconds")}
              for alarm in trial["alarms"]]
    row = {"identity": identity, "record": record, "core": core, "startup_s": startup,
           "elapsed_s": trial["wall_seconds"], "max_backlog_reports": trial["max_backlog_reports"],
           "calls": len(trial["calls"]),
           "compute_s": sum(call["runtime_seconds"] for call in trial["calls"]), "alarms": alarms}
    row["sha256"] = hashlib.sha256(common.canonical(row)).hexdigest()
    common.save(output, row)
    del reader, samples
    common.clear_record_caches()
    gc.collect()


def _replay_lane(task: tuple) -> None:
    runtime, run, method, core, records, identity = task
    # One record per task; the worker process is replaced after every two records.
    with ProcessPoolExecutor(max_workers=1, max_tasks_per_child=2) as pool:
        for record in records:
            pool.submit(_replay_one, (runtime, run, method, core, record, identity)).result()


def replay(runtime: Path, run: Path, method: str) -> None:
    closure = _closure(runtime, run)
    common_identity = common.panel_identity(run, closure)
    identity = {**common_identity, "method": method}
    cpus = common.load(PROTOCOL)["reader_logical_cpus"]
    jobs = [(runtime, run, method, cpu, list(range(lane, N_RECORDS, len(cpus))), identity)
            for lane, cpu in enumerate(cpus)]
    with ThreadPoolExecutor(max_workers=len(cpus)) as pool:
        list(pool.map(_replay_lane, jobs))
    files = common.ledger_hashes(run, method, identity)
    common.save(run / "predictions" / method / "seal.json", {"identity": identity, "files": files})


def score(runtime: Path, run: Path) -> dict:
    import numpy as np

    closure = _closure(runtime, run)
    common_identity = common.panel_identity(run, closure)
    for method in METHODS:
        identity = {**common_identity, "method": method}
        files = common.ledger_hashes(run, method, identity)
        if common.load(run / "predictions" / method / "seal.json") != {"identity": identity, "files": files}:
            raise ValueError(f"Missing or invalid sealed predictions for {method}")

    # Label data is first opened after both complete prediction seals validate.
    labels_path = run / "blind/design.json"
    seal = common.load(run / "blind/data_seal.json")
    if common.digest(labels_path) != seal["sha256"]["design.json"]:
        raise ValueError("Ground truth failed checksum")
    design = common.load(labels_path)
    from bayes_v3.release import _score_reader

    rng = np.random.default_rng(380523)
    draws = rng.integers(0, 30, size=(12000, 30))
    reports, boot = {}, {}
    for method in METHODS:
        records = [{"record": index, "replay": {"alarms": common.load(
            run / "predictions" / method / f"{index:04}.json")["alarms"]}} for index in range(N_RECORDS)]
        result = _score_reader(design, records, rate_hz=30, deadline_s=1.5, block_count=30)
        common.save(run / "scores" / f"{method}_ledger.json", result.pop("compact_ledger"))
        confusion = result.pop("block_confusion")[draws].sum(axis=1)
        counts = result.pop("block_counts")[draws].sum(axis=1)
        denominator = confusion[:, 1:, :].sum(axis=2) + confusion[:, :, 1:].sum(axis=1)
        macro_f1 = (2 * confusion.diagonal(axis1=1, axis2=2)[:, 1:] /
                    np.maximum(1, denominator)).mean(axis=1)
        samples = counts[:, 1:4] / counts[:, :1]
        boot[method] = {"detection": samples[:, 0], "family": samples[:, 1],
                        "joint": samples[:, 2], "macro_f1": macro_f1, "extras": counts[:, 4]}
        result["ci95_by_block"] = {key: np.quantile(values, [.025, .975]).tolist()
                                   for key, values in boot[method].items()}
        metrics = result["point_metrics"]
        result["passes"] = (all(metrics[key] >= .96 for key in ("detection", "family", "joint", "macro_f1"))
                            and metrics["extras"] <= 7)
        reports[method] = result
    paired = {key: {"estimate_candidate_minus_current":
                    reports["candidate"]["point_metrics"][key] - reports["current"]["point_metrics"][key],
                    "ci95": np.quantile(boot["candidate"][key] - boot["current"][key], [.025, .975]).tolist()}
              for key in boot["candidate"]}
    output = {**common_identity, "bootstrap": {"unit": "operating block", "replicates": 12000,
                                                "seed": 380523, "paired": True},
              "readers": reports, "candidate_minus_current": paired}
    common.save(run / "scores/results.json", output)
    return {method: report["point_metrics"] for method, report in reports.items()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("prepare", "freeze", "generate", "replay", "score", "run"))
    parser.add_argument("--runtime", type=Path, default=bootstrap.DEFAULT_RUNTIME)
    parser.add_argument("--run-dir", type=Path, default=RUN)
    parser.add_argument("--method", choices=METHODS)
    args = parser.parse_args()
    if args.stage == "replay" and not args.method:
        parser.error("replay requires --method current|candidate")
    if args.stage == "prepare" and args.run_dir.exists() and any(args.run_dir.iterdir()):
        parser.error("prepare requires an empty run directory")
    runtime = bootstrap.activate(args.runtime)
    run = args.run_dir.resolve()
    if args.stage == "prepare":
        prepare(runtime, run)
    elif args.stage == "freeze":
        print(freeze(runtime, run))
    elif args.stage == "generate":
        generate(runtime, run)
    elif args.stage == "replay":
        replay(runtime, run, args.method)
    elif args.stage == "score":
        print(json.dumps(score(runtime, run), indent=2))
    else:
        generate(runtime, run)
        for method in METHODS:
            replay(runtime, run, method)
        print(json.dumps(score(runtime, run), indent=2))


if __name__ == "__main__":
    main()
