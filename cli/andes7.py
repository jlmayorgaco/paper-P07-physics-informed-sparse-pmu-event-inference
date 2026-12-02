"""Run the prospective seven-class IEEE-39 comparison."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import secrets
import sys
import tempfile
import time

for option in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[option] = "1"

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from reproducibility import bootstrap

METHODS = ("physics", "trees", "cnnf")
WEIGHTS = ROOT / "models/weights/andes7"
PROTOCOL = ROOT / "reproducibility/andes7_protocol.json"
N_RECORDS = 555


def digest(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf8"))


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def save(path, value):
    """Publish an immutable JSON atomically; a retry must match existing data."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if load(path) != value:
            raise FileExistsError(f"Existing artifact differs: {path}")
        return
    data = json.dumps(value, indent=2, sort_keys=True, allow_nan=False).encode() + b"\n"
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".partial", delete=False) as f:
        f.write(data)
        tmp = Path(f.name)
    try:
        try:
            os.link(tmp, path)
        except FileExistsError:
            if load(path) != value:
                raise
    finally:
        tmp.unlink(missing_ok=True)


def digests(base, paths):
    return {p.relative_to(base).as_posix(): digest(p) for p in sorted(paths)}


def runtime_files(runtime):
    release_manifest = load(runtime / "runtime_manifest.json")
    receipt = load(runtime / "runtime_install.json")
    manifest_hash = hashlib.sha256(json.dumps(release_manifest, sort_keys=True).encode()).hexdigest()
    if receipt["archive_sha256"] != bootstrap.ARCHIVE_SHA256 or receipt["runtime_manifest_sha256"] != manifest_hash:
        raise ValueError("Installed runtime is inconsistent with the pinned archive")
    entries = release_manifest["files"]
    for relative, expected in entries.items():
        if digest(runtime / relative) != expected:
            raise ValueError(f"Installed runtime does not match its release: {relative}")
    return [runtime / name for name in (*entries, "runtime_manifest.json")]


def manifest(runtime, run, weights):
    import andes
    project_files = [Path(__file__).resolve(), PROTOCOL, ROOT / "simulators/blind_panel.py",
                     ROOT / "simulators/__init__.py", ROOT / "reproducibility/bootstrap.py",
                     ROOT / "data/prepare_development.py"]
    mirror = ROOT / "reproducibility/physics_sources.json"
    project_files.append(mirror)
    for public, entry in load(mirror).items():
        if digest(ROOT / public) != entry["sha256"] or digest(runtime / entry["runtime_path"]) != entry["sha256"]:
            raise ValueError(f"Public source differs from frozen runtime: {public}")
        project_files.append(ROOT / public)
    project_files.extend((ROOT / "models").glob("*.py"))
    dev = run / "development"
    dev_files = [dev / name / file for name in ("train", "cal") for file in ("pmu.npy", "design.json")]
    dev_files.append(dev / "provenance.json")
    return {
        "project_sha256": digests(ROOT, project_files),
        "weights_sha256": digests(weights, [p for p in weights.iterdir() if p.is_file()]),
        "runtime_sha256": digests(runtime, runtime_files(runtime)),
        "development_sha256": digests(dev, dev_files),
        "case_sha256": digest(andes.get_case("ieee39/ieee39_full.xlsx")),
        "software": {k: importlib.metadata.version(k) for k in
                     ("andes", "numpy", "scipy", "torch", "scikit-learn", "psutil")},
        "python": platform.python_version(),
    }


def freeze(runtime, run, weights):
    if (run / "draw.json").exists() or (run / "blind").exists():
        raise FileExistsError("Freeze must precede the draw")
    material = manifest(runtime, run, weights)
    fitted = load(weights / "manifest.json")
    for name, checksum in fitted["artifacts"].items():
        if material["weights_sha256"].get(name) != checksum:
            raise ValueError(f"Trained artifact differs from its fitting record: {name}")
    for split in ("train", "cal"):
        for basename in ("pmu", "design"):
            suffix = "npy" if basename == "pmu" else "json"
            if fitted[f"{split}_{basename}_sha256"] != material["development_sha256"][f"{split}/{basename}.{suffix}"]:
                raise ValueError(f"Fitting manifest refers to different {split} {basename} data")
    if fitted["source_sha256"] != material["project_sha256"]["models/andes_controls.py"]:
        raise ValueError("Control implementation differs from its training manifest")
    train, cal = [load(run / "development" / name / "design.json") for name in ("train", "cal")]
    if {r["parent"] for r in train} & {r["parent"] for r in cal}:
        raise ValueError("An augmented parent crosses the fit/calibration boundary")
    save(run / "freeze.json", {"closure_sha256": hashlib.sha256(canonical(material)).hexdigest(),
                               "material": material})


