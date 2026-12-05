"""Sequential, sealed elapsed-time replay for the asset decision study.

The script is intentionally isolated from cli/native_development.py: previous
frozen studies keep their original executable and hashes. Predictions for all
selected methods are sealed before this program reads CAL design labels.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import uuid
import zipfile

for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[key] = "1"

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
METHODS = ("prior", "proposed", "refitted_trees")
LANES = (13, 18, 17, 14)
RUNTIME_REL = "output/reproducibility/runtime"
RUNTIME_USED = ("src/andes_paired_torque_dec01.py",
                "src/bayes_v3/native_bank.json", "src/bayes_v3/native_bank.npz",
                "src/seven_trees.py", "src/bayes_v3/electrical.py",
                "src/bayes_v3/torque_innovation.py")
MODEL_SOURCES = ("cli/asset_replay.py", "reproducibility/fifo_replay.py",
    "reproducibility/bootstrap.py", "models/asset_decision.py", "models/asset_evidence.py",
    "models/rival_reader.py", "models/rival_evidence.py", "models/review_controls.py",
    "models/andes_controls.py", "cli/asset_fit.py",
    "reproducibility/asset_decision/decision_protocol.json",
    "output/reproducibility/runtime/src/bayes_v3/release.py")
PRIOR_WEIGHTS = "output/rival_study/weights/rival/rival.joblib"
TREE_WEIGHTS = "output/rival_study/weights/trees/trees.joblib"
PROVENANCE_FILES = ("reproducibility/asset_decision/protocol.json",
    "reproducibility/asset_decision/results.json",
    "reproducibility/asset_decision/failed_conditions.json",
    "reproducibility/asset_decision/design_addendum.json",
    "reproducibility/asset_decision/decision_protocol.json",
    "reproducibility/asset_decision/combined_receipt.json",
    "reproducibility/asset_decision/recovery_stratum/protocol.json",
    "reproducibility/asset_decision/recovery_stratum/results.json",
    "reproducibility/asset_decision/recovery_stratum/failed_conditions.json",
    "reproducibility/asset_decision/recovery_stratum/combined_receipt.json",
    "output/asset_decision/historical_recount.json")


def sha(path: Path) -> str:
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def digest_tree(folder: Path) -> dict[str, str]:
    return {p.relative_to(folder).as_posix(): sha(p)
            for p in sorted(folder.rglob("*")) if p.is_file()
            and "__pycache__" not in p.parts and p.suffix not in (".pyc", ".pyo")}


def runtime_hashes(runtime: Path) -> dict[str, str]:
    manifest_path = runtime / "runtime_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    expected = manifest.get("files", {})
    assets = {"runtime_manifest.json": sha(manifest_path)}
    for name in RUNTIME_USED:
        if name not in expected:
            raise RuntimeError(f"required runtime asset is not pinned by manifest: {name}")
        path = runtime.joinpath(*Path(name).parts)
        digest = sha(path)
        if digest != expected[name]:
            raise RuntimeError(f"pinned runtime asset mismatch for {name}")
        assets[name] = digest
    return assets


def selected_weight_hashes(weights: Path) -> dict[str, dict[str, str]]:
    paths = {"prior": ROOT / PRIOR_WEIGHTS,
             "refitted_trees": ROOT / TREE_WEIGHTS,
             "proposed_rival": weights / "rival.joblib",
             "proposed_policy": weights / "policy.json",
             "prior_calibration": ROOT / "output/rival_study/weights/rival/fit.json",
             "trees_calibration": ROOT / "output/rival_study/weights/trees/fit.json",
             "threshold_calibration_pmu": ROOT / "output/rival_study/estimation/calibration/pmu.npy",
             "threshold_calibration_design": ROOT / "output/rival_study/estimation/calibration/design.json",
             "threshold_calibration_split": ROOT / "output/rival_study/estimation/split.json",
             "threshold_calibration_fit_freeze": ROOT / "output/rival_study/fit_freeze.json"}
    proposed_receipt = next((weights / name for name in
        ("calibration.json", "fit.json", "fit_receipt.json", "calibration_receipt.json")
        if (weights / name).is_file()), None)
    if proposed_receipt is None:
        raise FileNotFoundError(f"proposed fit needs a calibration receipt with its selected extras: {weights}")
    paths["proposed_calibration"] = proposed_receipt
    result = {}
    for key, path in paths.items():
        if not path.is_file():
            raise FileNotFoundError(f"required frozen model asset missing: {path}")
        result[key] = {path.relative_to(ROOT).as_posix(): sha(path)}
    return result


def find_selected_calibration(doc, path="root"):
    selected = []
    if isinstance(doc, dict):
        value = doc.get("selected")
        if isinstance(value, dict) and "extras" in value:
            selected.append((path + ".selected", value))
        for key, item in doc.items():
            if isinstance(item, (dict, list)):
                selected.extend(find_selected_calibration(item, path + "." + str(key)))
    elif isinstance(doc, list):
        for index, item in enumerate(doc):
            selected.extend(find_selected_calibration(item, f"{path}[{index}]"))
    return selected


def calibration_selections(weights: Path) -> dict:
    prior = json.loads((ROOT / "output/rival_study/weights/rival/fit.json").read_text(encoding="utf-8"))
    trees = json.loads((ROOT / "output/rival_study/weights/trees/fit.json").read_text(encoding="utf-8"))
    receipt = next(weights / name for name in
        ("calibration.json", "fit.json", "fit_receipt.json", "calibration_receipt.json")
        if (weights / name).is_file())
    proposed = json.loads(receipt.read_text(encoding="utf-8"))
    selections = {
        "prior": prior["results"]["calibration"]["hybrid"]["selected"],
        "refitted_trees": trees["results"]["calibration"]["selected"],
    }
    if "selected_calibration" in proposed:
        policy = json.loads((weights / "policy.json").read_text(encoding="utf-8"))
        if proposed.get("selected") != policy:
            raise ValueError("proposed calibration receipt selected policy differs from policy.json")
        receipt_sources = proposed.get("sources")
        if not isinstance(receipt_sources, dict) or not receipt_sources:
            raise ValueError("proposed calibration receipt has no authenticated source hashes")
        for rel, expected in receipt_sources.items():
            path = ROOT / rel
            if not path.is_file() or sha(path) != expected:
                raise ValueError(f"proposed calibration source hash mismatch: {rel}")
        family_weights = proposed.get("family_weights")
        prior_artifact = ROOT / PRIOR_WEIGHTS
        if family_weights != sha(prior_artifact):
            raise ValueError("proposed calibration receipt is not bound to the frozen family weights")
        calibration_inputs = proposed.get("threshold_calibration_inputs")
        calibration_folder = ROOT / "output/rival_study/estimation/calibration"
        if not isinstance(calibration_inputs, dict) or any(
                calibration_inputs.get(name) != sha(calibration_folder / name)
                for name in ("pmu.npy", "design.json")):
            raise ValueError("proposed calibration receipt does not match frozen calibration data")
        proposed_selected = [("root.selected_calibration", proposed["selected_calibration"])]
    else:
        proposed_selected = find_selected_calibration(proposed)
    if len(proposed_selected) != 1:
        raise ValueError(f"proposed fit receipt must expose exactly one selected calibration point: {receipt}")
    selections["proposed"] = {**proposed_selected[0][1], "receipt_path": receipt.relative_to(ROOT).as_posix(),
                               "selection_path": proposed_selected[0][0]}
    for method, value in selections.items():
        value["within_shared_calibration_budget"] = int(value["extras"]) <= 7
    return {"max_extras": 7, "methods": selections,
            "all_methods_within_budget": all(value["within_shared_calibration_budget"] for value in selections.values()),
            "rule": "retain frozen calibration selections and report any budget failure; never retune on held CAL"}


def verify_combined_receipt(pmu_path: Path, design_path: Path) -> dict:
    rel = "reproducibility/asset_decision/combined_receipt.json"
    receipt = json.loads((ROOT / rel).read_text(encoding="utf-8"))
    observed = {"combined_array_sha256": sha(pmu_path),
                "combined_design_sha256": sha(design_path)}
    for key, actual in observed.items():
        if receipt.get(key) != actual:
            raise RuntimeError(f"combined data fails its receipt check: {key}")
    raw = np.load(pmu_path, mmap_mode="r", allow_pickle=False)
    if list(raw.shape) != receipt.get("shape") or len(raw) != receipt.get("rows"):
        raise RuntimeError("combined PMU shape/row count differs from its receipt")
    return {"receipt": rel, "receipt_sha256": sha(ROOT / rel),
            "observed": observed, "shape": list(raw.shape), "rows": len(raw)}


def verify_bundle(path: Path) -> dict:
    with zipfile.ZipFile(path, "r") as archive:
        hashes = json.loads(archive.read("bundle/HASHES.json"))
        names = set(archive.namelist())
        mismatches = [name for name, digest in hashes.items()
                      if name not in names or hashlib.sha256(archive.read(name)).hexdigest() != digest]
        if mismatches or len(hashes) != len(names) - 1:
            raise RuntimeError(f"portable evidence bundle failed its member digest check: {mismatches[:5]}")
        return {"archive_sha256": sha(path), "members": len(hashes), "verified": True}


def save_new(path: Path, obj) -> None:
    if path.exists():
        raise FileExistsError(f"preserving prior replay output: {path}")
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    with tmp.open("x", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, sort_keys=True, allow_nan=False)
        f.write("\n")
    os.rename(tmp, path)


def json_safe(x):
    if isinstance(x, dict): return {str(k): json_safe(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)): return [json_safe(v) for v in x]
    if isinstance(x, np.ndarray): return json_safe(x.tolist())
    if isinstance(x, np.integer): return int(x)
    if isinstance(x, (np.floating, float)):
        return float(x) if np.isfinite(x) else None
    return x


def model_for(method: str, weights: Path):
    if method == "prior":
        import joblib
        return joblib.load(ROOT / "output/rival_study/weights/rival/rival.joblib").new_stream(mode="hybrid")
    if method == "proposed":
        from models.asset_decision import build
        return build(weights)
    if method == "refitted_trees":
        from models.review_controls import build
        return build(ROOT / "output/rival_study/weights/trees", kind="trees")
    raise ValueError(method)


def predict_row(method: str, record: int, pmu_path: Path, reports: int,
                destination: Path, lane: int, weights: Path, runtime: Path):
    import psutil
    from reproducibility.fifo_replay import replay_fifo, ReplayFailure
    p = psutil.Process()
    if lane not in p.cpu_affinity():
        raise RuntimeError(f"required CPU lane {lane} is unavailable")
    p.cpu_affinity([lane])
    from reproducibility import bootstrap
    bootstrap.activate(runtime)
    raw = np.load(pmu_path, mmap_mode="r", allow_pickle=False)
    row = {"record": record, "method": method, "lane": lane,
           "status": "complete", "alarms": []}
    try:
        model = model_for(method, weights)
        try:
            replay = replay_fifo(model, np.asarray(raw[record, :reports]), record, rate_hz=30)
        except ReplayFailure as exc:
            replay = exc.partial
            row["status"] = "failed"
            row["failure"] = f"{type(exc).__name__}: {exc}"
        row.update(replay)
        row["alarms"] = replay.get("alarms", [])
        row["compute_seconds"] = sum(float(c["call_duration_seconds"]) for c in replay.get("calls", []))
        row["max_backlog_reports"] = replay.get("max_backlog_reports", 0)
    except Exception as exc:
        row["status"] = "failed"
        row["failure"] = f"{type(exc).__name__}: {exc}"
    save_new(destination, json_safe(row))


def predict_lane(method: str, records: list[int], pmu_path: Path, reports: int,
                 folder: Path, lane: int, weights: Path, runtime: Path):
    for record in records:
        predict_row(method, record, pmu_path, reports,
                    folder / f"{record:04d}.json", lane, weights, runtime)


def incidence_counts(condition: dict, alarms: list[dict], record: int) -> dict:
    from bayes_v3.release import _event_match, _alarm_code, _source_exact
    truth = condition.get("truth", [])
    matched, unused = _event_match(truth, alarms, 30., 1.5)
    class_counts = {str(code): {"events": 0, "detected": 0, "family": 0, "joint": 0}
                    for code in range(1, 8)}
    confusion = np.zeros((8, 8), dtype=int)
    for event, alarm in matched:
        code = int(event["code"])
        family = alarm is not None and int(alarm.get("code", 0)) == code
        exact = family and _source_exact(event, alarm)
        predicted = _alarm_code(alarm)
        confusion[code, predicted] += 1
        stats = class_counts[str(code)]
        stats["events"] += 1
        stats["detected"] += int(alarm is not None)
        stats["family"] += int(family)
        stats["joint"] += int(exact)
    extras = [alarms[j] for j in sorted(unused)]
    for alarm in extras:
        code = _alarm_code(alarm)
        if code:
            confusion[0, code] += 1
    return {"record": record, "block": int(condition["block"]),
        "parent": condition.get("parent"), "arm": condition.get("arm"),
        "counts": {"events": len(truth), "detected": sum(x["detected"] for x in class_counts.values()),
            "family": sum(x["family"] for x in class_counts.values()),
            "joint": sum(x["joint"] for x in class_counts.values()),
            "extras": len(extras), "quiet_extras": len(extras) if not truth else 0},
        "by_class": class_counts, "confusion": confusion.tolist(),
        "quiet_record": not bool(truth)}


def aggregate_incidence(records: list[dict]) -> dict:
    totals = {k: 0 for k in ("events", "detected", "family", "joint", "extras", "quiet_extras")}
    by_class = {str(code): {"events": 0, "detected": 0, "family": 0, "joint": 0}
                for code in range(1, 8)}
    confusion = np.zeros((8, 8), dtype=int)
    for row in records:
        for key, value in row["counts"].items(): totals[key] += int(value)
        confusion += np.asarray(row["confusion"], dtype=int)
        for code in by_class:
            for key, value in row["by_class"][code].items(): by_class[code][key] += int(value)
    events = totals["events"]
    tp = np.diag(confusion)[1:8]
    denom = confusion[1:8, :].sum(axis=1) + confusion[:, 1:8].sum(axis=0)
    macro_f1 = float((2 * tp / np.maximum(denom, 1)).mean())
    metrics = {"detection": totals["detected"] / events if events else None,
        "family": totals["family"] / events if events else None,
        "joint": totals["joint"] / events if events else None,
        "macro_f1": macro_f1, "extras": totals["extras"]}
    return {"records": len(records), "counts": totals, "by_class": by_class,
        "confusion": confusion.tolist(), "metrics_from_aggregate_counts": metrics}


def incidence_groups(condition: dict) -> list[str]:
    truth = condition.get("truth", [])
    groups = ["quiet" if not truth else "event"]
    intervals = sorted((int(e.get("onset", 0)), int(e.get("end", e.get("onset", 0)))) for e in truth)
    if any(intervals[i][0] <= intervals[i-1][1] for i in range(1, len(intervals))):
        groups.append("overlap")
    else:
        groups.append("nonoverlap")
    if any(int(e.get("code", 0)) in (1, 2, 4) and
           any(int(later.get("onset", 0)) > int(e.get("end", e.get("onset", 0)))
               for later in truth if later is not e) for e in truth):
        groups.append("post_clearance_recovery")
    return groups


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--development-dir", type=Path, default=ROOT / "output/asset_decision/combined/seven")
    ap.add_argument("--weights", type=Path, default=ROOT / "output/asset_decision/fit")
    ap.add_argument("--output", type=Path, default=ROOT / "output/asset_decision/replay")
    ap.add_argument("--reports", type=int, default=None, help="FIFO replay prefix length; defaults to full PMU exposure")
    args = ap.parse_args()
    args.development_dir = args.development_dir.resolve()
    args.weights = args.weights.resolve()
    args.output = args.output.resolve()
    try:
        args.output.relative_to(ROOT)
    except ValueError as exc:
        raise ValueError("portable verified replay output must be inside the workspace") from exc
    cal = args.development_dir / "cal"
    pmu_path, design_path = cal / "pmu.npy", cal / "design.json"
    if args.output.exists():
        raise FileExistsError(f"preserving prior asset replay: {args.output}")
    if not pmu_path.is_file() or not design_path.is_file():
        raise FileNotFoundError(f"held development inputs are incomplete: {cal}")
    import psutil
    available = set(psutil.Process().cpu_affinity())
    if not set(LANES).issubset(available):
        raise RuntimeError(f"required fixed CPU lanes {LANES} unavailable; allowed={sorted(available)}")
    raw = np.load(pmu_path, mmap_mode="r", allow_pickle=False)
    reports = raw.shape[1] if args.reports is None else args.reports
    if not 24 <= reports <= raw.shape[1]:
        raise ValueError("reports must include startup and remain within each record")
    weights = args.weights
    methods = list(METHODS)
    # Freeze exact inputs before dispatch. Hash design bytes now without parsing
    # labels; the design is opened only after all three prediction seals validate.
    pmu_digest, design_digest = sha(pmu_path), sha(design_path)
    runtime = ROOT / RUNTIME_REL
    source_paths = [ROOT / rel for rel in MODEL_SOURCES]
    if any(not p.is_file() for p in source_paths) or not (runtime / "runtime_manifest.json").is_file():
        missing = [str(p) for p in source_paths if not p.is_file()]
        raise FileNotFoundError(f"required replay/model sources are missing: {missing}")
    sources = {p.relative_to(ROOT).as_posix(): sha(p) for p in source_paths}
    weights_hashes = selected_weight_hashes(weights)
    selections = calibration_selections(weights)
    runtime_assets = runtime_hashes(runtime)
    from reproducibility import bootstrap
    runtime_requirement = {"archive_url": bootstrap.ARCHIVE_URL,
        "release_archive_sha256": bootstrap.ARCHIVE_SHA256,
        "runtime_manifest_sha256": runtime_assets["runtime_manifest.json"],
        "verified_manifest_dependencies": {name: runtime_assets[name] for name in RUNTIME_USED}}
    combined_data_receipt = verify_combined_receipt(pmu_path, design_path)
    provenance = {rel: sha(ROOT / rel) for rel in PROVENANCE_FILES if (ROOT / rel).is_file()}
    assets = {"weights_sha256": weights_hashes, "runtime_sha256": runtime_assets,
              "pmu_sha256": pmu_digest, "design_sha256": design_digest,
              "provenance_sha256": provenance}
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / "passes").mkdir()
    provenance_dir = args.output / "provenance"
    provenance_dir.mkdir()
    for rel in provenance:
        dest = provenance_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, dest)
    save_new(provenance_dir / "source_hashes.json", provenance)
    manifest = dict(schema=1, study="asset_decision", development_only=True,
        methods=methods, sequential_passes=True, held_development=str(args.development_dir / "cal"),
        pmu_sha256=assets["pmu_sha256"], reports=reports, hz=30, deadline_seconds=1.5,
        delivery="FIFO_one_report_per_call", cpu_lanes=list(LANES), workers=4,
        same_exposure_reports=reports, calibration_false_alarm_budget=7,
        calibration_selections=selections,
        combined_data_receipt=combined_data_receipt,
        runtime_archive_requirement=runtime_requirement,
        budget_rule="use the already frozen <=7 calibration-extras selections; do not retune on held CAL",
        sources_sha256=sources, assets_sha256=assets,
        integration_receipts={"protocol": provenance.get(PROVENANCE_FILES[0]),
            "results": provenance.get(PROVENANCE_FILES[1]),
            "failed_conditions": provenance.get(PROVENANCE_FILES[2]),
            "design_addendum": provenance.get(PROVENANCE_FILES[3]),
            "decision_protocol": provenance.get(PROVENANCE_FILES[4])},
        failed_conditions_preserved_separately=True, prediction_rows_are_truth_blind=True)
    save_new(args.output / "manifest.json", manifest)
    n = len(raw)
    # Sequential methods; within each pass use fixed-lane worker assignment.
    from concurrent.futures import ProcessPoolExecutor
    import multiprocessing
    for method in methods:
        folder = args.output / "passes" / method
        folder.mkdir()
        by_lane = {lane: [i for i in range(n) if i % 4 == j]
                   for j, lane in enumerate(LANES)}
        with ProcessPoolExecutor(max_workers=4,
                mp_context=multiprocessing.get_context("spawn")) as pool:
            futures = [pool.submit(predict_lane, method, ids, pmu_path, reports,
                                   folder, lane, weights, runtime)
                       for lane, ids in by_lane.items() if ids]
            for future in futures: future.result()
        row_hashes = {p.name: sha(p) for p in sorted(folder.glob("*.json"))}
        drift = {name: (sha(ROOT / name) != value) for name, value in sources.items()}
        current_assets = {"weights_sha256": selected_weight_hashes(weights),
                          "runtime_sha256": runtime_hashes(runtime),
                          "pmu_sha256": sha(pmu_path), "design_sha256": sha(design_path),
                          "provenance_sha256": {rel: sha(ROOT / rel) for rel in provenance}}
        seal = dict(method=method, rows_sha256=row_hashes, source_drift=drift,
                    assets_drift=current_assets != assets, eligible_for_blind_claim=False)
        save_new(folder / "prediction_seal.json", seal)
        failures_dir = args.output / "failures"
        failures_dir.mkdir(exist_ok=True)
        failed_rows = [json.loads((folder / name).read_text(encoding="utf-8"))
                       for name in row_hashes
                       if json.loads((folder / name).read_text(encoding="utf-8")).get("status") != "complete"]
        save_new(failures_dir / f"{method}.json", failed_rows)
        if any(drift.values()) or current_assets != assets:
            raise RuntimeError(f"frozen source, model assets, or held PMU changed during {method} pass")
        if len(row_hashes) != n:
            raise RuntimeError(f"{method} produced an incomplete row ledger")
    # Labels become accessible only after all three immutable prediction seals validate.
    for method in methods:
        folder = args.output / "passes" / method
        seal = json.loads((folder / "prediction_seal.json").read_text(encoding="utf-8"))
        for name, digest in seal["rows_sha256"].items():
            if sha(folder / name) != digest:
                raise RuntimeError(f"sealed prediction changed before label scoring: {method}/{name}")
    if (sha(pmu_path) != assets["pmu_sha256"] or sha(design_path) != assets["design_sha256"]
            or any(sha(ROOT / k) != v for k, v in sources.items())):
        raise RuntimeError("frozen source or held PMU changed before label scoring")
    save_new(args.output / "label_seal.json", dict(design_file="design.json",
        design_sha256=design_digest, prediction_seals={m: sha(args.output / "passes" / m / "prediction_seal.json") for m in methods}))
    from reproducibility import bootstrap
    bootstrap.activate(runtime)
    raw_design = json.loads(design_path.read_text(encoding="utf-8"))
    design = [dict(row, block=int(row["global_block_index"])) if "global_block_index" in row
              else dict(row, block=int(row["block"])) for row in raw_design]
    if len(design) != n:
        raise ValueError("PMU row count and design row count differ")
    from bayes_v3.release import _score_reader
    pass_rows = {}
    for method in methods:
        folder = args.output / "passes" / method
        pass_rows[method] = [json.loads((folder / f"{i:04d}.json").read_text(encoding="utf-8")) for i in range(n)]
        incidence = [incidence_counts(condition, pass_rows[method][i].get("alarms", []), i)
                     for i, condition in enumerate(design)]
        scored = aggregate_incidence(incidence)
        if scored["counts"]["events"]:
            scored["full_release_score"] = _score_reader(design,
                [dict(record=i, replay={"alarms": r.get("alarms", [])})
                 for i, r in enumerate(pass_rows[method])], rate_hz=30, deadline_s=1.5,
                 block_count=max(int(row["block"]) for row in design) + 1)
        scored.update(method=method, failures=sum(r["status"] != "complete" for r in pass_rows[method]),
                      total_compute_seconds=sum(r.get("compute_seconds", 0.) for r in pass_rows[method]),
                      same_exposure_reports=reports, development_only=True, eligible_for_blind_claim=False)
        misses = []
        for record, condition in enumerate(design):
            paired_row = incidence[record]
            # Exact event details use the same matcher as the population scorer.
            from bayes_v3.release import _event_match, _source_exact
            truth = condition.get("truth", [])
            matched, _ = _event_match(truth, pass_rows[method][record].get("alarms", []), 30., 1.5)
            for event, alarm in matched:
                family = alarm is not None and int(alarm.get("code", 0)) == int(event["code"])
                if not family or not _source_exact(event, alarm):
                    misses.append({"record": record, "block": paired_row["block"],
                        "truth": event, "alarm": alarm,
                        "miss_type": "not_detected" if alarm is None else
                            "wrong_family" if not family else "wrong_site_or_source"})
        save_new(folder / "exact_misses.json", misses)
        scored["incidence_rows"] = incidence
        save_new(folder / "scores.json", json_safe(scored))
    # Compare paired incidence counts within block and overlap/recovery strata.
    stratified = {}
    dimensions = {"all": ["all"] * n,
        "block": [str(int(row["block"])) for row in design]}
    groups_by_record = [incidence_groups(row) for row in design]
    for group in sorted({g for gs in groups_by_record for g in gs}):
        dimensions[group] = [group if group in gs else None for gs in groups_by_record]
    for dimension, keys in dimensions.items():
        for key in sorted({x for x in keys if x is not None}):
            indices = [i for i, value in enumerate(keys) if value == key]
            reference = aggregate_incidence([incidence_counts(design[i], pass_rows["prior"][i].get("alarms", []), i) for i in indices])
            stratified.setdefault(dimension, {})[key] = {"records": len(indices), "reference_prior": reference}
            for method in methods[1:]:
                other = aggregate_incidence([incidence_counts(design[i], pass_rows[method][i].get("alarms", []), i) for i in indices])
                count_delta = {name: other["counts"][name] - reference["counts"][name]
                               for name in reference["counts"]}
                stratified[dimension][key][method] = {"counts": other["counts"], "count_delta_vs_prior": count_delta,
                    "paired_record_count_deltas": [{name: incidence_counts(design[i], pass_rows[method][i].get("alarms", []), i)["counts"][name] -
                       incidence_counts(design[i], pass_rows["prior"][i].get("alarms", []), i)["counts"][name]
                       for name in reference["counts"]} for i in indices]}
    save_new(args.output / "paired_differences.json", json_safe({"reference":"prior",
        "paired_by_block_and_stratum":stratified, "records":n, "exposure_reports":reports,
        "comparison_basis":"paired event incidence counts; no per-record macro-F1 averaging"}))
    summary = {m: json.loads((args.output / "passes" / m / "scores.json").read_text(encoding="utf-8"))
               for m in methods}
    save_new(args.output / "report.json", json_safe({"methods":summary, "paired_differences":"paired_differences.json",
        "all_prediction_seals_validated_before_truth":True, "same_exposure_reports":reports,
        "development_only":True, "eligible_for_blind_claim":False}))
    if sha(design_path) != design_digest or sha(pmu_path) != assets["pmu_sha256"]:
        raise RuntimeError("held CAL data changed during scoring")
    if any(sha(ROOT / name) != digest for name, digest in sources.items()):
        raise RuntimeError("model or replay source changed during scoring")
    if (selected_weight_hashes(weights) != assets["weights_sha256"] or
            runtime_hashes(runtime) != assets["runtime_sha256"]):
        raise RuntimeError("model weights/runtime assets changed during scoring")
    # Portable evidence bundle: exact source/asset/data bytes plus immutable rows,
    # seals, and scored reports. Hashes are repeated in the ZIP index.
    with zipfile.ZipFile(args.output / "verified_bundle.zip", "x",
                         compression=zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
        members = {}
        inputs = {p.relative_to(ROOT).as_posix(): p for p in source_paths}
        inputs.update({pmu_path.relative_to(ROOT).as_posix(): pmu_path,
                       design_path.relative_to(ROOT).as_posix(): design_path})
        for names in assets["weights_sha256"].values():
            for name in names: inputs[name] = ROOT / name
        inputs.update({(runtime / name).relative_to(ROOT).as_posix(): runtime / name
                       for name in (*RUNTIME_USED, "runtime_manifest.json")})
        inputs.update({p.relative_to(ROOT).as_posix(): p for p in provenance_dir.rglob("*") if p.is_file()})
        inputs.update({p.relative_to(ROOT).as_posix(): p for p in args.output.rglob("*")
                       if p.is_file() and p.name != "verified_bundle.zip"})
        for name, path in sorted(inputs.items()):
            archive.write(path, arcname=name)
            members[name] = sha(path)
        archive.writestr("bundle/HASHES.json", json.dumps(members, indent=2, sort_keys=True) + "\n")
    bundle_receipt = verify_bundle(args.output / "verified_bundle.zip")
    save_new(args.output / "verified_bundle.receipt.json", bundle_receipt)


if __name__ == "__main__":
    main()
