"""Fit recovery covariance on training parents and calibrate input evidence."""
import argparse
import json
import os
from pathlib import Path
import sys

for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[name] = "1"

import numpy as np
from sklearn.utils.extmath import randomized_svd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from reproducibility import bootstrap


def fit(development, destination):
    from models.conditional_torque import LENGTH, PRE, EXTRAPOLATE, coordinates

    x = np.load(development / "train/pmu.npy", mmap_mode="r", allow_pickle=False)
    design = json.loads((development / "train/design.json").read_bytes())
    windows = []
    parents = set()
    for raw, row in zip(x, design, strict=True):
        if row["parent"] in parents or row["observation"] != "as recorded":
            continue
        parents.add(row["parent"])
        transitions = [t for e in row["truth"] for t in (e["onset"], e["end"])]
        values = coordinates(raw)
        for start in range(0, len(raw) - LENGTH + 1, 8):
            if any(start <= k < start + LENGTH for k in transitions):
                continue
            w = values[start:start + LENGTH].reshape(LENGTH, -1)
            w = w - EXTRAPOLATE @ w[:PRE]
            windows.append(w.ravel())
    training = np.stack(windows)
    runtime = Path(os.environ.get("P07_RUNTIME_ROOT", bootstrap.DEFAULT_RUNTIME))
    with np.load(runtime / "src/bayes_v3/torque_history.npz") as native:
        from models.conditional_torque import SCALE
        impulse = np.diff(native["response"] / SCALE, axis=1)
    free = np.concatenate([impulse[:, age:age + LENGTH] for age in range(5, 150, 8)])
    free = free.reshape(len(free), LENGTH, 32)
    free = free - np.einsum("ij,njc->nic", EXTRAPOLATE, free[:, :PRE])
    _, _, physics = randomized_svd(free.reshape(len(free), -1), n_components=20, random_state=73161)
    coefficients = training @ physics.T
    physical_variance = np.mean(coefficients**2, axis=0)
    residual = training - coefficients @ physics
    _, singular, empirical = randomized_svd(residual, n_components=32, random_state=73161)
    basis = np.vstack((physics, empirical))
    eigenvalues = np.concatenate((physical_variance, np.maximum(0., singular**2 / len(training) - 1.)))
    destination.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(destination, basis=basis, eigenvalues=eigenvalues,
                        threshold=10., training_windows=len(training))
    return {"physical_training_parents": len(parents), "recovery_windows": len(training),
            "past_trend_degree": 1, "covariance_rank": 52,
            "leading_eigenvalues": eigenvalues[:5].tolist()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development", type=Path, default=ROOT / "output/andes7_comparison/development")
    parser.add_argument("--output", type=Path, default=ROOT / "models/weights/conditional_torque.npz")
    args = parser.parse_args()
    bootstrap.activate()
    print(json.dumps(fit(args.development, args.output), indent=2))