def closure(runtime, run, weights):
    frozen = load(run / "freeze.json")
    if manifest(runtime, run, weights) != frozen["material"]:
        raise ValueError("Model, training data, software or protocol differs from the freeze")
    if hashlib.sha256(canonical(frozen["material"])).hexdigest() != frozen["closure_sha256"]:
        raise ValueError("Invalid freeze digest")
    return frozen["closure_sha256"]


def issue_draw(run, identity):
    path = run / "draw.json"
    if not path.exists():
        save(path, {"closure_sha256": identity, "seed": secrets.randbits(32),
                    "utc": datetime.now(timezone.utc).isoformat()})
    draw = load(path)
    if draw["closure_sha256"] != identity:
        raise ValueError("Draw belongs to a different freeze")
    return int(draw["seed"])


def generate(runtime, run, weights):
    from simulators.blind_panel import generate as simulate
    identity = closure(runtime, run, weights)
    seed = issue_draw(run, identity)
    return simulate(runtime, run / "blind", seed, identity, load(PROTOCOL)["solver_workers"])


def panel_identity(run, identity):
    seal = load(run / "blind/data_seal.json")
    shape_ok = (seal["records"], seal["event_slots"], seal["quiet"], seal["blocks"]) == (555, 510, 165, 30)
    if not shape_ok or seal["closure_sha256"] != identity or seal["seed"] != load(run / "draw.json")["seed"]:
        raise ValueError("Invalid blind panel contract")
    if digest(run / "blind/pmu.npy") != seal["sha256"]["pmu.npy"]:
        raise ValueError("Input measurements failed checksum")
    return {"closure_sha256": identity, "panel_sha256": seal["sha256"]["pmu.npy"],
            "data_seal_sha256": digest(run / "blind/data_seal.json"),
            "draw_sha256": digest(run / "draw.json")}


def build_reader(name, weights):
    if name == "physics":
        from bayes_v3.model import build
        return build()
    from models.andes_controls import build
    return build(name, weights)


def clear_record_caches():
    module = sys.modules.get("succ7_late_torque")
    if module is not None:
        getattr(module, "_DECISIONS", {}).clear()
        model = getattr(module, "model", None)
        if hasattr(model, "cache_clear"):
            model.cache_clear()


def replay_shard(task):
    import numpy as np
    import psutil
    runtime, run, method, core, ids, identity, weights = task
    if core not in psutil.Process().cpu_affinity():
        raise ValueError(f"Required logical CPU {core} unavailable")
    psutil.Process().cpu_affinity([core])
    bootstrap.activate(runtime)
    from fast7_trial_replay import replay_one

    # The reader receives only an isolated PMU prefix. The clock has no event labels.
    x = np.load(run / "blind/pmu.npy", allow_pickle=False, mmap_mode="r")
    for i in ids:
        out = run / "predictions" / method / f"{i:04}.json"
        if out.exists():
            existing = load(out)
            check_row(existing, identity, i)
            continue
        clear_record_caches()
        t = time.perf_counter()
        reader = build_reader(method, weights)
        startup = time.perf_counter() - t
        trial = replay_one(reader, x[i], [], i, rate_hz=30)
        alarms = [{k: v for k, v in alarm.items()
                   if k not in ("truth_onset_posthoc", "wall_latency_from_truth_onset_seconds")}
                  for alarm in trial["alarms"]]
        row = {"identity": identity, "record": i, "core": core, "startup_s": startup,
               "elapsed_s": trial["wall_seconds"], "max_backlog_reports": trial["max_backlog_reports"],
               "calls": len(trial["calls"]), "compute_s": sum(c["runtime_seconds"] for c in trial["calls"]),
               "alarms": alarms}
        row["sha256"] = hashlib.sha256(canonical(row)).hexdigest()
        save(out, row)
        del reader


def check_row(row, identity, i):
    if row["identity"] != identity or row["record"] != i:
        raise ValueError("Prediction identity changed")
    content = {k: v for k, v in row.items() if k != "sha256"}
    if row["sha256"] != hashlib.sha256(canonical(content)).hexdigest():
        raise ValueError(f"Corrupt prediction record {i}")


def ledger_hashes(run, method, identity):
    files = {}
    for i in range(N_RECORDS):
        file = run / "predictions" / method / f"{i:04}.json"
        check_row(load(file), identity, i)
        files[file.name] = digest(file)
    return files


def replay(runtime, run, method, weights):
    identity = {**panel_identity(run, closure(runtime, run, weights)), "method": method}
    cpus = load(PROTOCOL)["reader_logical_cpus"]
    tasks = [(runtime, run, method, core, list(range(j, N_RECORDS, len(cpus))), identity, weights)
             for j, core in enumerate(cpus)]
    with ProcessPoolExecutor(max_workers=len(cpus)) as executor:
        list(executor.map(replay_shard, tasks))
    files = ledger_hashes(run, method, identity)
    save(run / "predictions" / method / "seal.json", {"identity": identity, "files": files})


