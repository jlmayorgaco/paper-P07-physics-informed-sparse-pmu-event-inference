"""Replay the paired torque validation using an authenticated portable runtime.

Writes only to a new ignored output directory and compares its trajectories
with the preserved canonical evidence. The historical simulator is executed
unchanged; this wrapper supplies its portable SRC and isolated OUT paths.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
from pathlib import Path
import runpy
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from reproducibility import bootstrap


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, default=bootstrap.DEFAULT_RUNTIME)
    parser.add_argument("--out-dir", type=Path, default=ROOT / "output/torque_validation_replay")
    parser.add_argument("--reference", type=Path, default=ROOT / "reproducibility/torque_validation/paired_deltas.npz")
    args = parser.parse_args()
    os.environ.update({key: "1" for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS")})
    runtime = bootstrap.activate(args.runtime)
    src = (runtime / "src").resolve()
    out = args.out_dir.expanduser().resolve()
    reference = args.reference.expanduser().resolve()
    if not reference.is_file():
        raise FileNotFoundError(reference)
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(f"preserving existing replay output: {out}")
    out.mkdir(parents=True, exist_ok=True)

    # Activation imports and binds this exact runtime calibration module.
    cal = importlib.import_module("andes_paired_torque_dec01")
    cal_path = Path(cal.__file__).resolve()
    if src not in cal_path.parents:
        raise RuntimeError(f"calibration module is outside portable runtime: {cal_path}")
    source = ROOT / "simulators/torque_validation.py"
    source_sha_before = digest(source)
    namespace = runpy.run_path(str(source), run_name="_p07_torque_validation_portable")
    # run_path temporarily places the legacy checkout src first. Restore import
    # precedence before any lazy imports performed by the simulator's main().
    sys.path[:] = [str(src)] + [p for p in sys.path if Path(p or ".").resolve() != (ROOT / "src").resolve() and p != str(src)]
    # runpy returns a mapping copy on some Python versions; functions retain
    # the actual execution globals, so bind paths there explicitly.
    globals_ = namespace["main"].__globals__
    globals_["SRC"] = src
    globals_["OUT"] = out
    globals_["cal"] = cal
    globals_["main"]()
    if digest(source) != source_sha_before:
        raise RuntimeError("the historical simulator source changed during replay")

    # This historical NPZ stores eight dictionaries (one paired contrast for
    # each event/site), so load its locally produced object arrays explicitly.
    with np.load(reference, allow_pickle=True) as expected, np.load(out / "paired_deltas.npz", allow_pickle=True) as actual:
        expected_keys, actual_keys = sorted(expected.files), sorted(actual.files)
        if expected_keys != actual_keys:
            raise AssertionError(f"trajectory keys differ: reference={expected_keys}, replay={actual_keys}")
        rows = []
        all_equal = True
        for key in expected_keys:
            a, b = expected[key].item(), actual[key].item()
            if not isinstance(a, dict) or not isinstance(b, dict) or sorted(a) != sorted(b):
                raise AssertionError(f"{key}: nested trajectory fields differ")
            for field in sorted(a):
                left, right = np.asarray(a[field]), np.asarray(b[field])
                if left.shape != right.shape:
                    raise AssertionError(f"{key}/{field}: shapes differ: {left.shape} vs {right.shape}")
                delta = np.asarray(right, dtype=np.float64) - np.asarray(left, dtype=np.float64)
                equal = bool(np.array_equal(left, right))
                all_equal &= equal
                rows.append({"key": key, "field": field, "shape": list(left.shape), "bitwise_equal": equal,
                             "max_abs_difference": float(np.max(np.abs(delta))),
                             "rms_difference": float(np.sqrt(np.mean(delta * delta))),
                             "allclose_rtol_1e-6_atol_1e-7": bool(np.allclose(left, right, rtol=1e-6, atol=1e-7))})
    report = {"runtime": str(runtime), "src": str(src), "out": str(out),
              "reference": str(reference), "historical_source": str(source),
              "historical_source_sha256_before_and_after": source_sha_before,
              "calibration_module": str(cal_path), "calibration_sha256": digest(cal_path),
              "reference_sha256": digest(reference), "replay_sha256": digest(out / "paired_deltas.npz"),
              "paired_case_count": len(expected_keys), "compared_array_count": len(rows), "all_arrays_bitwise_equal": all_equal,
              "trajectories": rows}
    (out / "replay_comparison.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("src", "out", "paired_case_count", "compared_array_count", "all_arrays_bitwise_equal", "reference_sha256", "replay_sha256")}, indent=2))


if __name__ == "__main__":
    main()
