"""Select a joint-observer operating point by sealed whole-reader CAL replay.

All five threshold ledgers are completed and sealed before this program opens
CAL truth. It writes separate immutable records and never refits model weights.
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import multiprocessing
import os
from pathlib import Path
import sys
import uuid

for _name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[_name] = "1"

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
CS = (1, 10, 100, 1000, 10000)
RATE_HZ, DEADLINE_S, EXTRA_BUDGET = 30., 1.5, 7
_WORKER_PMU = None


class SourceDriftError(RuntimeError):
    """Raised when source or CAL inputs change during the locked replay."""


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def _sha_bytes(value):
    return hashlib.sha256(value).hexdigest()


def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _source_files(runtime):
    files = [Path(__file__).resolve(), ROOT/"cli/review_campaign.py",
             ROOT/"reproducibility/bootstrap.py"]
    files.extend(sorted((ROOT/"models").glob("*.py")))
    files.extend(sorted((ROOT/"models/physics").glob("*.py")))
    runtime_manifest = Path(runtime)/"runtime_manifest.json"
    if runtime_manifest.is_file():
        files.append(runtime_manifest)
    return sorted(set(p.resolve() for p in files))


def source_manifest(runtime):
    """Hash the calibration entry points, all local models, and runtime pin."""
    from reproducibility import bootstrap
    files = {p.relative_to(ROOT).as_posix() if p.is_relative_to(ROOT)
             else "runtime/" + p.name: sha(p) for p in _source_files(runtime)}
    return {"files": files, "runtime_archive_sha256": bootstrap.ARCHIVE_SHA256}


def input_manifest(run):
    """Hash only the designated CAL split inputs; never parse labels here."""
    cal = Path(run)/"development_balanced/cal"
    if any(part.lower() in {"blind", "test", "evaluation", "development_check", "robustness"}
           for part in cal.parts):
        raise ValueError("policy calibration accepts only development_balanced/cal")
    weights = Path(run)/"weights/joint_predictive_fit.npz"
    required = [cal/"pmu.npy", cal/"design.json", cal/"manifest.json", weights]
    missing = [str(p) for p in required if not p.is_file()]
    if missing:
        raise FileNotFoundError("required CAL or fixed-weight file missing: " + ", ".join(missing))
    return {str(p.relative_to(Path(run).resolve()).as_posix()): sha(p) for p in required}


def _guard_unchanged(source_before, source_after, data_before, data_after):
    if source_before != source_after or data_before != data_after:
        raise SourceDriftError("source or CAL input hashes changed during calibration")


def _write_immutable_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True,
                          allow_nan=False) + "\n").encode("utf-8")
    if path.exists():
        if path.read_bytes() != payload:
            raise FileExistsError(f"refusing to overwrite immutable artifact: {path}")
        return
    temporary = path.with_name(path.name + f".{os.getpid()}.{uuid.uuid4().hex}.partial")
    try:
        with temporary.open("xb") as stream:
            stream.write(payload)
        os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _row_digest(row):
    return _sha_bytes(_canonical({k: v for k, v in row.items() if k != "row_sha256"}))


def _read_valid_row(path, *, identity, record):
    if not path.is_file():
        return None
    row = json.loads(path.read_text(encoding="utf-8"))
    if (row.get("identity") != identity or int(row.get("record", -1)) != int(record)
            or row.get("row_sha256") != _row_digest(row)
            or not isinstance(row.get("alarms"), list)):
        raise ValueError(f"checkpoint identity/checksum mismatch; preserving {path}")
    return row


def _worker_init(runtime, pmu_path):
    global _WORKER_PMU
    from reproducibility import bootstrap
    bootstrap.activate(Path(runtime))
    _WORKER_PMU = np.load(pmu_path, mmap_mode="r", allow_pickle=False)


def _replay_prefixes(model, record):
    """Replay every causal report prefix on the measurement clock."""
    alarms = []
    for end in range(1, len(record)+1):
        alarms = model.predict(record[:end])
    for alarm in alarms:
        alarm["publish_call_end_seconds"] = int(alarm["published"])/RATE_HZ
    return alarms


def _replay_record(task):
    record_id, c_value, threshold, weights_path = task
    from models.joint_observer import build
    model = build(weights_path)
    # The fixed base model is unchanged; only the prospective birth threshold
    # varies across the five preregistered CAL operating points.
    model.torque.weights["threshold"] = np.asarray(threshold)
    alarms = _replay_prefixes(model, _WORKER_PMU[int(record_id)])
    return int(record_id), alarms


def _ordered_map(worker, tasks, workers, *, initializer=None, initargs=()):
    """Deterministic serial or spawn map used by replay and mocked tests."""
    workers = int(workers)
    if workers < 1:
        raise ValueError("workers must be at least 1")
    if workers == 1:
        if initializer is not None:
            initializer(*initargs)
        return list(map(worker, tasks))
    with ProcessPoolExecutor(max_workers=workers,
                             mp_context=multiprocessing.get_context("spawn"),
                             initializer=initializer, initargs=initargs) as pool:
        return list(pool.map(worker, tasks, chunksize=1))


def _threshold_identity(base_identity, c_value, threshold):
    return {**base_identity, "C": int(c_value), "threshold": float(threshold),
            "clock": "measurement", "method": "joint-policy"}


def _seal_stage(stage_dir, identity, record_count):
    files = {f"{i:04d}.json": sha(Path(stage_dir)/"records"/f"{i:04d}.json")
             for i in range(record_count)}
    seal = {"identity": identity, "record_count": record_count, "files": files,
            "ledger_sha256": _sha_bytes(_canonical(files))}
    _write_immutable_json(Path(stage_dir)/"seal.json", seal)
    return seal


def _verify_stage(stage_dir, identity, record_count):
    path = Path(stage_dir)/"seal.json"
    if not path.is_file():
        return False
    seal = json.loads(path.read_text(encoding="utf-8"))
    if seal.get("identity") != identity or int(seal.get("record_count", -1)) != record_count:
        raise ValueError(f"incompatible stage seal: {path}")
    expected = {f"{i:04d}.json" for i in range(record_count)}
    if set(seal.get("files", {})) != expected:
        raise ValueError(f"incomplete stage seal: {path}")
    for name, digest in seal["files"].items():
        if sha(Path(stage_dir)/"records"/name) != digest:
            raise ValueError(f"sealed row checksum mismatch: {path.parent/name}")
    if seal.get("ledger_sha256") != _sha_bytes(_canonical(seal["files"])):
        raise ValueError(f"ledger aggregate checksum mismatch: {path}")
    return True


def _replay_stage(run, runtime, pmu_path, weights_path, stage_dir,
                  identity, c_value, threshold, record_count, workers):
    if _verify_stage(stage_dir, identity, record_count):
        return
    records_dir = Path(stage_dir)/"records"
    records_dir.mkdir(parents=True, exist_ok=True)
    tasks = []
    for i in range(record_count):
        path = records_dir/f"{i:04d}.json"
        existing = _read_valid_row(path, identity=identity, record=i)
        if existing is None:
            tasks.append((i, int(c_value), float(threshold), str(weights_path)))
    if workers == 1:
        _worker_init(runtime, pmu_path)
        results = map(_replay_record, tasks)
        pool = None
    else:
        pool = ProcessPoolExecutor(max_workers=int(workers),
                                   mp_context=multiprocessing.get_context("spawn"),
                                   initializer=_worker_init,
                                   initargs=(str(runtime), str(pmu_path)))
        results = pool.map(_replay_record, tasks, chunksize=1)
    try:
        for task, (record_id, alarms) in zip(tasks, results, strict=True):
            if record_id != task[0]:
                raise ValueError("worker returned a record out of order")
            row = {"record": record_id, "identity": identity,
                   "C": int(c_value), "threshold": float(threshold), "alarms": alarms}
            row["row_sha256"] = _row_digest(row)
            _write_immutable_json(records_dir/f"{record_id:04d}.json", row)
    finally:
        if pool is not None:
            pool.shutdown(wait=True, cancel_futures=True)
    _seal_stage(stage_dir, identity, record_count)


def select_frontier(trials):
    """Choose maximum event micro-F1, then fewer extras, then larger C."""
    if not trials:
        raise ValueError("empty calibration frontier")
    return max(trials, key=lambda row: (float(row["event_micro_f1"]),
                                        -int(row["extras"]), int(row["C"])))


def birth_threshold(c_value, *, posterior_odds=False):
    """Convert the decision cost to the decoder's documented score units."""
    if not np.isfinite(c_value) or c_value <= 0:
        raise ValueError("decision cost must be finite and positive")
    return float(np.log(c_value) + (0. if posterior_odds else np.log(19.)))


