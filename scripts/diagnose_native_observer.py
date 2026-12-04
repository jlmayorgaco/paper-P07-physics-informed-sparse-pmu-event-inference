"""Development-only state reference diagnostic; never a blind event score.

The optional supplied electrical schedule and load scale deliberately isolate
state propagation from event recognition. Hidden states are loaded only by this
diagnostic scorer, never supplied to NativeStateTracker. Outputs identify this
assistance explicitly. No event declaration accuracy is computed here.
"""
from __future__ import annotations

import os
for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[key] = "1"

import argparse
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from models.native_state_model import NativeStateModel
from models.native_state_tracker import NativeStateTracker
from models.operating_point import estimate_load_scale, load_operating_point_bank


def sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--row", type=int, choices=(2, 3, 13, 86), required=True)
    parser.add_argument("--reports", type=int, default=720)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--no-assimilation", action="store_true")
    parser.add_argument("--supplied-torque", action="store_true")
    parser.add_argument("--supplied-scale", action="store_true")
    parser.add_argument("--score-births", action="store_true")
    parser.add_argument("--decode-inputs", action="store_true",
                        help="run the conditional torque/bias Bayes action; electrical modes remain supplied")
    parser.add_argument("--fitted-inputs", type=Path,
                        default=ROOT/"reproducibility/state_observer_development",
                        help="TRAIN-fitted noise and seven-point operating bank directory")
    parser.add_argument("--input-priors", type=Path,
                        default=ROOT/"reproducibility/state_observer_development/input_prior_fit.npz")
    parser.add_argument("--switch-sample-phase", choices=("before", "after"), default="after",
                        help="apply timed mode change before or after its coincident PMU sample")
    args = parser.parse_args()
    if args.output.exists() or args.output.with_suffix(".npz").exists():
        raise FileExistsError("preserving prior diagnostic output")
    folder = ROOT/"output/state_input_observer_20261203"
    data_folder = ROOT/"output/review_campaign_20261203_changepoint/development_balanced/cal"
    manifest = json.loads((folder/"recapture_manifest.json").read_text())
    profile = next(p for p in manifest["profiles"].values() if args.row in p["rows"])
    metadata = json.loads((folder/profile["metadata"]).read_text())
    reference = np.load(folder/profile["npz"], allow_pickle=False)
    data = np.load(data_folder/"pmu.npy", mmap_mode="r")[args.row]
    design = json.loads((data_folder/"design.json").read_text())[args.row]
    bank = load_operating_point_bank(args.fitted_inputs/"operating_point_bank.npz")
    noise = args.fitted_inputs/"noise_fit.npz"
    scale_fit = estimate_load_scale(np.asarray(data[:24, :, 2], float), bank, noise)
    gamma = metadata["condition"]["load_scale"] if args.supplied_scale else scale_fit["gamma"]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    result = dict(status="running", development_only=True, diagnostic_not_event_accuracy=True,
                  cal_row=args.row, unique_parent=profile["parent"],
                  supplied_electrical_modes_and_onsets=True,
                  supplied_switch_sample_phase=args.switch_sample_phase,
                  supplied_torque=args.supplied_torque, supplied_operating_scale=args.supplied_scale,
                  initialization_available_at_report=0 if args.supplied_scale else 23,
                  first24_are_startup_replay_not_live_decisions=not args.supplied_scale,
                  operating_scale_uncertainty_not_propagated=True,
                  operating_point_fit=scale_fit, used_load_scale=gamma,
                  reports_requested=args.reports, assimilate=not args.no_assimilation,
                  native_model_sha256=sha(ROOT/"models/native_state_model.py"),
                  tracker_sha256=sha(ROOT/"models/native_state_tracker.py"),
                  noise_fit_sha256=sha(noise), source_reference_sha256=sha(folder/profile["npz"]),
                  prediction_comparison_is_not_independent_replication=True)
    start = perf_counter()
    records, evidence = [], []
    plant = None
    decoder = None
    try:
        plant = NativeStateModel(load_scale=gamma)
        tracker = NativeStateTracker(plant, noise, bank["current_center_A"],
                                     assimilate=not args.no_assimilation)
        if args.decode_inputs:
            from models.native_input_decoder import NativeInputDecoder
            prior_fit = args.input_priors
            decoder = NativeInputDecoder(tracker, prior_fit)
            result["input_decoder_sha256"] = sha(ROOT/"models/native_input_decoder.py")
            result["input_prior_fit_sha256"] = sha(prior_fit)
            result["input_decoder_false_action_cost"] = decoder.cost
        native_indices = plant._nonzero_x[plant._free]
        initial_native = plant.state().copy()
        initial_reference = reference["x30"][0, native_indices]
        delta_indices = np.asarray(plant.system.GENROU.delta.a, int)
        omega_indices = np.asarray(plant.system.GENROU.omega.a, int)
        initial_rotor_delta = np.asarray(plant.system.dae.x)[delta_indices].copy()
        events = metadata["source_physical_truth"]
        gen_buses = list(map(int, plant.system.GENROU.bus.v))
        for k in range(min(args.reports, len(data))):
            # Known-mode assistance is deliberate and recorded above. Switches
            # occur at report k after the preceding integration interval, with
            # continuous differential state retained. Edge-grid discrepancies
            # are reported, not disguised as a detector result.
            for event in events:
                code = int(event["code"])
                if code in (1, 2, 4) and k in (int(event["onset"]), int(event["end"])):
                    site = event.get("bus") if code == 1 else event.get("line") if code == 2 else event.get("idx")
                    tracker.queue_electrical(code, site, active=(k == int(event["onset"])),
                                             amplitude=float(event["strength"]),
                                             after_observation=(args.switch_sample_phase == "after"))
            force = np.zeros(10)
            if args.supplied_torque:
                for event in events:
                    if int(event["code"]) == 3 and int(event["onset"]) <= k-1 < int(event["end"]):
                        force[gen_buses.index(int(event["bus"]))] += float(event["strength"])
            if args.supplied_torque or decoder is None:
                plant.set_torque(force)
            row = tracker.step(data[k])
            if decoder is not None:
                decision_started = perf_counter()
                declared = decoder.update()
                row["compute_seconds"] += perf_counter()-decision_started
                for alarm in declared:
                    print(json.dumps({"conditional_input_declaration": alarm}), flush=True)
            state = tracker.filter.mean[:tracker.np].copy()
            error = state-reference["x30"][k, native_indices]
            increment_error = error-(initial_native-initial_reference)
            rotor_delta_error = ((np.asarray(plant.system.dae.x)[delta_indices]-initial_rotor_delta)
                                 -(reference["x30"][k, delta_indices]-reference["x30"][0, delta_indices]))
            rotor_omega_error = np.asarray(plant.system.dae.x)[omega_indices]-reference["x30"][k, omega_indices]
            records.append(dict(index=k, nis=row["nis"], observed=row["observed"],
                                compute_seconds=row["compute_seconds"],
                                state_rms=float(np.sqrt(np.mean(error**2))),
                                state_increment_rms=float(np.sqrt(np.mean(increment_error**2))),
                                rotor_delta_increment_rms=float(np.sqrt(np.mean(rotor_delta_error**2))),
                                rotor_omega_rms=float(np.sqrt(np.mean(rotor_omega_error**2))),
                                state_max=float(np.max(np.abs(error))), state=state))
            checkpoints = {399+12, 434-1, 434+15, 434+30, 221+15, 221+30, 384+15, 417+15}
            if args.score_births and k in checkpoints and k >= 47:
                onsets = list(range(k-23, k-3, 3))
                labels, comparison = tracker.compare_births(sorted(set(onsets)))
                order = np.argsort(comparison.log_bayes_factors)[::-1][:5]
                evidence.append(dict(report=k, best=[dict(code=int(labels[i][0]), site=int(labels[i][1]),
                                                           onset=int(labels[i][2]),
                                                           log_bayes_factor=float(comparison.log_bayes_factors[i]),
                                                           amplitude=float(comparison.amplitude_means[i])) for i in order]))
                print(json.dumps(evidence[-1]), flush=True)
            if k%60 == 0:
                print(json.dumps({"report": k, "wall_s": perf_counter()-start,
                                  "state_rms": records[-1]["state_rms"], "nis": row["nis"]}), flush=True)
        result["status"] = "complete"
    except Exception as exc:
        result.update(status="failed", failure_type=type(exc).__name__, failure=str(exc))
        if plant is not None:
            failure_path = args.output.with_suffix(".failure.npz")
            np.savez_compressed(failure_path, **plant.snapshot())
            result["failure_snapshot_sha256"] = sha(failure_path)
    finally:
        result["process_seconds"] = perf_counter()-start
        result["reports_completed"] = len(records)
        result["native_source_unchanged_during_run"] = (
            result["native_model_sha256"] == sha(ROOT/"models/native_state_model.py"))
        result["tracker_source_unchanged_during_run"] = (
            result["tracker_sha256"] == sha(ROOT/"models/native_state_tracker.py"))
        if not result["native_source_unchanged_during_run"] or not result["tracker_source_unchanged_during_run"]:
            result["source_drift_invalidates_formal_validation"] = True
        result["input_evidence_checkpoints"] = evidence
        if decoder is not None:
            result["conditional_input_declarations"] = decoder.history
            result["conditional_input_ends"] = decoder.ends
            result["decision_checks"] = decoder.diagnostics
        if records:
            timings = np.array([r["compute_seconds"] for r in records])
            result["timing_seconds"] = {"median": float(np.median(timings)),
                                         "p95": float(np.quantile(timings, .95)),
                                         "max": float(max(timings)), "sum": float(sum(timings))}
            result["state_error"] = {"last_rms": records[-1]["state_rms"],
                                       "max_rms": max(r["state_rms"] for r in records)}
            np.savez_compressed(args.output.with_suffix(".npz"),
                                **{key: np.asarray([r[key] for r in records]) for key in records[0]})
        if plant is not None:
            plant.close()
        args.output.write_text(json.dumps(result, indent=2, allow_nan=False)+"\n")
        print(json.dumps(result), flush=True)
    return 0 if result["status"] == "complete" else 1


if __name__ == "__main__":
    raise SystemExit(main())
