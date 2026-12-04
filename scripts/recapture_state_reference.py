"""Recapture saved CAL physical profiles with full ANDES DAE state history.

This is a state-reference diagnostic only. It exports labels separately and
never passes truth to a state observer. It uses the exact existing parent
seeds, noise seeds, condition and physical truth; it does not draw new inputs.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import sys
import time
from unittest.mock import patch

for _key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[_key] = "1"

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output/state_input_observer_20261203"
DATA = ROOT / "output/review_campaign_20261203_changepoint/development_balanced/cal"
RUNTIME = ROOT / "output/reproducibility/runtime"
RATE = 30
REPORTS = 720
DEFAULT_ROWS = (2, 86, 3, 13)
ORIGINAL_CAPTURE_SCRIPT_SHA256 = "25d0a123a75ec5b3c2ef0b984cfa6b8d3ddc9211b826e783201d40b82d6244d6"

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(RUNTIME / "src"))
from reproducibility import bootstrap
bootstrap.activate(RUNTIME)
from simulators.ieee39 import plants
from simulators.review_campaign import _simulate_one


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def canonical_hash(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                  allow_nan=False).encode()).hexdigest()


def _names(values):
    if values is None:
        return []
    return [str(x) for x in list(values)]


def capture(run_row: dict):
    """Run the exact campaign helper while retaining its final ANDES System."""
    import andes
    base_load = andes.load
    systems = []

    def retain_loaded(*args, **kwargs):
        system = base_load(*args, **kwargs)
        systems.append(system)
        return system

    with patch.object(andes, "load", retain_loaded):
        record, audit = _simulate_one(plants, run_row, stress=False)
    if not systems:
        raise RuntimeError("ANDES load was not captured during the authorized replay")
    system = systems[-1]
    ts = system.dae.ts
    t = np.asarray(ts.t, dtype=np.float64).copy()
    x = np.asarray(ts.x, dtype=np.float64).copy()
    y = np.asarray(ts.y, dtype=np.float64).copy()
    if t.ndim != 1 or x.ndim != 2 or y.ndim != 2 or len(t) != len(x) or len(t) != len(y):
        raise RuntimeError(f"unexpected full DAE history shapes t={t.shape}, x={x.shape}, y={y.shape}")
    if not np.isfinite(t).all() or not np.isfinite(x).all() or not np.isfinite(y).all():
        raise RuntimeError("captured ANDES state history contains nonfinite entries")
    grid = np.arange(REPORTS, dtype=float) / RATE
    if t[0] > grid[1] + 1e-10 or t[-1] < grid[-1] - 1e-10:
        raise RuntimeError(f"captured DAE history does not cover report grid through {grid[-1]} s: {t[[0,-1]]}")

    def sample(matrix):
        return np.column_stack([np.interp(grid, t, matrix[:, j]) for j in range(matrix.shape[1])])

    x30, y30 = sample(x), sample(y)
    dae = system.dae
    x_names, y_names = _names(getattr(dae, "x_name", None)), _names(getattr(dae, "y_name", None))
    gen = system.GENROU
    governor = system.TGOV1N
    buses = [int(b) for b in gen.bus.v]
    xdelta = np.asarray(gen.delta.a, dtype=int).reshape(-1)
    xomega = np.asarray(gen.omega.a, dtype=int).reshape(-1)
    ytm = np.asarray(gen.tm.a, dtype=int).reshape(-1)
    governor_order = [list(governor.syn.v).index(k) for k in gen.idx.v]
    ypout = np.asarray(governor.pout.a, dtype=int).reshape(-1)[governor_order]
    if not (len(buses) == len(xdelta) == len(xomega) == len(ytm) == len(ypout)):
        raise RuntimeError("GENROU/governor state and address vectors are not aligned")
    rotor_delta, rotor_omega = x[:, xdelta], x[:, xomega]
    signed_shaft = y[:, ytm] - y[:, ypout]
    signed_shaft30 = y30[:, ytm] - y30[:, ypout]
    state_addresses = {
        "x": [{"index": int(i), "name": x_names[int(i)] if int(i) < len(x_names) else None}
              for i in range(x.shape[1])],
        "y": [{"index": int(i), "name": y_names[int(i)] if int(i) < len(y_names) else None}
              for i in range(y.shape[1])],
        "GENROU_delta_x_indices": xdelta.tolist(), "GENROU_omega_x_indices": xomega.tolist(),
        "GENROU_tm_y_indices": ytm.tolist(), "TGOV1N_pout_y_indices_in_GENROU_order": ypout.tolist(),
        "GENROU_bus_order": buses,
        "GENROU_delta_names": [x_names[i] if i < len(x_names) else None for i in xdelta],
        "GENROU_omega_names": [x_names[i] if i < len(x_names) else None for i in xomega],
        "GENROU_tm_names": [y_names[i] if i < len(y_names) else None for i in ytm],
        "TGOV1N_pout_names": [y_names[i] if i < len(y_names) else None for i in ypout],
    }
    state_audit = {
        "system_model": "ANDES GENROU / TGOV1N full IEEE-39 DAE",
        "raw_history_samples": int(len(t)), "x_state_count": int(x.shape[1]),
        "y_algebraic_count": int(y.shape[1]), "report_rate_hz": RATE,
        "t_raw_start_s": float(t[0]), "t_raw_end_s": float(t[-1]),
        "report_zero_sampling": "np.interp at t=0 uses the first stored DAE state at t=1/128 s (left-edge constant), matching plants.py report-grid sampling",
        "timestep_min_s": float(np.min(np.diff(t))), "timestep_max_s": float(np.max(np.diff(t))),
        "genrou_buses": buses,
        "rotor_delta_units": "ANDES GENROU state units as stored (rad)",
        "rotor_omega_units": "ANDES GENROU state units as stored (p.u. speed)",
        "signed_shaft_forcing_definition": "GENROU.tm algebraic minus matched TGOV1N.pout algebraic; p.u.; sign preserved",
        "signed_shaft_forcing_minmax_pu": [float(signed_shaft.min()), float(signed_shaft.max())],
        "signed_shaft_forcing30_minmax_pu": [float(signed_shaft30.min()), float(signed_shaft30.max())],
        "time_series_field_names_present": bool(x_names and y_names),
    }
    return system, record, audit, (t, x, y, x30, y30, rotor_delta, rotor_omega, signed_shaft, signed_shaft30), state_addresses, state_audit, len(systems)


def audit_signed_forcing(t128, forcing128, forcing30, buses, physical_truth):
    """Compare the captured mechanical residual with scheduled input away from edges."""
    t128 = np.asarray(t128, dtype=float)
    actual = np.asarray(forcing128, dtype=float)
    grid30 = np.arange(REPORTS, dtype=float) / RATE
    schedule128 = np.zeros_like(actual)
    schedule30 = np.zeros((REPORTS, len(buses)), dtype=float)
    guards = np.ones(len(t128), dtype=bool)
    for event in physical_truth:
        if int(event.get("code", -1)) != 3 or int(event["bus"]) not in buses:
            continue
        j = list(buses).index(int(event["bus"]))
        duration = int(event.get("duration", int(event["end"])-int(event["onset"])))
        start_s, end_s = int(event["onset"])/RATE, (int(event["onset"])+duration)/RATE
        magnitude = float(event["strength"])
        schedule128[(t128 >= start_s) & (t128 < end_s), j] += magnitude
        lo, hi = int(event["onset"]), int(event["onset"])+duration
        schedule30[lo:hi, j] += magnitude
        guards &= np.abs(t128-start_s) > .03
        guards &= np.abs(t128-end_s) > .03
    raw_error = np.abs(actual-schedule128)
    guarded_error = float(np.max(raw_error[guards])) if np.any(guards) else None
    report_error = float(np.max(np.abs(np.asarray(forcing30)-schedule30)))
    return {"definition": "GENROU.tm - corresponding TGOV1N.pout; signed p.u.",
            "raw_128hz_max_abs_error_outside_30ms_event_edge_guard_pu": guarded_error,
            "raw_128hz_guard_seconds": .03,
            "report30_max_abs_difference_from_half_open_event_schedule_pu": report_error,
            "report30_edge_difference_is_expected": True,
            "note": "The TDS step is 1/128 s while event truth is report-aligned at 30 Hz; linear interpolation at the report-grid event edges can be fractional. Raw internal-grid forcing is authoritative for this audit.",
            "scheduled_torque_truth_event_count": sum(int(e.get("code", -1)) == 3 for e in physical_truth)}


def main(argv=None):
    global OUT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", nargs="*", type=int, default=list(DEFAULT_ROWS),
                        help="only existing CAL row indices; defaults to 2,86,3,13")
    parser.add_argument("--output-dir", type=Path, default=OUT,
                        help="destination for resumable state-reference outputs")
    args = parser.parse_args(argv)
    if tuple(args.rows) != DEFAULT_ROWS:
        raise ValueError(f"this authorization permits exactly rows {DEFAULT_ROWS}, got {tuple(args.rows)}")
    OUT = args.output_dir.expanduser().resolve()
    if OUT.exists() and any(OUT.iterdir()):
        # This folder is reserved for this exact recapture. Resume is safe only
        # for completed parent files whose source/profile receipt still matches.
        print("output folder already has contents; validating resumable capture")
    else:
        OUT.mkdir(parents=True, exist_ok=True)
    design_path = DATA / "design.json"
    data_path, source_path, manifest_path = DATA / "pmu.npy", DATA / "source_pmu.npy", DATA / "manifest.json"
    design = json.loads(design_path.read_text(encoding="utf-8"))
    data = np.load(data_path, mmap_mode="r", allow_pickle=False)
    source_pmu = np.load(source_path, mmap_mode="r", allow_pickle=False)
    if data.shape != (len(design), REPORTS, 8, 5) or source_pmu.shape != data.shape:
        raise ValueError("CAL arrays/design are not aligned with the expected 720x8x5 schema")
    wanted = [design[i] for i in args.rows]
    parent_rows = {}
    for idx, row in zip(args.rows, wanted, strict=True):
        parent = str(row["parent"])
        parent_rows.setdefault(parent, []).append(int(idx))
    if len(parent_rows) != 3:
        raise RuntimeError(f"expected exact parent dedup to three simulations, got {len(parent_rows)}")
    file_inputs = {"cal_design_sha256": sha(design_path), "cal_pmu_sha256": sha(data_path),
                   "cal_source_pmu_sha256": sha(source_path), "cal_manifest_sha256": sha(manifest_path),
                   "recapture_script_sha256": sha(Path(__file__)),
                   "review_campaign_source_sha256": sha(ROOT/"simulators/review_campaign.py"),
                   "plants_source_sha256": sha(ROOT/"simulators/ieee39/plants.py"),
                   "runtime_calibration_sha256": sha(RUNTIME/"src/andes_paired_torque_dec01.py"),
                   "runtime_manifest_sha256": sha(RUNTIME/"runtime_manifest.json")}
    run_manifest_path = OUT / "recapture_manifest.json"
    prior = json.loads(run_manifest_path.read_text(encoding="utf-8")) if run_manifest_path.is_file() else None
    if prior:
        prior_inputs = prior.get("inputs", {})
        if any(prior_inputs.get(key) != value for key, value in file_inputs.items()
               if key != "recapture_script_sha256"):
            raise RuntimeError("existing recapture has different input/source hashes; refusing overwrite or resume")
    completed = dict(prior.get("profiles", {})) if prior else {}
    # Fully sealed prior output is a read-only verification. Do not rewrite its
    # original manifest, metadata, or state arrays during a replay invocation.
    if prior and prior.get("status") == "complete" and len(completed) == len(parent_rows):
        for profile_key, item in completed.items():
            npz_path = OUT / item["npz"]
            meta_path = OUT / item["metadata"]
            if not npz_path.is_file() or not meta_path.is_file():
                raise RuntimeError(f"completed profile is missing: {profile_key}")
            if sha(npz_path) != item.get("npz_sha256") or sha(meta_path) != item.get("metadata_sha256"):
                raise RuntimeError(f"completed profile failed its receipt hash: {profile_key}")
        print(json.dumps({"status": "verified_existing_read_only", "manifest": str(run_manifest_path),
                          "profiles": len(completed), "simulations_run": 0}, sort_keys=True))
        return
    inherited_invocations = int(prior.get("physical_solver_invocations", 0)) if prior else 0
    legacy_prior_invocations = prior.get("total_physical_solver_invocations_including_discarded_attempt") if prior else None
    inherited_runtime = float(prior.get("sum_saved_profile_replay_runtime_seconds", 0.)) if prior else 0.
    run_manifest = {"status": "running", "purpose": "separate state-reference diagnostic; not observer input",
                    "promoted_cli_source_sha256": sha(Path(__file__)),
                    "original_capture_script_sha256": ORIGINAL_CAPTURE_SCRIPT_SHA256,
                    "authorized_cal_rows": list(args.rows), "deduplicated_parent_count": 3,
                    "row_parent_map": {str(i): str(design[i]["parent"]) for i in args.rows},
                    "inputs": file_inputs, "profiles": completed,
                    "observer_received_truth_or_state": False, "new_seeds_or_conditions": False,
                    "no_retries_with_redrawn_randomness": True,
                    "discarded_same_input_attempts": list(prior.get("discarded_same_input_attempts", [])) if prior else [],
                    "completed_unique_profile_replays": len(completed),
                    "physical_solver_invocations": inherited_invocations,
                    "new_physical_solver_invocations": 0,
                    "legacy_prior_invocations_including_discarded_attempt": legacy_prior_invocations,
                    "inherited_saved_profile_replay_runtime_seconds": inherited_runtime,
                    "andes_version": importlib.metadata.version("andes")}
    run_manifest_path.write_text(json.dumps(run_manifest, indent=2, sort_keys=True)+"\n", encoding="utf-8")

    for parent, row_indexes in parent_rows.items():
        first_index = row_indexes[0]
        row = design[first_index]
        physical = row.get("physical_truth", row.get("truth", []))
        job = {"parent": parent, "split": "cal", "seed": row["seed"],
               "noise_seed": row["noise_seed"], "condition": row["condition"],
               "stress": row.get("stress", {}), "truth": physical,
               "physical_truth": physical}
        profile_id = hashlib.sha256(parent.encode()).hexdigest()[:20]
        npz_path = OUT / f"parent_{profile_id}.npz"
        meta_path = OUT / f"parent_{profile_id}.json"
        profile_key = profile_id
        if profile_key in completed and npz_path.is_file() and meta_path.is_file():
            if sha(npz_path) == completed[profile_key].get("npz_sha256") and sha(meta_path) == completed[profile_key].get("metadata_sha256"):
                print(json.dumps({"parent": parent, "status": "verified_existing_read_only", "simulations_run": 0}), flush=True)
                continue
            raise RuntimeError(f"existing parent output failed its sealed hash: {parent}")
        if npz_path.exists() or meta_path.exists():
            raise FileExistsError(f"unsealed partial profile output exists for {parent}; inspect before resuming")

        import andes
        started = time.perf_counter()
        system, replayed, audit, arrays, addresses, state_audit, solver_invocations = capture(job)
        t, x, y, x30, y30, rotor_delta, rotor_omega, signed_shaft, signed_shaft30 = arrays
        row_diagnostics = []
        for idx in row_indexes:
            target = np.asarray(source_pmu[idx], dtype=np.float32)
            exact = np.array_equal(replayed, target)
            max_abs = float(np.max(np.abs(replayed.astype(np.float64)-target.astype(np.float64))))
            row_diagnostics.append({"row": idx, "arm": design[idx].get("arm"),
                "row_source_sha256": hashlib.sha256(np.ascontiguousarray(target).view(np.uint8)).hexdigest(),
                "replay_exact_match": bool(exact), "max_abs_error": max_abs,
                "changed_scalars": int(np.count_nonzero(replayed != target)),
                "recorded_integrator_step_s": design[idx].get("simulation_audit", {}).get("integrator_step_s"),
                "original_simulation_retry_attempts": design[idx].get("simulation_audit", {}).get("retry_attempts", [])})
        gen = system.GENROU
        torque_truth = [dict(e) for e in physical if int(e.get("code", -1)) == 3]
        force_schedule = np.zeros((REPORTS, len(gen.bus.v)), dtype=np.float64)
        for event in torque_truth:
            if int(event["bus"]) not in [int(b) for b in gen.bus.v]:
                continue
            j = [int(b) for b in gen.bus.v].index(int(event["bus"]))
            duration = int(event.get("duration", int(event["end"])-int(event["onset"])))
            lo, hi = int(event["onset"]), int(event["onset"])+duration
            force_schedule[lo:hi, j] += float(event["strength"])
        forcing_audit = audit_signed_forcing(t, signed_shaft, signed_shaft30,
            [int(b) for b in gen.bus.v], physical)
        profile_meta = {
            "parent": parent, "rows": row_indexes,
            "source_physical_truth": physical, "seed": row["seed"], "noise_seed": row["noise_seed"],
            "condition": row["condition"], "stress": row.get("stress"),
            "simulation_input_sha256": canonical_hash({k: job[k] for k in ("seed", "noise_seed", "condition", "stress", "truth")}),
            "case_sha256": audit.get("case_sha256"), "andes_version": audit.get("andes_version"),
            "replay_runtime_seconds": time.perf_counter()-started,
            "simulation_audit": audit, "state_audit": state_audit,
            "state_addresses": addresses, "source_pmu_comparisons": row_diagnostics,
            "signed_shaft_truth_schedule_report_grid": "per-GENROU bus, p.u., reports [onset,end)",
            "signed_shaft_forcing_audit": forcing_audit,
            "state_reference_only_not_for_observer": True,
            "truth_not_passed_to_observer": True,
        }
        np.savez_compressed(npz_path, t128=t, x128=x, y128=y, t30=np.arange(REPORTS)/RATE,
                            x30=x30, y30=y30, genrou_bus=np.asarray([int(b) for b in gen.bus.v]),
                            genrou_delta128=rotor_delta, genrou_omega128=rotor_omega,
                            signed_shaft_forcing128=signed_shaft,
                            signed_shaft_forcing30=signed_shaft30,
                            scheduled_torque30=force_schedule,
                            replayed_source_pmu=replayed)
        meta_path.write_text(json.dumps(profile_meta, indent=2, sort_keys=True, allow_nan=False)+"\n", encoding="utf-8")
        completed[profile_key] = {"parent": parent, "npz": npz_path.name, "metadata": meta_path.name,
                                  "npz_sha256": sha(npz_path), "metadata_sha256": sha(meta_path),
                                  "source_pmu_exact_all_rows": all(x["replay_exact_match"] for x in row_diagnostics),
                                  "rows": row_indexes}
        run_manifest["physical_solver_invocations"] += int(solver_invocations)
        run_manifest["new_physical_solver_invocations"] += int(solver_invocations)
        run_manifest["completed_unique_profile_replays"] = len(completed)
        run_manifest["profiles"] = completed
        run_manifest["status"] = "running"
        run_manifest_path.write_text(json.dumps(run_manifest, indent=2, sort_keys=True)+"\n", encoding="utf-8")
        # Release the large ANDES system before the next parent simulation.
        del system
        print(json.dumps({"parent": parent, "rows": row_indexes,
                          "all_source_pmu_exact": completed[profile_key]["source_pmu_exact_all_rows"],
                          "max_replay_error": max(d["max_abs_error"] for d in row_diagnostics),
                          "runtime_s": completed[profile_key].get("runtime_seconds", profile_meta["replay_runtime_seconds"])}), flush=True)

    run_manifest["profiles"] = completed
    run_manifest["status"] = "complete" if len(completed) == len(parent_rows) else "partial"
    run_manifest["sum_saved_profile_replay_runtime_seconds"] = sum(
        float(json.loads((OUT / item["metadata"]).read_text(encoding="utf-8")).get("replay_runtime_seconds", 0.))
        for item in completed.values())
    run_manifest["new_saved_profile_replay_runtime_seconds"] = max(
        0., run_manifest["sum_saved_profile_replay_runtime_seconds"]-inherited_runtime)
    run_manifest["state_export_format"] = {"t128": "s", "x128": "ANDES DAE x state vector", "y128": "ANDES DAE y algebraic vector",
        "x30/y30": "linear interpolation at exact original report times k/30, k=0..719",
        "genrou_delta128": "GENROU delta state columns, radians", "genrou_omega128": "GENROU omega state columns, per-unit speed",
        "signed_shaft_forcing128": "GENROU.tm minus matched TGOV1N.pout, p.u., signed"}
    run_manifest_path.write_text(json.dumps(run_manifest, indent=2, sort_keys=True)+"\n", encoding="utf-8")
    if run_manifest["status"] != "complete":
        raise RuntimeError("recapture ended partial; existing state outputs and manifest preserved")
    print(json.dumps({"status": run_manifest["status"], "parents": len(completed),
                      "profiles": completed, "manifest": str(run_manifest_path)}, sort_keys=True))


if __name__ == "__main__":
    main()