def _score_threshold(design, records, c_value, threshold, scorer):
    result = scorer(design, records, rate_hz=RATE_HZ, deadline_s=DEADLINE_S,
                    block_count=max(int(row["block"]) for row in design)+1)
    point = result["point_metrics"]
    counts = result["counts"]
    alarm_count = int(counts["detected"])+int(counts["extras"])
    truth_count = int(counts["events"])
    correct_family = int(counts["family"])
    micro = 2*correct_family/max(1, truth_count+alarm_count)
    extras = int(counts["extras"])
    return {"C": int(c_value), "threshold": float(threshold),
            "event_micro_f1": float(micro), "metrics": point,
            "counts": counts, "total_alarms": alarm_count,
            "extras": extras, "extra_alarm_budget": EXTRA_BUDGET,
            "within_extra_alarm_budget": extras <= EXTRA_BUDGET,
            "by_class": result["by_class"], "extras_by_code": result["extras_by_code"],
            "fault_open_confusion": result["fault_open_confusion"],
            "fault_and_torque_extras": result["fault_and_torque_extras"]}


def _write_npz_immutable(path, arrays):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        with np.load(path, allow_pickle=False) as existing:
            if set(existing.files) != set(arrays) or any(
                    not np.array_equal(existing[key], arrays[key]) for key in arrays):
                raise FileExistsError(f"refusing to overwrite immutable model: {path}")
        return
    temporary = path.with_name(path.stem + f".{os.getpid()}.{uuid.uuid4().hex}.partial.npz")
    try:
        np.savez_compressed(temporary, **arrays)
        os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def calibrate(run_dir, workers=8):
    """Replay five fixed C values, seal all predictions, then open CAL truth."""
    run = Path(run_dir).resolve()
    if int(workers) < 1:
        raise ValueError("workers must be at least 1")
    if (run/"freeze.json").exists() or (run/"draw.json").exists() or (run/"blind").exists():
        raise ValueError("policy calibration must precede freeze and blind draw")
    cal = run/"development_balanced/cal"
    weights_path = run/"weights/joint_predictive_fit.npz"
    with np.load(weights_path, allow_pickle=False) as bundle:
        posterior_odds = bool(bundle["changepoint_decoder"]) if "changepoint_decoder" in bundle else False
    runtime = Path(os.environ.get("P07_RUNTIME_ROOT", ROOT/"output/reproducibility/runtime")).resolve()
    pmu_path, design_path = cal/"pmu.npy", cal/"design.json"
    data_before = input_manifest(run)
    source_before = source_manifest(runtime)
    identity_base = {"run": str(run), "dataset": "development_balanced/cal",
                     "data_sha256": data_before, "source": source_before,
                     "base_weights_sha256": sha(weights_path)}
    fingerprint = _sha_bytes(_canonical(identity_base))
    output = run/"policy_calibration"/fingerprint
    if (output/"invalid.json").exists():
        raise SourceDriftError(f"this calibration fingerprint is invalid: {output/'invalid.json'}")
    start = {"identity": identity_base, "fingerprint": fingerprint,
             "C_values": list(CS), "threshold_rule": ("theta=log(C); score=joint-label posterior odds"
                  if posterior_odds else "theta=log(19)+log(C)"),
             "measurement_clock_seconds": "published_report/30",
             "selection": "maximum event micro-F1; fewer extras; larger C"}
    _write_immutable_json(output/"start.json", start)
    shape = np.load(pmu_path, mmap_mode="r", allow_pickle=False).shape
    if len(shape) != 4 or shape[1:] != (720, 8, 5):
        raise ValueError(f"unexpected CAL PMU shape: {shape}")
    record_count = int(shape[0])
    if record_count <= 0:
        raise ValueError("empty CAL split")

    stages = []
    for c_value in CS:
        threshold = birth_threshold(c_value, posterior_odds=posterior_odds)
        stage_identity = _threshold_identity(identity_base, c_value, threshold)
        stage_dir = output/f"C{c_value}"
        _replay_stage(run, runtime, pmu_path, weights_path, stage_dir,
                      stage_identity, c_value, threshold, record_count, int(workers))
        if not _verify_stage(stage_dir, stage_identity, record_count):
            raise AssertionError(f"stage did not seal: {stage_dir}")
        stages.append((c_value, threshold, stage_dir))

    # Verify all five immutable ledgers before parsing CAL design/truth.
    if len(stages) != len(CS) or not all(_verify_stage(
            output/f"C{c}", _threshold_identity(identity_base, c, birth_threshold(c, posterior_odds=posterior_odds)),
            record_count) for c in CS):
        raise ValueError("all five threshold ledgers must be sealed before scoring")
    try:
        source_after = source_manifest(runtime)
        data_after = input_manifest(run)
        _guard_unchanged(source_before, source_after, data_before, data_after)
    except SourceDriftError as exc:
        _write_immutable_json(output/"invalid.json", {"reason": str(exc),
            "source_before": source_before, "source_after": source_manifest(runtime),
            "data_before": data_before, "data_after": input_manifest(run)})
        raise

    # Labels are opened only after every C ledger has a verified seal.
    design = json.loads(design_path.read_text(encoding="utf-8"))
    if len(design) != record_count:
        raise ValueError("CAL design and PMU record counts differ")
    from reproducibility import bootstrap
    bootstrap.activate(runtime)
    from bayes_v3.release import _score_reader
    trials = []
    for c_value, threshold, stage_dir in stages:
        records = []
        identity = _threshold_identity(identity_base, c_value, threshold)
        for i in range(record_count):
            row = _read_valid_row(Path(stage_dir)/"records"/f"{i:04d}.json",
                                  identity=identity, record=i)
            records.append({"record": i, "replay": {"alarms": row["alarms"]}})
        trials.append(_score_threshold(design, records, c_value, threshold, _score_reader))

    # Check source/data again after scoring, before writing any canonical outputs.
    source_final = source_manifest(runtime)
    data_final = input_manifest(run)
    try:
        _guard_unchanged(source_before, source_final, data_before, data_final)
    except SourceDriftError as exc:
        _write_immutable_json(output/"invalid.json", {"reason": str(exc),
            "source_before": source_before, "source_after": source_final,
            "data_before": data_before, "data_after": data_final})
        raise

    selected = select_frontier(trials)
    _write_immutable_json(output/"frontier.json", {"frontier": trials,
        "selected_C": selected["C"], "criterion": start["selection"],
        "test_results_used": False, "source": source_before, "data": data_before})
    with np.load(weights_path, allow_pickle=False) as bundle:
        arrays = {key: np.asarray(bundle[key]) for key in bundle.files}
    arrays["threshold"] = np.asarray(selected["threshold"])
    policy_path = run/"weights/joint_policy.npz"
    _write_npz_immutable(policy_path, arrays)
    selection = {"selected": "joint-policy", "C": selected["C"],
        "threshold": selected["threshold"],
        "criterion": "maximum CAL event micro-F1, then fewer extras, then larger C",
        "event_micro_f1": selected["event_micro_f1"], "frontier": trials,
        "weights_sha256": sha(policy_path), "base_weights_sha256": sha(weights_path),
        "calibration_fingerprint": fingerprint, "source_provenance": source_before,
        "data_provenance": data_before, "ledger_seals": {
            str(c): sha(output/f"C{c}"/"seal.json") for c in CS},
        "test_results_used": False}
    _write_immutable_json(run/"weights/joint_selection.json", selection)
    return selection


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, default=ROOT/"output/review_campaign_20261203")
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args(argv)
    result = calibrate(args.run_dir, workers=args.workers)
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
