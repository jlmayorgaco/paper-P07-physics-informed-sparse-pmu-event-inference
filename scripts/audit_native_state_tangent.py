"""Independent finite-difference audit of NativeStateModel at load scale 1.04.

Uses no campaign rows, truth labels, CAL/blind records, or random seeds. The
report is a local numerical check of a single initialized operating point.
"""
from __future__ import annotations

import hashlib
import json
import os
for _key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[_key] = "1"
from pathlib import Path
import sys
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def sha256(path: Path) -> str:
    return hashlib.file_digest(path.open("rb"), "sha256").hexdigest()


def finite_stats(reference: np.ndarray, estimate: np.ndarray) -> dict:
    delta = np.asarray(estimate, float) - np.asarray(reference, float)
    ref = np.asarray(reference, float)
    return {
        "shape": list(ref.shape),
        "max_abs_error": float(np.max(np.abs(delta))),
        "rms_error": float(np.sqrt(np.mean(delta**2))),
        "relative_frobenius_error": float(np.linalg.norm(delta) / max(np.linalg.norm(ref), 1e-30)),
        "reference_frobenius_norm": float(np.linalg.norm(ref)),
    }


def set_projected_from_baseline(model, target: np.ndarray, base_state: np.ndarray, linearization: dict) -> None:
    """Warm-start the native nonlinear projection from baseline tangents.

    Reusing the already computed local sensitivity avoids recomputing a full
    EIG/Jacobian linearization for every finite-difference column. The final
    algebraic/zero-Tf values still come from the native nonlinear projection.
    """
    system = model.system
    delta = np.asarray(target, float) - base_state
    system.dae.x[model._nonzero_x] += model._state_basis @ delta
    system.dae.x[model._zero_x] += linearization["zero_x_sensitivity"] @ delta
    system.dae.y[:] += linearization["y_sensitivity"] @ delta
    model._project_constraints()
    system.TDS.custom_event = True
    model._last_linearization = None


