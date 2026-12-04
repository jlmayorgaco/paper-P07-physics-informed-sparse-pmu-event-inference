"""Causal initial operating-point inference from absolute current magnitudes.

This module estimates a single common constant-power load multiplier from the
first reports. Voltage features are relative to report zero and do not carry an
absolute operating-point magnitude. Current-magnitude measurements include a
known channel center and retain their physical scale.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Mapping

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.optimize import minimize_scalar

PMUS = (2, 5, 6, 10, 19, 22, 29, 39)
GAMMA_GRID = np.array([.94, .96, .98, 1., 1.02, 1.04, 1.06], dtype=float)
CURRENT_CHANNELS = np.arange(2, 32, 4)
DEFAULT_RUNTIME = Path(__file__).resolve().parents[1] / "output/reproducibility/runtime"
DEFAULT_NOISE_FIT = Path(__file__).resolve().parents[1] / "output/state_input_observer_20261203/noise_fit.npz"


def _sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _noise_arrays(noise_fit):
    if isinstance(noise_fit, (str, Path)):
        with np.load(noise_fit, allow_pickle=False) as z:
            return {key: z[key] for key in z.files}
    if isinstance(noise_fit, Mapping):
        return {key: np.asarray(value) for key, value in noise_fit.items()}
    raise TypeError("noise_fit must be a mapping or an NPZ path")


def current_mean_covariance(noise_fit=DEFAULT_NOISE_FIT, reports: int = 24) -> np.ndarray:
    """Covariance of the mean of 24 correlated current-magnitude reports.

    The first nine TRAIN-fitted latent states in ``pmu_noise_state`` describe
    standardized current magnitude. For ``x[t]=F x[t-1]+w[t]`` with stationary
    covariance P and measurement map H, this sums all lag covariances of the
    mean and adds the white observation covariance. It returns physical A^2.
    """
    n = int(reports)
    if n < 1:
        raise ValueError("reports must be a positive integer")
    arrays = _noise_arrays(noise_fit)
    required = {"F", "Q", "H", "P", "R", "scale"}
    missing = required - arrays.keys()
    if missing:
        raise ValueError(f"noise fit lacks arrays {sorted(missing)}")
    f, q, h, p, r = (np.asarray(arrays[k], dtype=float) for k in ("F", "Q", "H", "P", "R"))
    scale = np.asarray(arrays["scale"], dtype=float)
    if f.shape != (19, 19) or q.shape != (19, 19) or p.shape != (19, 19):
        raise ValueError("expected the calibrated 19-state current-noise model")
    if h.shape != (32, 19) or r.shape != (32, 32) or scale.shape != (32,):
        raise ValueError("noise model dimensions do not match eight PMU channels")
    if not all(np.isfinite(a).all() for a in (f, q, h, p, r, scale)):
        raise ValueError("noise model arrays must be finite")
    # The first nine states and first nine columns of H are the calibrated
    # current-magnitude latent system. Reject changes to this stated layout.
    fi, qi, pi = f[:9, :9], q[:9, :9], p[:9, :9]
    hi = h[CURRENT_CHANNELS, :9]
    ri = r[np.ix_(CURRENT_CHANNELS, CURRENT_CHANNELS)]
    if not np.allclose(h[CURRENT_CHANNELS, 9:], 0., rtol=0., atol=1e-12):
        raise ValueError("current-magnitude observations load on unexpected latent states")
    if np.max(np.abs(fi @ pi @ fi.T + qi - pi)) > 1e-7:
        raise ValueError("provided P is not stationary for the first nine current states")
    lag0 = hi @ pi @ hi.T + ri
    covariance_sum = n * lag0
    lag_power = fi.copy()
    for lag in range(1, n):
        gamma_lag = hi @ lag_power @ pi @ hi.T
        covariance_sum += (n-lag) * (gamma_lag + gamma_lag.T)
        lag_power = lag_power @ fi
    standardized = covariance_sum / (n*n)
    physical_scale = scale[CURRENT_CHANNELS]
    physical = physical_scale[:, None] * standardized * physical_scale[None, :]
    physical = 0.5 * (physical + physical.T)
    eig = np.linalg.eigvalsh(physical)
    if eig[0] <= 0:
        physical += np.eye(8) * (abs(float(eig[0])) + 1e-12)
    return physical


def load_operating_point_bank(path: str | Path) -> dict:
    """Load and validate a sealed seven-point ANDES operating-current bank."""
    source = Path(path)
    meta_path = source.with_suffix(".json")
    if not source.is_file() or not meta_path.is_file():
        raise FileNotFoundError(f"operating-point bank and receipt are required: {source}")
    metadata = json.loads(meta_path.read_text(encoding="utf-8"))
    if metadata.get("bank_sha256") != _sha256(source):
        raise ValueError("operating-point bank checksum does not match its receipt")
    with np.load(source, allow_pickle=False) as z:
        gamma, current, center, buses = (z[k] for k in ("gamma", "current_magnitude_A", "current_center_A", "pmu_bus"))
        extra = {k: z[k] for k in ("base_dae_x220", "x_names", "base_voltage_complex", "base_current_complex") if k in z}
    gamma, current, center, buses = map(lambda x: np.asarray(x), (gamma, current, center, buses))
    if gamma.shape != (7,) or current.shape != (7, 8) or center.shape != (8,) or tuple(buses.astype(int)) != PMUS:
        raise ValueError("operating-point bank geometry or PMU order is invalid")
    if not all(np.isfinite(x).all() for x in (gamma, current, center)) or np.any(np.diff(gamma) <= 0):
        raise ValueError("bank values must be finite and gamma points strictly increasing")
    return {"gamma": gamma.astype(float), "current_magnitude_A": current.astype(float),
            "current_center_A": center.astype(float), "pmu_bus": buses.astype(int),
            **{k: np.asarray(v) for k, v in extra.items()},
            "metadata": metadata, "path": str(source.resolve())}


def estimate_load_scale(current_magnitude_first24, bank, noise_fit=DEFAULT_NOISE_FIT) -> dict:
    """Estimate a bounded common PQ load multiplier without condition metadata.

    ``current_magnitude_first24`` is the first 24 observed current-magnitude
    samples, including the fixed legacy channel center. The center is removed,
    and a natural cubic spline through the seven ANDES PF/TDS.init bank points
    is fitted by generalized least squares with the correlated TRAIN noise
    covariance of the 24-sample mean.
    """
    x = np.asarray(current_magnitude_first24, dtype=float)
    if x.shape != (24, 8) or not np.isfinite(x).all():
        raise ValueError("input must be finite [24,8] current magnitudes including channel centers")
    if not isinstance(bank, Mapping):
        bank = load_operating_point_bank(bank)
    gamma = np.asarray(bank["gamma"], dtype=float)
    model = np.asarray(bank["current_magnitude_A"], dtype=float)
    center = np.asarray(bank["current_center_A"], dtype=float)
    if gamma.shape != (7,) or model.shape != (7, 8) or center.shape != (8,):
        raise ValueError("bank must contain seven [8]-channel current references and centers")
    observed = x.mean(axis=0) - center
    covariance = current_mean_covariance(noise_fit, reports=24)
    chol = np.linalg.cholesky(covariance)
    spline = CubicSpline(gamma, model, axis=0, bc_type="natural", extrapolate=False)

    def whiten(v):
        return np.linalg.solve(chol, np.asarray(v, dtype=float))

    def objective(value):
        residual = observed - spline(float(value))
        q = whiten(residual)
        return float(q @ q)

    result = minimize_scalar(objective, bounds=(float(gamma[0]), float(gamma[-1])),
                             method="bounded", options={"xatol": 1e-10, "maxiter": 300})
    if not result.success or not np.isfinite(result.x) or not np.isfinite(result.fun):
        raise RuntimeError("bounded operating-point GLS did not converge")
    estimate = float(result.x)
    residual = observed - spline(estimate)
    slope = spline(estimate, 1)
    whitened_slope = whiten(slope)
    information = float(whitened_slope @ whitened_slope)
    if not np.isfinite(information) or information <= 0:
        raise RuntimeError("operating-point bank has no local load-scale information")
    edge = min(abs(estimate-float(gamma[0])), abs(estimate-float(gamma[-1]))) <= 1e-6
    return {"gamma": estimate,
            "conditional_variance": 1. / information,
            "conditional_standard_error": float(np.sqrt(1. / information)),
            "fisher_information": information,
            "residual_chi2": float(result.fun),
            "residual_dof": 7,
            "residual_chi2_per_dof": float(result.fun/7),
            "at_grid_boundary": bool(edge),
            "observation_mean_current_A": observed.tolist(),
            "fitted_current_A": spline(estimate).tolist(),
            "slope_current_A_per_gamma": slope.tolist(),
            "mean_covariance_A2": covariance.tolist(),
            "reports_used": 24,
            "method": "bounded GLS over natural cubic interpolation of seven nominal constant-power PQ operating points",
            "uses_condition_load_scale": False}


def build_operating_point_bank(destination: str | Path, *, runtime: str | Path | None = None,
                               gamma_grid=GAMMA_GRID) -> dict:
    """Build seven no-event ANDES PF + TDS.init current references.

    Each gamma uses a fresh case load, nominal power flow, the same scalar P/Q
    setpoint scaling as the physical plant, a second power flow, and TDS.init.
    TDS.run is intentionally not called.
    """
    target = Path(destination).expanduser().resolve()
    receipt_path = target.with_suffix(".json")
    if target.exists() or receipt_path.exists():
        raise FileExistsError(f"preserving existing operating-point bank or receipt: {target}")
    gamma = np.asarray(gamma_grid, dtype=float)
    if gamma.shape != (7,) or not np.allclose(gamma, GAMMA_GRID, rtol=0, atol=1e-12):
        raise ValueError(f"bank builder only accepts the frozen gamma grid {GAMMA_GRID.tolist()}")
    runtime_root = Path(runtime).expanduser().resolve() if runtime else DEFAULT_RUNTIME.resolve()
    runtime_src = runtime_root / "src"
    if str(runtime_src) not in sys.path:
        sys.path.insert(0, str(runtime_src))
    from reproducibility import bootstrap
    bootstrap.activate(runtime_root)
    import andes
    import importlib.metadata
    import andes_paired_torque_dec01 as calibration

    andes.config_logger(stream_level=50, file=False)
    case = Path(calibration.CASE).resolve()
    reference = Path(calibration.REFERENCE)
    terminal_path = reference / "terminal_mapping.csv"
    stochastic_path = reference / "stochastic_model.json"
    stochastic = json.loads(stochastic_path.read_text(encoding="utf-8"))
    center = np.asarray(stochastic["families"]["current_magnitude"]["normalization_center"], dtype=float)
    if center.shape != (8,):
        raise ValueError("calibrated current center must have eight PMU values")
    currents, dae_x220, voltages, mapped_currents, x_names = [], [], [], [], None
    audits = []
    for value in gamma:
        system = andes.load(str(case), no_output=True, setup=False)
        system.PQ.config.p2p, system.PQ.config.p2i, system.PQ.config.p2z = 1., 0., 0.
        system.PQ.config.q2q, system.PQ.config.q2i, system.PQ.config.q2z = 1., 0., 0.
        if not system.setup() or not system.PFlow.run():
            raise RuntimeError(f"nominal PFlow failed at gamma={value}")
        base_p, base_q = np.asarray(system.PQ.p0.v, dtype=float).copy(), np.asarray(system.PQ.q0.v, dtype=float).copy()
        system.PQ.p0.v[:] = base_p * float(value)
        system.PQ.q0.v[:] = base_q * float(value)
        if not system.PFlow.run():
            raise RuntimeError(f"scaled constant-power PFlow failed at gamma={value}")
        p_total = float(np.sum(system.PQ.p0.v))
        q_total = float(np.sum(system.PQ.q0.v))
        if not np.isclose(p_total/float(np.sum(base_p)), value, rtol=0., atol=1e-10):
            raise RuntimeError(f"P setpoints were not scaled as requested at gamma={value}")
        bmat, rows = calibration.terminal_operators(system)
        system.TDS.config.fixt = 1
        system.TDS.config.tstep = 1/128
        system.TDS.config.tf = 24
        system.TDS.config.no_tqdm = 1
        system.TDS.init()
        voltage = np.asarray(system.Bus.v.v, dtype=float) * np.exp(1j*np.asarray(system.Bus.a.v, dtype=float))
        current_magnitude = np.abs(bmat @ voltage)
        current_complex = bmat @ voltage
        # Capture the 220-state initialized DAE vector and names as operating-
        # point diagnostics only (TDS.init creates no trajectory samples).
        x_state = np.asarray(system.dae.x, dtype=float).copy()
        if x_state.shape != (220,):
            raise RuntimeError(f"expected 220 initialized ANDES differential states, got {x_state.shape}")
        dae_x220.append(x_state)
        if x_names is None:
            names = getattr(system.dae, "x_name", None)
            x_names = np.asarray(list(names) if names is not None else [], dtype="U128")
        voltages.append(voltage.copy())
        mapped_currents.append(current_complex.copy())
        if current_magnitude.shape != (8,) or not np.isfinite(current_magnitude).all():
            raise RuntimeError(f"nonfinite mapped initial currents at gamma={value}")
        if [int(row["pmu_bus"]) for row in rows] != list(PMUS):
            raise RuntimeError("terminal mapping PMU ordering changed")
        currents.append(current_magnitude)
        audits.append({"gamma": float(value), "pflow_nominal": True, "pflow_scaled": True,
                       "tds_init_called": True, "tds_run_called": False,
                       "scaled_total_P_pu": p_total, "scaled_total_Q_pu": q_total,
                       "scaled_setpoint_ratio": p_total/float(np.sum(base_p)),
                       "mapped_current_magnitude_A": current_magnitude.tolist(),
                       "TDS_tf_config_s": float(system.TDS.config.tf),
                       "TDS_tstep_config_s": float(system.TDS.config.tstep),
                       "physical_event_devices": 0})
        del system
    current_array = np.asarray(currents, dtype=float)
    if current_array.shape != (7, 8) or not np.isfinite(current_array).all():
        raise RuntimeError("operating-point current bank has invalid geometry")
    if not np.isfinite(dae_x220).all():
        raise RuntimeError("ANDES initial DAE state contains nonfinite values")
    target.parent.mkdir(parents=True, exist_ok=True)
    meta = {"schema": 1, "status": "development_only_operating_point_bank",
            "gamma_grid": gamma.tolist(), "pmu_bus": list(PMUS),
            "model": "IEEE-39 full ANDES case; native PQ p2p=q2q=1 and impedance fractions zero",
            "procedure": "nominal PFlow; scale Ppf/Qpf setpoints by gamma; scaled PFlow; same terminal operator; TDS.init; no events; no TDS.run",
            "case_sha256": _sha256(case), "terminal_mapping_sha256": _sha256(terminal_path),
            "stochastic_model_sha256": _sha256(stochastic_path),
            "calibration_source_sha256": _sha256(Path(calibration.__file__)),
            "andes_version": importlib.metadata.version("andes"),
            "current_center_A": center.tolist(), "current_magnitude_A_semantics": "mapped terminal branch-current magnitudes before adding calibrated channel center",
            "audits": audits, "noise_fit_path": str(DEFAULT_NOISE_FIT.resolve()),
            "noise_fit_sha256": _sha256(DEFAULT_NOISE_FIT),
            "noise_fit_current_latents": "first nine states (current magnitude) only",
            "builder": "models.operating_point.build_operating_point_bank",
            "no_event_simulations": True, "tds_run_calls": 0}
    with tempfile.TemporaryDirectory(prefix=f".{target.stem}.", dir=target.parent) as temp:
        stage = Path(temp)
        bank_temp = stage / target.name
        json_temp = stage / receipt_path.name
        np.savez_compressed(bank_temp, gamma=gamma, current_magnitude_A=current_array,
                            current_center_A=center, pmu_bus=np.asarray(PMUS, dtype=int),
                            base_dae_x220=np.asarray(dae_x220), x_names=x_names,
                            base_voltage_complex=np.asarray(voltages),
                            base_current_complex=np.asarray(mapped_currents))
        meta["bank_sha256"] = _sha256(bank_temp)
        meta["receipt_sha256"] = hashlib.sha256(json.dumps(meta, sort_keys=True, separators=(",", ":"),
                                                    allow_nan=False).encode()).hexdigest()
        json_temp.write_text(json.dumps(meta, indent=2, sort_keys=True, allow_nan=False)+"\n", encoding="utf-8")
        if target.exists() or receipt_path.exists():
            raise FileExistsError(f"preserving existing operating-point bank or receipt: {target}")
        bank_temp.replace(target)
        json_temp.replace(receipt_path)
    return meta


__all__ = ["GAMMA_GRID", "current_mean_covariance", "load_operating_point_bank",
           "estimate_load_scale", "build_operating_point_bank"]
