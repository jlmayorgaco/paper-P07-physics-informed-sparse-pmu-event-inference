"""Source-independent measurement-noise dynamics fitted on quiet TRAIN parents.

Current magnitude/angle share the archived calibrated VAR/AR structure used by
the synthetic reporter. Overall process scales and white voltage variances are
estimated again from the designated TRAIN split. No event-source labels enter
the noise-state realization. Clipping/quantization remain Gaussian approximations.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.linalg import block_diag, solve_discrete_lyapunov

SCALE = np.tile(np.array([.0015, .0015, 5., .012]), 8)


def _sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _psd(value):
    value = np.asarray(value, dtype=float)
    eigenvalues, vectors = np.linalg.eigh((value+value.T)/2)
    return (vectors*np.maximum(eigenvalues, 1e-12))@vectors.T


def family_realization(spec):
    """Return latent transition/process/loading/stationary covariance in units."""
    transition = block_diag(np.asarray(spec["VAR1_transition"], float),
                            np.diag(spec["PMU_local_AR1"]))
    process = block_diag(_psd(spec["innovation_covariance"]),
                         _psd(spec["PMU_local_innovation_covariance"]))
    loading = np.vstack((np.asarray(spec["loadings"], float), np.eye(8))).T
    loading *= float(spec["normalization_scale"])
    if max(abs(np.linalg.eigvals(transition))) >= 1:
        raise ValueError("measurement-noise transition must be stationary")
    stationary = solve_discrete_lyapunov(transition, process)
    return transition, process, loading, (stationary+stationary.T)/2


def fit_noise_state(train_dir, stochastic_model, destination):
    """Fit scales using only wholly quiet, available, unique TRAIN parents."""
    folder, source, target = Path(train_dir), Path(stochastic_model), Path(destination)
    if any(part.lower() in {"cal", "blind", "test", "evaluation"} for part in folder.parts):
        raise ValueError("noise calibration accepts TRAIN only")
    design = json.loads((folder/"design.json").read_text(encoding="utf-8"))
    raw = np.load(folder/"pmu.npy", mmap_mode="r", allow_pickle=False)
    if raw.shape != (len(design), 720, 8, 5):
        raise ValueError("TRAIN data must have the registered 720x8x5 shape")
    selected, parents, covariances, currents = [], set(), [], []
    for index, row in enumerate(design):
        parent = str(row["parent"])
        if row.get("truth") or row.get("physical_truth") or parent in parents:
            continue
        values = np.asarray(raw[index], float)
        if not np.all(values[:, :, 4] > .5):
            continue
        if row.get("split", "train") != "train":
            raise ValueError("TRAIN design contains a nontraining row")
        values = values[:, :, :4]
        values[:, :, 1] = np.unwrap(values[:, :, 1], axis=0)
        values[:, :, 3] = np.rad2deg(np.unwrap(np.deg2rad(values[:, :, 3]), axis=0))
        matrix = values.reshape(720, 32)
        covariances.append(np.cov(matrix, rowvar=False, ddof=1))
        currents.append(np.mean(values[:, :, 2], axis=0))
        selected.append(index); parents.add(parent)
    if len(parents) < 3:
        raise ValueError("need at least three independent quiet TRAIN parents")
    empirical = np.mean(covariances, axis=0)
    specification = json.loads(source.read_text(encoding="utf-8"))
    families = specification["families"]
    transitions, processes, stationary_blocks, loadings = [], [], [], []
    diagnostics = {}
    for channel, name in ((2, "current_magnitude"), (3, "current_angle")):
        transition, process, loading, stationary = family_realization(families[name])
        fields = np.arange(channel, 32, 4)
        predicted = loading@stationary@loading.T
        multiplier = float(np.trace(empirical[np.ix_(fields, fields)])/np.trace(predicted))
        if not np.isfinite(multiplier) or multiplier <= 0:
            raise ValueError("invalid fitted current-noise process multiplier")
        transitions.append(transition); processes.append(multiplier*process)
        stationary_blocks.append(multiplier*stationary)
        block = np.zeros((32, transition.shape[0]))
        block[fields] = loading/SCALE[fields, None]
        loadings.append(block)
        diagnostics[name] = {"process_variance_multiplier": multiplier,
                             "empirical_trace_physical_units": float(np.trace(empirical[np.ix_(fields, fields)])),
                             "reference_trace_physical_units": float(np.trace(predicted))}
    transition = block_diag(*transitions)
    process = block_diag(*processes)
    stationary = block_diag(*stationary_blocks)
    loading = np.column_stack(loadings)
    # Voltage channels are independent white draws in the registered reporter.
    white = np.zeros(32)
    for channel in (0, 1):
        fields = np.arange(channel, 32, 4)
        white[fields] = np.diag(empirical)[fields]/SCALE[fields]**2
    # Finite-precision reporting leaves a small nonzero observation floor.
    mean_current = np.mean(currents, axis=0).astype(np.float32)
    white[2::4] = np.maximum(np.spacing(mean_current).astype(float)**2/(12*25), 1e-12)
    white[3::4] = 1e-12
    receipt = {"train_pmu_sha256": _sha(folder/"pmu.npy"),
               "train_design_sha256": _sha(folder/"design.json"),
               "stochastic_structure_sha256": _sha(source), "quiet_parents": len(parents),
               "parent_ids": sorted(parents), "selected_rows": selected,
               "fit": "equal-parent quiet covariance trace; fixed calibrated VAR/AR structure",
               "diagnostics": diagnostics, "latent_dimension": len(transition),
               "approximation": "unclipped Gaussian latent noise; float32 quantization variance floor"}
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() or target.with_suffix(".json").exists():
        raise FileExistsError("preserving existing fitted noise realization")
    np.savez_compressed(target, F=transition, Q=process, H=loading, P=stationary,
                        R=np.diag(white), scale=SCALE,
                        receipt_json=json.dumps(receipt, sort_keys=True))
    receipt["weights_sha256"] = _sha(target)
    target.with_suffix(".json").write_text(json.dumps(receipt, indent=2)+"\n", encoding="utf-8")
    return receipt