def run(output: Path | None = None) -> dict:
    # Limit BLAS threads before constructing the native system.
    for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        os.environ[name] = "1"
    from models.native_state_model import NativeStateModel

    started = time.perf_counter()
    if output is not None and output.exists():
        raise FileExistsError("preserving earlier tangent audit")
    source = ROOT/"models/native_state_model.py"
    source_before = sha256(source)
    model = NativeStateModel(load_scale=1.04, dt=1/30)
    default_newton_tolerance = float(model.system.TDS.config.tol)
    model.system.TDS.config.tol = 1e-6
    try:
        lin = model.linearize()
        x0 = model.state()
        names = np.asarray(lin["state_names"]).astype(str)
        F, Gamma, H = (np.asarray(lin[k], float) for k in ("F", "Gamma", "H"))
        nstate = len(x0)
        if nstate != 150 or F.shape != (nstate, nstate) or Gamma.shape != (nstate, 10) or H.shape != (32, nstate):
            raise RuntimeError(f"unexpected native tangent geometry: state={x0.shape}, F={F.shape}, Gamma={Gamma.shape}, H={H.shape}")
        if np.asarray(lin["B_torque"]).shape != (nstate, 10) or not np.all(np.isfinite(lin["B_torque"])):
            raise RuntimeError(f"native torque B matrix must be finite [{nstate},10]")
        baseline_snapshot = model.snapshot()

        # H is checked for every reduced coordinate, with state restored and
        # algebraic/dependent states projected before each measurement.
        h_fd = np.zeros_like(H)
        h_steps = np.empty(len(x0))
        for j, name in enumerate(names):
            eps = 1e-4 * max(1., abs(float(x0[j])))
            h_steps[j] = eps
            values = []
            for sign in (-1., 1.):
                model.restore(baseline_snapshot)
                perturbed = x0.copy()
                perturbed[j] += sign * eps
                set_projected_from_baseline(model, perturbed, x0, lin)
                values.append(model.measurement().copy())
            h_fd[:, j] = (values[1] - values[0]) / (2*eps)
        h_stats = finite_stats(H, h_fd)

        # Native one-report base response and local transition. The zero-input
        # trajectory is the affine reference for state finite differences.
        model.restore(baseline_snapshot)
        m0 = model.measurement().copy()
        model.clear_torque()
        model.advance(model.dt)
        xbase1 = model.state().copy()
        mbase1 = model.measurement().copy()
        base_state_drift = xbase1 - x0
        base_measurement_drift = mbase1 - m0
        model.restore(baseline_snapshot)

        # Finite-difference every angle/speed state coordinate, using small
        # physical perturbations. Other states remain untouched.
        selected = [j for j, name in enumerate(names)
                    if "GENROU" in name.upper() and ("DELTA" in name.upper() or "OMEGA" in name.upper())]
        if not selected:
            raise RuntimeError("reduced state has no GENROU angle/speed coordinates available for finite-difference audit")
        f_fd = np.zeros((nstate, len(selected)))
        f_eps = []
        for c, j in enumerate(selected):
            eps = 1e-4 * max(1., abs(float(x0[j])))
            f_eps.append(eps)
            endpoint = []
            for sign in (-1., 1.):
                model.restore(baseline_snapshot)
                perturbed = x0.copy()
                perturbed[j] += sign * eps
                set_projected_from_baseline(model, perturbed, x0, lin)
                model.clear_torque()
                model.advance(model.dt)
                endpoint.append(model.state().copy())
            f_fd[:, c] = (endpoint[1] - endpoint[0]) / (2*eps)
        f_stats = finite_stats(F[:, selected], f_fd)

        # Use a resolved perturbation and tight solver accuracy for derivatives.
        gamma_fd = np.zeros_like(Gamma)
        gamma_eps = 1e-3
        for g in range(10):
            endpoint = []
            for sign in (-1., 1.):
                model.restore(baseline_snapshot)
                torque = np.zeros(10)
                torque[g] = sign * gamma_eps
                model.set_torque(torque)
                model.advance(model.dt)
                endpoint.append(model.state().copy())
            gamma_fd[:, g] = (endpoint[1] - endpoint[0]) / (2*gamma_eps)
        gamma_stats = finite_stats(Gamma, gamma_fd)

        # Positive mechanical torque should initially raise each generator's
        # speed. Compare the finite-difference input response at one report.
        omega_rows = []
        for g in range(10):
            target = f"OMEGA GENROU {g+1}"
            hits = [j for j, name in enumerate(names) if name.upper().strip() == target]
            if not hits:
                hits = [j for j, name in enumerate(names)
                        if "OMEGA" in name.upper() and "GENROU" in name.upper() and name.strip().endswith(str(g+1))]
            omega_rows.append({"generator": g+1,
                               "omega_state_name": names[hits[0]] if hits else None,
                               "positive_torque_delta_omega": float(gamma_fd[hits[0], g]) if hits else None,
                               "positive_response": bool(gamma_fd[hits[0], g] > 0) if hits else None})

        # Verify zero torque does not create an independent input response.
        model.restore(baseline_snapshot)
        model.set_torque(np.zeros(10))
        model.advance(model.dt)
        zero_input_endpoint = model.state().copy()
        zero_input_error = float(np.max(np.abs(zero_input_endpoint-xbase1)))

        report = {
            "status": "complete",
            "scope": "single operating point numerical tangent audit; no CAL/blind records, labels, or seeds",
            "load_scale": 1.04,
            "andes_version": __import__("importlib.metadata", fromlist=["version"]).version("andes"),
            "dt_s": float(model.dt),
            "default_newton_tolerance": default_newton_tolerance,
            "audit_newton_tolerance": float(model.system.TDS.config.tol),
            "state_dimension": nstate,
            "torque_input_dimension": 10,
            "measurement_dimension": 32,
            "state_names": names.tolist(),
            "H_finite_difference_after_projection": h_stats,
            "H_step_min_max": [float(h_steps.min()), float(h_steps.max())],
            "F_finite_difference_delta_omega_coordinates": f_stats,
            "F_checked_state_names": names[selected].tolist(),
            "F_step_min_max": [float(min(f_eps)), float(max(f_eps))],
            "Gamma_finite_difference_torque_inputs": gamma_stats,
            "Gamma_torque_step_pu": gamma_eps,
            "positive_torque_speed_sign": omega_rows,
            "base_one_report_state_drift_inf": float(np.max(np.abs(base_state_drift))),
            "base_one_report_measurement_drift_inf": float(np.max(np.abs(base_measurement_drift))),
            "zero_torque_vs_base_endpoint_inf": zero_input_error,
            "physical_mean_inf_at_initial_op": float(np.max(np.abs(lin["physical_mean"]))),
            "mask_all_available_at_op": bool(np.all(lin["mask"])),
            "elapsed_s": float(time.perf_counter()-started),
            "native_model_source_sha256": source_before,
            "native_source_unchanged": source_before == sha256(source),
            "audit_source_sha256": sha256(Path(__file__)),
        }
        if output is not None:
            target = output.resolve()
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf-8")
        return report
    except Exception as exc:
        if output is not None:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps({"status": "failed", "failure": str(exc),
                "native_model_source_sha256": source_before,
                "audit_source_sha256": sha256(Path(__file__)),
                "elapsed_s": time.perf_counter()-started}, indent=2)+"\n")
        raise
    finally:
        model.close()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    result = run(parser.parse_args().output)
    print(json.dumps(result, indent=2, allow_nan=False))
