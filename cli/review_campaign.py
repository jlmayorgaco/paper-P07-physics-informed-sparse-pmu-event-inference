"""Develop, freeze and evaluate the review-revision readers on new ANDES data.

Development may be inspected. Evaluation seeds are issued only after freezing;
all prediction ledgers must be sealed before the scoring stage opens labels.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import multiprocessing
import os
from pathlib import Path
import secrets
import sys
import time

for _variable in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[_variable] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from reproducibility import bootstrap

RUN = ROOT / "output/review_campaign_20261203"
METHODS = ("published", "joint", "trees", "cnnf", "spectral", "joint-v1", "joint-v2", "joint-v3", "joint-final", "joint-policy")
PRIMARY_METHODS = ("published", "joint", "trees", "cnnf")
DEVELOPMENT_DATASETS = ("development_check", "development_balanced/cal")
JOINT_VARIANTS = {"joint-v1": "weights/joint_torque_v1_fixed.npz",
                  "joint-v2": "weights/joint_torque_v2.npz",
                  "joint-v3": "weights/joint_torque_v3.npz",
                  "joint-final": "weights/joint_torque_final.npz",
                  "joint-policy": "weights/joint_policy.npz"}
ELIGIBLE_VARIANTS = ("joint-final",)


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def save(path, value):
    """Immutable, atomic evidence file; refuse conflicting reruns."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if load(path) != value:
            raise FileExistsError(f"conflicting evidence: {path}")
        return
    tmp = path.with_name(path.name + f".{os.getpid()}.partial")
    try:
        tmp.write_bytes(json.dumps(value, indent=2, sort_keys=True, allow_nan=False).encode() + b"\n")
        os.link(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def material(run):
    if not ((run / "weights/fitting.json").is_file() or
            all((run / "weights" / name).is_file() for name in
                ("control_fitting.json", "joint_predictive_fit.json"))):
        raise ValueError("completed fitting and calibration receipt required before freezing")
    import numpy as np
    selection = load(run / "weights/joint_selection.json")
    selected_weights = run / JOINT_VARIANTS[selection["selected"]]
    if selection.get("weights_sha256") != sha(selected_weights):
        raise ValueError("selected weights disagree with the calibration receipt")
    if any(sha(run / path) != digest for path, digest in selection["data_provenance"].items()):
        raise ValueError("calibration inputs changed after policy selection")
    for path, digest in selection["source_provenance"]["files"].items():
        if not path.startswith("runtime/") and sha(ROOT / path) != digest:
            raise ValueError("model or calibration source changed after policy selection")
    with np.load(selected_weights, allow_pickle=False) as bundle:
        if not np.isfinite(float(bundle["threshold"])):
            raise ValueError("joint threshold has not been calibrated")
        for key, filename in (("train_pmu_sha256", "pmu.npy"), ("train_design_sha256", "design.json")):
            if str(bundle[key]) != sha(run / "development_balanced/train" / filename):
                raise ValueError("selected weights were fitted on different training inputs")
    paths = [Path(__file__).resolve(), ROOT / "cli/review_robustness.py", ROOT / "cli/calibrate_policy.py", ROOT / "simulators/review_campaign.py",
             ROOT / "data/complete_integrity.py", ROOT / "data/merge_development.py", ROOT / "reproducibility/bootstrap.py",
             ROOT / "reproducibility/review_campaign_protocol.json"]
    paths.extend(sorted((ROOT / "models").glob("*.py")))
    paths.extend(sorted((ROOT / "models/physics").glob("*.py")))
    source = {p.relative_to(ROOT).as_posix(): sha(p) for p in paths}
    weights = {p.relative_to(run).as_posix(): sha(p) for p in sorted((run / "weights").rglob("*")) if p.is_file()}
    data = {f"{split}/{name}": sha(run / split / name)
            for split in ("train", "cal", "train_pairs", "cal_pairs", "development_check")
            for name in ("pmu.npy", "design.json", "manifest.json")}
    data.update({f"development_balanced/{split}/{name}": sha(run / "development_balanced" / split / name)
                 for split in ("train", "cal") for name in ("pmu.npy", "design.json", "manifest.json")})
    if not weights:
        raise ValueError("fit all readers before freezing")
    runtime = Path(os.environ.get("P07_RUNTIME_ROOT", bootstrap.DEFAULT_RUNTIME))
    from cli.andes7 import runtime_files
    authenticated = {p.relative_to(runtime).as_posix(): sha(p) for p in runtime_files(runtime)}
    return {"source": source, "weights": weights, "development": data, "runtime": authenticated,
            "runtime_archive_sha256": bootstrap.ARCHIVE_SHA256,
            "software": {name: importlib.metadata.version(name) for name in
                         ("numpy", "scipy", "andes", "scikit-learn", "psutil", "torch")}}


def check_freeze(run):
    frozen = load(run / "freeze.json")
    actual = material(run)
    if actual != frozen["material"] or hashlib.sha256(canonical(actual)).hexdigest() != frozen["sha256"]:
        raise ValueError("sources, parameters or development data changed after the freeze")
    return frozen["sha256"]


def prepare(runtime, run, split, blocks, parents):
    from simulators.review_campaign import generate_campaign
    if (run / "freeze.json").exists():
        raise ValueError("development is immutable after freezing; use a new run directory")
    if split == "blind":
        raise ValueError("use generate, after freeze, for evaluation data")
    return generate_campaign(runtime, seed={"train": 8316201, "cal": 8316203, "development_check": 8316207}[split],
                             split=split, blocks=blocks, parents_per_block=parents,
                             output=run / split, layout="compact7" if split == "development_check" else "parents",
                             observer=None, workers=1)


def prepare_pairs(runtime, run, split):
    if split not in ("train", "cal") or (run / "freeze.json").exists():
        raise ValueError("paired development accepts only unfrozen train/cal splits")
    from simulators.review_campaign import generate_campaign
    return generate_campaign(runtime, seed=8316211 if split == "train" else 8316213,
              split=split, blocks=10 if split == "train" else 4,
              output=run / (split + "_pairs"), layout="compact7", observer=None, workers=1)


def fit_readers(run, part="all"):
    if (run / "freeze.json").exists():
        raise ValueError("cannot refit frozen models")
    from models.review_controls import train
    from models.joint_recovery import fit, calibrate
    destination = run / "weights"
    development = run / "development_balanced"
    if (destination / "fitting.json").exists():
        raise FileExistsError("fitting receipt exists; use a new run for another design")
    control_receipt = destination / "control_fitting.json"
    if part in ("controls", "all") and not control_receipt.exists():
        control = train(development / "train", development / "cal", destination)
        from models import andes_controls as adapted
        from models.review_controls import _event_threshold
        from unittest.mock import patch
        # The enlarged CNN control retains its documented features and causal
        # trigger. Select that trigger on CAL event F1 rather than forcing a
        # much smaller alarm budget than the physical reader achieved.
        def f1_threshold(probabilities, design, labels, thresholds=None):
            return _event_threshold(probabilities, design, labels)
        with patch.object(adapted, "_event_threshold", f1_threshold):
            adapted_cnn = adapted.train(development / "train", development / "cal", destination / "adapted_cnn")
        save(control_receipt, {"controls": control, "adapted_cnn": adapted_cnn,
              "trigger_selection": "CAL event F1 for both learned pipelines; no forced seven-extra budget",
              "train_design_sha256": sha(development / "train/design.json"),
              "cal_design_sha256": sha(development / "cal/design.json")})
    if part == "controls":
        return load(control_receipt)
    controls = load(control_receipt)
    if (controls["train_design_sha256"] != sha(development / "train/design.json") or
            controls["cal_design_sha256"] != sha(development / "cal/design.json")):
        raise ValueError("control fitting receipt belongs to different data")
    covariance = fit(development / "train", destination / "joint_torque.npz")
    calibration = calibrate(development / "cal", destination / "joint_torque.npz", destination / "joint_torque.npz")
    save(destination / "fitting.json", {"controls": controls,
                                      "joint_fit": covariance, "joint_calibration": calibration})


def freeze(run):
    if (run / "draw.json").exists() or (run / "blind").exists():
        raise ValueError("the freeze must precede evaluation seed and data")
    protocol = load(ROOT / "reproducibility/review_campaign_protocol.json")
    frozen = material(run)
    save(run / "freeze.json", {"material": frozen, "sha256": hashlib.sha256(canonical(frozen)).hexdigest(),
                               "utc": datetime.now(timezone.utc).isoformat(), "protocol": protocol})


def fit_candidate(run):
    """Fit the final covariance and amplitude priors; policy calibration is separate."""
    if (run / "freeze.json").exists():
        raise ValueError("no fitting after freezing")
    from models.joint_recovery import fit
    destination = run / "weights/joint_predictive_fit.npz"
    receipt = run / "weights/joint_predictive_fit.json"
    paths = [Path(__file__).resolve(), *sorted((ROOT / "models").glob("*.py"))]
    before = {p.relative_to(ROOT).as_posix(): sha(p) for p in paths}
    if destination.exists() or receipt.exists():
        if receipt.is_file():
            result = load(receipt)
            if result["implementation"] == before and sha(destination) == result["fit"]["sha256"]:
                return result
        raise FileExistsError("existing fit preserved; use a new study directory for another design")
    result = fit(run / "development_balanced/train", destination,
                 covariance_kind="physical_cluster", include_current_phase39=True,
                 changepoint_decoder=True)
    after = {p.relative_to(ROOT).as_posix(): sha(p) for p in paths}
    if before != after:
        raise ValueError("source drift during fitting; output is ineligible and preserved")
    save(receipt, {"implementation": before, "fit": result})
    return result


def calibrate_variant(run, variant, workers):
    """Calibrate a documented development variant without replacing attempt 1."""
    if (run / "freeze.json").exists():
        raise ValueError("no calibration after freezing")
    from models.joint_recovery import fit, calibrate
    destination = run / JOINT_VARIANTS[variant]
    receipt = run / "weights" / (variant + "_calibration.json")
    if receipt.exists():
        result = load(receipt)
        if sha(destination) != result["calibration"]["sha256"]:
            raise ValueError("calibration output changed")
        return result
    if destination.exists():
        raise FileExistsError("incomplete calibration preserved; use a new variant path")
    development = run / "development_balanced"
    source_files = [ROOT / "cli/review_campaign.py", ROOT / "reproducibility/bootstrap.py",
                    *sorted((ROOT / "models").glob("*.py")), *sorted((ROOT / "models/physics").glob("*.py"))]
    def implementation():
        return {p.relative_to(ROOT).as_posix(): sha(p) for p in source_files}
    source_before = implementation()
    development_before = {f"{split}/{name}": sha(development / split / name)
                          for split in ("train", "cal") for name in ("pmu.npy", "design.json")}
    save(run / "weights" / (variant + "_start.json"), {"implementation": source_before,
         "development": development_before, "utc": datetime.now(timezone.utc).isoformat()})
    if variant == "joint-v1":
        source = run / "weights/joint_torque.npz"
        fitted = load(run / "weights/fitting.json")["joint_fit"]
    else:
        source = run / "weights" / (variant.replace("joint-", "joint_torque_") + "_fit.npz")
        fitted = fit(development / "train", source, covariance_kind="physical_cluster",
                     include_current_phase39=variant in ("joint-v3", "joint-final"))
    calibration = calibrate(development / "cal", destination, source, workers=workers)
    development_after = {f"{split}/{name}": sha(development / split / name)
                         for split in ("train", "cal") for name in ("pmu.npy", "design.json")}
    source_after = implementation()
    if source_before != source_after or development_before != development_after:
        save(run / "weights" / (variant + "_invalid.json"), {"reason": "implementation or development data changed during calibration",
             "before": source_before, "after": source_after, "calibration": calibration})
        raise ValueError("calibration invalid: source/data drift; output preserved and cannot be selected")
    result = {"variant": variant, "fit": fitted, "calibration": calibration,
              "source_sha256": sha(source), "implementation": source_before,
              "development": development_before, "implementation_sha256": sha(ROOT / "models/joint_recovery.py")}
    save(receipt, result)
    return result


def select_joint(run):
    if (run / "freeze.json").exists() or (run / "draw.json").exists():
        raise ValueError("candidate selection must precede freezing and the blind draw")
    if (run / "weights/joint_selection.json").exists():
        selection = load(run / "weights/joint_selection.json")
        if selection["selected"] == "joint-policy":
            return selection
    scores = {}
    for method in ELIGIBLE_VARIANTS:
        receipt_path = run / "weights" / (method + "_calibration.json")
        if not receipt_path.is_file() or (run / "weights" / (method + "_invalid.json")).exists():
            raise ValueError("only implementation-locked calibrations are eligible")
        receipt = load(receipt_path)
        if not receipt.get("implementation"):
            raise ValueError("only implementation-locked calibrations are eligible")
        if any(sha(ROOT / path) != digest for path, digest in receipt["implementation"].items()):
            raise ValueError("reader implementation changed after the locked calibration")
        path = run / "scores/development_balanced/cal/measurement" / ("results-" + method + ".json")
        result = load(path)
        if result["frozen"] or result["clock"] != "measurement":
            raise ValueError("selection accepts only development CAL measurement-clock results")
        scores[method] = result["readers"][method]["point_metrics"]
    selected = max(scores, key=lambda m: (scores[m]["macro_f1"], scores[m]["joint"], -scores[m]["extras"], m))
    result = {"selected": selected, "criterion": "CAL macro-F1, then exact diagnosis, fewer extras, deterministic name",
              "scores": scores, "weights_sha256": {m: sha(run / JOINT_VARIANTS[m]) for m in ELIGIBLE_VARIANTS},
              "selection_data": "development_balanced/cal", "test_results_used": False}
    save(run / "weights/joint_selection.json", result)
    return result


def generate(runtime, run, blocks):
    from simulators.review_campaign import generate_campaign
    identity = check_freeze(run)
    if not (run / "draw.json").exists():
        save(run / "draw.json", {"seed": secrets.randbits(32), "freeze": identity, "blocks": blocks,
                                  "utc": datetime.now(timezone.utc).isoformat()})
    draw = load(run / "draw.json")
    if draw["freeze"] != identity or draw["blocks"] != blocks:
        raise ValueError("evaluation draw/configuration differs")
    return generate_campaign(runtime, seed=draw["seed"], split="blind", blocks=blocks,
                             output=run / "blind", layout="compact7", observer=None, workers=1)


def build(method, run):
    if method == "published":
        from bayes_v3.model import build as factory
        return factory()
    if method == "joint" or method in JOINT_VARIANTS:
        from models.joint_observer import build as factory
        selected = load(run / "weights/joint_selection.json")["selected"] if method == "joint" else method
        return factory(run / JOINT_VARIANTS[selected])
    if method == "cnnf":
        from models.andes_controls import build as factory
        return factory("cnnf", run / "weights/adapted_cnn")
    from models.review_controls import build as factory
    return factory(run / "weights", kind=method)


def _replay_task(task):
    runtime, run, dataset, method, record_id, cpu, identity, clock = task
    import numpy as np
    import psutil
    psutil.Process().cpu_affinity([cpu])
    bootstrap.activate(runtime)
    x = np.load(run / dataset / "pmu.npy", allow_pickle=False, mmap_mode="r")
    loading = time.perf_counter()
    model = build(method, run)
    loading = time.perf_counter() - loading
    t0 = time.perf_counter()
    if clock == "elapsed":
        from fast7_trial_replay import replay_one
        trial = replay_one(model, x[record_id], [], record_id, rate_hz=30)
        alarms = trial["alarms"]
        compute = sum(c["runtime_seconds"] for c in trial["calls"])
        backlog = trial["max_backlog_reports"]
    else:
        # Development-only measurement clock. Never call this elapsed delivery.
        alarms = []
        for end in range(1, len(x[record_id]) + 1):
            alarms = model.predict(x[record_id, :end])
        for a in alarms:
            a["publish_call_end_seconds"] = int(a["published"]) / 30
        compute, backlog = time.perf_counter() - t0, None
    save(run / "predictions" / dataset / clock / method / f"{record_id:04d}.json",
         {"record": record_id, "identity": identity, "method": method, "clock": clock,
          "elapsed_seconds": time.perf_counter() - t0, "compute_seconds": compute,
          "max_backlog_reports": backlog, "cpu": cpu,
          "initialization_seconds_excluded": loading, "alarms": alarms})
    return record_id


def _replay_lane(tasks):
    # A lane owns one logical CPU throughout. Pool scheduling must not move a
    # faster stream onto a CPU still processing another lane's slower stream.
    ctx = multiprocessing.get_context("spawn")
    for start in range(0, len(tasks), 4):
        # Recreate the pool explicitly. Some Python 3.13 pool versions stall
        # when max_tasks_per_child retires a worker with map tasks queued.
        with ProcessPoolExecutor(max_workers=1, mp_context=ctx) as executor:
            for index in executor.map(_replay_task, tasks[start:start+4], chunksize=1):
                print(f"{tasks[0][2]}/{tasks[0][3]} record {index}", flush=True)


def replay(runtime, run, dataset, method, clock, workers):
    import numpy as np
    import psutil
    if dataset not in DEVELOPMENT_DATASETS and clock != "elapsed":
        raise ValueError("primary blind predictions require actual elapsed-time replay")
    if dataset not in DEVELOPMENT_DATASETS and not (run / "freeze.json").exists():
        raise ValueError("freeze before evaluation")
    frozen = check_freeze(run) if (run / "freeze.json").exists() else "development-only"
    folder = run / dataset
    manifest = load(folder / "manifest.json")
    if dataset not in DEVELOPMENT_DATASETS and (manifest["records_failed"] or manifest["failed_parents"]):
        raise ValueError("simulation failures prevent a complete-cohort evaluation")
    data = np.load(folder / "pmu.npy", allow_pickle=False, mmap_mode="r")
    n = len(data)
    del data
    identity = {"freeze": frozen, "pmu_sha256": sha(folder / "pmu.npy"),
                "design_sha256": sha(folder / "design.json"), "clock": clock}
    cpus = psutil.Process().cpu_affinity()[::2][:workers]
    if len(cpus) != workers:
        raise ValueError("requested CPU lanes unavailable")
    targets = run / "predictions" / dataset / clock / method
    tasks = []
    for i in range(n):
        path = targets / f"{i:04d}.json"
        if path.exists():
            row = load(path)
            if row["identity"] != identity or row["method"] != method or row["record"] != i:
                raise ValueError("incompatible prediction checkpoint")
        else:
            tasks.append((runtime, run, dataset, method, i, cpus[i % workers], identity, clock))
    by_lane = [[task for task in tasks if task[5] == cpu] for cpu in cpus]
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(_replay_lane, lane) for lane in by_lane if lane]
        for future in futures:
            future.result()
    save(targets / "seal.json", {"identity": identity,
          "files": {f"{i:04d}.json": sha(targets / f"{i:04d}.json") for i in range(n)}})


