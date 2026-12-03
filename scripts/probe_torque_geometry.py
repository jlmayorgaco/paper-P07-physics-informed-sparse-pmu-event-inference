"""Inspect frozen torque templates without generating or scoring PMU streams.

The installed runtime supplies torque_history.npz and recovery_training.npz.
This is a model-geometry diagnostic, not a detection/localization experiment.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path

for variable in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[variable] = "1"

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
READER = ROOT / "models/physics/torque_innovation.py"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bank-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    bank_dir = args.bank_dir.resolve()
    files = [bank_dir / name for name in ("torque_history.npz", "recovery_training.npz")]
    if not all(path.is_file() for path in files):
        parser.error("bank directory must contain both frozen response archives")
    spec = importlib.util.spec_from_file_location("torque_geometry_reader", READER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.HERE = bank_dir
    results = []
    for mask_code, availability in ((255, "all_pmus"), (253, "PMU5_missing")):
        for after_electrical in (False, True):
            mask, sites, basis, signatures, energies, _, _ = module.operators(mask_code, after_electrical)
            with np.load(files[0]) as bank:
                response = bank["response"][:, :, mask] / np.broadcast_to(module.SD, (8, 4))[mask]
            step = np.zeros((len(sites), module.L, int(mask.sum())))
            step[:, module.LEFT:] = response[:, :module.RIGHT]
            detrended = np.einsum("ij,njc->nic", module.P, step).reshape(len(sites), -1)
            raw_energy = np.sum(step * step, axis=(1, 2))
            trend_energy = np.einsum("ij,ij->i", detrended, detrended)
            projected = detrended - (detrended @ basis.T) @ basis
            if not np.allclose(projected, signatures, atol=1e-8, rtol=1e-8):
                raise ValueError("reconstructed signatures do not match the frozen reader")
            if not np.allclose(np.sum(projected * projected, axis=1), energies, atol=1e-8, rtol=1e-8):
                raise ValueError("reconstructed energies do not match the frozen reader")
            for j, site in enumerate(sites):
                results.append({
                    "availability": availability,
                    "after_electrical": after_electrical,
                    "site": str(site),
                    "nuisance_rank": len(basis),
                    "raw_energy": float(raw_energy[j]),
                    "detrended_energy": float(trend_energy[j]),
                    "projected_energy": float(energies[j]),
                    "fraction_retained_after_motion_projection": float(energies[j] / trend_energy[j]),
                })
    # Counterexamples to interpreting an instantaneous complex cosine as
    # full physical-event indistinguishability.
    g1, g2 = np.array([1 + 0j]), np.array([1j])
    complex_cosine = abs(np.vdot(g1, g2)) / (np.linalg.norm(g1) * np.linalg.norm(g2))
    t = np.arange(24) / 30
    trajectory_1, trajectory_2 = np.exp(-t), np.exp(-2 * t)
    # Invariant range does not imply invariant directions of its columns.
    ynet = np.array([[3., -1., 0.], [-1., 3., -1.], [0., -1., 3.]])
    injection = np.eye(3)[:, [0, 2]]
    a1 = np.linalg.solve(ynet + injection @ np.diag([1., 1.]) @ injection.T, injection)
    a2 = np.linalg.solve(ynet + injection @ np.diag([2., 10.]) @ injection.T, injection)
    coherence = lambda a: abs(a[:, 0] @ a[:, 1]) / (np.linalg.norm(a[:, 0]) * np.linalg.norm(a[:, 1]))
    result = {
        "scope": "frozen response-bank geometry only; no new simulation, training, or event scoring",
        "source_sha256": {"reader": sha256(READER), **{path.name: sha256(path) for path in files}},
        "rows": results,
        "algebraic_counterexamples": {
            "complex_cosine": float(complex_cosine),
            "fixed_phase_unit_amplitude_distance": float(np.linalg.norm(g1 - g2)),
            "static_alias_first_output_equal": bool(trajectory_1[0] == trajectory_2[0]),
            "dynamic_trajectory_distance": float(np.linalg.norm(trajectory_1 - trajectory_2)),
            "same_range_projector_difference": float(np.linalg.norm(a1 @ np.linalg.pinv(a1) - a2 @ np.linalg.pinv(a2))),
            "individual_column_coherence_before": float(coherence(a1)),
            "individual_column_coherence_after": float(coherence(a2)),
            "interpretation": "complex collinearity need not mean equality for real physical amplitudes; static alias need not persist dynamically",
        },
        "limitations": [
            "Template energy is not a measured detection rate or localization accuracy.",
            "Energy discarded as nuisance can be genuinely confounded with recovery; retaining it requires a calibrated arrival-state prior.",
            "This diagnostic does not establish that any proposed change improves accuracy or false-alarm performance.",
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    for row in results:
        if row["site"] in ("BUS32", "BUS35", "BUS36"):
            print(f"{row['availability']} after_electrical={row['after_electrical']} "
                  f"{row['site']}: retained={100 * row['fraction_retained_after_motion_projection']:.3f}% "
                  f"rank={row['nuisance_rank']}")
    print(f"Saved {args.output}")


if __name__ == "__main__":
    main()
