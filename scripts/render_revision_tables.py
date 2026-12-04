#!/usr/bin/env python3
"""Render compact IEEE tables from already-audited revision summaries."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
CLASS_LABELS = {
    "1": "Fault",
    "2": "Line open",
    "3": "Torque pulse",
    "4": "Load step",
    "5": "Missing PMU",
    "6": "Torque + loss",
    "7": "PMU bias",
}
LABELS = {
    "bank": "Response bank",
    "trees": "Expanded ExtraTrees",
    "cnnf": "Expanded CNN-F",
    "cnnf_sourcefix": "Expanded CNN-F",
    "bank-no-parallel": "No parallel route",
    "bank-no-projection": "No recovery projection",
    "bank-no-projection_rerun": "No recovery projection",
    "noise_0p1_rerun": r"0.1\% added error",
    "noise_1p0_four_lane": r"1\% added error",
    "filter_only": "Causal filter",
    "bank-cached": "Response bank (cached)",
    "bank_cached": "Response bank (cached)",
    "noise_1p0_cached": r"1\% added error",
}
MACRO_TAGS = {
    "bank": "Bank", "bank_cached": "Bank", "trees": "Trees",
    "cnnf": "Cnn", "cnnf_sourcefix": "Cnn",
    "bank-no-parallel": "NoParallel", "bank-no-projection_rerun": "NoProjection",
    "noise_0p1_rerun": "NoiseLow", "noise_1p0_cached": "NoiseHigh",
    "filter_only": "Filter",
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path.resolve())


def tex_escape(s: str) -> str:
    return s.replace("&", r"\&").replace("%", r"\%").replace("_", r"\_")


def resolve_path(s: str) -> Path:
    p = Path(s)
    return p if p.is_absolute() else ROOT / p


def validate_summary(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    data = load_json(path)
    for key, expected in (("development_only", True), ("new_independent_test", False), ("no_test_seed_issued", True)):
        if data.get(key) is not expected:
            raise ValueError(f"{rel(path)}: expected {key}={expected!r}")
    runs = data.get("runs")
    if not isinstance(runs, list):
        raise ValueError(f"{rel(path)}: runs must be an array")
    checked: list[dict[str, Any]] = []
    for i, raw in enumerate(runs):
        if not isinstance(raw, dict):
            raise ValueError(f"{rel(path)}: runs[{i}] must be an object")
        metrics = raw.get("point_metrics") or {}
        if not isinstance(metrics, dict):
            raise ValueError(f"{rel(path)}: runs[{i}].point_metrics must be an object")
        for name, value in metrics.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"{rel(path)}: invalid point metric {name}={value!r}")
            if name == "extras":
                if value < 0 or not float(value).is_integer():
                    raise ValueError(f"{rel(path)}: extras must be a nonnegative integer, got {value!r}")
            elif value < 0 or value > 1:
                raise ValueError(f"{rel(path)}: point metric {name} outside [0,1]: {value!r}")
        records, events = raw.get("records"), raw.get("events")
        failures = raw.get("failures", 0)
        if not isinstance(failures, int) or failures < 0:
            raise ValueError(f"{rel(path)}: runs[{i}].failures must be a nonnegative integer")
        # Preserve partial/mismatched rows for transparent reporting; annotate them below.
        checked.append({
            **raw,
            "_summary_path": rel(path),
            "_records_ok": records == 120,
            "_events_ok": events == 121,
            "_status": "Complete" if records == 120 and events == 121 and failures == 0 else "Incomplete",
        })
    return data, checked


def label_for(run: dict[str, Any]) -> str:
    basename = Path(str(run.get("path", ""))).name
    return LABELS.get(basename, LABELS.get(str(run.get("method", "")), str(run.get("method", "Unspecified"))))


def metric(run: dict[str, Any], key: str, precision: int = 3) -> str:
    val = (run.get("point_metrics") or {}).get(key)
    if val is None:
        return "--"
    if key == "extras":
        return str(int(val))
    return f"{val:.{precision}f}"


def failure_text(run: dict[str, Any]) -> str:
    f = int(run.get("failures", 0))
    return "Complete" if run["_status"] == "Complete" else f"Incomplete ({f} failures)" if f else "Incomplete"


def metric_macros(rows: list[dict[str, Any]], group: str) -> str:
    """Bind prose to the same audited values as the numeric tables."""
    lines = []
    for run in rows:
        name = Path(str(run.get("path", ""))).name
        tag = MACRO_TAGS.get(name)
        if tag is None:
            raise ValueError(f"no stable prose macro tag for {name}")
        stem = "Revision" + group + tag
        values = {suffix: metric(run, key) for suffix, key in (
            ("Detection", "detection"), ("Family", "family"),
            ("Exact", "joint"), ("FOne", "macro_f1"), ("Extras", "extras"))}
        by_class = run["by_class"]
        for suffix, key in (("Events", "events"), ("DetectedN", "detected"),
                            ("FamilyN", "family"), ("ExactN", "joint")):
            values[suffix] = str(sum(int(v[key]) for v in by_class.values()))
        for suffix, key in (("ElectricalEvents", "events"),
                            ("ElectricalFamilyN", "family"), ("ElectricalExactN", "joint")):
            values[suffix] = str(sum(int(by_class[str(c)][key]) for c in (1, 2)))
        values["BiasDetectedN"] = str(by_class["7"]["detected"])
        for suffix, value in values.items():
            lines.append("\\newcommand{\\" + stem + suffix + "}{" + value + "}")
    return "\n".join(lines) + "\n"


def comparison_tex(rows: list[dict[str, Any]], title: str) -> str:
    # The calling article owns the float, caption and label. Keep the
    # generated numeric fragment reusable at either one or two columns.
    out = [r"\begin{tabular}{@{}lrrrrr@{}}", r"\toprule",
           r"Method & Det. & Family & Exact & Macro-F1 & Extras \\", r"\midrule"]
    incomplete = []
    for run in rows:
        label = label_for(run)
        if run["_status"] != "Complete":
            incomplete.append(f"{label}: {run.get('records')} records, "
                              f"{run.get('events')} events, {run.get('failures', 0)} failures")
            label += r"\textsuperscript{*}"
        out.append("{} & {} & {} & {} & {} & {} ".format(
            label, metric(run, "detection"), metric(run, "family"),
            metric(run, "joint"), metric(run, "macro_f1"), metric(run, "extras")) + r"\\")
    out.extend([r"\bottomrule", r"\end{tabular}"])
    if incomplete:
        out.append(r"\par\smallskip\parbox{\linewidth}{\footnotesize $^*$ "
                   + tex_escape("; ".join(incomplete)) + ".}")
    out.append("")
    return "\n".join(out)


def render_latency(path: Path) -> tuple[str, dict[str, Any]]:
    data = load_json(path)
    auth = data.get("authentication", {})
    primary_sha = auth.get("results_sha256_actual")
    expected_sha = "92c47dc20c59525aba38cd3a7eb997c2c03de63807caecbfc3383cea80a389f6"
    if primary_sha != expected_sha or auth.get("results_sha256_expected") != expected_sha:
        raise ValueError(f"latency audit is not anchored to expected primary SHA {expected_sha}")
    method = data.get("event_latency_seconds_by_method_and_class", {}).get("physics", {})
    if set(method) != set(CLASS_LABELS):
        raise ValueError("latency audit must contain exactly seven physics class rows")
    n_total = sum(int(method[k]["matched_latency_seconds"].get("n", 0)) for k in CLASS_LABELS)
    if n_total != 441:
        raise ValueError(f"expected 441 matched primary latencies, found {n_total}")
    lines = [r"\begin{tabular}{@{}lrrrrr@{}}", r"\toprule",
             r"Class & $n$ & $H_{50}$ & $D_{50}$ & $L_{50}$ & $L_{95}$ \\", r"\midrule"]
    receipt_rows = []
    for k, label in CLASS_LABELS.items():
        row = method[k]
        n = int(row["matched_latency_seconds"].get("n", 0))
        h = row["observed_horizon_seconds"].get("median")
        d = row["remaining_after_observed_prefix_seconds"].get("median")
        l = row["matched_latency_seconds"].get("median")
        l95 = row["matched_latency_seconds"].get("p95")
        vals = [h, d, l, l95]
        f = lambda x: "--" if x is None else f"{x:.3f}"
        lines.append(f"{label} & {n} & {f(h)} & {f(d)} & {f(l)} & {f(l95)} " + r"\\")
        receipt_rows.append({"class": int(k), "label": label, "n": n, "H50_s": h, "D50_s": d, "L50_s": l, "L95_s": l95})
    lines.extend([r"\bottomrule", r"\end{tabular}", ""])
    return "\n".join(lines), {"anchor_results_sha256": primary_sha, "matched_total": n_total, "rows": receipt_rows}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--nominal-summary", default="reproducibility/review_revision_20261204/ablation_summary.json")
    parser.add_argument("--measurement-summary")
    parser.add_argument("--elapsed-summary")
    parser.add_argument("--latency-json", default="reproducibility/review_revision_20261204/primary_latency_audit.json")
    args = parser.parse_args()
    nominal_path = resolve_path(args.nominal_summary)
    latency_path = resolve_path(args.latency_json)
    nominal_data, nominal_runs = validate_summary(nominal_path)
    latency_tex, latency_receipt = render_latency(latency_path)
    out_dir = ROOT / "tables/generated"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "development_revision_comparison.tex").write_text(
        comparison_tex(nominal_runs, "Development-only ablation comparison; 120 records and 121 event slots per complete run."), encoding="utf-8")
    (out_dir / "primary_latency_table.tex").write_text(latency_tex, encoding="utf-8")

    measurement_info: dict[str, Any] = {"written": False, "existing_path": "tables/generated/measurement_revision_comparison.tex"}
    measurement_path = None
    measurement_runs: list[dict[str, Any]] = []
    if args.measurement_summary:
        measurement_path = resolve_path(args.measurement_summary)
        _, measurement_runs = validate_summary(measurement_path)
        (out_dir / "measurement_revision_comparison.tex").write_text(
            comparison_tex(measurement_runs, "Development-only measurement sensitivity comparison; no independent test data."), encoding="utf-8")
        measurement_info = {"written": True, "source_summary_path": rel(measurement_path)}
    existing_measurement = out_dir / "measurement_revision_comparison.tex"
    if not measurement_info["written"] and existing_measurement.exists():
        measurement_info["existing_sha256"] = sha256(existing_measurement)

    elapsed_path = None
    elapsed_runs: list[dict[str, Any]] = []
    if args.elapsed_summary:
        elapsed_path = resolve_path(args.elapsed_summary)
        _, elapsed_runs = validate_summary(elapsed_path)
        if not elapsed_runs or any(r.get("clock") != "elapsed" or r.get("delivery") != "fifo"
                                   for r in elapsed_runs):
            raise ValueError("elapsed comparison requires complete FIFO elapsed runs")
        for key in ("inputs", "cpu_lanes"):
            reference = elapsed_runs[0].get(key)
            if reference is None or any(r.get(key) != reference for r in elapsed_runs):
                raise ValueError(f"elapsed comparison differs in {key}")
        (out_dir / "elapsed_revision_comparison.tex").write_text(
            comparison_tex(elapsed_runs, "Expanded-control FIFO elapsed comparison."), encoding="utf-8")
    sources = ([nominal_path, latency_path] + ([measurement_path] if measurement_path else [])
               + ([elapsed_path] if elapsed_path else []))
    primary_path = ROOT / "reproducibility/andes7/results.json"
    if sha256(primary_path) != latency_receipt["anchor_results_sha256"]:
        raise ValueError("primary prose macros must use the authenticated frozen result")
    primary = load_json(primary_path)["readers"]
    primary_rows = [dict(primary[key], path=tag) for key, tag in
                    (("physics", "bank"), ("trees", "trees"), ("cnnf", "cnnf"))]
    macro_text = "% Generated from audited summaries and frozen primary results.\n"
    for group, rows in (("Primary", primary_rows), ("Dev", nominal_runs),
                        ("Measure", measurement_runs), ("Elapsed", elapsed_runs)):
        macro_text += metric_macros(rows, group)
    (out_dir / "revision_metrics.tex").write_text(macro_text, encoding="utf-8")
    sources.append(primary_path)
    receipt = {
        "schema": "revision-table-render-receipt-v1",
        "inputs": [{"path": rel(p), "sha256": sha256(p)} for p in sources],
        "summary_flags": {"development_only": nominal_data["development_only"], "new_independent_test": nominal_data["new_independent_test"], "no_test_seed_issued": nominal_data["no_test_seed_issued"]},
        "latency": latency_receipt,
        "nominal_summary_path": rel(nominal_path),
        "nominal_rows": [{"method": r.get("method"), "path": r.get("path"), "label": label_for(r), "records": r.get("records"), "events": r.get("events"), "failures": r.get("failures", 0), "status": r["_status"], "point_metrics": r.get("point_metrics"), "summary_path": r["_summary_path"]} for r in nominal_runs],
        "measurement_summary_path": rel(measurement_path) if measurement_path else None,
        "measurement_rows": [{"method": r.get("method"), "path": r.get("path"), "label": label_for(r), "records": r.get("records"), "events": r.get("events"), "failures": r.get("failures", 0), "status": r["_status"], "point_metrics": r.get("point_metrics"), "summary_path": r["_summary_path"]} for r in measurement_runs],
        "measurement_table": measurement_info,
        "elapsed_summary_path": rel(elapsed_path) if elapsed_path else None,
        "elapsed_rows": [{"method": r.get("method"), "path": r.get("path"),
                          "records": r.get("records"), "events": r.get("events"),
                          "failures": r.get("failures", 0), "status": r["_status"],
                          "point_metrics": r.get("point_metrics"), "cpu_lanes": r.get("cpu_lanes")}
                         for r in elapsed_runs],
        "output_sha256": {},
    }
    outputs = [out_dir / "development_revision_comparison.tex", out_dir / "primary_latency_table.tex",
               out_dir / "revision_metrics.tex"]
    if measurement_info["written"]:
        outputs.append(out_dir / "measurement_revision_comparison.tex")
    if elapsed_path:
        outputs.append(out_dir / "elapsed_revision_comparison.tex")
    receipt["output_sha256"] = {rel(p): sha256(p) for p in outputs}
    receipt_path = out_dir / "revision_tables_receipt.json"
    receipt_path.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Wrote {len(outputs)} tables; receipt {rel(receipt_path)}")


if __name__ == "__main__":
    main()
