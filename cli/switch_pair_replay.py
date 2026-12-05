"""Truth-blind, sequential FIFO comparison for the frozen switch-pair panel.

This harness is separate from earlier development CLIs. It predicts the full
prior pass, seals it, then predicts and seals the candidate pass. Held labels
are read only after both prediction ledgers and frozen files validate.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import multiprocessing
import os
from pathlib import Path
import re
import sys
import threading
import time
import uuid

for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[name] = "1"

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
METHODS = ("prior", "candidate")
LANES = (13, 18, 17, 14)
HELD = ROOT / "output/switch_pair/held"
FIT = ROOT / "output/switch_pair/fit"
FREEZE = FIT / "freeze.json"
PANEL_RECEIPT_CANDIDATES = (
    ROOT / "output/switch_pair/held/receipt.json",
    ROOT / "reproducibility/switch_pair/panel_receipt.json",
    ROOT / "reproducibility/switch_pair/held_receipt.json",
    ROOT / "reproducibility/switch_pair/receipt.json",
)


def sha(path: Path) -> str:
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_new(path: Path, value) -> None:
    if path.exists():
        raise FileExistsError(f"preserving prior evidence: {path}")
    temp = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
    with temp.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")
    os.rename(temp, path)


def clean(value):
    if isinstance(value, dict):
        return {str(k): clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    if isinstance(value, np.ndarray):
        return clean(value.tolist())
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, (np.floating, float)):
        return float(value) if np.isfinite(value) else None
    return value


def receipt_field(text: str, key: str):
    """Read only a named scalar/list from the receipt, never decode truth rows."""
    match = re.search(r'"' + re.escape(key) + r'"\s*:\s*("(?:\\.|[^"\\])*"|\[[^\]]*\]|-?\d+(?:\.\d+)?|true|false|null)', text)
    if not match:
        return None
    return json.loads(match.group(1))


def verify_freeze(freeze_path: Path, held: Path, receipt_path: Path | None = None) -> tuple[dict, dict]:
    """Validate every frozen file and input receipt without parsing held truth."""
    if not freeze_path.is_file():
        raise FileNotFoundError(f"fit/source freeze is required before replay: {freeze_path}")
    freeze = json.loads(freeze_path.read_text(encoding="utf-8"))
    files = freeze.get("files")
    if not isinstance(files, dict) or not files:
        raise ValueError("freeze.json must contain a non-empty files mapping")
    checked = {}
    for relative, expected in sorted(files.items()):
        rel = Path(relative)
        if rel.is_absolute() or ".." in rel.parts:
            raise ValueError(f"unsafe path in fit freeze: {relative}")
        path = ROOT.joinpath(*rel.parts)
        if not path.is_file() or sha(path) != expected:
            raise RuntimeError(f"frozen source/fit asset mismatch: {relative}")
        checked[relative.replace("\\", "/")] = expected

    held_files = {str((held / name).relative_to(ROOT)).replace("\\", "/")
                  for name in ("pmu.npy", "design.json")}
    required = held_files | {"models/switch_pair.py", "cli/switch_pair_replay.py",
        "output/switch_pair/fit/bank.npz", "output/switch_pair/fit/policy.json",
        "output/rival_study/weights/rival/rival.joblib"}
    if not required.issubset(checked):
        raise ValueError(f"freeze omits required model, fit, predecessor, or held files: {sorted(required-set(checked))}")
    if receipt_path is None:
        receipt_rel = freeze.get("panel_receipt") or freeze.get("receipt")
        receipt_path = ROOT / receipt_rel if receipt_rel else next(
            (p for p in PANEL_RECEIPT_CANDIDATES if p.is_file()), None)
    if receipt_path is None or not receipt_path.is_file():
        raise FileNotFoundError("a held-panel generation receipt is required and must be named in freeze.json")
    try:
        receipt_rel = receipt_path.resolve().relative_to(ROOT).as_posix()
    except ValueError as exc:
        raise ValueError("panel receipt must be inside the workspace") from exc
    if checked.get(receipt_rel) != sha(receipt_path):
        raise RuntimeError("panel receipt is not bound by fit/freeze.json")
    receipt_text = receipt_path.read_text(encoding="utf-8")
    for receipt_key in ("protocol_sha256", "generator_sha256", "case_sha256"):
        digest = receipt_field(receipt_text, receipt_key)
        if digest is not None and digest not in checked.values():
            raise RuntimeError(f"freeze.json does not bind receipt dependency {receipt_key}")
    expected = {
        "pmu.npy": ("pmu_sha256", "array_sha256", "held_pmu_sha256", "combined_array_sha256"),
        "design.json": ("design_sha256", "design_json_sha256", "held_design_sha256", "combined_design_sha256"),
    }
    for filename, keys in expected.items():
        actual = sha(held / filename)
        declared = next((receipt_field(receipt_text, key) for key in keys
                         if receipt_field(receipt_text, key) is not None), None)
        if declared != actual:
            raise RuntimeError(f"held {filename} does not match generation receipt")
    array = np.load(held / "pmu.npy", mmap_mode="r", allow_pickle=False)
    if array.ndim != 4 or array.shape[1:] != (720, 8, 5):
        raise ValueError(f"expected held PMUs shaped (N,720,8,5), found {array.shape}")
    if receipt_field(receipt_text, "raw_record_count") not in (None, len(array)) or \
            receipt_field(receipt_text, "rows") not in (None, len(array)) or \
            receipt_field(receipt_text, "shape") not in (None, list(array.shape)):
        raise RuntimeError("held array shape/rows disagree with its generation receipt")
    if receipt_field(receipt_text, "dtype") not in (None, str(array.dtype)):
        raise RuntimeError("held array dtype differs from its generation receipt")
    return freeze, {"path": receipt_rel, "sha256": sha(receipt_path),
                    "pmu_sha256": sha(held / "pmu.npy"),
                    "design_sha256": sha(held / "design.json"),
                    "shape": list(array.shape), "rows": len(array)}


def verify_frozen_files(files: dict[str, str]) -> None:
    drift = [rel for rel, digest in files.items() if sha(ROOT / rel) != digest]
    if drift:
        raise RuntimeError(f"frozen sources, fit assets, or held input changed: {drift}")


def build_model(method: str):
    if method == "prior":
        import joblib
        artifact = ROOT / "output/rival_study/weights/rival/rival.joblib"
        return joblib.load(artifact).new_stream(mode="hybrid")
    if method == "candidate":
        from models.switch_pair import build
        return build()
    raise ValueError(method)


def predict_one(method: str, index: int, pmu_path: Path, reports: int,
                output: Path, lane: int, runtime: Path, files: dict[str, str]):
    import psutil
    process = psutil.Process()
    if lane not in process.cpu_affinity():
        raise RuntimeError(f"fixed CPU lane {lane} is unavailable")
    process.cpu_affinity([lane])
    started_utc = datetime.now(timezone.utc).isoformat()
    started = time.perf_counter()
    result = {"record": index, "method": method, "lane": lane,
              "pid": os.getpid(), "started_utc": started_utc,
              "status": "complete", "alarms": []}
    try:
        from reproducibility import bootstrap
        bootstrap.activate(runtime)
        raw = np.load(pmu_path, mmap_mode="r", allow_pickle=False)
        model = build_model(method)
        from reproducibility.fifo_replay import ReplayFailure, replay_fifo
        try:
            replay = replay_fifo(model, np.asarray(raw[index, :reports]), index, rate_hz=30)
        except ReplayFailure as exc:
            replay = exc.partial
            result["status"] = "failed"
            result["failure"] = f"{type(exc).__name__}: {exc}"
        result.update(replay)
        result["alarms"] = replay.get("alarms", [])
        result["compute_seconds"] = sum(float(c["call_duration_seconds"])
                                        for c in replay.get("calls", []))
        result["max_backlog_reports"] = replay.get("max_backlog_reports", 0)
    except Exception as exc:
        result["status"] = "failed"
        result["failure"] = f"{type(exc).__name__}: {exc}"
    result["finished_utc"] = datetime.now(timezone.utc).isoformat()
    result["worker_wall_seconds"] = time.perf_counter() - started
    write_new(output, clean(result))


def lane_task(method: str, indices: list[int], pmu_path: Path, reports: int,
              folder: Path, lane: int, runtime: Path, files: dict[str, str]):
    import psutil
    process = psutil.Process()
    if lane not in process.cpu_affinity():
        raise RuntimeError(f"fixed CPU lane {lane} is unavailable")
    process.cpu_affinity([lane])
    verify_frozen_files(files)
    for index in indices:
        predict_one(method, index, pmu_path, reports,
                    folder / f"{index:04d}.json", lane, runtime, files)


def host_load_sampler(path: Path, stop: threading.Event):
    import psutil
    path.parent.mkdir(parents=True, exist_ok=True)
    psutil.cpu_percent(interval=None)
    with path.open("x", encoding="utf-8") as stream:
        while not stop.is_set():
            snapshot = {"utc": datetime.now(timezone.utc).isoformat(),
                "system_cpu_percent": psutil.cpu_percent(interval=None),
                "available_memory_bytes": psutil.virtual_memory().available}
            stream.write(json.dumps(snapshot) + "\n")
            stream.flush()
            stop.wait(2.)


def _event_data(condition: dict, alarms: list[dict], record: int) -> tuple[dict, list[dict]]:
    from bayes_v3.release import _alarm_code, _event_match, _source_exact
    truth = condition.get("truth", [])
    matches, unused = _event_match(truth, alarms, 30., 1.5)
    outcomes = []
    for event_index, (event, alarm) in enumerate(matches):
        family = alarm is not None and int(alarm.get("code", 0)) == int(event["code"])
        exact = bool(family and _source_exact(event, alarm))
        outcomes.append({"event_index": event_index, "class": int(event["code"]),
            "truth_source": event.get("source"), "truth_onset": event.get("onset"),
            "truth_end": event.get("end"), "alarm": alarm,
            "detected": alarm is not None, "family_correct": bool(family), "exact_source": exact,
            "publish_call_end_seconds": None if alarm is None else alarm.get("publish_call_end_seconds"),
            "detection_latency_seconds": None if alarm is None else
                float(alarm.get("publish_call_end_seconds", 0.)) - int(event.get("onset", 0))/30.})
    extras = []
    for alarm_index in sorted(unused):
        alarm = alarms[alarm_index]
        extras.append({"alarm_index": alarm_index, "code": _alarm_code(alarm),
                       "source": alarm.get("source", alarm.get("site")),
                       "pmu": alarm.get("pmu"), "alarm": alarm,
                       "route": f"{_alarm_code(alarm)}:{alarm.get('source', alarm.get('site',''))}:{alarm.get('pmu','')}"})
    stratum = condition.get("stratum", condition.get("arm", "unspecified"))
    return ({"record": record, "block": int(condition.get("block", condition.get("global_block_index", -1))),
             "stratum": stratum, "family": condition.get("family"),
             "arm": condition.get("arm"), "events": outcomes, "extras": extras,
             "quiet": not bool(truth), "quiet_extras": len(extras) if not truth else 0}, extras)


def summarize(records: list[dict]) -> dict:
    class_rows = {str(code): {"events": 0, "detected": 0, "family_correct": 0,
                              "exact_source": 0, "missed": 0}
                  for code in range(1, 8)}
    extras = quiet_extras = 0
    false_routes = {}
    quiet_false_routes = {}
    event_stream_false_routes = {}
    for record in records:
        extras += len(record["extras"])
        quiet_extras += record["quiet_extras"]
        for extra in record["extras"]:
            key = extra["route"]
            false_routes[key] = false_routes.get(key, 0) + 1
            scoped = quiet_false_routes if record["quiet"] else event_stream_false_routes
            scoped[key] = scoped.get(key, 0) + 1
        for event in record["events"]:
            row = class_rows[str(event["class"])]
            row["events"] += 1
            row["detected"] += int(event["detected"])
            row["family_correct"] += int(event["family_correct"])
            row["exact_source"] += int(event["exact_source"])
            row["missed"] += int(not event["detected"])
    return {"records": len(records), "by_class": class_rows,
            "events": sum(x["events"] for x in class_rows.values()),
            "detected": sum(x["detected"] for x in class_rows.values()),
            "family_correct": sum(x["family_correct"] for x in class_rows.values()),
            "exact_source": sum(x["exact_source"] for x in class_rows.values()),
            "extras": extras, "quiet_records": sum(r["quiet"] for r in records),
            "quiet_extras": quiet_extras, "false_alarm_routes": false_routes,
            "quiet_false_alarm_routes": quiet_false_routes,
            "event_stream_false_alarm_routes": event_stream_false_routes}


def _increment(out: dict, group: str, metric: str, value: bool):
    key = f"{group}:{metric}"
    item = out.setdefault(key, {"events": 0, "successes": 0})
    item["events"] += 1
    item["successes"] += int(value)


def compare_records(design: list[dict], ledgers: dict[str, list[dict]]) -> dict:
    from bayes_v3.release import _alarm_code, _event_match
    per_record = {method: [] for method in METHODS}
    paired_events = []
    paired_by_stratum = {}
    paired_by_block = {}
    paired_by_class = {}
    paired_counts = {metric: {"gain": 0, "loss": 0, "tie_success": 0, "tie_failure": 0}
                     for metric in ("detected", "family_correct", "exact_source")}
    for i, condition in enumerate(design):
        for method in METHODS:
            record_data, _ = _event_data(condition, ledgers[method][i].get("alarms", []), i)
            per_record[method].append(record_data)
        p_events = per_record["prior"][i]["events"]
        c_events = per_record["candidate"][i]["events"]
        for j, (prior_event, candidate_event) in enumerate(zip(p_events, c_events, strict=True)):
            paired = {"record": i, "block": per_record["prior"][i]["block"],
                      "stratum": per_record["prior"][i]["stratum"],
                      "event_index": j, "class": prior_event["class"],
                      "truth_source": prior_event["truth_source"],
                      "truth_onset": prior_event["truth_onset"], "outcomes": {}}
            for metric in paired_counts:
                before, after = bool(prior_event[metric]), bool(candidate_event[metric])
                paired["outcomes"][metric] = {"prior": before, "candidate": after,
                                                "gain": bool(after and not before),
                                                "loss": bool(before and not after)}
                cell = paired_counts[metric]
                if after and not before: cell["gain"] += 1
                elif before and not after: cell["loss"] += 1
                elif after: cell["tie_success"] += 1
                else: cell["tie_failure"] += 1
                class_bucket = paired_by_class.setdefault(str(prior_event["class"]), {}).setdefault(metric,
                    {"events": 0, "gain": 0, "loss": 0, "tie_success": 0, "tie_failure": 0})
                class_bucket["events"] += 1
                if after and not before: class_bucket["gain"] += 1
                elif before and not after: class_bucket["loss"] += 1
                elif after: class_bucket["tie_success"] += 1
                else: class_bucket["tie_failure"] += 1
                for axis, key in (("stratum", str(paired["stratum"])),
                                  ("block", str(paired["block"]))):
                    group = paired_by_stratum if axis == "stratum" else paired_by_block
                    bucket = group.setdefault(key, {}).setdefault(metric,
                        {"events": 0, "gain": 0, "loss": 0, "tie_success": 0, "tie_failure": 0})
                    bucket["events"] += 1
                    if after and not before: bucket["gain"] += 1
                    elif before and not after: bucket["loss"] += 1
                    elif after: bucket["tie_success"] += 1
                    else: bucket["tie_failure"] += 1
            paired_events.append(paired)
        if len(p_events) != len(c_events):
            raise RuntimeError(f"truth event alignment differs between readers at record {i}")
    summaries = {method: summarize(per_record[method]) for method in METHODS}
    extra_delta = {"candidate_minus_prior": summaries["candidate"]["extras"] - summaries["prior"]["extras"],
                   "quiet_candidate_minus_prior": summaries["candidate"]["quiet_extras"] - summaries["prior"]["quiet_extras"]}
    return {"summaries": summaries, "per_record": per_record,
            "paired_event_outcomes": paired_events, "paired_counts": paired_counts,
            "paired_by_class": paired_by_class, "paired_by_stratum": paired_by_stratum,
            "paired_by_block": paired_by_block,
            "extra_count_differences": extra_delta,
            "false_alarm_routes": {method: summaries[method]["false_alarm_routes"] for method in METHODS}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--held", type=Path, default=HELD)
    parser.add_argument("--fit", type=Path, default=FIT)
    parser.add_argument("--freeze", type=Path, default=None)
    parser.add_argument("--panel-receipt", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=ROOT / "output/switch_pair/replay")
    parser.add_argument("--reports", type=int, default=None, help="diagnostic prefix; default uses all 720 reports")
    parser.add_argument("--rows", default="all", help="diagnostic record indices; default uses all records")
    args = parser.parse_args()
    args.held = args.held.resolve()
    args.fit = args.fit.resolve()
    args.output = args.output.resolve()
    freeze_path = args.freeze.resolve() if args.freeze else args.fit / "freeze.json"
    if args.output.exists():
        raise FileExistsError(f"preserving previous switch-pair replay: {args.output}")
    runtime = ROOT / "output/reproducibility/runtime"
    freeze, panel = verify_freeze(freeze_path, args.held, args.panel_receipt.resolve() if args.panel_receipt else None)
    files = {k.replace("\\", "/"): v for k, v in freeze["files"].items()}
    raw = np.load(args.held / "pmu.npy", mmap_mode="r", allow_pickle=False)
    reports = raw.shape[1] if args.reports is None else int(args.reports)
    if not 24 <= reports <= raw.shape[1]:
        raise ValueError("reports must include model startup and be within the record")
    rows = list(range(len(raw))) if args.rows == "all" else [int(x) for x in args.rows.split(",")]
    if len(rows) != len(set(rows)) or any(i < 0 or i >= len(raw) for i in rows):
        raise ValueError("rows must be distinct valid held indices")
    import psutil
    available = set(psutil.Process().cpu_affinity())
    if not set(LANES).issubset(available):
        raise RuntimeError(f"required fixed CPU lanes {LANES} unavailable; allowed={sorted(available)}")
    if len(rows) == 0:
        raise ValueError("no records selected")
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / "passes").mkdir()
    started_utc = datetime.now(timezone.utc).isoformat()
    manifest = {"study": "switch_pair_held", "methods": list(METHODS),
        "sequential_passes": True, "held_panel": str(args.held),
        "panel_receipt": panel, "freeze_path": freeze_path.relative_to(ROOT).as_posix(),
        "freeze_sha256": sha(freeze_path), "frozen_file_count": len(files),
        "reports": reports, "full_record_reports": raw.shape[1], "rate_hz": 30,
        "deadline_seconds": 1.5, "delivery": "FIFO one report per call",
        "startup_convention": "native causal prefix; reader constructor excluded; first report available at t=0",
        "fixed_cpu_lanes": list(LANES), "rows": rows,
        "diagnostic_subset": len(rows) != len(raw) or reports != raw.shape[1],
        "truth_blind_prediction": True, "started_utc": started_utc}
    write_new(args.output / "manifest.json", manifest)
    all_ledgers = {}
    pass_summaries = {}
    for method in METHODS:
        verify_frozen_files(files)
        folder = args.output / "passes" / method
        folder.mkdir()
        by_lane = {lane: [record for offset, record in enumerate(rows) if offset % 4 == slot]
                   for slot, lane in enumerate(LANES)}
        pass_started = time.perf_counter()
        telemetry_path = args.output / "logs" / f"host_{method}.jsonl"
        stop_sampling = threading.Event()
        sampler = threading.Thread(target=host_load_sampler,
            args=(telemetry_path, stop_sampling), daemon=True)
        sampler.start()
        try:
            with ProcessPoolExecutor(max_workers=4,
                    mp_context=multiprocessing.get_context("spawn")) as pool:
                futures = [pool.submit(lane_task, method, ids, args.held / "pmu.npy",
                    reports, folder, lane, runtime, files) for lane, ids in by_lane.items() if ids]
                for future in futures:
                    future.result()
        finally:
            stop_sampling.set()
            sampler.join()
        elapsed = time.perf_counter() - pass_started
        row_files = sorted(folder.glob("[0-9][0-9][0-9][0-9].json"))
        row_hashes = {p.name: sha(p) for p in row_files}
        if len(row_hashes) != len(rows):
            raise RuntimeError(f"{method} pass is missing prediction rows")
        verify_frozen_files(files)
        seal = {"method": method, "rows_sha256": row_hashes,
                "frozen_files_verified": True, "frozen_file_drift": [],
                "pmu_sha256": panel["pmu_sha256"], "truth_design_sha256": panel["design_sha256"],
                "eligible_for_blind_claim": False}
        write_new(folder / "prediction_seal.json", seal)
        run_log = args.output / "logs" / f"{method}.jsonl"
        run_log.parent.mkdir(exist_ok=True)
        with run_log.open("x", encoding="utf-8") as log:
            for path in row_files:
                item = json.loads(path.read_text(encoding="utf-8"))
                log.write(json.dumps({k: item.get(k) for k in
                    ("record", "method", "lane", "pid", "status", "started_utc", "finished_utc",
                     "worker_wall_seconds", "compute_seconds", "max_backlog_reports", "failure")}) + "\n")
        rows_data = [json.loads((folder / f"{i:04d}.json").read_text(encoding="utf-8")) for i in rows]
        all_ledgers[method] = rows_data
        telemetry = [json.loads(line) for line in telemetry_path.read_text(encoding="utf-8").splitlines()]
        pass_summaries[method] = {"pass_wall_seconds": elapsed,
            "complete_records": sum(row["status"] == "complete" for row in rows_data),
            "failed_records": sum(row["status"] != "complete" for row in rows_data),
            "sum_compute_seconds": sum(float(row.get("compute_seconds", 0.)) for row in rows_data),
            "mean_record_compute_seconds": float(np.mean([float(row.get("compute_seconds", 0.)) for row in rows_data])),
            "host_load_samples": len(telemetry),
            "mean_system_cpu_percent": float(np.mean([x["system_cpu_percent"] for x in telemetry])) if telemetry else None,
            "max_system_cpu_percent": float(max(x["system_cpu_percent"] for x in telemetry)) if telemetry else None,
            "minimum_available_memory_bytes": min((x["available_memory_bytes"] for x in telemetry), default=None),
            "mean_available_memory_bytes": float(np.mean([x["available_memory_bytes"] for x in telemetry])) if telemetry else None,
            "host_load_log": f"output/switch_pair/replay/logs/host_{method}.jsonl"}
    # Do not open held design until both independent prediction passes are sealed.
    verify_frozen_files(files)
    for method in METHODS:
        folder = args.output / "passes" / method
        seal = json.loads((folder / "prediction_seal.json").read_text(encoding="utf-8"))
        if any(sha(folder / name) != digest for name, digest in seal["rows_sha256"].items()):
            raise RuntimeError(f"prediction ledger failed seal verification: {method}")
    if sha(args.held / "pmu.npy") != panel["pmu_sha256"] or sha(args.held / "design.json") != panel["design_sha256"]:
        raise RuntimeError("held panel changed before label scoring")
    label_seal = {"design_sha256": panel["design_sha256"],
        "prediction_seals": {method: sha(args.output / "passes" / method / "prediction_seal.json")
                             for method in METHODS},
        "opened_after_both_prediction_seals": True}
    write_new(args.output / "label_seal.json", label_seal)
    from reproducibility import bootstrap
    bootstrap.activate(runtime)
    raw_design = json.loads((args.held / "design.json").read_text(encoding="utf-8"))
    design = [dict(row, block=int(row.get("global_block_index", row.get("block", -1))))
              for row in raw_design]
    if len(design) != len(raw) or any(int(row.get("block", -1)) < 0 for row in design):
        raise ValueError("held design rows or global block indices are inconsistent")
    selected_design = [design[i] for i in rows]
    compared = compare_records(selected_design, all_ledgers)
    failures = {method: [{"record": row["record"], "failure": row.get("failure"),
                          "started_utc": row.get("started_utc"), "finished_utc": row.get("finished_utc")}
                         for row in all_ledgers[method] if row["status"] != "complete"]
                for method in METHODS}
    result = {"schema": 1, "study": "switch_pair_held", "development_or_held_validation": True,
        "eligible_for_blind_claim": False, "manifest": manifest,
        "pass_timing": pass_summaries, "paired_comparison": compared,
        "failures": failures, "auditable_logs": {m: f"output/switch_pair/replay/logs/{m}.jsonl" for m in METHODS},
        "all_predictions_sealed_before_truth": True,
        "finished_utc": datetime.now(timezone.utc).isoformat()}
    write_new(args.output / "comparison.json", clean(result))
    reproducibility_dir = ROOT / "reproducibility/switch_pair"
    reproducibility_dir.mkdir(parents=True, exist_ok=True)
    if args.output.resolve() == ROOT / "output/switch_pair/replay":
        write_new(reproducibility_dir / "comparison.json", clean(result))
    if sha(args.held / "pmu.npy") != panel["pmu_sha256"] or sha(args.held / "design.json") != panel["design_sha256"]:
        raise RuntimeError("held panel changed during scoring")
    verify_frozen_files(files)
    print(json.dumps({"methods": pass_summaries,
                      "paired_counts": compared["paired_counts"],
                      "extra_count_differences": compared["extra_count_differences"],
                      "failures": {k: len(v) for k, v in failures.items()}}, sort_keys=True))


if __name__ == "__main__":
    main()
