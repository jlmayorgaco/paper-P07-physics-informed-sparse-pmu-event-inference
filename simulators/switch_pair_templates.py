"""Generate a train-only native response bank for physical switch pairs.

Each pair compares a real IEEE-39 ANDES fault/line event with a quiet run at
the same operating point and measurement-noise seed. The bank contains the
paired physical jump at onset and at fault clearance/line reclosure. It has no
reader, calibration, held-panel, or prediction dependencies.
"""
from __future__ import annotations

import os
for _name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[_name] = "1"

from concurrent.futures import ProcessPoolExecutor, as_completed
import hashlib
import importlib.metadata
import json
import multiprocessing
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "simulators"))
import rival_development as native

OUT = ROOT / "output/switch_pair/fit"
RECEIPT = ROOT / "reproducibility/switch_pair/template_receipt.json"
ONSET = 300
DURATIONS = (8, 14)
LOAD_SCALES = (.96, 1.04)
FAULT_BUSES = (1, 2, 5, 10, 16, 19, 29, 32, 35)
LINE_SOURCES = ("LINE1-2", "LINE1-39", "LINE2-3", "LINE5-6", "LINE10-32",
                "LINE16-17", "LINE16-21", "LINE22-23", "LINE29-38")
CHANNEL_UNITS = ("log_voltage_magnitude", "voltage_angle_rad",
                 "current_magnitude_A", "current_angle_deg")
ANGLE_PERIODS = {1: 2 * np.pi, 3: 360.0}


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def wrapped_difference(a, b):
    """Elementwise a-b, with circular difference in V-angle and I-angle."""
    d = np.asarray(a, dtype=float) - np.asarray(b, dtype=float)
    for column, period in ANGLE_PERIODS.items():
        d[..., column] = (d[..., column] + period / 2) % period - period / 2
    return d


def transition_jump(event, quiet, report: int) -> np.ndarray:
    """Quiet-paired after-minus-before transition means, shape (8,4).

    Three reports immediately before and after the scheduled transition are
    used. The scheduled report is retained as the edge center if the first
    native DAE change is sampled one report later.
    """
    report = int(report)
    if report < 3 or report + 3 > len(event) or report + 3 > len(quiet):
        raise ValueError("transition lacks three complete reports on both sides")
    paired = wrapped_difference(event[:, :, :4], quiet[:, :, :4])
    before = paired[report-3:report].mean(axis=0)
    after = paired[report:report+3].mean(axis=0)
    return wrapped_difference(after, before)


def _simulate_pair(task):
    """Spawn-safe matched native DAE pair; returned errors retain task IDs."""
    for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        os.environ[name] = "1"
    code, site, asset, duration, scale, replicate, seed, noise_seed = task
    attempted = 0
    try:
        plants = native.setup_runtime()
        condition = {"load_scale": float(scale)}
        if code == 1:
            event = dict(code=1, source=site, bus=int(asset["bus"]), onset=ONSET,
                         end=ONSET + int(duration), duration=int(duration), strength=1.0)
        else:
            event = dict(code=2, source=site, line=str(asset["idx"]), a=int(asset["a"]),
                         b=int(asset["b"]), onset=ONSET, end=ONSET + int(duration),
                         duration=int(duration), strength=1.0)
        attempted = 1
        quiet_record, quiet_audit = plants.simulate_andes_record(
            [], condition, seed=int(seed), noise_seed=int(noise_seed))
        attempted = 2
        event_record, event_audit = plants.simulate_andes_record(
            [event], condition, seed=int(seed), noise_seed=int(noise_seed))
        on = transition_jump(event_record, quiet_record, ONSET)
        off = transition_jump(event_record, quiet_record, ONSET + int(duration))
        return dict(ok=True, code=int(code), site=site, duration=int(duration),
                    load_scale=float(scale), replicate=int(replicate), seed=int(seed),
                    noise_seed=int(noise_seed), attempted_integrations=attempted,
                    on=on.astype(np.float32),
                    off=off.astype(np.float32), event_audit=event_audit,
                    quiet_audit=quiet_audit)
    except Exception as exc:
        return dict(ok=False, code=int(code), site=site, duration=int(duration),
                    load_scale=float(scale), replicate=int(replicate), seed=int(seed),
                    noise_seed=int(noise_seed), attempted_integrations=attempted,
                    error=repr(exc))


