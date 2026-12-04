"""Fit a TRAIN-only one-step native state-transition error covariance.

This reuses sealed full-state captures; it performs no new ANDES source
simulations and reads no CAL or blind records. The fitted Q is the equal-parent
uncentered second moment of baseline-aligned one-step state residuals.
"""
from __future__ import annotations

import argparse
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
CAPTURE_MANIFEST = ROOT / "output/native_uncertainty_20261203/one_step_balanced_v4/one_step_manifest.json"
DEFAULT_OUT = ROOT / "output/native_transition_error_20261204"
SAMPLE_COUNT = 720
DT = 1.0 / 30.0


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def selected_source_indices(stride: int = 6, sample_count: int = SAMPLE_COUNT,
                            edge_reports=()) -> np.ndarray:
    """Select source reports for true k→k+1 transitions, including event edges."""
    if stride < 1 or sample_count < 2:
        raise ValueError("stride must be positive and sample_count at least two")
    selected = set()
    for anchor in range(0, sample_count - 1, stride):
        for k in (anchor - 1, anchor):
            if 0 <= k < sample_count - 1:
                selected.add(k)
    for k in edge_reports:
        k = int(k)
        if 0 <= k < sample_count - 1:
            selected.add(k)
    return np.asarray(sorted(selected), dtype=np.int32)


def equal_parent_uncentered_q(parent_residuals: list[np.ndarray]) -> np.ndarray:
    """Equal-weight parents, using E[rrᵀ] without subtracting a sample mean."""
    if not parent_residuals:
        raise ValueError("at least one parent's residuals are required")
    dims = {np.asarray(x).shape[1] for x in parent_residuals if np.asarray(x).ndim == 2}
    if len(dims) != 1 or len(dims) == 0:
        raise ValueError("parent residuals must be 2-D with a common state dimension")
    n = dims.pop()
    q = np.zeros((n, n), dtype=np.float64)
    for residual in parent_residuals:
        x = np.asarray(residual, dtype=np.float64)
        if x.ndim != 2 or x.shape[1] != n or len(x) == 0 or not np.isfinite(x).all():
            raise ValueError("invalid or empty parent residual array")
        q += (x.T @ x) / len(x)
    q /= len(parent_residuals)
    return (q + q.T) * 0.5


def _set_cpu_affinity(core: int = 13) -> dict:
    """Pin process to one Windows CPU when supported; report the actual result."""
    if os.name != "nt":
        return {"requested_core": core, "applied": False, "reason": "not_windows"}
    try:
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.SetProcessAffinityMask.argtypes = [wintypes.HANDLE, ctypes.c_size_t]
        kernel32.SetProcessAffinityMask.restype = wintypes.BOOL
        handle = kernel32.GetCurrentProcess()
        ok = bool(kernel32.SetProcessAffinityMask(handle, 1 << core))
        return {"requested_core": core, "applied": ok,
                "error_code": None if ok else int(ctypes.get_last_error())}
    except Exception as exc:  # audit remains explicit if affinity is unavailable
        return {"requested_core": core, "applied": False,
                "reason": f"{type(exc).__name__}: {exc}"}


