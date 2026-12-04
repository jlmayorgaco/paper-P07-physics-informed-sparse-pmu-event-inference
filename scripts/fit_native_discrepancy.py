"""Fit TRAIN-only native-model discrepancy from a sealed parent selection.

This is a development calibration utility. It never reads CAL or blind data,
never redraws a failed parent, and refuses to overwrite an existing output.
"""
from __future__ import annotations

import argparse
from contextlib import nullcontext
import hashlib
import json
import os
from pathlib import Path
import sys
import time

for _thread_env in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[_thread_env] = "1"

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from models.native_discrepancy import fit_native_discrepancy, known_noise_covariances

TRAIN = ROOT / "output/review_campaign_20261203_changepoint/development_balanced/train"
NOISE_FIT = ROOT / "output/state_input_observer_20261203/noise_fit.npz"
OP_BANK = ROOT / "output/state_input_observer_20261203/operating_point_bank.npz"
DEFAULT_OUT = ROOT / "output/native_uncertainty_20261203"
BLOCKS = (0, 5, 10, 15)
SAMPLE_COUNT = 720
DT = 1 / 30


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def select_train_parents(rows: list[dict]) -> list[dict]:
    """Predeclared 4×(fault,torque) selection, unique physical parents only."""
    selected = []
    used = set()
    for code in (1, 3):
        for block in BLOCKS:
            matches = [(i, row) for i, row in enumerate(rows)
                       if row.get("split") == "train" and row.get("arm") == "physical"
                       and int(row.get("block", -1)) == block
                       and len(row.get("physical_truth", [])) == 1
                       and int(row["physical_truth"][0].get("code", -1)) == code]
            matches.sort(key=lambda item: item[0])
            chosen = next(((i, row) for i, row in matches if row.get("parent") not in used), None)
            if chosen is None:
                raise RuntimeError(f"no eligible unique TRAIN parent for code={code}, block={block}")
            i, row = chosen
            used.add(row["parent"])
            selected.append({"row_index": int(i), "row": row})
    return selected


