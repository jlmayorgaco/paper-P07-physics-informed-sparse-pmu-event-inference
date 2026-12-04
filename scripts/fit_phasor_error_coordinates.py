"""Transform the sealed V4 TRAIN residuals and fit a Cartesian diagnostic model.

This script consumes saved residuals only. It does not invoke ANDES, redraw
seeds, read CAL/blind records, or overwrite prior outputs.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import sys
import time

for _key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[_key] = "1"

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TRAIN = ROOT / "output/review_campaign_20261203_changepoint/development_balanced/train"
V4 = ROOT / "output/native_uncertainty_20261203/one_step_balanced_v4"
NOISE = ROOT / "output/state_input_observer_20261203/noise_fit.npz"
BANK = ROOT / "output/state_input_observer_20261203/operating_point_bank.npz"
TERMINALS = ROOT / "output/reproducibility/runtime/data/andes_reference/terminal_mapping.csv"
DEFAULT_OUT = ROOT / "output/native_uncertainty_20261203/cartesian_v4"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def open_placeholders(targets: np.ndarray, event: dict, terminal_rows: list[dict]) -> np.ndarray:
    """Return [reports,8] current placeholders from the event/readout contract."""
    targets = np.asarray(targets, dtype=int)
    result = np.zeros((len(targets), 8), bool)
    if int(event.get("code", -1)) != 2:
        return result
    a = int(event.get("a", -1)); b = int(event.get("b", -1))
    opened_pmus = [int(row["pmu_bus"]) for row in terminal_rows
                   if {int(row["src"]), int(row["dst"])} == {a, b}]
    for bus in opened_pmus:
        result[:, (2, 5, 6, 10, 19, 22, 29, 39).index(bus)] = (
            (targets >= int(event["onset"])) & (targets < int(event["end"]))
        )
    return result


def _segment(target: int, onset: int, end: int) -> str:
    if target < onset:
        return "pre_event"
    if target < end:
        return "event_active"
    return "post_clear"


def run(output: Path = DEFAULT_OUT, *, residual_kind='one-step') -> dict:
    from models.native_discrepancy import fit_native_discrepancy, known_noise_covariances
    from models.phasor_error_coordinates import (
        DIM, average_transformed_noise, polar_to_cartesian_jacobians,
        polar_to_cartesian_residuals,
    )

    if residual_kind not in ('one-step', 'same-state'):
        raise ValueError('residual_kind must be one-step or same-state')
    if output.exists():
        raise FileExistsError(f"refusing to overwrite existing output {output}")
    for path in (TRAIN / "design.json", TRAIN / "pmu.npy", TRAIN / "source_pmu.npy",
                 NOISE, BANK, TERMINALS, V4 / "one_step_manifest.json"):
        if not path.is_file():
            raise FileNotFoundError(path)
    v4_manifest_path = V4 / "one_step_manifest.json"
    v4_manifest = json.loads(v4_manifest_path.read_text(encoding="utf-8"))
    if v4_manifest.get("status") != "complete" or v4_manifest.get("fit_status") != "diagnostic_review_only":
        raise RuntimeError("V4 must be a completed review-only TRAIN artifact")
    if v4_manifest.get("state_frame") is None or "baseline-aligned" not in v4_manifest["state_frame"]:
        raise RuntimeError("V4 is not baseline aligned")
    rows = json.loads((TRAIN / "design.json").read_text(encoding="utf-8"))
    pmu = np.load(TRAIN / "pmu.npy", mmap_mode="r", allow_pickle=False)
    source = np.load(TRAIN / "source_pmu.npy", mmap_mode="r", allow_pickle=False)
    if pmu.shape != source.shape or pmu.shape[0] != len(rows):
        raise RuntimeError("TRAIN design and PMU arrays do not align")
    with TERMINALS.open(newline="", encoding="utf-8") as f:
        terminal_rows = list(csv.DictReader(f))
    bus_order = (2, 5, 6, 10, 19, 22, 29, 39)
    if tuple(int(x["pmu_bus"]) for x in terminal_rows) != bus_order:
        raise RuntimeError("terminal mapping PMU order differs from calibrated channel order")
    bank = np.load(BANK, allow_pickle=False)
    current_center = np.asarray(bank["current_center_A"], float)
    with np.load(NOISE, allow_pickle=False) as z:
        noise0, noise1 = known_noise_covariances({k: z[k] for k in z.files})

    profile_records = v4_manifest["profiles"]
    if len(profile_records) != 16 or len({p["parent"] for p in profile_records}) != 16:
        raise RuntimeError("V4 selection must contain sixteen unique TRAIN parents")
    selected_indices = [int(p["row_index"]) for p in profile_records]
    max_reports = max(len(np.load(p["one_step_file"], allow_pickle=False)["report_indices"])
                      for p in profile_records)
    parents = len(profile_records)
    polar = np.zeros((parents, max_reports, DIM), float)
    cart = np.zeros_like(polar)
    masks = np.zeros_like(polar, bool)
    indices = np.full((parents, max_reports), -1, dtype=np.int64)
    jac = np.zeros((parents, max_reports, DIM, DIM), float)
    current_pred = np.zeros((parents, max_reports, 8), complex)
    events = []
    stats_records = []

    for pidx, record in enumerate(profile_records):
        idx = int(record["row_index"])
        row = rows[idx]
        if row.get("split") != "train" or row.get("arm") != "physical" or len(row.get("physical_truth", [])) != 1:
            raise RuntimeError(f"ineligible nonphysical/overlay row in V4: {idx}")
        if not np.array_equal(np.asarray(pmu[idx], np.float32), np.asarray(source[idx], np.float32)):
            raise RuntimeError(f"source PMU mismatch for TRAIN row {idx}")
        ev = row["physical_truth"][0]
        if int(ev["code"]) not in (1, 2, 3, 4):
            raise RuntimeError(f"nonphysical selected code {ev['code']}")
        with np.load(record["one_step_file"], allow_pickle=False) as z:
            source_k = np.asarray(z["report_indices"], dtype=int)
            prefix = 'one_step' if residual_kind == 'one-step' else 'same_state'
            r = np.asarray(z[prefix+'_residuals'], float)
            saved_mask = np.asarray(z[prefix+'_masks'], bool)
            frame = str(z["state_frame"].item()) if "state_frame" in z.files else "unknown"
        if frame != "baseline_aligned":
            raise RuntimeError(f"V4 row {idx} lacks aligned-state provenance")
        target = source_k + int(residual_kind == 'one-step')
        n = len(target)
        if not np.all((target >= 0) & (target < len(pmu[idx]))):
            raise RuntimeError(f"out-of-range target report for row {idx}")
        placeholders = open_placeholders(target, ev, terminal_rows)
        cart_r, cart_m, phasor = polar_to_cartesian_residuals(
            np.asarray(pmu[idx, target]), r, current_center, open_placeholder=placeholders)
        cart_r[~saved_mask] = 0.
        cart_m &= saved_mask
        polar[pidx, :n] = r
        cart[pidx, :n] = cart_r
        masks[pidx, :n] = cart_m
        indices[pidx, :n] = target
        current_pred[pidx, :n] = phasor
        jac[pidx, :n] = polar_to_cartesian_jacobians(phasor)
        events.append(ev)
        stats_records.append({"row_index": idx, "parent": record["parent"], "code": int(ev["code"]),
                              "onset": int(ev["onset"]), "end": int(ev["end"]),
                              "target_reports": int(n), "open_current_placeholder_samples": int(placeholders.sum() // 1),
                              "valid_cartesian_current_features": int(cart_m[:, 2::4].sum()+cart_m[:, 3::4].sum())})

    c0_cart, c1_cart, cov_audit = average_transformed_noise(noise0, noise1, jac, indices, masks)
    fit = fit_native_discrepancy(cart, c0_cart, c1_cart, masks, time_indices=indices)
    output.mkdir(parents=True)
    model_path = output / "cartesian_discrepancy_diagnostic.npz"
    fit.save(model_path)
    residual_path = output / "cartesian_residuals_train.npz"
    np.savez_compressed(residual_path, residuals=cart.astype(np.float32), masks=masks,
                        target_reports=indices, predicted_current=current_pred,
                        known_noise_c0_cart=c0_cart, known_noise_c1_cart=c1_cart,
                        polar_residuals=polar.astype(np.float32), selected_row_indices=np.asarray(selected_indices))

    family_stats = {}
    phase_points = []
    phase_points_by_pmu = {str(bus): [] for bus in (2, 5, 6, 10, 19, 22, 29, 39)}
    complex_by_family = {}
    for pidx, ev in enumerate(events):
        code = int(ev["code"])
        complex_by_family.setdefault(str(code), [])
        for t in range(max_reports):
            target = indices[pidx, t]
            if target < 0:
                continue
            stage = _segment(int(target), int(ev["onset"]), int(ev["end"]))
            row_stats = family_stats.setdefault(str(code), {}).setdefault(stage, {"samples": 0, "energy_sum": 0.})
            for j in range(8):
                if not masks[pidx, t, 4*j+2:4*j+4].all():
                    continue
                pair = cart[pidx, t, 4*j+2:4*j+4]
                row_stats["samples"] += 1
                row_stats["energy_sum"] += float(pair @ pair)
                if code == 1 and stage == "event_active":
                    amplitude = abs(current_pred[pidx, t, j])
                    phase_abs_deg = abs(float(polar[pidx, t, 4*j+3]))*.012
                    if amplitude > 0.:
                        point = (float(1/amplitude), phase_abs_deg,
                                 float(np.linalg.norm(pair)), code, int(j), int(target))
                        phase_points.append(point)
                        phase_points_by_pmu[str((2, 5, 6, 10, 19, 22, 29, 39)[j])].append(point)
    for code, segments in family_stats.items():
        for stage, values in segments.items():
            values["complex_rms_normalized"] = float(np.sqrt(values.pop("energy_sum") / max(values["samples"], 1)))
    if len(phase_points) >= 2:
        x = np.asarray([q[0] for q in phase_points]); y = np.asarray([q[1] for q in phase_points])
        pearson = float(np.corrcoef(x, y)[0, 1]) if np.std(x) and np.std(y) else None
    else:
        pearson = None
    if len(phase_points) >= 2:
        order_x = np.argsort(np.argsort(x)); order_y = np.argsort(np.argsort(y))
        spearman = float(np.corrcoef(order_x, order_y)[0, 1]) if np.std(order_x) and np.std(order_y) else None
    else:
        spearman = None

    per_pmu_phase = {}
    for bus, points in phase_points_by_pmu.items():
        inv_amp = np.asarray([q[0] for q in points], float)
        phase = np.asarray([q[1] for q in points], float)
        complex_error = np.asarray([q[2] for q in points], float)
        valid_corr = len(points) >= 2 and np.std(inv_amp) > 0 and np.std(phase) > 0
        per_pmu_phase[bus] = {
            "samples": int(len(points)),
            "pearson_abs_phase_vs_inverse_amplitude": float(np.corrcoef(inv_amp, phase)[0, 1]) if valid_corr else None,
            "phase_abs_deg_mean": float(phase.mean()) if len(phase) else None,
            "phase_abs_deg_median": float(np.median(phase)) if len(phase) else None,
            "complex_error_normalized_rms": float(np.sqrt(np.mean(complex_error**2))) if len(complex_error) else None,
            "predicted_current_amplitude_A_median": float(np.median(1/inv_amp)) if len(inv_amp) else None,
        }

    source_paths = [TRAIN/"design.json", TRAIN/"pmu.npy", TRAIN/"source_pmu.npy", NOISE, BANK,
                    TERMINALS, v4_manifest_path, ROOT/"models/native_discrepancy.py",
                    ROOT/"models/phasor_error_coordinates.py", Path(__file__)]
    manifest = {
        "status": "diagnostic_complete", "fit_status": "diagnostic_review_only",
        "residual_kind": residual_kind,
        "dynamic_transition_error_included": residual_kind == 'one-step',
        "fit_eligible_for_observer": False, "split": "train", "parents": parents,
        "selection_rule": "exact sixteen unique physical TRAIN rows from V4; no overlays; no new seeds or simulations",
        "coordinate_semantics": "per PMU: voltage magnitude, voltage angle, Cartesian current real/imaginary; current error is exact complex difference / 5 A",
        "known_sensor_noise_transform": "equal-parent average J_t C0 J_t' and J_t C1 J_(t-1)' at the predicted current phasor; lag pairs use only consecutive target reports",
        "open_placeholder_policy": "current Cartesian discrepancy rows masked for PMUs whose terminal branch is open and producer current is forced to zero; transformed known sensor covariance remains represented on valid rows",
        "source_hashes": {str(p): sha256(p) for p in source_paths},
        "artifact_hashes": {str(model_path): sha256(model_path), str(residual_path): sha256(residual_path)},
        "v4_rows": stats_records, "family_cartesian_rms": family_stats,
        "fault_active_phase_error_vs_inverse_predicted_amplitude": {
            "pairs": int(len(phase_points)), "pearson": pearson, "spearman": spearman,
            "phase_error_abs_deg_mean": float(np.mean([q[1] for q in phase_points])) if phase_points else None,
            "phase_error_abs_deg_median": float(np.median([q[1] for q in phase_points])) if phase_points else None,
            "complex_error_normalized_rms": float(np.sqrt(np.mean([q[2]**2 for q in phase_points]))) if phase_points else None,
        },
        "fault_active_phase_error_by_pmu": per_pmu_phase,
        "noise_covariance_transform_audit": cov_audit,
        "fit": dict(fit.diagnostics), "finished_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "note": "No CAL/blind data were read. The output is diagnostic and is not approved for detector use.",
    }
    (output/"manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True,
                                                       allow_nan=False)+"\n", encoding="utf-8")
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUT)
    parser.add_argument('--residual-kind', choices=('one-step', 'same-state'), default='one-step')
    args = parser.parse_args(argv)
    result = run(args.output, residual_kind=args.residual_kind)
    print(json.dumps({k: result[k] for k in (
        "status", "fit_status", "parents", "family_cartesian_rms",
        "fault_active_phase_error_vs_inverse_predicted_amplitude", "fit")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
