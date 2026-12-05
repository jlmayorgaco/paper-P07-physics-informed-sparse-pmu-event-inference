"""Fit and freeze the physical rivals and the refitted ExtraTrees development control."""
from __future__ import annotations

import os
for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[name] = "1"

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

import joblib
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from reproducibility import bootstrap

BASE = ROOT / "output/review_campaign_20261203_changepoint/development_balanced"
WORK = ROOT / "output/rival_study"


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def load(path):
    return Path(path).read_text(encoding="utf-8")


def save(path, data):
    with Path(path).open("x", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, allow_nan=False, indent=2)
        stream.write("\n")


def inputs(folder):
    return {n: sha(folder / n) for n in ("pmu.npy", "design.json")}


def prepare(base, work):
    original = base / "train"
    paired = work / "seven/train"
    source = np.load(original / "pmu.npy", mmap_mode="r")
    rows = json.loads(load(original / "design.json"))
    paired_source = np.load(paired / "pmu.npy", mmap_mode="r")
    paired_rows = json.loads(load(paired / "design.json"))
    if len(source) != len(rows) or len(paired_source) != len(paired_rows):
        raise ValueError("Instrument data and development design disagree")
    partitions = {label: [i for i, row in enumerate(rows) if (row["block"] % 5 == 4) == hold]
                  for label, hold in (("train", False), ("calibration", True))}
    fit_rows = [rows[i] for i in partitions["train"]] + paired_rows
    cal_rows = [rows[i] for i in partitions["calibration"]]
    if {r["parent"] for r in fit_rows} & {r["parent"] for r in cal_rows}:
        raise ValueError("A training parent crossed into threshold calibration")
    destination = work / "estimation"
    destination.mkdir(exist_ok=False)
    for name, subset, obs in (
        ("train", fit_rows, np.concatenate((source[partitions["train"]], paired_source))),
        ("calibration", cal_rows, source[partitions["calibration"]]),
    ):
        out = destination / name
        out.mkdir()
        np.save(out / "pmu.npy", obs, allow_pickle=False)
        save(out / "design.json", subset)
    save(destination / "split.json", {"archive_train": inputs(original), "paired_train": inputs(paired),
         "internal_holdout_blocks": sorted({r["block"] for r in cal_rows}),
         "training_views": len(fit_rows), "threshold_calibration_views": len(cal_rows),
         "fit_inputs": inputs(destination/"train"), "calibration_inputs": inputs(destination/"calibration")})


def select_threshold(frontier):
    feasible = [v for v in frontier if v["extras"] <= 7]
    if not feasible:
        least = min(v["extras"] for v in frontier)
        feasible = [v for v in frontier if v["extras"] == least]
    return max(feasible, key=lambda v: (v["event_f1"], -v["extras"], v["threshold"]))


def tune_rivals(model, cal_records, rows, mode):
    from models.rival_reader import CADENCE, FIRST, publish_from_scores, _extract
    from bayes_v3.release import _event_match
    pubs = np.arange(FIRST, cal_records.shape[1], CADENCE, dtype=int)
    grid = (np.log([.25, .5, 1., 1.5, 2., 3., 4., 6., 8., 12., 16., 24., 32., 64., 128.])
            if mode == "hybrid" else [0., 1., 2., 3., 4., 6., 8., 10., 12., 16., 24., 32., 48., 64., 96., 128., 256., 512., 1024., 4096.])
    totals = np.zeros((len(grid), 4), dtype=int)
    for raw, row in zip(cal_records, rows, strict=True):
        feat, sites, onsets = _extract(model.evidence, raw, pubs, model.channels)
        scores = model._score_features(feat, mode)
        scores[sites == ""] = -np.inf
        for i, cut in enumerate(grid):
            proposed, _ = publish_from_scores(pubs, scores, sites, onsets, threshold=cut, mode=mode)
            alarms = [dict(a, publish_call_end_seconds=a["published"]/30.) for a in proposed]
            matches, unused = _event_match(row["truth"], alarms, 30., 1.5)
            totals[i] += [len(matches), sum(a is not None for _, a in matches),
                          sum(a is not None and a["code"] == e["code"] for e, a in matches),
                          len(unused)]
    frontier = []
    for cut, (events, hits, families, extras) in zip(grid, totals.tolist()):
        frontier.append(dict(threshold=float(cut), events=events, trigger_hits=hits,
                             class_hits=families, extras=extras, event_f1=2*families/max(1,events+hits+extras)))
    return frontier


def fit_models(work, method):
    bootstrap.activate()
    estimation = work / "estimation"
    train, cal = estimation / "train", estimation / "calibration"
    design = json.loads(load(estimation/"split.json"))
    if inputs(train) != design["fit_inputs"] or inputs(cal) != design["calibration_inputs"]:
        raise ValueError("TRAIN inputs changed after partitioning")
    output = work / "weights" / method
    output.mkdir(parents=True, exist_ok=False)
    if method == "trees":
        from models.review_controls import _fit_one
        recipe = _fit_one(train, cal, output, "trees")
        bundle = joblib.load(output/"trees.joblib")
        choice = select_threshold(recipe["calibration"]["frontier"])
        bundle["threshold"] = choice["threshold"]
        bundle["calibration"]["published_operating_point"] = choice
        joblib.dump(bundle, output/"trees.joblib", compress=3)
        recipe.update(artifact_sha256=sha(output/"trees.joblib"), common_selection=choice,
                      threshold=choice["threshold"])
    else:
        from models.rival_reader import fit
        model = fit(train)
        raw = np.load(cal/"pmu.npy", mmap_mode="r")
        rows = json.loads(load(cal/"design.json"))
        recipe = {"training": model.metadata, "continuation": model.evidence.background_fit, "calibration": {}}
        model.thresholds = {}
        for mode in ("hybrid", "physical"):
            frontier = tune_rivals(model, raw, rows, mode)
            selected = select_threshold(frontier)
            model.thresholds[mode] = selected["threshold"]
            recipe["calibration"][mode] = dict(selected=selected, frontier=frontier)
        joblib.dump(model, output/"rival.joblib", compress=3)
        recipe["artifact_sha256"] = sha(output/"rival.joblib")
    save(output/"fit.json", dict(method=method, split=design, results=recipe))