def build_plan(catalog, case_path):
    buses = {int(bus) for bus in catalog["buses"]}
    lines = {str(row["source"]): row for row in catalog["lines"]}
    missing_buses = sorted(set(FAULT_BUSES) - buses)
    missing_lines = sorted(set(LINE_SOURCES) - set(lines))
    if missing_buses or missing_lines:
        raise ValueError(f"native catalogue missing requested assets: buses={missing_buses}, lines={missing_lines}")

    # One pair per asset and duration. The load point alternates with asset and
    # duration so both short/long transitions see both operating conditions.
    tasks, plan_rows = [], []
    site_specs = [(1, f"BUS{bus}", dict(bus=bus)) for bus in FAULT_BUSES]
    site_specs += [(2, source, dict(lines[source])) for source in LINE_SOURCES]
    for site_index, (code, site, asset) in enumerate(site_specs):
        for di, duration in enumerate(DURATIONS):
            scale = LOAD_SCALES[(site_index + di) % len(LOAD_SCALES)]
            replicate = 0
            pair_id = code * 100000 + site_index * 100 + di
            seed = 870_000 + pair_id
            noise_seed = 970_000 + pair_id
            task = (code, site, asset, duration, scale, replicate, seed, noise_seed)
            tasks.append(task)
            plan_rows.append(dict(code=code, site=site, duration=duration,
                onset_report=ONSET, return_report=ONSET + duration,
                load_scale=scale, replicate=replicate, arm_pair="native_event / matched_quiet",
                seed=seed, shared_noise_seed=noise_seed,
                asset=dict(asset), task_index=len(tasks)-1))
    protocol = dict(
        schema=1,
        study="Train-only physical onset/clearance and opening/reclosure response templates",
        status="predeclared before native integrations",
        data_source="Native ANDES IEEE-39 full workbook via bayes_v2.plants.simulate_andes_record",
        case_sha256=sha(case_path),
        simulator_source_sha256=sha(Path(native.__file__)),
        generator_sha256=sha(Path(__file__)),
        andes_version=importlib.metadata.version("andes"),
        split="train only; no CAL, held panel, prediction, or classifier files are read",
        catalogue=dict(fault_buses=list(FAULT_BUSES), line_sources=list(LINE_SOURCES),
            count_by_code={"1": len(FAULT_BUSES), "2": len(LINE_SOURCES)}),
        conditions=dict(load_scales=list(LOAD_SCALES), assignment="alternating by site and duration; each site spans both conditions"),
        transitions=dict(onset_report=ONSET, durations_reports=list(DURATIONS),
            return_edge="onset + duration", transition_mean_reports=3,
            before_interval="[edge-3, edge)", after_interval="[edge, edge+3)",
            output="paired event-minus-quiet mean(after) minus mean(before); circular difference for columns 1 and 3",
            report_zero_based=True),
        channels=dict(order=list(CHANNEL_UNITS),
            source_representation="physical noisy PMU record; log-voltage magnitude channel remains logarithmic, voltage angle radians, current magnitude amperes, current angle degrees"),
        counterfactual=dict(quiet_truth=[], same_load_scale=True,
            same_seed=True, same_measurement_noise_seed=True,
            comparison="event and quiet records are separate full native DAE integrations with identical pre-event operating point and noise draws"),
        plan=plan_rows,
        pair_count=len(tasks), physical_integrations_planned=2*len(tasks),
        parallelism=dict(max_workers=2, blas_threads=1),
        coverage_expectation=dict(rows=len(tasks), site_count_by_code={"1":len(FAULT_BUSES),"2":len(LINE_SOURCES)},
            each_site_has_all_durations=True, each_site_spans_both_load_scales=True),
        inspected_existing_train=dict(
            datasets=["output/rival_study/seven/train"],
            note="Existing training trajectories include BUS32 and LINE1-39 only at 30-report duration; short 8/14-report event and return pairs with a quiet counterfactual were absent. No held panel or prediction data are used."),
        not_claimed="These are physical response templates, not event-classification performance or validation results.")
    return tasks, protocol


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    if not 1 <= args.workers <= 2:
        raise ValueError("at most two workers are permitted")
    if (OUT / "bank.npz").exists():
        raise FileExistsError(OUT / "bank.npz")
    plants = native.setup_runtime()
    import andes
    case_path = Path(andes.get_case("ieee39/ieee39_full.xlsx"))
    catalog = plants.andes_catalog(case_path)
    tasks, protocol = build_plan(catalog, case_path)
    RECEIPT.parent.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    receipt = dict(status="running", protocol=protocol, planned_pairs=len(tasks),
                   completed_pairs=0, successful_pairs=0, failures=[])
    RECEIPT.write_text(json.dumps(receipt, indent=2, allow_nan=False)+"\n", encoding="utf-8")

    results = []
    with ProcessPoolExecutor(max_workers=args.workers,
            mp_context=multiprocessing.get_context("spawn")) as pool:
        futures = {pool.submit(_simulate_pair, task): task for task in tasks}
        for future in as_completed(futures):
            result = future.result()
            results.append(result)
            done = len(results)
            print(f"completed {done}/{len(tasks)} {result['site']} d={result['duration']} "
                  f"scale={result['load_scale']} ok={result['ok']}", flush=True)
            if done % 8 == 0 or done == len(tasks):
                receipt["completed_pairs"] = done
                receipt["successful_pairs"] = sum(r["ok"] for r in results)
                receipt["failures"] = [dict(code=r["code"], site=r["site"],
                    duration=r["duration"], load_scale=r["load_scale"], seed=r["seed"],
                    error=r["error"]) for r in results if not r["ok"]]
                RECEIPT.write_text(json.dumps(receipt, indent=2, allow_nan=False)+"\n", encoding="utf-8")

    results.sort(key=lambda r: (r["code"], r["site"], r["duration"], r["load_scale"]))
    good = [r for r in results if r["ok"]]
    if not good:
        receipt.update(status="failed", final_failures=receipt["failures"])
        RECEIPT.write_text(json.dumps(receipt, indent=2, allow_nan=False)+"\n", encoding="utf-8")
        raise RuntimeError("all native switch-pair integrations failed")
    bank_path = OUT / "bank.npz"
    np.savez_compressed(bank_path,
        codes=np.asarray([r["code"] for r in good], dtype=np.int8),
        sites=np.asarray([r["site"] for r in good], dtype="<U16"),
        durations=np.asarray([r["duration"] for r in good], dtype=np.int16),
        on=np.stack([r["on"] for r in good]).astype(np.float32),
        off=np.stack([r["off"] for r in good]).astype(np.float32))
    coverage = {str(code): {site: {str(duration): sum(
        r["ok"] and r["code"] == code and r["site"] == site and r["duration"] == duration
        for r in results) for duration in DURATIONS} for site in
        sorted({r["site"] for r in results if r["code"] == code})}
        for code in (1, 2)}
    with np.load(bank_path, allow_pickle=False) as bank_file:
        bank_shape = list(bank_file["on"].shape)
    receipt.update(status="complete" if not receipt["failures"] else "partial_with_failures",
        completed_pairs=len(results), successful_pairs=len(good),
        physical_integrations_attempted=sum(r["attempted_integrations"] for r in results),
        bank_rows=len(good), bank_shape=bank_shape,
        bank_sha256=sha(bank_path), coverage=coverage,
        failures=[dict(code=r["code"], site=r["site"], duration=r["duration"],
            load_scale=r["load_scale"], seed=r["seed"], error=r["error"])
            for r in results if not r["ok"]],
        audit_receipts=[dict(code=r["code"],site=r["site"],duration=r["duration"],
            load_scale=r["load_scale"],event=r["event_audit"],quiet=r["quiet_audit"])
            for r in good],
        output=str(bank_path.relative_to(ROOT)), channels=list(CHANNEL_UNITS),
        array_semantics="on/off are paired physical edge jumps in native channel units; shape (N,8,4)")
    RECEIPT.write_text(json.dumps(receipt, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    print(json.dumps({k:v for k,v in receipt.items() if k not in ("protocol","audit_receipts")},
                     indent=2, allow_nan=False), flush=True)


if __name__ == "__main__":
    main()
