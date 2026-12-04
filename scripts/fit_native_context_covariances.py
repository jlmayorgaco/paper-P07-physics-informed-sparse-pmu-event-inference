"""Fit context-conditioned native transition covariances from sealed TRAIN residuals.

No simulator, CAL data, or blind data is used. Each context covariance is an
equal-parent average of uncentered E[r r^T], so reports within a parent do not
increase that parent's weight. These estimates describe only their named
physical mode and are not uncertainty estimates for quiet operation outside
the normal-context subset.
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
DEFAULT_SOURCE = ROOT / "output/native_transition_error_20261204"
DEFAULT_OUT = ROOT / "output/native_context_error_20261204"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def equal_parent_uncentered_q(parent_residuals: list[np.ndarray]) -> np.ndarray:
    """Average per-parent E[rrᵀ], retaining residual mean energy."""
    if not parent_residuals:
        raise ValueError("context has no contributing parents")
    dimensions = {np.asarray(x).shape[1] for x in parent_residuals
                  if np.asarray(x).ndim == 2}
    if len(dimensions) != 1:
        raise ValueError("parent residuals must be 2-D with one common dimension")
    dimension = dimensions.pop()
    result = np.zeros((dimension, dimension), dtype=np.float64)
    for residual in parent_residuals:
        residual = np.asarray(residual, dtype=np.float64)
        if (residual.ndim != 2 or residual.shape[1] != dimension or
                residual.shape[0] == 0 or not np.isfinite(residual).all()):
            raise ValueError("invalid context residual array")
        result += residual.T @ residual / residual.shape[0]
    result /= len(parent_residuals)
    return (result + result.T) * 0.5


def context_masks(codes: np.ndarray, segments: np.ndarray) -> dict[str, np.ndarray]:
    """Return transition masks under the preregistered physical-mode map."""
    codes = np.asarray(codes, dtype=np.int64)
    segments = np.asarray(segments, dtype=str)
    if codes.ndim != 1 or segments.shape != codes.shape:
        raise ValueError("parent codes and segment labels must be aligned vectors")
    allowed = {"pre_event", "event_active", "post_clear"}
    if not set(np.unique(segments)).issubset(allowed):
        raise ValueError("unknown transition segment label")
    selected = {
        "normal": (np.isin(codes, (3, 4))) | (np.isin(codes, (1, 2)) & (segments == "pre_event")),
        "fault_active": (codes == 1) & (segments == "event_active"),
        "line_active": (codes == 2) & (segments == "event_active"),
        "fault_recovery": (codes == 1) & (segments == "post_clear"),
        "line_recovery": (codes == 2) & (segments == "post_clear"),
    }
    return selected


def _fit(source: Path, output: Path) -> dict:
    started = time.perf_counter()
    if output.exists():
        raise FileExistsError(f"refusing to overwrite existing output: {output}")
    data_path = source / "native_transition_error.npz"
    manifest_path = source / "transition_error_manifest.json"
    script_path = Path(__file__).resolve()
    if not data_path.is_file() or not manifest_path.is_file():
        raise FileNotFoundError("source transition artifact or manifest is missing")
    before = {str(p): sha256(p) for p in (data_path, manifest_path, script_path)}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("status") != "complete" or manifest.get("split") != "train":
        raise RuntimeError("source must be a complete TRAIN-only transition fit")
    parent_rows = manifest.get("parents", [])
    if len(parent_rows) != 16 or manifest.get("parents_completed") != 16:
        raise RuntimeError("expected all 16 completed TRAIN physical parents")
    if any(int(item.get("code", -1)) not in (1, 2, 3, 4) for item in parent_rows):
        raise RuntimeError("unexpected nonphysical parent in TRAIN source")
    with np.load(data_path, allow_pickle=False) as z:
        required = {"Q", "free_state_names", "residuals", "segment_labels",
                    "parent_ids", "residual_parent_index"}
        if not required.issubset(z.files):
            raise RuntimeError(f"source NPZ missing keys: {sorted(required-set(z.files))}")
        q_global = np.asarray(z["Q"], dtype=np.float64)
        names = np.asarray(z["free_state_names"])
        residuals = np.asarray(z["residuals"], dtype=np.float64)
        segments = np.asarray(z["segment_labels"]).astype(str)
        parent_ids = np.asarray(z["parent_ids"]).astype(str)
        parent_index = np.asarray(z["residual_parent_index"], dtype=np.int64)
    if residuals.ndim != 2 or residuals.shape[1] != len(names):
        raise RuntimeError("residuals and state names have inconsistent dimensions")
    if segments.shape != (len(residuals),) or parent_index.shape != (len(residuals),):
        raise RuntimeError("transition labels are not aligned with residuals")
    if len(parent_rows) != len(parent_ids) or not np.array_equal(
            parent_ids, np.asarray([x["parent"] for x in parent_rows]).astype(str)):
        raise RuntimeError("parent ordering differs between manifest and NPZ")
    if np.any(parent_index < 0) or np.any(parent_index >= len(parent_rows)):
        raise RuntimeError("residual parent index is out of range")
    codes = np.asarray([int(x["code"]) for x in parent_rows], dtype=np.int64)
    transition_codes = codes[parent_index]
    masks = context_masks(transition_codes, segments)
    q_by_context, counts = {}, {}
    for name, mask in masks.items():
        parent_arrays = [residuals[mask & (parent_index == i)] for i in range(len(parent_rows))
                         if np.any(mask & (parent_index == i))]
        q_by_context[name] = equal_parent_uncentered_q(parent_arrays)
        counts[name] = {
            "parents": len(parent_arrays),
            "transitions": int(mask.sum()),
            "parent_transition_counts": {
                str(parent_rows[i]["parent"]): int(np.sum(mask & (parent_index == i)))
                for i in range(len(parent_rows)) if np.any(mask & (parent_index == i))
            },
        }
    after = {str(p): sha256(p) for p in (data_path, manifest_path, script_path)}
    if before != after:
        raise RuntimeError("source artifact changed during fit")
    expected_global = equal_parent_uncentered_q([
        residuals[parent_index == i] for i in range(len(parent_rows))
    ])
    if not np.allclose(expected_global, q_global, rtol=1e-10, atol=1e-14):
        raise RuntimeError("reconstructed global covariance differs from source Q")
    output.mkdir(parents=True, exist_ok=False)
    artifact = output / "native_context_error.npz"
    np.savez_compressed(artifact, Q=q_by_context["normal"], Q_global=q_global,
                        Q_normal=q_by_context["normal"], Q_fault_active=q_by_context["fault_active"],
                        Q_line_active=q_by_context["line_active"],
                        Q_fault_recovery=q_by_context["fault_recovery"],
                        Q_line_recovery=q_by_context["line_recovery"],
                        free_state_names=names)
    eigens = {name: np.linalg.eigvalsh(q) for name, q in q_by_context.items()}
    receipt = {
        "status": "complete", "purpose": "TRAIN-only context-conditioned transition covariance fit",
        "split": "train", "cal_or_blind_read": False, "simulation_performed": False,
        "method": "equal-parent average of uncentered per-parent E[r r^T]; no mean subtraction or shrinkage",
        "context_definition": {
            "normal": "all selected transitions from physical code 3/4 parents plus pre-onset transitions from code 1/2 parents",
            "fault_active": "code 1 with source report onset <= k < end",
            "line_active": "code 2 with source report onset <= k < end",
            "fault_recovery": "code 1 with source report k >= end",
            "line_recovery": "code 2 with source report k >= end",
        },
        "default_Q": "Q_normal", "state_dimension": int(residuals.shape[1]),
        "free_state_names": names.astype(str).tolist(), "total_parents": len(parent_rows),
        "contexts": counts,
        "eigenvalue_ranges": {name: {"min": float(v[0]), "max": float(v[-1]),
                                     "numerical_rank": int(np.linalg.matrix_rank(q_by_context[name]))}
                               for name, v in eigens.items()},
        "source": {"artifact": str(data_path), "artifact_sha256": before[str(data_path)],
                   "manifest": str(manifest_path), "manifest_sha256": before[str(manifest_path)],
                   "fit_script": str(script_path), "fit_script_sha256": before[str(script_path)],
                   "source_manifest_sha256": manifest.get("source_manifest_sha256"),
                   "model_source_hashes": manifest.get("model_source_hashes", {})},
        "artifact": str(artifact), "artifact_sha256": sha256(artifact),
        "limitations": [
            "These are empirical TRAIN residual second moments, not calibrated posterior covariances or confidence intervals.",
            "The normal context pools only the prescribed pre-event, torque, and load transitions; it does not represent quiet transitions during faults or line openings.",
            "The active/recovery matrices apply only when the corresponding physical mode is accepted and known; do not extrapolate open-line uncertainty to quiet operation.",
            "Reports are grouped by physical parent; no report-level independence or sampling confidence is asserted.",
        ],
        "source_hashes_before_after": {"before": before, "after": after},
        "elapsed_seconds": float(time.perf_counter() - started),
    }
    (output / "context_error_manifest.json").write_text(
        json.dumps(receipt, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return receipt


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    result = _fit(args.source, args.output)
    print(json.dumps({"status": result["status"], "contexts": result["contexts"],
                      "artifact_sha256": result["artifact_sha256"],
                      "elapsed_seconds": result["elapsed_seconds"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