def score(runtime, run, dataset, methods, clock="elapsed"):
    if dataset == "blind" and (tuple(methods) != PRIMARY_METHODS or clock != "elapsed"):
        raise ValueError("primary blind scoring requires all four prespecified elapsed-time ledgers")
    import numpy as np
    from bayes_v3.release import _score_reader
    folder = run / dataset
    if dataset not in DEVELOPMENT_DATASETS:
        check_freeze(run)
    # First validate every selected reader's seal; labels are opened afterwards.
    selected = {}
    for method in methods:
        pred = run / "predictions" / dataset / clock / method
        seal = load(pred / "seal.json")
        if any(sha(pred / file) != digest for file, digest in seal["files"].items()):
            raise ValueError("prediction ledger checksum mismatch")
        if seal["identity"]["clock"] != clock:
            raise ValueError("prediction ledger uses another clock")
        if seal["identity"]["pmu_sha256"] != sha(folder / "pmu.npy"):
            raise ValueError("prediction/data identity mismatch")
        if seal["identity"]["design_sha256"] != sha(folder / "design.json"):
            raise ValueError("prediction/truth identity mismatch")
        selected[method] = [load(pred / key) for key in sorted(seal["files"])]
        if any(row["record"] != i or row["method"] != method or row["identity"] != seal["identity"]
               for i, row in enumerate(selected[method])):
            raise ValueError("prediction rows disagree with their seal")
    if len({canonical(rows[0]["identity"]) for rows in selected.values()}) != 1:
        raise ValueError("methods have different inputs or delivery clocks")
    design = load(folder / "design.json")
    blocks = max(int(r["block"]) for r in design) + 1
    draws = np.random.default_rng(20261203).integers(0, blocks, size=(12000, blocks))
    reports, samples = {}, {}
    for method, rows in selected.items():
        if len(rows) != len(design):
            raise ValueError("incomplete reader ledger")
        result = _score_reader(design, [{"record": i, "replay": {"alarms": row["alarms"]}}
                                      for i, row in enumerate(rows)], rate_hz=30, deadline_s=1.5, block_count=blocks)
        ledger = result.pop("compact_ledger")
        bc = result.pop("block_counts")
        cf = result.pop("block_confusion")
        counts = bc[draws].sum(axis=1)
        conf = cf[draws].sum(axis=1)
        den = conf[:, 1:, :].sum(axis=2) + conf[:, :, 1:].sum(axis=1)
        f1 = (2 * conf.diagonal(axis1=1, axis2=2)[:, 1:] / np.maximum(1, den)).mean(axis=1)
        result["ci95_by_block"] = {
            **{key: np.quantile(counts[:, j] / np.maximum(1, counts[:, 0]), [.025, .975]).tolist()
               for j, key in enumerate(("detection", "family", "joint"), 1)},
            "macro_f1": np.quantile(f1, [.025, .975]).tolist(),
            "extras": np.quantile(counts[:, 4], [.025, .975]).tolist()}
        result["block_counts"] = bc.tolist()
        result["block_confusion"] = cf.tolist()
        samples[method] = {"macro_f1": f1, "extras": counts[:, 4],
             **{key: counts[:, j] / np.maximum(1, counts[:, 0])
                for j, key in enumerate(("detection", "family", "joint"), 1)}}
        reports[method] = result
        save(run / "scores" / dataset / clock / f"{method}_ledger.json", ledger)
    differences = {}
    if "joint" in reports:
        for control in (m for m in methods if m != "joint"):
            differences[control] = {key: {
                "estimate": reports["joint"]["point_metrics"][key] - reports[control]["point_metrics"][key],
                "ci95": np.quantile(values - samples[control][key], [.025, .975]).tolist()}
                for key, values in samples["joint"].items()}
    output_name = "results.json" if tuple(methods) == PRIMARY_METHODS else "results-" + "-".join(methods) + ".json"
    save(run / "scores" / dataset / clock / output_name, {"dataset": dataset, "blocks": blocks,
         "methods": methods, "clock": selected[methods[0]][0]["clock"], "readers": reports,
         "joint_minus_comparator": differences,
         "new_physical_simulation": True, "frozen": dataset not in DEVELOPMENT_DATASETS})
    return {m: v["point_metrics"] for m, v in reports.items()}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=("prepare", "prepare-pairs", "balance", "fit", "fit-candidate", "calibrate", "select", "freeze", "generate", "replay", "score"))
    p.add_argument("--run-dir", type=Path, default=RUN)
    p.add_argument("--runtime", type=Path, default=bootstrap.DEFAULT_RUNTIME)
    p.add_argument("--split", choices=("train", "cal", "development_check"), default="train")
    p.add_argument("--blocks", type=int, default=30)
    p.add_argument("--parents", type=int, default=10)
    p.add_argument("--dataset", default="blind")
    p.add_argument("--method", choices=METHODS)
    p.add_argument("--methods", nargs="+", choices=METHODS, default=list(PRIMARY_METHODS))
    p.add_argument("--clock", choices=("elapsed", "measurement"), default="elapsed")
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--part", choices=("all", "controls", "joint"), default="all")
    p.add_argument("--variant", choices=tuple(JOINT_VARIANTS))
    a = p.parse_args()
    runtime = bootstrap.activate(a.runtime)
    run = a.run_dir.resolve()
    if a.stage == "prepare": result = prepare(runtime, run, a.split, a.blocks, a.parents)
    elif a.stage == "prepare-pairs": result = prepare_pairs(runtime, run, a.split)
    elif a.stage == "balance":
        from data.complete_integrity import complete
        from data.merge_development import merge, verify_train_cal_disjoint
        if (run / "freeze.json").exists(): p.error("cannot alter development after freeze")
        result = {}
        for split in ("train", "cal"):
            merged = run / "development_combined" / split
            sources = [run / split, run / (split + "_pairs")]
            if (merged / "manifest.json").exists():
                m = load(merged / "manifest.json")
                if [Path(o["folder"]).resolve() for o in m["origins"]] != [s.resolve() for s in sources]:
                    raise ValueError("existing merged development has different origins")
                for origin in m["origins"]:
                    source = Path(origin["folder"])
                    if sha(source / "manifest.json") != origin["manifest_sha256"]:
                        raise ValueError("development origin changed since merge")
                    if any(sha(source / name) != digest for name, digest in origin["input_sha256"].items()):
                        raise ValueError("development input changed since merge")
                for name in ("pmu", "source_pmu", "design"):
                    suffix = ".json" if name == "design" else ".npy"
                    if sha(merged / (name + suffix)) != m[name + "_sha256"]:
                        raise ValueError("merged development checksum mismatch")
            else:
                merge(sources, merged)
            balanced = run / "development_balanced" / split
            if (balanced / "manifest.json").exists():
                b = load(balanced / "manifest.json")
                if b["source_manifest_sha256"] != sha(merged / "manifest.json"):
                    raise ValueError("balanced development origin changed")
                if any(sha(balanced / name) != digest for name, digest in b["output_sha256"].items()):
                    raise ValueError("balanced development checksum mismatch")
                result[split] = b
            else:
                result[split] = complete(merged, balanced)
        verify_train_cal_disjoint(run / "development_combined/train/manifest.json",
                                 run / "development_combined/cal/manifest.json")
    elif a.stage == "fit": result = fit_readers(run, a.part)
    elif a.stage == "fit-candidate": result = fit_candidate(run)
    elif a.stage == "calibrate":
        if a.variant is None: p.error("calibrate requires --variant")
        result = calibrate_variant(run, a.variant, a.workers)
    elif a.stage == "select": result = select_joint(run)
    elif a.stage == "freeze": result = freeze(run)
    elif a.stage == "generate": result = generate(runtime, run, a.blocks)
    elif a.stage == "replay":
        if a.method is None: p.error("replay requires --method")
        result = replay(runtime, run, a.dataset, a.method, a.clock, a.workers)
    else: result = score(runtime, run, a.dataset, a.methods, a.clock)
    if result is not None: print(json.dumps(result, indent=2), flush=True)


if __name__ == "__main__":
    main()