def score(runtime, run, weights):
    import numpy as np
    from bayes_v3.release import _score_reader
    common = panel_identity(run, closure(runtime, run, weights))
    for name in METHODS:
        identity = {**common, "method": name}
        files = ledger_hashes(run, name, identity)
        if load(run / "predictions" / name / "seal.json") != {"identity": identity, "files": files}:
            raise ValueError(f"Missing or invalid sealed predictions for {name}")
    # First evaluation access to truth is after every prediction seal has passed.
    labels = run / "blind/design.json"
    if digest(labels) != load(run / "blind/data_seal.json")["sha256"]["design.json"]:
        raise ValueError("Ground truth failed checksum")
    design = load(labels)
    rng = np.random.default_rng(380523)
    blocks = rng.integers(0, 30, size=(12000, 30))
    report, draws = {}, {}
    for name in METHODS:
        records = [{"record": i, "replay": {"alarms": load(
            run / "predictions" / name / f"{i:04}.json")["alarms"]}} for i in range(N_RECORDS)]
        result = _score_reader(design, records, rate_hz=30, deadline_s=1.5, block_count=30)
        save(run / "scores" / f"{name}_ledger.json", result.pop("compact_ledger"))
        conf = result.pop("block_confusion")[blocks].sum(axis=1)
        counts = result.pop("block_counts")[blocks].sum(axis=1)
        denominator = conf[:, 1:, :].sum(axis=2) + conf[:, :, 1:].sum(axis=1)
        f1 = (2 * conf.diagonal(axis1=1, axis2=2)[:, 1:] / np.maximum(1, denominator)).mean(axis=1)
        samples = counts[:, 1:4] / counts[:, :1]
        draws[name] = dict(detection=samples[:, 0], family=samples[:, 1], joint=samples[:, 2],
                           macro_f1=f1, extras=counts[:, 4])
        result["ci95_by_block"] = {k: np.quantile(v, [.025, .975]).tolist() for k,v in draws[name].items()}
        metrics = result["point_metrics"]
        result["passes"] = (all(metrics[k] >= .96 for k in ("detection", "family", "joint", "macro_f1"))
                            and metrics["extras"] <= 7)
        report[name] = result
    differences = {}
    for other in ("trees", "cnnf"):
        differences[other] = {key: {"estimate": report["physics"]["point_metrics"][key]
                                           - report[other]["point_metrics"][key],
                                      "ci95": np.quantile(v - draws[other][key], [.025, .975]).tolist()}
                              for key, v in draws["physics"].items()}
    save(run / "scores/results.json", {**common, "readers": report, "physics_minus_comparator": differences})
    return {k: v["point_metrics"] for k,v in report.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("setup", "prepare", "train", "freeze", "generate", "replay", "score", "run"))
    parser.add_argument("--runtime", type=Path, default=bootstrap.DEFAULT_RUNTIME)
    parser.add_argument("--runtime-archive", type=Path, help="optional local release asset for setup")
    parser.add_argument("--run-dir", type=Path, default=ROOT / "output/andes7_comparison")
    parser.add_argument("--weights", type=Path, help="default: published weights, or run-dir/refit for train")
    parser.add_argument("--method", choices=METHODS, help="reader to run for the replay stage")
    args = parser.parse_args()
    if args.stage == "replay" and not args.method:
        parser.error("replay requires --method")
    if args.stage == "setup":
        print(bootstrap.materialize(args.runtime_archive, args.runtime))
        return
    runtime = bootstrap.activate(args.runtime)
    run = args.run_dir.resolve()
    weights = (args.weights or (run / "refit" if args.stage == "train" else WEIGHTS)).resolve()
    if args.stage in ("prepare", "train") and (run / "freeze.json").exists():
        parser.error("Use a new run directory for development after a freeze")
    if args.stage == "prepare":
        from data.prepare_development import prepare_packaged
        prepare_packaged(run / "development", runtime)
    if args.stage == "train":
        from models.andes_controls import train
        if weights.exists() and any(weights.iterdir()):
            parser.error("Choose a new empty --weights directory for retraining")
        train(run / "development/train", run / "development/cal", weights)
    if args.stage == "freeze":
        freeze(runtime, run, weights)
    if args.stage in ("generate", "run"):
        generate(runtime, run, weights)
    if args.stage == "replay":
        replay(runtime, run, args.method, weights)
    if args.stage == "run":
        for name in METHODS:
            replay(runtime, run, name, weights)
    if args.stage in ("score", "run"):
        print(json.dumps(score(runtime, run, weights), indent=2))


if __name__ == "__main__":
    main()