def _raw_to_model(raw: np.ndarray, current_center: np.ndarray, base_current: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Convert a 720×8×5 record to model normalized values and validity mask."""
    raw = np.asarray(raw, dtype=float)
    if raw.shape != (SAMPLE_COUNT, 8, 5):
        raise ValueError(f"expected [720,8,5] PMU record, got {raw.shape}")
    out = np.zeros((SAMPLE_COUNT, 32), float)
    mask = np.ones((SAMPLE_COUNT, 32), bool)
    for j in range(8):
        out[:, 4*j] = raw[:, j, 0] / .0015
        out[:, 4*j+1] = np.unwrap(raw[:, j, 1]) / .0015
        out[:, 4*j+2] = (raw[:, j, 2] - current_center[j] - abs(base_current[j])) / 5.
        # The campaign stores this field in degrees; the native measurement
        # API and FEATURE_SCALE use degrees as well.
        out[:, 4*j+3] = np.rad2deg(np.unwrap(np.deg2rad(raw[:, j, 3]))) / .012
        valid = raw[:, j, 4] > .5
        mask[:, 4*j:4*j+4] = valid[:, None]
    return out, mask


def _prediction_to_model(pred: np.ndarray) -> np.ndarray:
    """Keep normalized magnitudes and causally unwrap normalized angles."""
    from models.native_state_model import FEATURE_SCALE
    physical = np.asarray(pred, float) * FEATURE_SCALE
    out = np.asarray(pred, float).copy()
    for j in range(8):
        out[:, 4*j+1] = np.unwrap(physical[:, 4*j+1]) / .0015
        out[:, 4*j+3] = np.rad2deg(np.unwrap(np.deg2rad(physical[:, 4*j+3]))) / .012
    return out


def _measurement_residual(observed: np.ndarray, predicted: np.ndarray) -> np.ndarray:
    """Residual in normalized units, using circular differences for phase channels."""
    from models.native_state_model import FEATURE_SCALE
    delta = np.asarray(observed, float) - np.asarray(predicted, float)
    if delta.shape[-1] != 32:
        raise ValueError("expected 32 normalized measurement channels")
    delta = delta.copy()
    for j in range(8):
        voltage_angle = delta[..., 4*j+1] * .0015
        current_angle = delta[..., 4*j+3] * .012
        delta[..., 4*j+1] = (voltage_angle + np.pi) % (2*np.pi) / .0015 - np.pi/.0015
        delta[..., 4*j+3] = (current_angle + 180.) % 360. / .012 - 180./.012
    return delta


def _event_schedule(model, event: dict):
    code = int(event["code"])
    if code == 1:
        model.apply_electrical(1, event["source"], True)
    elif code == 3:
        buses = np.asarray(model.system.GENROU.bus.v, dtype=int)
        candidates = np.flatnonzero(buses == int(event["bus"]))
        if len(candidates) != 1:
            raise RuntimeError(f"cannot map torque source bus {event['bus']} to one GENROU input")
        torque = np.zeros(model.system.GENROU.n)
        torque[int(candidates[0])] = float(event["strength"])
        model.set_torque(torque)
    else:
        raise ValueError(f"selected physical code {code} is unsupported")


def replay_parent(row: dict, pmu: np.ndarray, center: np.ndarray, load_scale: float,
                  runtime: Path | None = None) -> dict:
    """Run one deterministic parent through native ANDES; labels drive training inputs only."""
    from models.augmented_native_model import AugmentedNativeModel
    event = row["physical_truth"][0]
    if len(row.get("physical_truth", [])) != 1 or int(event["code"]) not in (1, 3):
        raise ValueError("only one-event physical TRAIN rows of code 1 or 3 are eligible")
    t0 = time.perf_counter()
    model = AugmentedNativeModel(load_scale=load_scale, runtime=runtime)
    init_seconds = time.perf_counter() - t0
    pred = np.empty((SAMPLE_COUNT, 32), float)
    start = time.perf_counter()
    try:
        for k in range(SAMPLE_COUNT):
            pred[k] = model.measurement()
            if k + 1 == SAMPLE_COUNT:
                continue
            # Explicit convention: observe report k, then set the input for k→k+1.
            if k == int(event["onset"]):
                _event_schedule(model, event)
            if k == int(event["end"]):
                if int(event["code"]) == 1:
                    model.apply_electrical(1, event["source"], False)
                else:
                    model.clear_torque()
            model.advance(DT)
    finally:
        model.close()
    elapsed = time.perf_counter() - start
    observed, mask = _raw_to_model(pmu, center, model._base_i if hasattr(model, "_base_i") else np.zeros(8))
    # `close` releases the ANDES system but leaves base-current arrays accessible;
    # a guard above supports fake/native test doubles as well.
    prediction = _prediction_to_model(pred)
    residual = observed - prediction
    return {"prediction": prediction.astype(np.float32), "observed": observed.astype(np.float32),
            "residual": residual.astype(np.float32), "mask": mask,
            "init_seconds": float(init_seconds), "replay_seconds": float(elapsed),
            "measurement_mask_fraction": float(mask.mean())}


def _gamma_estimate(pmu: np.ndarray, bank_path: Path) -> dict:
    from models.operating_point import estimate_load_scale
    bank = np.load(bank_path, allow_pickle=False)
    center = np.asarray(bank["current_center_A"], float)
    return estimate_load_scale(np.asarray(pmu[:24, :, 2], float), bank_path)


def _fit_subset_residuals(paths: list[dict], noise_fit: Path):
    with np.load(noise_fit, allow_pickle=False) as z:
        n0, n1 = known_noise_covariances({k: z[k] for k in z.files})
    residuals = np.stack([item["true_gamma"]["residual"] for item in paths])
    masks = np.stack([item["true_gamma"]["mask"] for item in paths])
    fit = fit_native_discrepancy(residuals, n0, n1, masks)
    return fit, n0, n1


def segment_diagnostics(residual: np.ndarray, mask: np.ndarray, onset: int, end: int) -> dict:
    """RMS in normalized feature units by event segment and PMU feature."""
    x, m = np.asarray(residual, float), np.asarray(mask, bool)
    if x.shape != (SAMPLE_COUNT, 32) or m.shape != x.shape:
        raise ValueError("segment diagnostic expects [720,32] residual and mask")
    intervals = {"pre_event": (0, onset), "event_active": (onset, end),
                 "post_clear": (end, SAMPLE_COUNT)}
    result = {}
    for name, (a, b) in intervals.items():
        a, b = max(0, int(a)), min(SAMPLE_COUNT, int(b))
        if b <= a:
            result[name] = {"reports": 0}
            continue
        valid = m[a:b]
        count = valid.sum(axis=0)
        rms = np.sqrt(np.divide(np.sum(np.where(valid, x[a:b] ** 2, 0.), axis=0),
                                np.maximum(count, 1)))
        result[name] = {"reports": int(b-a), "valid_fraction": float(valid.mean()),
                        "rms_by_pmu_feature": rms.reshape(8, 4).tolist(),
                        "overall_rms": float(np.sqrt(np.sum(np.where(valid, x[a:b]**2, 0.)) /
                                                     max(int(count.sum()), 1)))}
    return result


def sparse_segment_diagnostics(residual: np.ndarray, mask: np.ndarray, target_reports,
                               onset: int, end: int) -> dict:
    x, m = np.asarray(residual, float), np.asarray(mask, bool)
    targets = np.asarray(target_reports, dtype=int)
    if x.shape != m.shape or x.shape[0] != len(targets):
        raise ValueError("sparse residuals, masks and target reports must align")
    result = {}
    for name, select in {
        "pre_event": targets < int(onset),
        "event_active": (targets >= int(onset)) & (targets < int(end)),
        "post_clear": targets >= int(end),
    }.items():
        valid, values = m[select], x[select]
        if not len(values) or not valid.any():
            result[name] = {"reports": int(len(values)), "valid_fraction": 0., "overall_rms": None}
            continue
        count = valid.sum(axis=0)
        per = np.sqrt(np.sum(np.where(valid, values**2, 0.), axis=0) /
                      np.maximum(count, 1))
        result[name] = {"reports": int(len(values)), "valid_fraction": float(valid.mean()),
                        "rms_by_pmu_feature": per.reshape(8, 4).tolist(),
                        "overall_rms": float(np.sqrt(np.sum(np.where(valid, values**2, 0.)) /
                                                     max(int(count.sum()), 1)))}
    gaps = np.diff(targets)
    result["sampling"] = {"target_reports": targets.tolist(),
                          "consecutive_pairs": int(np.sum(gaps == 1)),
                          "gaps": gaps.tolist()}
    return result


def lag_pair_segment_coverage(target_reports, onset: int, end: int) -> dict:
    """Count actual adjacent forecast-target pairs by event phase."""
    targets = np.asarray(target_reports, dtype=int)
    adjacent_right = targets[1:][np.diff(targets) == 1]
    stages = {"pre_event": lambda k: k <= onset,
              "event_active": lambda k: onset < k <= end,
              "post_clear": lambda k: k > end}
    return {name: int(sum(bool(predicate(int(k))) for k in adjacent_right))
            for name, predicate in stages.items()}


def select_balanced_training_parents(rows: list[dict]) -> list[dict]:
    """Predeclare 16 unique physical single-event TRAIN parents (4 per class)."""
    selected, used = [], set()
    for code in (1, 2, 3, 4):
        for block in BLOCKS:
            matches = [(i, row) for i, row in enumerate(rows)
                       if row.get("split") == "train" and row.get("arm") == "physical"
                       and int(row.get("block", -1)) == block
                       and len(row.get("physical_truth", [])) == 1
                       and int(row["physical_truth"][0].get("code", -1)) == code]
            matches.sort(key=lambda item: item[0])
            chosen = next(((i, row) for i, row in matches if row.get("parent") not in used), None)
            if chosen is None:
                raise RuntimeError(f"no eligible unique TRAIN parent for code={code}, block={block}")
            i, row = chosen
            used.add(row["parent"])
            selected.append({"row_index": int(i), "row": row})
    return selected


def _capture_full_reference(row: dict, pmu: np.ndarray, destination: Path) -> dict:
    """Recapture one exact TRAIN source trajectory and export its full states."""
    from scripts.recapture_state_reference import capture
    physical = row.get("physical_truth", [])
    job = {"parent": row["parent"], "split": "train", "seed": row["seed"],
           "noise_seed": row["noise_seed"], "condition": row["condition"],
           "stress": row.get("stress", {}), "truth": physical, "physical_truth": physical}
    started = time.perf_counter()
    system = None
    try:
        system, replayed, audit, arrays, addresses, state_audit, invocations = capture(job)
        if not np.array_equal(np.asarray(replayed, np.float32), np.asarray(pmu, np.float32)):
            difference = float(np.max(np.abs(np.asarray(replayed, float)-np.asarray(pmu, float))))
            raise RuntimeError(f"replayed TRAIN PMU differs from stored parent (max_abs={difference:g})")
        t128, x128, y128, x30, y30 = arrays[:5]
        destination.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(destination, t128=t128, x128=x128, y128=y128,
                            x30=x30, y30=y30, replayed_pmu=np.asarray(replayed, np.float32),
                            x_names=np.asarray([x["name"] for x in addresses["x"]], dtype="U128"),
                            y_names=np.asarray([y["name"] for y in addresses["y"]], dtype="U128"))
        return {"status": "complete", "parent": row["parent"], "seed": int(row["seed"]),
                "noise_seed": int(row["noise_seed"]), "truth": physical,
                "load_scale": float(row["condition"]["load_scale"]),
                "exact_match_to_train_pmu": True, "solver_invocations": int(invocations),
                "capture_seconds": float(time.perf_counter()-started),
                "state_file": str(destination), "state_file_sha256": sha256(destination),
                "state_audit": state_audit, "state_addresses": addresses,
                "simulation_audit": audit,
                "time_report_grid": "t30=k/30, k=0..719; x30/y30 interpolated from the original ANDES trajectory"}
    except Exception as exc:
        return {"status": "failed", "parent": row["parent"],
                "error_type": type(exc).__name__, "error": str(exc),
                "elapsed_seconds": float(time.perf_counter()-started)}
    finally:
        if system is not None:
            del system


def one_step_residuals(row: dict, trace: dict, pmu: np.ndarray, center: np.ndarray,
                       load_scale: float, runtime: Path | None = None, stride: int = 6,
                       baseline_align: bool = False) -> dict:
    """Score conditional one-step PMU prediction from captured free states.

    Full TRAIN states are used only to condition training residuals. The native
    transition uses the truth-derived input only for the forecast interval.
    """
    from models.augmented_native_model import AugmentedNativeModel
    state_npz = np.load(trace["state_file"], allow_pickle=False)
    x30 = np.asarray(state_npz["x30"], float)
    y30 = np.asarray(state_npz["y30"], float)
    if x30.shape[0] != SAMPLE_COUNT:
        raise ValueError("captured x30 does not match the 720-report record")
    if y30.shape[0] != SAMPLE_COUNT:
        raise ValueError("captured y30 does not match the 720-report record")
    event = row["physical_truth"][0]
    event_code = int(event["code"])
    model = AugmentedNativeModel(load_scale=load_scale, runtime=runtime)
    addresses = trace.get("state_addresses")
    if addresses is None:
        model.close()
        raise ValueError("state-reference coordinate names are required for full-state injection")
    if [str(x) for x in model.system.dae.x_name] != [str(x["name"]) for x in addresses["x"]]:
        model.close()
        raise ValueError("captured differential state names/order differ from native model")
    if [str(y) for y in model.system.dae.y_name] != [str(y["name"]) for y in addresses["y"]]:
        model.close()
        raise ValueError("captured algebraic state names/order differ from native model")
    observed, mask = _raw_to_model(pmu, center, model._base_i)
    inferred_initial = model.state().copy()
    true_initial_free = x30[0][model._nonzero_x][model._free].copy()
    indexes = set(one_step_source_indices(stride))
    for k in (int(event["onset"])-1, int(event["onset"]), int(event["end"])-1, int(event["end"])):
        if 0 <= k < SAMPLE_COUNT-1:
            indexes.add(k)
    indexes = sorted(indexes)
    residuals, masks, same_state_residuals = [], [], []
    mode_active = False
    try:
        for k in indexes:
            # Mode in the state at report k reflects an input already active
            # during k-1→k. The new action below starts after observing k.
            active_at_k = int(event["onset"]) < k <= int(event["end"])
            if active_at_k != mode_active:
                _set_native_event(model, event, active_at_k)
                mode_active = active_at_k
            if baseline_align:
                true_free_k = x30[k][model._nonzero_x][model._free]
                state_k = inferred_initial + (true_free_k - true_initial_free)
                model.set_state(state_k, project=True)
            else:
                # Inject the recorded full DAE state by verified coordinate names,
                # then solve algebraic consistency for this native operating point.
                model.system.dae.x[:] = x30[k]
                model.system.dae.y[:] = y30[k]
                model._project_constraints()
                model._update_fg()
                # Direct injection bypasses NativeStateModel.set_state(); request
                # a fresh ANDES factorization at this independent reference state.
                model.system.TDS.custom_event = True
                model.system.TDS._last_switch_t = float(model.system.dae.t)
                state_k = None
            readout_open = int(event["onset"]) <= k < int(event["end"])
            readout = (model.current_readout(event["source"], closed=not readout_open)
                       if event_code == 2 else nullcontext())
            with readout:
                yhat_k = model.measurement()
            same_state_residuals.append(_measurement_residual(observed[k], yhat_k))
            interval_active = int(event["onset"]) <= k < int(event["end"])
            if interval_active != mode_active:
                _set_native_event(model, event, interval_active)
                mode_active = interval_active
                if baseline_align:
                    model.set_state(state_k, project=True)
            model.advance(DT)
            readout_next_open = int(event["onset"]) <= k + 1 < int(event["end"])
            readout_next = (model.current_readout(event["source"], closed=not readout_next_open)
                            if event_code == 2 else nullcontext())
            with readout_next:
                predicted_next = model.measurement()
            residuals.append(_measurement_residual(observed[k+1], predicted_next))
            masks.append(mask[k+1])
    finally:
        model.close()
    return {"report_indices": np.asarray(indexes, dtype=np.int16),
            "one_step_residuals": np.asarray(residuals, dtype=np.float32),
            "one_step_masks": np.asarray(masks, dtype=bool),
            "same_state_residuals": np.asarray(same_state_residuals, dtype=np.float32),
            "same_state_masks": np.asarray([mask[k] for k in indexes], dtype=bool),
            "state_frame": np.asarray("baseline_aligned" if baseline_align else "absolute")}


def one_step_source_indices(stride: int = 6, sample_count: int = SAMPLE_COUNT) -> list[int]:
    """Indices k used for forecasts k→k+1, sampling true lag-one pairs around anchors.

    Include k-1 and k for each stride anchor k. Their forecast targets are k and
    k+1, an actual consecutive pair. This retains broad report coverage while
    estimating AR(1) from real adjacent reports rather than stride gaps.
    """
    if int(stride) < 1 or int(sample_count) < 2:
        raise ValueError("stride must be positive and sample_count at least two")
    indices = set()
    for anchor in range(0, int(sample_count) - 1, int(stride)):
        for source in (anchor - 1, anchor):
            if 0 <= source < int(sample_count) - 1:
                indices.add(source)
    return sorted(indices)


def _set_native_event(model, event: dict, active: bool) -> None:
    code = int(event["code"])
    if code == 1:
        model.apply_electrical(1, event["source"], active)
    elif code == 2:
        model.apply_electrical(2, event["source"], active)
    elif code == 3:
        if active:
            buses = np.asarray(model.system.GENROU.bus.v, dtype=int)
            candidates = np.flatnonzero(buses == int(event["bus"]))
            if len(candidates) != 1:
                raise RuntimeError(f"cannot map torque source bus {event['bus']} to one GENROU input")
            torque = np.zeros(model.system.GENROU.n)
            torque[int(candidates[0])] = float(event["strength"])
            model.set_torque(torque)
        else:
            model.clear_torque()
    elif code == 4:
        model.apply_electrical(4, event.get("idx", event["source"]), active,
                               amplitude=float(event["strength"]))
    else:
        raise ValueError(f"unsupported training event code {code}")


def run_one_step_pilot(output: Path, train: Path = TRAIN, noise_fit: Path = NOISE_FIT,
                       op_bank: Path = OP_BANK, runtime: Path | None = None,
                       *, selected_count: int = 1, balanced: bool = False,
                       reuse_profiles_from: Path | None = None,
                       baseline_align: bool = False) -> dict:
    """Capture selected TRAIN profiles and evaluate a bounded one-step smoke."""
    rows = json.loads((train / "design.json").read_text(encoding="utf-8"))
    selection = select_balanced_training_parents(rows) if balanced else select_train_parents(rows)
    if not 1 <= selected_count <= len(selection):
        raise ValueError("selected_count is outside the predeclared selection")
    selection = selection[:selected_count]
    pmus = np.load(train / "pmu.npy", mmap_mode="r", allow_pickle=False)
    source = np.load(train / "source_pmu.npy", mmap_mode="r", allow_pickle=False)
    if pmus.shape != source.shape or pmus.shape[0] != len(rows):
        raise RuntimeError("TRAIN arrays and design are not aligned")
    bank = np.load(op_bank, allow_pickle=False)
    center = np.asarray(bank["current_center_A"], float)
    if runtime is None:
        runtime = ROOT / "output/reproducibility/runtime"
    runtime_src = runtime / "src" if (runtime / "src").is_dir() else runtime
    source_hashes = {str(p): sha256(p) for p in
                     (train / "design.json", train / "pmu.npy", train / "source_pmu.npy", noise_fit, op_bank)}
    selected_rows = [{"row_index": int(v["row_index"]), "parent": v["row"]["parent"],
                      "event": v["row"]["physical_truth"][0], "block": int(v["row"]["block"])}
                     for v in selection]
    manifest_path = output / "one_step_manifest.json"
    if output.exists():
        if not manifest_path.is_file():
            raise FileExistsError(f"unsealed output exists; refusing to overwrite: {output}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("selection") != selected_rows or manifest.get("source_hashes") != source_hashes:
            raise RuntimeError("existing one-step output has different selection or input hashes")
        if manifest.get("status") not in ("running", "incomplete_fail_closed"):
            raise FileExistsError(f"one-step output is sealed: {output}")
        sealed = {int(v["row_index"]) for v in manifest.get("profiles", [])}
        failed = {int(v["row_index"]) for v in manifest.get("failures", [])}
        if sealed & failed:
            raise RuntimeError("a failed selected parent cannot be retried on resume")
        for item in manifest.get("profiles", []):
            for field, hash_field in (("state_file", "state_file_sha256"), ("one_step_file", "one_step_file_sha256")):
                f = Path(item[field])
                if not f.is_file() or sha256(f) != item[hash_field]:
                    raise RuntimeError(f"resume output failed its stored hash: {f}")
    else:
        output.mkdir(parents=True)
        manifest = {"status": "running", "fit_type": "state-conditioned one-step model discrepancy",
                    "split": "train", "selection": selected_rows,
                    "selection_rule": "first unique physical single-event row per code and block 0,5,10,15",
                    "stride_reports": 6, "includes_event_edge_reports": True,
                    "state_frame": "incremental states aligned to inferred-gamma initial operating point" if baseline_align else "absolute captured states",
                    "truth_used_only_for_training_transition": True, "source_hashes": source_hashes,
                    "native_state_model_sha256": sha256(ROOT / "models/native_state_model.py"),
                    "augmented_native_model_sha256": sha256(ROOT / "models/augmented_native_model.py"),
                    "thread_limits": {key: os.environ.get(key) for key in
                                      ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS")},
                    "failures": [], "parents_completed": 0, "reports_completed": 0}
        _write_json(manifest_path, manifest)
    profile_dir = output / "state_profiles"; profile_dir.mkdir(exist_ok=True)
    completed_rows = {int(v["row_index"]) for v in manifest.get("profiles", [])}
    failed_rows = {int(v["row_index"]) for v in manifest.get("failures", [])}
    reusable_records = {}
    if reuse_profiles_from is not None:
        reuse_manifest_path = reuse_profiles_from / "one_step_manifest.json"
        if not reuse_manifest_path.is_file():
            raise FileNotFoundError(reuse_manifest_path)
        reuse_manifest = json.loads(reuse_manifest_path.read_text(encoding="utf-8"))
        reusable_records = {int(v["row_index"]): v for v in reuse_manifest.get("profiles", [])}
    for item in selection:
        idx, row = item["row_index"], item["row"]
        if int(idx) in completed_rows or int(idx) in failed_rows:
            continue
        parent = row["parent"]
        profile_path = profile_dir / f"parent_{idx:04d}.npz"
        if idx in reusable_records:
            saved_record = reusable_records[idx]
            if saved_record.get("parent") != parent:
                raise RuntimeError(f"reused state profile parent does not match selected row {idx}")
            profile_path = Path(saved_record["state_file"])
            if not profile_path.is_file() or sha256(profile_path) != saved_record.get("state_file_sha256"):
                raise RuntimeError(f"reused state profile failed its stored SHA: {profile_path}")
            trace = {k: v for k, v in saved_record.items()
                     if k in ("status", "parent", "seed", "noise_seed", "truth", "load_scale",
                              "exact_match_to_train_pmu", "solver_invocations", "capture_seconds",
                              "state_file", "state_file_sha256", "state_audit", "state_addresses",
                              "simulation_audit", "time_report_grid")}
            trace["status"] = "complete"
            trace["reused_state_profile_no_replay"] = True
        elif profile_path.is_file():
            with np.load(profile_path, allow_pickle=False) as z:
                if "replayed_pmu" not in z.files or not np.array_equal(
                        np.asarray(z["replayed_pmu"], np.float32), np.asarray(pmus[idx], np.float32)):
                    raise RuntimeError(f"partial state profile does not exactly match TRAIN row {idx}")
                trace = {"status": "complete", "parent": parent, "state_file": str(profile_path),
                         "state_file_sha256": sha256(profile_path), "exact_match_to_train_pmu": True,
                         "resumed_partial_state_profile": True}
                if "x_names" in z.files and "y_names" in z.files:
                    trace["state_addresses"] = {"x": [{"name": str(v)} for v in z["x_names"]],
                                                 "y": [{"name": str(v)} for v in z["y_names"]]}
                else:
                    prior_path = output.parent / "one_step_pilot_circular" / "one_step_manifest.json"
                    addresses = None
                    if prior_path.is_file():
                        prior = json.loads(prior_path.read_text(encoding="utf-8"))
                        match = next((v for v in prior.get("profiles", []) if v.get("parent") == parent), None)
                        if match is not None:
                            with np.load(match["state_file"], allow_pickle=False) as previous:
                                if np.array_equal(z["x30"], previous["x30"]) and np.array_equal(z["y30"], previous["y30"]):
                                    addresses = match.get("state_addresses")
                    if addresses is None:
                        raise RuntimeError(f"partial state profile {idx} lacks verifiable coordinate names")
                    trace["state_addresses"] = addresses
        else:
            trace = _capture_full_reference(row, np.asarray(pmus[idx]), profile_path)
        if trace["status"] != "complete":
            manifest["failures"].append({"row_index": idx, **trace})
            _write_json(manifest_path, manifest)
            continue
        try:
            # Exact noisy measurement match establishes input provenance; source_pmu
            # must also agree for uncorrupted physical single-event records.
            source_exact = bool(np.array_equal(np.asarray(pmus[idx], np.float32),
                                               np.asarray(source[idx], np.float32)))
            if not source_exact:
                raise RuntimeError("physical single-event pmu and source_pmu differ")
            gamma_est = _gamma_estimate(np.asarray(pmus[idx]), op_bank)
            result = one_step_residuals(row, trace, np.asarray(pmus[idx]), center,
                                        float(gamma_est["gamma"]), runtime_src,
                                        baseline_align=baseline_align)
            step_path = output / f"one_step_parent_{idx:04d}.npz"
            np.savez_compressed(step_path, **result)
            event = row["physical_truth"][0]
            mask = result["one_step_masks"]
            residual = result["one_step_residuals"]
            rms = float(np.sqrt(np.mean(residual[mask]**2))) if np.any(mask) else None
            manifest.setdefault("profiles", []).append({**trace, "row_index": int(idx),
                "event": event, "source_pmu_exact": source_exact, "gamma_estimate": gamma_est,
                "one_step_file": str(step_path),
                "one_step_file_sha256": sha256(step_path), "one_step_rms_normalized": rms,
                "reports_scored": int(len(result["report_indices"])),
                "one_step_segment_diagnostics": sparse_segment_diagnostics(
                    result["one_step_residuals"], result["one_step_masks"],
                    np.asarray(result["report_indices"], int)+1, event["onset"], event["end"]),
                "same_state_rms_normalized": float(np.sqrt(np.mean(result["same_state_residuals"][result["same_state_masks"]]**2)))})
            manifest["parents_completed"] += 1
            manifest["reports_completed"] += int(len(result["report_indices"]))
        except Exception as exc:
            manifest["failures"].append({"row_index": idx, "parent": parent,
                                         "error_type": type(exc).__name__, "error": str(exc)})
        _write_json(manifest_path, manifest)
    manifest["status"] = "complete" if manifest["parents_completed"] == selected_count and not manifest["failures"] else "incomplete_fail_closed"
    with np.load(noise_fit, allow_pickle=False) as z:
        n0, n1 = known_noise_covariances({k: z[k] for k in z.files})
    if manifest["status"] == "complete" and manifest["parents_completed"] >= 2:
        by_row = {int(v["row_index"]): v for v in manifest["profiles"]}
        records = [by_row[int(v["row_index"])] for v in selection if int(v["row_index"]) in by_row]
        loaded = [np.load(v["one_step_file"], allow_pickle=False) for v in records]
        all_residuals = [v["one_step_residuals"] for v in loaded]
        all_masks = [v["one_step_masks"] for v in loaded]
        all_target_indices = [v["report_indices"].astype(np.int64)+1 for v in loaded]
        max_len = max(len(x) for x in all_residuals)
        channels = all_residuals[0].shape[1]
        padded = np.zeros((len(records), max_len, channels), dtype=float)
        padded_masks = np.zeros_like(padded, dtype=bool)
        target_indices = np.full((len(records), max_len), -1, dtype=np.int64)
        for i, (res, mask, targets) in enumerate(zip(all_residuals, all_masks, all_target_indices, strict=True)):
            n = len(res)
            padded[i, :n] = res
            padded_masks[i, :n] = mask
            target_indices[i, :n] = targets
        one_step = fit_native_discrepancy(padded, n0, n1, padded_masks,
                                          time_indices=target_indices)
        model_path = output / "native_discrepancy_one_step.npz"
        one_step.save(model_path)
        manifest["one_step_fit"] = dict(one_step.diagnostics)
        manifest["one_step_model_sha256"] = sha256(model_path)
        manifest["lag_policy"] = "only true consecutive target report pairs contribute to AR(1) lag-one covariance; stride gaps are excluded"
        coverage = {}
        for record in records:
            with np.load(record["one_step_file"], allow_pickle=False) as z:
                targets = np.asarray(z["report_indices"], dtype=int) + 1
            event = record["event"]
            coverage[record["parent"]] = lag_pair_segment_coverage(
                targets, int(event["onset"]), int(event["end"]))
        manifest["lag_pair_coverage_by_parent_and_segment"] = coverage
        manifest["lag_pair_coverage_by_segment"] = {
            stage: int(sum(v[stage] for v in coverage.values()))
            for stage in ("pre_event", "event_active", "post_clear")}
    manifest["finished_at_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    _write_json(output / "one_step_manifest.json", manifest)
    return manifest


def recompute_from_saved_profile(output: Path, profile: Path,
                                 train: Path = TRAIN, row_index: int = 0,
                                 op_bank: Path = OP_BANK, runtime: Path | None = None) -> dict:
    """Recompute the one-step pilot from an existing exact reference capture."""
    if output.exists():
        raise FileExistsError(f"refusing to overwrite existing corrected pilot: {output}")
    rows = json.loads((train / "design.json").read_text(encoding="utf-8"))
    row = rows[int(row_index)]
    if row.get("split") != "train" or row.get("arm") != "physical" or len(row.get("physical_truth", [])) != 1:
        raise ValueError("saved-profile pilot row is not one physical single-event TRAIN record")
    pmu = np.load(train / "pmu.npy", mmap_mode="r", allow_pickle=False)[int(row_index)]
    source = np.load(train / "source_pmu.npy", mmap_mode="r", allow_pickle=False)[int(row_index)]
    if not np.array_equal(np.asarray(pmu, np.float32), np.asarray(source, np.float32)):
        raise RuntimeError("TRAIN physical record is not bytewise shared with source_pmu")
    bank = np.load(op_bank, allow_pickle=False)
    center = np.asarray(bank["current_center_A"], float)
    runtime = runtime or ROOT / "output/reproducibility/runtime"
    runtime_src = runtime / "src" if (runtime / "src").is_dir() else runtime
    prior_manifest = profile.parent.parent / "one_step_manifest.json"
    saved = json.loads(prior_manifest.read_text(encoding="utf-8"))
    profile_record = next((x for x in saved.get("profiles", []) if int(x.get("row_index", -1)) == int(row_index)), None)
    if profile_record is None:
        raise RuntimeError("saved profile receipt does not provide state coordinate names")
    trace = {"state_file": str(profile.resolve()), "state_addresses": profile_record["state_addresses"]}
    gamma_est = _gamma_estimate(np.asarray(pmu), op_bank)
    started = time.perf_counter()
    result = one_step_residuals(row, trace, np.asarray(pmu), center,
                                float(gamma_est["gamma"]), runtime_src)
    output.mkdir(parents=True)
    path = output / f"one_step_parent_{int(row_index):04d}.npz"
    np.savez_compressed(path, **result)
    same = result["same_state_residuals"][result["same_state_masks"]]
    step = result["one_step_residuals"][result["one_step_masks"]]
    manifest = {"status": "complete_diagnostic_only", "model_validation": "failed_by_review",
                "fit_type": "state-conditioned one-step diagnostic; no model fit emitted",
                "row_index": int(row_index), "parent": row["parent"],
                "event": row["physical_truth"][0], "exact_profile_reused": True,
                "gamma_estimate_from_first_24_current_reports": gamma_est,
                "profile_path": str(profile.resolve()), "profile_sha256": sha256(profile),
                "source_hashes": {str(p): sha256(p) for p in
                    (train / "design.json", train / "pmu.npy", train / "source_pmu.npy", op_bank)},
                "native_state_model_sha256": sha256(ROOT / "models/native_state_model.py"),
                "script_sha256": sha256(Path(__file__)), "reports_scored": int(len(result["report_indices"])),
                "same_state_rms_normalized": float(np.sqrt(np.mean(same**2))),
                "one_step_rms_normalized": float(np.sqrt(np.mean(step**2))),
                "runtime_seconds": float(time.perf_counter()-started),
                "one_step_file": str(path), "one_step_file_sha256": sha256(path),
                "reason": "diagnostic angular-unit correction; fit withheld pending root review"}
    _write_json(output / "one_step_manifest.json", manifest)
    return manifest


def run(output: Path = DEFAULT_OUT, train: Path = TRAIN, noise_fit: Path = NOISE_FIT,
        op_bank: Path = OP_BANK, runtime: Path | None = None) -> dict:
    if output.exists():
        raise FileExistsError(f"refusing to overwrite existing output: {output}")
    design_path, pmu_path, source_path = train / "design.json", train / "pmu.npy", train / "source_pmu.npy"
    for path in (design_path, pmu_path, source_path, noise_fit, op_bank):
        if not path.is_file():
            raise FileNotFoundError(path)
    rows = json.loads(design_path.read_text(encoding="utf-8"))
    selected = select_train_parents(rows)
    parents = sorted({item["row"]["parent"] for item in selected})
    if len(parents) != 8:
        raise RuntimeError("selection must contain eight unique parents")
    # Read all metadata before doing any solver work; selected indices are frozen.
    source = np.load(source_path, mmap_mode="r", allow_pickle=False)
    pmus = np.load(pmu_path, mmap_mode="r", allow_pickle=False)
    if pmus.shape[0] != len(rows) or source.shape[0] != len(rows):
        raise RuntimeError("TRAIN arrays and design row counts differ")
    manifest = {"status": "running", "split": "train", "selection_rule": {
        "codes": [1, 3], "blocks": list(BLOCKS), "records_per_code": 4,
        "physical_arm_only": True, "one_physical_truth_only": True,
        "parent_unique": True, "selection": "first eligible design row in each requested block"},
        "source_hashes": {str(p): sha256(p) for p in (design_path, pmu_path, source_path, noise_fit, op_bank)},
        "selected": [{"row_index": v["row_index"], "parent": v["row"]["parent"],
                      "block": int(v["row"]["block"]), "event": v["row"]["physical_truth"][0],
                      "load_scale_truth_training_only": float(v["row"]["condition"]["load_scale"])}
                     for v in selected],
        "replay_convention": "measure report k, then apply truth-derived event input for interval k→k+1",
        "failures": [], "completed_replays": 0}
    output.mkdir(parents=True)
    _write_json(output / "run_manifest.json", manifest)
    # Establish runtime source identity before potentially long runs.
    model_src = ROOT / "models/native_state_model.py"
    manifest["native_state_model_sha256_before"] = sha256(model_src)
    if runtime is None:
        runtime = ROOT / "output/reproducibility/runtime"
    cal_path = runtime / "src/andes_paired_torque_dec01.py"
    if cal_path.is_file():
        manifest["runtime_calibration_sha256"] = sha256(cal_path)
    bank_z = np.load(op_bank, allow_pickle=False)
    center = np.asarray(bank_z["current_center_A"], float)
    output.mkdir(parents=True, exist_ok=True)
    _write_json(output / "run_manifest.json", manifest)
    records = []
    for selected_item in selected:
        i, row = selected_item["row_index"], selected_item["row"]
        raw = np.asarray(pmus[i], dtype=float)
        try:
            gamma_est = _gamma_estimate(raw, op_bank)
            runtime_src = runtime / "src" if (runtime / "src").is_dir() else runtime
            true_result = replay_parent(row, raw, center, float(row["condition"]["load_scale"]), runtime_src)
            est_result = replay_parent(row, raw, center, float(gamma_est["gamma"]), runtime_src)
            record = {"row_index": i, "parent": row["parent"], "block": int(row["block"]),
                      "event": row["physical_truth"][0], "gamma_estimate": gamma_est,
                      "true_gamma": true_result, "estimated_gamma": est_result}
            records.append(record)
            outdir = output / "parents"; outdir.mkdir(exist_ok=True)
            np.savez_compressed(outdir / f"parent_{i:04d}.npz",
                residual_true_gamma=true_result["residual"], residual_estimated_gamma=est_result["residual"],
                observed=true_result["observed"], prediction_true_gamma=true_result["prediction"],
                prediction_estimated_gamma=est_result["prediction"], mask=true_result["mask"])
            manifest["completed_replays"] += 2
            manifest["selected"][len(records)-1].update({
                "gamma_estimate": float(gamma_est["gamma"]),
                "gamma_conditional_se": float(gamma_est["conditional_standard_error"]),
                "true_gamma_init_s": true_result["init_seconds"], "true_gamma_replay_s": true_result["replay_seconds"],
                "estimated_gamma_init_s": est_result["init_seconds"], "estimated_gamma_replay_s": est_result["replay_seconds"],
                "estimated_gamma_residual_rms": float(np.sqrt(np.mean(est_result["residual"]**2))),
                "true_gamma_segment_diagnostics": segment_diagnostics(
                    true_result["residual"], true_result["mask"],
                    row["physical_truth"][0]["onset"], row["physical_truth"][0]["end"])})
        except Exception as exc:
            manifest["failures"].append({"row_index": i, "parent": row["parent"],
                                         "error_type": type(exc).__name__, "error": str(exc)})
        _write_json(output / "run_manifest.json", manifest)
    manifest["native_state_model_sha256_after"] = sha256(model_src)
    manifest["completed_parents"] = len(records)
    if manifest["native_state_model_sha256_after"] != manifest["native_state_model_sha256_before"]:
        manifest["status"] = "source_drift_fail_closed"
    elif manifest["failures"] or len(records) != 8:
        manifest["status"] = "incomplete_fail_closed"
    else:
        fit, n0, n1 = _fit_subset_residuals(records, noise_fit)
        failed_model_path = output / "native_discrepancy_open_loop_failed.npz"
        fit.save(failed_model_path)
        manifest["status"] = "complete_diagnostic_only"
        manifest["fit_status"] = "failed_for_conditional_observer_integration"
        manifest["fit_interpretation"] = (
            "pooled open-loop residual covariance includes accumulated fault trajectory mismatch; "
            "not a one-step innovation model")
        manifest["fit"] = dict(fit.diagnostics)
        manifest["known_noise_lag1_frobenius"] = float(np.linalg.norm(n1, "fro"))
        manifest["true_gamma_residual_rms_by_parent"] = {
            x["parent"]: float(np.sqrt(np.mean(x["true_gamma"]["residual"]**2))) for x in records}
        manifest["estimated_gamma_residual_rms_by_parent"] = {
            x["parent"]: float(np.sqrt(np.mean(x["estimated_gamma"]["residual"]**2))) for x in records}
        manifest["native_discrepancy_sha256"] = sha256(failed_model_path)
    manifest["finished_at_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    _write_json(output / "run_manifest.json", manifest)
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--train", type=Path, default=TRAIN)
    parser.add_argument("--noise-fit", type=Path, default=NOISE_FIT)
    parser.add_argument("--op-bank", type=Path, default=OP_BANK)
    parser.add_argument("--runtime", type=Path, default=None)
    parser.add_argument("--one-step", action="store_true",
                        help="recapture TRAIN full states and fit state-conditioned one-step residuals")
    parser.add_argument("--balanced", action="store_true",
                        help="select 16 physical parents, four each from classes 1–4")
    parser.add_argument("--baseline-align", action="store_true",
                        help="align captured free-state increments to the inferred-gamma initial operating point")
    parser.add_argument("--reuse-profiles-from", type=Path, default=None,
                        help="reuse verified captured full-state profiles without recapturing them")
    parser.add_argument("--selected-count", type=int, default=1,
                        help="number of predeclared selected parents to process in one-step mode")
    args = parser.parse_args(argv)
    if args.one_step:
        suffix = ("one_step_balanced_v4" if args.balanced and args.baseline_align
                  else "one_step_balanced" if args.balanced
                  else "one_step_pilot")
        destination = args.output / suffix
        result = run_one_step_pilot(destination, args.train, args.noise_fit, args.op_bank,
                                    args.runtime, selected_count=args.selected_count,
                                    balanced=args.balanced,
                                    reuse_profiles_from=args.reuse_profiles_from,
                                    baseline_align=args.baseline_align)
        print(json.dumps({k: result.get(k) for k in
                          ("status", "parents_completed", "reports_completed", "failures")}, indent=2))
        return 0 if result["status"] == "complete" else 2
    result = run(args.output, args.train, args.noise_fit, args.op_bank, args.runtime)
    print(json.dumps({k: result[k] for k in ("status", "completed_replays", "completed_parents", "failures")}, indent=2))
    return 0 if result["status"] == "complete_diagnostic_only" else 2


if __name__ == "__main__":
    raise SystemExit(main())
