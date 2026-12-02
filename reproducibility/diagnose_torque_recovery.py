"""Posthoc torque/recovery diagnostics for a fully scored, sealed ANDES7 run.

This report never changes primary predictions or scores. It requires the
primary score result and every scored reader's prediction seal before reading
the blinded design. Its PMU-clock counterfactual is descriptive and must not
be used to tune the frozen reader or its threshold.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from reproducibility import bootstrap

N_RECORDS = 555
RATE_HZ = 30.0
DEADLINE_S = 1.5
IDENTITY_FIELDS = ("closure_sha256", "panel_sha256", "data_seal_sha256", "draw_sha256")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def row_digest(row: dict) -> str:
    return hashlib.sha256(canonical({k: v for k, v in row.items() if k != "sha256"})).hexdigest()


def verify_outputs_before_truth(run: Path):
    """Verify result, score ledgers and prediction seals without opening blind truth."""
    results_path = run / "scores/results.json"
    if not results_path.is_file():
        raise FileNotFoundError(f"primary scores are not complete: {results_path}")
    results = read_json(results_path)
    readers = results.get("readers")
    if not isinstance(readers, dict) or len(readers) < 2:
        raise ValueError("results.json must contain at least two scored readers")
    methods = sorted(readers)

    predictions: dict[str, list[dict]] = {}
    for method in methods:
        folder = run / "predictions" / method
        seal_path = folder / "seal.json"
        if not seal_path.is_file():
            raise FileNotFoundError(f"prediction seal is missing for {method}: {seal_path}")
        seal = read_json(seal_path)
        expected_identity = {key: results[key] for key in IDENTITY_FIELDS}
        expected_identity["method"] = method
        if seal.get("identity") != expected_identity:
            raise ValueError(f"prediction seal identity does not match scored run: {method}")
        file_hashes = seal.get("files")
        expected_names = {f"{i:04}.json" for i in range(N_RECORDS)}
        if not isinstance(file_hashes, dict) or set(file_hashes) != expected_names:
            raise ValueError(f"prediction seal record set/count invalid: {method}")
        rows = []
        for i in range(N_RECORDS):
            path = folder / f"{i:04}.json"
            if not path.is_file() or sha256(path) != file_hashes[path.name]:
                raise ValueError(f"prediction row digest mismatch: {method}/{path.name}")
            row = read_json(path)
            if row.get("identity") != expected_identity or row.get("record") != i:
                raise ValueError(f"prediction row identity mismatch: {method}/{path.name}")
            if row.get("sha256") != row_digest(row):
                raise ValueError(f"prediction row internal digest mismatch: {method}/{path.name}")
            alarms = row.get("alarms")
            if not isinstance(alarms, list):
                raise ValueError(f"prediction row has no alarm list: {method}/{path.name}")
            rows.append(row)
        predictions[method] = rows

    # A compact score ledger contains truth labels, so do not open it until
    # every scored reader's prediction seal and every prediction row verify.
    score_ledgers = {}
    for method in methods:
        path = run / "scores" / f"{method}_ledger.json"
        if not path.is_file():
            raise FileNotFoundError(f"scored ledger is missing for {method}: {path}")
        score_ledgers[method] = read_json(path)

    return results, score_ledgers, predictions


def _event_kind(event: dict, truth: list[dict]) -> str | None:
    """Classify torque as post-clearance fault/open using only truth after gates."""
    onset = int(event.get("onset", 0))
    prior = [e for e in truth if int(e.get("code", 0)) in (1, 2)
             and int(e.get("end", e.get("onset", 0))) <= onset]
    if not prior:
        return None
    initiating = max(prior, key=lambda e: (int(e.get("end", e.get("onset", 0))), int(e.get("onset", 0))))
    return "after_fault" if int(initiating["code"]) == 1 else "after_opening"


def _counts_for_postclearance_torque(ledger: list[dict]) -> dict:
    totals = {kind: {"events": 0, "matched_any_alarm": 0, "matched_class3": 0,
                     "matched_exact_source": 0, "matched_class3_and_source": 0}
              for kind in ("after_fault", "after_opening")}
    for record in ledger:
        truth = record.get("truth", [])
        for match in record.get("events", []):
            event = match.get("truth", {})
            if int(event.get("code", 0)) != 3:
                continue
            kind = _event_kind(event, truth)
            if kind is None:
                continue
            row = totals[kind]
            row["events"] += 1
            alarm = match.get("alarm")
            if alarm is None:
                continue
            row["matched_any_alarm"] += 1
            class_ok = int(alarm.get("code", 0)) == 3
            source_ok = str(alarm.get("source", "")) == str(event.get("source", ""))
            row["matched_class3"] += int(class_ok)
            row["matched_exact_source"] += int(source_ok)
            row["matched_class3_and_source"] += int(class_ok and source_ok)
    return totals


def _counterfactual_rows(predictions: list[dict]) -> list[dict]:
    rows = []
    for row in predictions:
        alarms = []
        for alarm in row["alarms"]:
            if "published" not in alarm:
                raise ValueError(f"cannot form PMU-clock counterfactual: alarm lacks published report in record {row['record']}")
            item = dict(alarm)
            item["publish_call_end_seconds"] = float(item["published"]) / RATE_HZ
            alarms.append(item)
        rows.append({"record": row["record"], "replay": {"alarms": alarms}})
    return rows


def _event_clock_comparison(design: list[dict], actual_rows: list[dict], counterfactual_rows: list[dict], event_match):
    counts = {kind: {"events": 0, "actual_matched_any": 0, "pmu_clock_matched_any": 0,
                     "actual_class3": 0, "pmu_clock_class3": 0,
                     "actual_class3_exact_source": 0, "pmu_clock_class3_exact_source": 0,
                     "rescued_by_pmu_clock": 0, "actual_only": 0, "missed_under_both_clocks": 0}
              for kind in ("after_fault", "after_opening")}
    for truth_row, actual, cf in zip(design, actual_rows, counterfactual_rows, strict=True):
        truth = truth_row.get("truth", [])
        actual_matches, _ = event_match(truth, actual["replay"]["alarms"], RATE_HZ, DEADLINE_S)
        cf_matches, _ = event_match(truth, cf["replay"]["alarms"], RATE_HZ, DEADLINE_S)
        for (event_a, alarm_a), (event_b, alarm_b) in zip(actual_matches, cf_matches, strict=True):
            if int(event_a.get("code", 0)) != 3:
                continue
            kind = _event_kind(event_a, truth)
            if kind is None:
                continue
            row = counts[kind]
            row["events"] += 1
            a_any, c_any = alarm_a is not None, alarm_b is not None
            a_class = a_any and int(alarm_a.get("code", 0)) == 3
            c_class = c_any and int(alarm_b.get("code", 0)) == 3
            a_exact = a_class and str(alarm_a.get("source", "")) == str(event_a.get("source", ""))
            c_exact = c_class and str(alarm_b.get("source", "")) == str(event_a.get("source", ""))
            row["actual_matched_any"] += int(a_any)
            row["pmu_clock_matched_any"] += int(c_any)
            row["actual_class3"] += int(a_class)
            row["pmu_clock_class3"] += int(c_class)
            row["actual_class3_exact_source"] += int(a_exact)
            row["pmu_clock_class3_exact_source"] += int(c_exact)
            row["rescued_by_pmu_clock"] += int(not a_any and c_any)
            row["actual_only"] += int(a_any and not c_any)
            row["missed_under_both_clocks"] += int(not a_any and not c_any)
    return counts


def _compact_result(result: dict) -> dict:
    return {key: result[key] for key in (
        "point_metrics", "counts", "extras_by_code", "extras_by_recovery", "by_class")}


def _assert_same_primary(saved: dict, recomputed: dict, method: str) -> None:
    for section in ("point_metrics", "counts", "extras_by_code", "extras_by_recovery"):
        a, b = saved.get(section), recomputed.get(section)
        if a is None or b is None or set(a) != set(b):
            raise ValueError(f"primary score ledger/results mismatch for {method}/{section}")
        for key in a:
            av, bv = a[key], b[key]
            if isinstance(av, (int, float)) and isinstance(bv, (int, float)):
                if not math.isclose(float(av), float(bv), rel_tol=0., abs_tol=1e-12):
                    raise ValueError(f"primary score changed for {method}/{section}/{key}")
            elif av != bv:
                raise ValueError(f"primary score changed for {method}/{section}/{key}")


def _atomic_write(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError(f"preserving existing diagnostic output: {path}")
    payload = json.dumps(value, indent=2, sort_keys=True, allow_nan=False).encode("utf-8") + b"\n"
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".partial", delete=False) as stream:
        stream.write(payload)
        temporary = Path(stream.name)
    try:
        try:
            os.link(temporary, path)
        except FileExistsError:
            raise FileExistsError(f"preserving concurrently created diagnostic output: {path}")
    finally:
        temporary.unlink(missing_ok=True)


def diagnose(run: Path, runtime: Path, output: Path) -> dict:
    run = run.expanduser().resolve()
    output = output.expanduser().resolve()
    output_root = (ROOT / "output").resolve()
    if output_root not in output.parents:
        raise ValueError(f"diagnostic output must be inside ignored workspace output/: {output}")
    if output.exists():
        raise FileExistsError(f"preserving existing diagnostic output: {output}")

    # Hard gate: only results, score ledgers and sealed prediction artifacts
    # are opened before all prediction seals have passed verification.
    results, score_ledgers, predictions = verify_outputs_before_truth(run)

    # Now that the score and all required reader seals are verified, the truth
    # file may be opened. The PMU array is never opened by this diagnostic.
    data_seal_path = run / "blind/data_seal.json"
    data_seal = read_json(data_seal_path)
    if sha256(data_seal_path) != results["data_seal_sha256"]:
        raise ValueError("data seal does not match the scored run identity")
    design_path = run / "blind/design.json"
    if sha256(design_path) != data_seal.get("sha256", {}).get("design.json"):
        raise ValueError("truth design checksum does not match the sealed blind panel")
    design = read_json(design_path)
    if len(design) != N_RECORDS:
        raise ValueError(f"expected {N_RECORDS} truth records, found {len(design)}")

    bootstrap.activate(runtime)
    from bayes_v3.release import _event_match, _score_reader

    report = {
        "analysis": "posthoc clock counterfactual; no primary score/prediction mutation, no threshold or model retuning",
        "primary_result_sha256": sha256(run / "scores/results.json"),
        "data_seal_sha256": sha256(data_seal_path),
        "truth_sha256": sha256(design_path),
        "rate_hz": RATE_HZ,
        "deadline_s": DEADLINE_S,
        "readers": {},
    }
    for method in sorted(predictions):
        actual_rows = [{"record": row["record"], "replay": {"alarms": row["alarms"]}}
                       for row in predictions[method]]
        primary = _score_reader(design, actual_rows, rate_hz=RATE_HZ,
                                deadline_s=DEADLINE_S, block_count=30)
        compact = primary["compact_ledger"]
        saved_ledger = score_ledgers[method]
        if saved_ledger != compact:
            raise ValueError(f"saved scored ledger does not reproduce from sealed predictions: {method}")
        _assert_same_primary(results["readers"][method], primary, method)
        cf_rows = _counterfactual_rows(predictions[method])
        counterfactual = _score_reader(design, cf_rows, rate_hz=RATE_HZ,
                                       deadline_s=DEADLINE_S, block_count=30)
        report["readers"][method] = {
            "primary": _compact_result(primary),
            "posthoc_pmu_clock": _compact_result(counterfactual),
            "primary_postclearance_torque": _counts_for_postclearance_torque(compact),
            "posthoc_pmu_clock_postclearance_torque": _event_clock_comparison(
                design, actual_rows, cf_rows, _event_match),
            "primary_extras_by_family": results["readers"][method].get("extras_by_code", {}),
            "primary_extras_after_final_event_end": results["readers"][method].get(
                "extras_by_recovery", {}).get("class3_extras_after_last_event_end"),
            "prediction_seal_sha256": sha256(run / "predictions" / method / "seal.json"),
            "score_ledger_sha256": sha256(run / "scores" / f"{method}_ledger.json"),
        }
    _atomic_write(output, report)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", required=True, type=Path,
                        help="completed and scored run directory containing blind/, predictions/, and scores/")
    parser.add_argument("--runtime", type=Path, default=bootstrap.DEFAULT_RUNTIME,
                        help="authenticated runtime used for the run")
    parser.add_argument("--output", required=True, type=Path,
                        help="new JSON destination under ignored output/")
    args = parser.parse_args()
    result = diagnose(args.run_dir, args.runtime, args.output)
    print(json.dumps({"output": str(args.output.resolve()),
                      "readers": sorted(result["readers"]),
                      "analysis": result["analysis"]}, indent=2))


if __name__ == "__main__":
    main()