def _validate_inputs(output: Path) -> tuple[dict, list[dict], list[dict], np.ndarray, np.ndarray]:
    if output.exists():
        raise FileExistsError(f"refusing to overwrite existing output: {output}")
    manifest = json.loads(CAPTURE_MANIFEST.read_text(encoding="utf-8"))
    if manifest.get("status") != "complete" or manifest.get("split") != "train":
        raise RuntimeError("capture manifest is not a completed TRAIN manifest")
    if manifest.get("failures"):
        raise RuntimeError("sealed capture manifest contains failed parents")
    selection, profiles = manifest.get("selection", []), manifest.get("profiles", [])
    if len(selection) != 16 or len(profiles) != 16:
        raise RuntimeError("expected the sealed 16-parent balanced selection")
    train = TRAIN
    for raw_path, expected in manifest.get("source_hashes", {}).items():
        source = Path(raw_path)
        if not source.is_file() or sha256(source) != expected:
            raise RuntimeError(f"source input hash mismatch: {source}")
    rows = json.loads((train / "design.json").read_text(encoding="utf-8"))
    pmu = np.load(train / "pmu.npy", mmap_mode="r", allow_pickle=False)
    source_pmu = np.load(train / "source_pmu.npy", mmap_mode="r", allow_pickle=False)
    if pmu.shape != source_pmu.shape or len(rows) != len(pmu):
        raise RuntimeError("TRAIN design and PMU arrays are not aligned")
    if pmu.shape[1:] != (SAMPLE_COUNT, 8, 5):
        raise RuntimeError(f"unexpected TRAIN array shape {pmu.shape}")
    if len({item["parent"] for item in selection}) != 16:
        raise RuntimeError("selected physical parents are not unique")
    by_row = {int(item["row_index"]): item for item in profiles}
    if set(by_row) != {int(item["row_index"]) for item in selection}:
        raise RuntimeError("capture profile rows do not match sealed selection")
    for chosen in selection:
        i = int(chosen["row_index"])
        row = rows[i]
        if row.get("split") != "train" or row.get("arm") != "physical":
            raise RuntimeError(f"selected row {i} is not a physical TRAIN row")
        if row.get("parent") != chosen.get("parent") or len(row.get("physical_truth", [])) != 1:
            raise RuntimeError(f"selected row {i} parent/truth differs from the sealed manifest")
        event = row["physical_truth"][0]
        if event != chosen.get("event") or int(event.get("code", -1)) not in (1, 2, 3, 4):
            raise RuntimeError(f"selected row {i} event differs or is not a supported physical class")
        profile = by_row[i]
        if profile.get("parent") != row["parent"] or profile.get("event") != event:
            raise RuntimeError(f"capture profile does not match TRAIN row {i}")
        capture = Path(profile["state_file"])
        if not capture.is_file() or sha256(capture) != profile.get("state_file_sha256"):
            raise RuntimeError(f"state capture hash mismatch: {capture}")
        if profile.get("status") != "complete" or not profile.get("exact_match_to_train_pmu"):
            raise RuntimeError(f"capture for row {i} is incomplete or not PMU-matched")
        with np.load(capture, allow_pickle=False) as z:
            if z["x30"].shape != (SAMPLE_COUNT, 220) or z["y30"].shape != (SAMPLE_COUNT, 479):
                raise RuntimeError(f"state dimensions are inconsistent for row {i}")
            replay = np.asarray(z["replayed_pmu"], dtype=np.float32)
            if not np.array_equal(replay, np.asarray(source_pmu[i], dtype=np.float32)):
                raise RuntimeError(f"captured source PMU differs from TRAIN source_pmu at row {i}")
    return manifest, selection, profiles, pmu, source_pmu


def _native_names_match(model, profile: dict) -> None:
    addresses = profile["state_addresses"]
    x_names = [str(v["name"]) for v in addresses["x"]]
    y_names = [str(v["name"]) for v in addresses["y"]]
    if list(map(str, model.system.dae.x_name)) != x_names:
        raise RuntimeError("captured/native differential state names or order differ")
    if list(map(str, model.system.dae.y_name)) != y_names:
        raise RuntimeError("captured/native algebraic state names or order differ")
    if tuple(profile["state_addresses"]["GENROU_bus_order"]) != tuple(map(int, model.system.GENROU.bus.v)):
        raise RuntimeError("captured/native GENROU order differs")


def _state_coordinates(x30: np.ndarray, model) -> np.ndarray:
    return np.asarray(x30, dtype=np.float64)[:, model._nonzero_x][:, model._free]


def transition_residuals(model, x30: np.ndarray, event: dict, source_indices: np.ndarray) -> np.ndarray:
    """Compute aligned state residuals for requested one-step transitions."""
    xi_source = _state_coordinates(x30, model)
    xi_native0 = model.state().copy()
    xi_aligned = xi_native0[None, :] + (xi_source - xi_source[0])
    residuals = np.empty((len(source_indices), len(xi_native0)), dtype=np.float64)
    mode_active = False
    from scripts.fit_native_discrepancy import _set_native_event
    for n, k in enumerate(source_indices):
        # The state records are sampled on the original 30 Hz clock. Sparse
        # fitting still forecasts one report only, but the native DAE must see
        # the true report time before timed switches and algebraic projection.
        model.system.dae.t = float(int(k) * DT)
        active_at_k = int(event["onset"]) < int(k) <= int(event["end"])
        if active_at_k != mode_active:
            _set_native_event(model, event, active_at_k)
            mode_active = active_at_k
        model.set_state(xi_aligned[int(k)], project=True)
        interval_active = int(event["onset"]) <= int(k) < int(event["end"])
        if interval_active != mode_active:
            _set_native_event(model, event, interval_active)
            mode_active = interval_active
            model.set_state(xi_aligned[int(k)], project=True)
        model.advance(DT)
        residuals[n] = xi_aligned[int(k)+1] - model.state()
    return residuals


def _segment_name(k: int, onset: int, end: int) -> str:
    if k < onset:
        return "pre_event"
    if k < end:
        return "event_active"
    return "post_clear"