def freeze(work):
    scope = ["cli/native_development.py", "cli/rival_study.py", "models/rival_reader.py",
             "models/rival_evidence.py", "models/review_controls.py", "models/andes_controls.py",
             "models/bank_review_variants.py", "models/exact_load_cache.py",
             "reproducibility/fifo_replay.py", "reproducibility/rival_study/observer_protocol.json",
             "output/reproducibility/runtime/src/bayes_v3/native_bank.npz",
             "output/reproducibility/runtime/src/bayes_v3/release.py", "simulators/rival_development.py",
             "simulators/rival_development_v2.py", "simulators/rival_integrity_views.py"]
    digests = {n: sha(ROOT/n) for n in scope}
    weights = {p.relative_to(work).as_posix(): sha(p) for p in sorted((work/"weights").rglob("*")) if p.is_file()}
    if not {"weights/trees/trees.joblib","weights/rival/rival.joblib"}.issubset(weights):
        raise ValueError("Both control and rival weights must be frozen")
    # No CAL truth is opened to fit or select a model. Its hash binds the future score.
    save(work/"fit_freeze.json", dict(methods=["bank-cached","trees","rival-physical","rival-hybrid"],
         sources=digests, weights=weights, held_development_inputs=inputs(work/"seven/cal"),
         development_only=True, independent_blind=False, hz=30, elapsed_seconds=1.5,
         hardware_lanes=[13,18,17,14], operating_point_selection="max same-family onset F1 at <=7 internal calibration extras; if infeasible minimize extras first",
         primary_sha=sha(ROOT/"reproducibility/andes7/results.json")))


def replay(work):
    """Run sequential passes; never rescore or overwrite an interrupted pass."""
    import psutil
    seal = json.loads(load(work/"fit_freeze.json"))
    log_dir = work/"telemetry"
    log_dir.mkdir(exist_ok=True)
    for method in seal["methods"]:
        if (inputs(work/"seven/cal") != seal["held_development_inputs"]
                or any(sha(ROOT/k)!=v for k,v in seal["sources"].items())
                or any(sha(work/k)!=v for k,v in seal["weights"].items())):
            raise ValueError("Fit, executable sources or held measurements changed after freeze")
        destination = work/"elapsed"/method
        if destination.exists():
            manifest = json.loads(load(destination/"manifest.json"))
            score = json.loads(load(destination/"scores.json"))
            if (manifest["pmu_sha256"] != seal["held_development_inputs"]["pmu.npy"] or
                manifest["method"] != method or score.get("source_drift")):
                raise ValueError("Stored pass differs from frozen experiment")
            continue
        command = [sys.executable, "-u", str(ROOT/"cli/native_development.py"),
                   "--development-dir", str(work/"seven"), "--split", "cal", "--clock", "elapsed",
                   "--delivery", "fifo", "--workers", "4", "--cpus", ",".join(map(str,seal["hardware_lanes"])),
                   "--method", method, "--output", str(destination)]
        if method != "bank-cached":
            command.extend(["--control-weights", str(work/"weights"/("trees" if method=="trees" else "rival"))])
        print(f"Starting {method}", flush=True)
        with (log_dir/(method+".txt")).open("x", encoding="utf-8") as log:
            proc = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
            with (log_dir/(method+".jsonl")).open("x",encoding="utf-8") as host:
                while proc.poll() is None:
                    try:
                        children = {p.pid for p in psutil.Process(proc.pid).children(recursive=True)}
                    except psutil.NoSuchProcess:
                        children = set()
                    samples = []
                    for p in psutil.process_iter(["name","cpu_times"]):
                        name = (p.info["name"] or "").lower()
                        if "python" in name and p.pid not in children | {proc.pid, os.getpid()}:
                            times = p.info["cpu_times"]
                            samples.append([p.pid,round(times.user+times.system,2) if times else None])
                    host.write(json.dumps(dict(unix=time.time(),other_python_cpu_seconds=samples,
                                               available_bytes=psutil.virtual_memory().available))+"\n")
                    host.flush()
                    try:
                        proc.wait(timeout=20)
                    except subprocess.TimeoutExpired:
                        pass
        if proc.returncode:
            raise RuntimeError(f"{method} replay failed, see {log_dir}")
        print(f"Finished {method}", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=("prepare","fit-trees","fit-rival","freeze","replay"))
    p.add_argument("--base", type=Path, default=BASE)
    p.add_argument("--work", type=Path, default=WORK)
    args = p.parse_args()
    if args.stage == "prepare":
        prepare(args.base, args.work)
    elif args.stage == "freeze":
        freeze(args.work)
    elif args.stage == "replay":
        replay(args.work)
    else:
        fit_models(args.work, args.stage.split("-")[1])


if __name__ == "__main__":
    main()