def _fit(output: Path, runtime: Path | None = None) -> dict:
    started = time.perf_counter()
    affinity = _set_cpu_affinity(13)
    manifest, selection, profiles, pmu, source_pmu = _validate_inputs(output)
    from models.sampled_native_model import SampledNativeModel
    from scripts.fit_native_discrepancy import one_step_source_indices

    runtime_root = runtime or ROOT / "output/reproducibility/runtime"
    runtime_src = runtime_root / "src" if (runtime_root / "src").is_dir() else runtime_root
    profile_by_row = {int(item["row_index"]): item for item in profiles}
    residual_by_parent, records, errors = [], [], []
    state_names = None
    model_hashes = {str(ROOT / p): sha256(ROOT / p) for p in (
        "models/native_state_model.py", "models/augmented_native_model.py",
        "models/sampled_native_model.py", "scripts/fit_native_discrepancy.py")}
    model_hashes[str(Path(__file__).resolve())] = sha256(Path(__file__).resolve())
    try:
        for chosen in selection:
            row_index = int(chosen["row_index"])
            row = json.loads((TRAIN / "design.json").read_text(encoding="utf-8"))[row_index]
            profile = profile_by_row[row_index]
            event = row["physical_truth"][0]
            path = Path(profile["state_file"])
            try:
                with np.load(path, allow_pickle=False) as z:
                    x30 = np.asarray(z["x30"], dtype=np.float64)
                model = SampledNativeModel(load_scale=float(row["condition"]["load_scale"]), runtime=runtime_src)
                try:
                    _native_names_match(model, profile)
                    if len(model.state()) != 150:
                        raise RuntimeError(f"expected 150 free coordinates, got {len(model.state())}")
                    current_names = np.asarray(model.system.dae.x_name).astype(str)[model._nonzero_x][model._free]
                    if state_names is None:
                        state_names = current_names.astype("U128")
                    elif not np.array_equal(current_names, state_names.astype(str)):
                        raise RuntimeError("native free state names/order changed across selected parents")
                    edge = [int(event["onset"])-1, int(event["onset"]),
                            int(event["end"])-1, int(event["end"])]
                    indexes = selected_source_indices(6, SAMPLE_COUNT, edge)
                    # Guard the common stride policy against accidental divergence.
                    expected = set(one_step_source_indices(6)) | {k for k in edge if 0 <= k < SAMPLE_COUNT-1}
                    if set(map(int, indexes)) != expected:
                        raise RuntimeError("transition report selection differs from sealed stride-6 policy")
                    residual = transition_residuals(model, x30, event, indexes)
                finally:
                    model.close()
                if residual.shape != (len(indexes), 150) or not np.isfinite(residual).all():
                    raise RuntimeError("invalid/nonfinite one-step transition residual array")
                residual_by_parent.append(residual)
                segment_labels = np.asarray([_segment_name(int(k), int(event["onset"]), int(event["end"]))
                                             for k in indexes], dtype="U16")
                records.append({"parent": row["parent"], "row_index": row_index,
                                "code": int(event["code"]), "source": str(event.get("source", "")),
                                "bus": int(event.get("bus", -1)), "block": int(row["block"]),
                                "load_scale": float(row["condition"]["load_scale"]),
                                "onset": int(event["onset"]), "end": int(event["end"]),
                                "n_transitions": int(len(indexes)), "report_indices": indexes.tolist(),
                                "segment_counts": {name: int(np.sum(segment_labels == name))
                                                   for name in ("pre_event", "event_active", "post_clear")},
                                "state_capture": str(path), "state_capture_sha256": profile["state_file_sha256"],
                                "residual": residual, "segments": segment_labels})
            except Exception as exc:
                errors.append({"parent": row.get("parent"), "row_index": row_index,
                               "error_type": type(exc).__name__, "error": str(exc)})
                break
    finally:
        pass
    if errors:
        output.mkdir(parents=True, exist_ok=False)
        receipt = {"status": "failed_closed", "failures": errors,
                   "parents_attempted": len(records)+len(errors), "parents_completed": len(records),
                   "fit_eligible_for_observer": False, "Q_emitted": False,
                   "source_manifest_sha256": sha256(CAPTURE_MANIFEST),
                   "source_manifest": str(CAPTURE_MANIFEST), "elapsed_seconds": time.perf_counter()-started,
                   "affinity": affinity, "thread_limits": {k: os.environ.get(k) for k in
                       ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS")}}
        (output / "transition_error_manifest.json").write_text(json.dumps(receipt, indent=2)+"\n", encoding="utf-8")
        return receipt
    q = equal_parent_uncentered_q(residual_by_parent)
    all_residuals = np.concatenate(residual_by_parent, axis=0)
    all_segments = np.concatenate([item["segments"] for item in records])
    if state_names is None:
        raise RuntimeError("no native free-state names were recorded")
    if len(state_names) != q.shape[0]:
        raise RuntimeError("free state name list does not match fitted Q dimension")
    for item in records:
        item.pop("segments", None)
        item.pop("residual", None)
    output.mkdir(parents=True, exist_ok=False)
    np.savez_compressed(output / "native_transition_error.npz", Q=q,
                        free_state_names=state_names, residuals=all_residuals,
                        segment_labels=all_segments,
                        parent_ids=np.asarray([x["parent"] for x in records], dtype="U96"),
                        parent_row_indices=np.asarray([x["row_index"] for x in records], dtype=np.int32),
                        source_report_indices=np.concatenate([np.asarray(x["report_indices"], dtype=np.int32)
                                                              for x in records]),
                        residual_parent_index=np.concatenate([np.full(x["n_transitions"], i, dtype=np.int16)
                                                              for i, x in enumerate(records)]))
    q_eigenvalues = np.linalg.eigvalsh(q)
    seg_summary = {}
    for segment in ("pre_event", "event_active", "post_clear"):
        selected = all_segments == segment
        vals = all_residuals[selected]
        seg_summary[segment] = {"transitions": int(len(vals)),
                                "rms_state_l2": float(np.sqrt(np.mean(np.sum(vals*vals, axis=1)))) if len(vals) else None,
                                "rms_coordinate": float(np.sqrt(np.mean(vals*vals))) if len(vals) else None}
    family_summary = {}
    for code in (1, 2, 3, 4):
        chosen_parents = [i for i, item in enumerate(records) if int(item["code"]) == code]
        family_arrays = [residual_by_parent[i] for i in chosen_parents]
        family_all = np.concatenate(family_arrays, axis=0)
        family_summary[str(code)] = {
            "parents": int(len(family_arrays)),
            "transitions": int(len(family_all)),
            "rms_state_l2": float(np.sqrt(np.mean(np.sum(family_all*family_all, axis=1)))),
            "rms_coordinate": float(np.sqrt(np.mean(family_all*family_all))),
            "mean_state_l2": float(np.linalg.norm(np.mean(family_all, axis=0))),
            "mean_state_by_coordinate": np.mean(family_all, axis=0).tolist(),
            "equal_parent_rms_coordinate": float(np.sqrt(np.mean([
                np.mean(parent*parent) for parent in family_arrays])))
        }
    artifact = output / "native_transition_error.npz"
    receipt = {"status": "complete", "fit_type": "TRAIN-only one-step physical state transition residual",
               "fit_eligible_for_observer": False, "split": "train", "parents": records,
               "parents_completed": len(records), "transition_count": int(len(all_residuals)),
               "state_dimension": int(q.shape[0]), "q_construction": "equal-parent-weighted uncentered second moment E[rr^T]; no mean subtraction, no arbitrary shrinkage",
               "q_sha256": sha256(artifact), "q_trace": float(np.trace(q)),
               "q_eigenvalue_min": float(q_eigenvalues[0]), "q_eigenvalue_max": float(q_eigenvalues[-1]),
               "q_numerical_rank": int(np.linalg.matrix_rank(q)), "segments": seg_summary,
               "families_by_code": family_summary,
               "source_manifest": str(CAPTURE_MANIFEST), "source_manifest_sha256": sha256(CAPTURE_MANIFEST),
               "source_hashes": manifest.get("source_hashes", {}), "model_source_hashes": model_hashes,
               "free_state_names": state_names.tolist(), "state_frame": manifest.get("state_frame"),
               "input_policy": "truth-derived input used only for TRAIN one-step transition; event schedule is applied after source report k as in the sealed producer convention",
               "alignment": "xi_aligned(k)=xi_native(0)+xi_source(k)-xi_source(0), with exact full-state captures and native algebraic projection",
               "sampling": "stride-6 consecutive one-step pairs plus onset-1,onset,end-1,end source reports",
               "affinity": affinity, "thread_limits": {k: os.environ.get(k) for k in
                   ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS")},
               "elapsed_seconds": float(time.perf_counter()-started), "artifact": str(artifact)}
    (output / "transition_error_manifest.json").write_text(json.dumps(receipt, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    return receipt


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--runtime", type=Path, default=None)
    args = parser.parse_args(argv)
    result = _fit(args.output, args.runtime)
    print(json.dumps({k: result.get(k) for k in
                      ("status", "parents_completed", "transition_count", "state_dimension", "elapsed_seconds", "Q_emitted", "failures")
                      if k in result}, indent=2))
    return 0 if result.get("status") == "complete" else 1


if __name__ == "__main__":
    raise SystemExit(main())
