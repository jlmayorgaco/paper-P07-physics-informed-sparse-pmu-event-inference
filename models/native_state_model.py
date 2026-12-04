"""Native ANDES IEEE-39 DAE model for development-time state observers.

This module wraps the installed ANDES equations.  It is not a reduced-plant
surrogate and makes no event decisions.  Measurements, events, and torque are
explicit inputs; no truth labels or future samples are consumed.
"""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import sys
from typing import Any

import andes
import numpy as np
from scipy.linalg import expm, lu_factor, lu_solve, qr

ROOT = Path(__file__).resolve().parents[1]
PMUS = (2, 5, 6, 10, 19, 22, 29, 39)
FEATURE_SCALE = np.tile(np.array([.0015, .0015, 5., .012]), 8)
_RUNTIME_SRC = ROOT / "output" / "reproducibility" / "runtime" / "src"
if str(_RUNTIME_SRC) not in sys.path:
    sys.path.insert(0, str(_RUNTIME_SRC))


def _calibration(runtime: str | Path | None):
    base = Path(runtime) if runtime is not None else _RUNTIME_SRC
    candidates = [base] if base.is_dir() else []
    candidates += [base.parent / "src"]
    candidates = [p for p in candidates if (p / "andes_paired_torque_dec01.py").is_file()]
    if not candidates:
        raise FileNotFoundError(f"could not locate runtime calibration module under {base}")
    path = candidates[0] / "andes_paired_torque_dec01.py"
    spec = importlib.util.spec_from_file_location("_p07_native_calibration", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot import runtime calibration at {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _dense(matrix) -> np.ndarray:
    if isinstance(matrix, np.ndarray):
        return np.asarray(matrix, dtype=float)
    out = np.zeros(tuple(map(int, matrix.size)), dtype=float)
    if len(matrix.V):
        np.add.at(out, (np.asarray(matrix.I, dtype=int), np.asarray(matrix.J, dtype=int)),
                  np.asarray(matrix.V, dtype=float))
    return out


def _algebraic_left_null_constraints(gx, gy):
    """Compute consistency constraints from the full folded algebraic Jacobian.

    Row-only EIG dead-equation detection is not enough to choose a nonlinear
    projection chart: the constraints are the left nullspace of G_z, applied to
    G_x. This retains the native system's locally feasible state tangent.
    """
    gx_d, gz_d = _dense(gx), _dense(gy)
    U, singular, Vh = np.linalg.svd(gz_d, full_matrices=True)
    tol = max(gz_d.shape) * np.finfo(float).eps * (singular[0] if len(singular) else 1.)
    rank = int(np.sum(singular > tol))
    left_null = U[:, rank:].T
    C = left_null @ gx_d
    if C.size and np.linalg.matrix_rank(C, tol=max(C.shape)*np.finfo(float).eps*np.linalg.norm(C, 2)) != C.shape[0]:
        raise RuntimeError("native algebraic left-null constraints are rank deficient")
    right_null = Vh[rank:, :].T
    return C, right_null, left_null, {"algebraic_rank": rank, "left_nullity": int(left_null.shape[0]),
               "singular_tolerance": float(tol), "left_null_residual_inf": float(np.max(np.abs(left_null @ gz_d))) if left_null.size else 0.}


def _constraint_basis(constraint, nstate: int, preferred: np.ndarray | None = None):
    if constraint is None:
        free = np.arange(nstate, dtype=int)
        return free, np.eye(nstate), np.array([], dtype=int)
    C = _dense(constraint)
    rank = int(np.linalg.matrix_rank(C))
    dependent = np.array([], dtype=int)
    if preferred is not None and len(preferred) >= rank:
        _, _, preferred_pivots = qr(C[:, preferred], mode="economic", pivoting=True)
        candidate = np.asarray(preferred, dtype=int)[preferred_pivots[:rank]]
        if np.linalg.matrix_rank(C[:, candidate]) == rank and np.linalg.cond(C[:, candidate]) < 1e4:
            dependent = candidate
    if len(dependent) != rank:
        _, _, pivots = qr(C, mode="economic", pivoting=True)
        dependent = np.asarray(pivots[:rank], dtype=int)
    free = np.flatnonzero(~np.isin(np.arange(nstate), dependent))
    basis = np.zeros((nstate, len(free)))
    basis[free, np.arange(len(free))] = 1.
    basis[dependent] = -np.linalg.solve(C[:, dependent], C[:, free])
    return free, basis, dependent


class NativeStateModel:
    """Native full-network IEEE-39 DAE with causal state and measurement APIs.

    State coordinates are ANDES nonzero-``Tf`` differential states after its
    zero-state folding, dead-algebra elimination, and state-constraint basis.
    ``advance`` integrates only explicit inputs and ``measurement`` reads the
    current DAE state.  Runtime calibration is inherited from the specified
    P07 runtime tree.
    """

    def __init__(self, load_scale: float = 1., runtime: str | Path | None = None,
                 dt: float = 1/30):
        if not np.isfinite(load_scale) or load_scale <= 0:
            raise ValueError("load_scale must be positive and finite")
        if not np.isfinite(dt) or dt <= 0:
            raise ValueError("dt must be positive and finite")
        for key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
            os.environ.setdefault(key, "1")
        self.dt = float(dt)
        self.load_scale = float(load_scale)
        self.calibration = _calibration(runtime)
        andes.config_logger(stream_level=40, file=False)
        case = Path(andes.get_case("ieee39/ieee39_full.xlsx"))
        self.system = andes.load(str(case), no_output=True, setup=False)
        s = self.system
        s.PQ.config.p2p, s.PQ.config.p2i, s.PQ.config.p2z = 1., 0., 0.
        s.PQ.config.q2q, s.PQ.config.q2i, s.PQ.config.q2z = 1., 0., 0.
        # Pre-register the native fault devices so activation is a discrete
        # input after setup; all start inactive and do not alter the OP.
        self._fault_by_bus: dict[int, int] = {}
        for bus in map(int, s.Bus.idx.v):
            idx = f"NATIVE_F{bus}"
            s.add("Fault", idx=idx, bus=bus, tf=1e8, tc=1e8 + 1., xf=.10, rf=.01)
            self._fault_by_bus[bus] = len(self._fault_by_bus)
        if not s.setup() or not s.PFlow.run():
            raise RuntimeError("native IEEE-39 nominal setup or power flow failed")
        # Match the campaign/runtime convention: solve nominal first, scale
        # constant-power setpoints, then solve the requested operating point.
        if self.load_scale != 1.:
            s.PQ.p0.v[:] = np.asarray(s.PQ.p0.v, dtype=float) * self.load_scale
            s.PQ.q0.v[:] = np.asarray(s.PQ.q0.v, dtype=float) * self.load_scale
            if not s.PFlow.run():
                raise RuntimeError("native IEEE-39 scaled power flow failed")
        self._p0 = np.asarray(s.PQ.Ppf.v, dtype=float).copy()
        self._q0 = np.asarray(s.PQ.Qpf.v, dtype=float).copy()
        s.TDS.config.fixt = 1
        s.TDS.config.tstep = 1/128
        s.TDS.config.tf = .1
        s.TDS.config.no_tqdm = 1
        s.TDS.init()
        self._fault_active = np.zeros(s.Fault.n, dtype=bool)
        fault_s_update = s.Fault.s_update_var

        def update_fault_activation(*args, **kwargs):
            result = fault_s_update(*args, **kwargs)
            s.Fault.uf.v[:] = self._fault_active.astype(float)
            return result

        s.Fault.s_update_var = update_fault_activation
        self._gen_update = s.GENROU.g_update
        self._torque = np.zeros(s.GENROU.n, dtype=float)

        def torque_update():
            self._gen_update()
            s.GENROU.tm.e[:] += self._torque

        s.GENROU.g_update = torque_update
        self._build_reduction()
        self._fix_algebraic_gauge()
        self._base_x = np.asarray(s.dae.x, dtype=float).copy()
        self._base_y = np.asarray(s.dae.y, dtype=float).copy()
        self._terminal_B, self._terminal_meta = self.calibration.terminal_operators(s)
        if tuple(int(item["pmu_bus"]) for item in self._terminal_meta) != PMUS:
            raise RuntimeError("runtime PMU terminal order differs from the eight registered buses")
        self._terminal_lines = [self._find_terminal_line(item) for item in self._terminal_meta]
        self._base_v, self._base_i = self._phasors()
        self._baseline_state = self.state()
        self._update_jacobians()
        self._last_linearization = None
        self._closed = False

    def _build_reduction(self) -> None:
        """Build the exact native EIG state map at the initialized topology."""
        from andes.routines.eig import EIG

        s, dae = self.system, self.system.dae
        self._eig = EIG(s, {"plot": 0, "tol": 1e-6, "gy_tol": 1e-6})
        self._eig.x_name = np.asarray(dae.x_name)
        self._eig.x_tex_name = np.asarray(dae.x_tex_name)
        self._eig.find_zero_states()
        self._zero_x = np.asarray(self._eig.zstate_idx, dtype=int).copy()
        self._nonzero_x = np.flatnonzero(np.asarray(dae.Tf) != 0)
        fx, fy, gx, gy, tf = dae.fx, dae.fy, dae.gx, dae.gy, np.asarray(dae.Tf, float).copy()
        if len(self._zero_x):
            fx, fy, gx, gy, tf = self._eig._fold_zstates(fx, fy, gx, gy, tf)
        self._ndiff, self._m_aug = int(fx.size[0]), int(gy.size[0])
        self._eig.find_dead_algebs(gy, gx)
        self._dead_y = np.asarray(self._eig.dead_algeb_idx, dtype=int).copy()
        self._alive_aug = np.asarray(sorted(set(range(self._m_aug)) - set(map(int, self._dead_y))), dtype=int)
        self._constraint, self._gauge_basis, self._left_null, self._constraint_audit = _algebraic_left_null_constraints(gx, gy)
        if self._constraint.shape[0] != 20:
            raise RuntimeError(f"native IEEE-39 algebraic constraints have unexpected rank {self._constraint.shape[0]}")
        aug_col_norm = np.linalg.norm(_dense(gy), axis=0)
        aug_row_norm = np.linalg.norm(_dense(gy), axis=1)
        active_tol = max(1e-12, self._constraint_audit["singular_tolerance"])
        self._aug_active_cols = np.flatnonzero(aug_col_norm > active_tol)
        self._aug_active_rows = np.flatnonzero(aug_row_norm > active_tol)
        if len(self._dead_y):
            fx, fy, gx, gy = self._eig._eliminate_algebs(fx, fy, gx, gy)
        self._eig._regularize_dead_columns(gy)
        self._fxr, self._fyr, self._gxr, self._gyr = map(_dense, (fx, fy, gx, gy))
        self._tf = np.asarray(tf, dtype=float)
        state_names = np.asarray(s.dae.x_name).astype(str)[self._nonzero_x]
        preferred = np.flatnonzero(np.char.find(state_names, "IEEEST") >= 0)
        self._free, self._state_basis, self._dependent = _constraint_basis(
            self._constraint, self._ndiff, preferred=preferred)
        self._dep_full_x = self._nonzero_x[self._dependent]
        self._y_alive = self._aug_active_cols[self._aug_active_cols < self.system.dae.m]
        zero_aug = self._aug_active_cols[self._aug_active_cols >= self.system.dae.m] - self.system.dae.m
        self._zero_alive_x = self._zero_x[zero_aug]
        if self._ndiff - len(self._dependent) != len(self._free):
            raise RuntimeError("inconsistent native reduced-state dimensions")
        self._zero_names = np.asarray(self.system.dae.x_name).astype(str)[self._zero_x]
        if self._ndiff != len(self._nonzero_x):
            raise RuntimeError("ANDES nonzero-Tf state ordering did not match EIG fold")

    def _update_fg(self) -> None:
        # ANDES stores variable values on model instances; its TDS Newton loop
        # synchronizes them after each correction. Mirror that order whenever
        # this adapter sets a state or evaluates a local DAE residual.
        self.system.vars_to_models()
        self.system.TDS.fg_update(models=self.system.exist.pflow_tds)

    def _update_jacobians(self) -> None:
        self._update_fg()
        self.system.j_update(models=self.system.exist.pflow_tds)
        self._dense_jacobian_cache = None

    def _phasors(self) -> tuple[np.ndarray, np.ndarray]:
        s = self.system
        v = np.asarray(s.Bus.v.v, dtype=float)
        a = np.asarray(s.Bus.a.v, dtype=float)
        phasor = v * np.exp(1j*a)
        return phasor, phasor @ self._terminal_B.T

    def _find_terminal_line(self, item: dict) -> int:
        s = self.system
        src, dst = int(item["src"]), int(item["dst"])
        rows = [k for k, (a, b) in enumerate(zip(s.Line.bus1.v, s.Line.bus2.v))
                if {int(a), int(b)} == {src, dst}]
        if len(rows) != 1:
            raise RuntimeError(f"terminal mapping {src}-{dst} has {len(rows)} native line matches")
        return rows[0]

    def state(self) -> np.ndarray:
        """Return the current reduced differential-state vector."""
        x = np.asarray(self.system.dae.x, dtype=float)[self._nonzero_x]
        return x[self._free].copy()

    def state_vector(self) -> np.ndarray:
        """Alias for :meth:`state`; coordinates are absolute native states."""
        return self.state()

    def _map_reduced_to_full_x(self, state: np.ndarray) -> np.ndarray:
        if state.shape != (len(self._free),) or not np.all(np.isfinite(state)):
            raise ValueError(f"state must be a finite vector of shape ({len(self._free)},)")
        full = np.asarray(self.system.dae.x, dtype=float).copy()
        base_diff = self._base_x[self._nonzero_x]
        base_free = base_diff[self._free]
        xdiff = base_diff + self._state_basis @ (state - base_free)
        full[self._nonzero_x] = xdiff
        return full

    def _project_constraints(self, tolerance: float = 2.5e-8, max_iter: int = 15) -> None:
        """Newton-project algebraics, zero-Tf states, and dependent states.

        Dead algebraics are held at their current values as in the native EIG
        elimination.  Failure raises; no unconverged state is silently accepted.
        """
        s, dae = self.system, self.system.dae
        if not len(self._dependent) and not len(self._zero_x):
            self._update_fg()
            if np.linalg.norm(dae.g, ord=np.inf) > tolerance:
                raise RuntimeError("algebraic state is inconsistent and no native projection variables exist")
            return
        yidx = self._y_alive
        rows_f = self._zero_x
        unknown_x = np.r_[self._dep_full_x, self._zero_alive_x]
        for _ in range(max_iter):
            self._update_jacobians()
            gres = np.asarray(dae.g, dtype=float)
            fres = np.asarray(dae.f, dtype=float)[rows_f]
            residual = np.r_[gres, fres]
            residual_inf = float(np.linalg.norm(residual, ord=np.inf))
            norm = float(np.linalg.norm(residual))
            if residual_inf <= tolerance:
                self._fix_algebraic_gauge()
                residual_inf = max(float(np.linalg.norm(dae.g, ord=np.inf)),
                                   float(np.linalg.norm(np.asarray(dae.f, float)[rows_f], ord=np.inf)))
                if residual_inf > tolerance:
                    raise RuntimeError(f"gauge selection disturbed DAE consistency ({residual_inf:g})")
                return
            gx, gy, fx, fy = map(_dense, (dae.gx, dae.gy, dae.fx, dae.fy))
            J = np.block([
                [gx[:, unknown_x], gy[:, yidx]],
                [fx[rows_f][:, unknown_x], fy[rows_f][:, yidx]],
            ])
            if J.shape[0] != J.shape[1]:
                raise RuntimeError(f"native consistency projection has non-square chart {J.shape}")
            try:
                lu, piv = lu_factor(J, check_finite=False)
            except Exception as exc:
                raise RuntimeError("native consistency projection chart is singular") from exc
            if np.min(np.abs(np.diag(lu))) < 1e-12:
                raise RuntimeError("native consistency projection chart is numerically singular")
            correction = lu_solve((lu, piv), -residual, check_finite=False)
            oldx = dae.x.copy()
            oldy = dae.y.copy()
            accepted = False
            step = 1.
            for _line in range(8):
                dae.x[:] = oldx
                dae.y[:] = oldy
                dae.x[unknown_x] += step * correction[:len(unknown_x)]
                dae.y[yidx] += step * correction[len(unknown_x):]
                self._update_fg()
                trial = np.r_[np.asarray(dae.g, float), np.asarray(dae.f, float)[rows_f]]
                if np.linalg.norm(trial) < norm:
                    accepted = True
                    break
                step *= .5
            if not accepted:
                dae.x[:] = oldx
                dae.y[:] = oldy
                self._update_fg()
                raise RuntimeError(f"native consistency projection did not decrease residual ({norm:g})")
        self._update_fg()
        residual = max(float(np.linalg.norm(dae.g, ord=np.inf)),
                       float(np.linalg.norm(np.asarray(dae.f)[rows_f], ord=np.inf)) if len(rows_f) else 0.)
        raise RuntimeError(f"native consistency projection failed after {max_iter} iterations ({residual:g})")

    def _folded_jacobians(self):
        dae = self.system.dae
        # Same block permutation as EIG._fold_zstates, without constructing an
        # EIG routine and sparse selection matrices at every PMU report.
        x, z = self._nonzero_x, self._zero_x
        fx, fy, gx, gy = map(_dense, (dae.fx, dae.fy, dae.gx, dae.gy))
        self._dense_jacobian_cache = (fx, fy, gx, gy)
        folded = (
            fx[np.ix_(x, x)],
            np.column_stack((fy[x], fx[np.ix_(x, z)])),
            np.vstack((gx[:, x], fx[np.ix_(z, x)])),
            np.block([[gy, gx[:, z]], [fy[z], fx[np.ix_(z, z)]]]),
        )
        return folded, np.asarray(dae.Tf, float)[x], z, None

    def _projection_tangent(self, Gx: np.ndarray, Gz: np.ndarray):
        """Return the current chart tangent and its normalized constraint rows.

        The left-null basis of the initialized algebraic Jacobian drifts away
        from an operating point.  The chart itself gives a better conditioned
        representation: solve the dependent-state/algebraic block against
        each free coordinate, then write the resulting graph as C R = 0.
        """
        dependent, free = self._dependent, self._free
        active_cols = self._aug_active_cols
        Jproj = np.column_stack((Gx[:, dependent], Gz[:, active_cols]))
        if Jproj.shape != (Gz.shape[0], Gz.shape[0]):
            raise RuntimeError(f"native projection tangent chart is not square: {Jproj.shape}")
        try:
            lu, piv = lu_factor(Jproj, check_finite=False)
        except Exception as exc:
            raise RuntimeError("native projection tangent chart is singular") from exc
        if np.min(np.abs(np.diag(lu))) < 1e-12:
            raise RuntimeError("native projection tangent chart is numerically singular")
        Sx = lu_solve((lu, piv), -Gx[:, free], check_finite=False)
        rank = len(dependent)
        C = np.zeros((rank, self._ndiff), dtype=float)
        C[:, dependent] = np.eye(rank)
        C[:, free] = -Sx[:rank]
        return C, Sx, lu, piv

    def _fix_algebraic_gauge(self) -> None:
        """Choose null algebraic coordinates so the state flow stays tangent."""
        self._update_jacobians()
        (fxa, fya, gxa, gza), tf, z, _ = self._folded_jacobians()
        dae = self.system.dae
        N = self._gauge_basis
        audit = self._constraint_audit
        C, _, _, _ = self._projection_tangent(gxa, gza)
        if N.shape[1] != 20 or C.shape[0] != 20:
            raise RuntimeError(f"native algebraic gauge changed dimension: N={N.shape}, C={C.shape}")
        nonzero = np.flatnonzero(np.asarray(dae.Tf) != 0)
        fx, fy, _, _ = self._dense_jacobian_cache
        dz = np.concatenate((fy[nonzero], fx[nonzero][:, z]), axis=1)
        minv = 1/np.asarray(dae.Tf, dtype=float)[nonzero]
        gauge_flow = minv[:, None] * (dz @ N)
        K = C @ gauge_flow
        if np.linalg.matrix_rank(K) != 20:
            raise RuntimeError("native algebraic gauge flow constraint is singular")
        flow = minv * np.asarray(dae.f, dtype=float)[nonzero]
        eta = np.linalg.solve(K, -(C @ flow))
        dz_gauge = N @ eta
        dae.x[z] += dz_gauge[dae.m:]
        self._update_fg()
        self._constraint_audit = {**audit, "gauge_condition_rank": int(np.linalg.matrix_rank(K)),
                                  "gauge_condition_number": float(np.linalg.cond(K))}
        self._last_linearization = None

    def set_state(self, vec, project: bool = True) -> None:
        """Set free states and project the remaining native variables locally.

        A local constraint tangent supplies initial guesses for algebraics and folded
        zero-Tf states before the nonlinear Newton consistency solve.
        """
        target = np.asarray(vec, dtype=float)
        if target.shape != (len(self._free),) or not np.all(np.isfinite(target)):
            raise ValueError(f"state must be a finite vector of shape ({len(self._free)},)")
        if project:
            current = self.state()
            lin = self._last_linearization
            if (lin is None or lin["time"] != float(self.system.dae.t)
                    or not np.array_equal(lin["state"], current)):
                lin = self.observation_model()
            delta = target-current
            self.system.dae.x[self._nonzero_x] += lin["state_basis"] @ delta
            self.system.dae.x[self._zero_x] += lin["zero_x_sensitivity"] @ delta
            self.system.dae.y[:] += lin["y_sensitivity"] @ delta
            self._project_constraints()
        else:
            self.system.dae.x[:] = self._map_reduced_to_full_x(target)
            self._update_fg()
        self.system.TDS.custom_event = True
        self._last_linearization = None

    def _measurement_raw(self) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        s = self.system
        v = np.asarray(s.Bus.v.v, dtype=float)
        a = np.asarray(s.Bus.a.v, dtype=float)
        voltage = v * np.exp(1j*a)
        current = voltage @ self._terminal_B.T
        mask = np.ones(32, dtype=bool)
        out = np.zeros(32, dtype=float)
        for j, bus in enumerate(PMUS):
            uid = int(s.Bus.idx2uid(bus))
            out[4*j] = np.log(max(v[uid], 1e-14) / max(abs(self._base_v[uid]), 1e-14))
            out[4*j+1] = np.angle(voltage[uid] / self._base_v[uid])
            if not int(s.Line.u.v[self._terminal_lines[j]]):
                # A disconnected monitored terminal has no current measurement.
                mask[4*j+2:4*j+4] = False
                continue
            cur, base = current[j], self._base_i[j]
            if abs(cur) < 1e-12:
                mask[4*j+3] = False
                out[4*j+2] = (abs(cur)-abs(base))
                continue
            out[4*j+2] = abs(cur)-abs(base)
            out[4*j+3] = np.rad2deg(np.angle(cur / base)) if abs(base) >= 1e-12 else 0.
        return out, mask, voltage, current

    def measurement(self) -> np.ndarray:
        """Return the 32 normalized relative PMU features at the current state."""
        raw, _, _, _ = self._measurement_raw()
        return raw / FEATURE_SCALE

    def measurement_mask(self) -> np.ndarray:
        """Return valid-channel flags; current-angle is false for zero current."""
        return self._measurement_raw()[1]

    def _measurement_y_jacobian(self) -> np.ndarray:
        s = self.system
        B = self._terminal_B
        v = np.asarray(s.Bus.v.v, dtype=float)
        a = np.asarray(s.Bus.a.v, dtype=float)
        phasor = v * np.exp(1j*a)
        current = phasor @ B.T
        hy = np.zeros((32, s.dae.m), dtype=float)
        for j, bus in enumerate(PMUS):
            uid = int(s.Bus.idx2uid(bus))
            hy[4*j, int(s.Bus.v.a[uid])] = 1/max(v[uid], 1e-14) / FEATURE_SCALE[4*j]
            hy[4*j+1, int(s.Bus.a.a[uid])] = 1/FEATURE_SCALE[4*j+1]
            if not int(s.Line.u.v[self._terminal_lines[j]]):
                continue
            cur = current[j]
            if abs(cur) < 1e-12:
                continue
            dv = B[j] * np.exp(1j*a)
            da = B[j] * (1j*phasor)
            hy[4*j+2, s.Bus.v.a] = np.real(np.conj(cur)/abs(cur)*dv) / FEATURE_SCALE[4*j+2]
            hy[4*j+2, s.Bus.a.a] = np.real(np.conj(cur)/abs(cur)*da) / FEATURE_SCALE[4*j+2]
            hy[4*j+3, s.Bus.v.a] = np.rad2deg(np.imag(dv/cur)) / FEATURE_SCALE[4*j+3]
            hy[4*j+3, s.Bus.a.a] = np.rad2deg(np.imag(da/cur)) / FEATURE_SCALE[4*j+3]
        return hy

    def observation_model(self) -> dict[str, Any]:
        """Current observation tangent; no unused flow exponential is computed.

        The unobservable algebraic gauge has zero voltage/current derivative.
        Its value is fixed after the correction by the flow constraint.
        """
        self._update_jacobians()
        (_, _, Gx, Gz), _, _, _ = self._folded_jacobians()
        C, Sx, _, _ = self._projection_tangent(Gx, Gz)
        basis = np.zeros((self._ndiff, len(self._free)))
        basis[self._free, np.arange(len(self._free))] = 1.
        basis[self._dependent] = Sx[:len(self._dependent)]
        z_sens = np.zeros((Gz.shape[1], len(self._free)))
        z_sens[self._aug_active_cols] = Sx[len(self._dependent):]
        hy = self._measurement_y_jacobian()
        if np.max(np.abs(hy @ self._gauge_basis[:self.system.dae.m])) > 1e-10:
            raise RuntimeError("algebraic gauge changes the PMU observation")
        result = {"H": hy @ z_sens[:self.system.dae.m],
                  "physical_mean": self.measurement(), "state": self.state(),
                  "time": float(self.system.dae.t), "state_basis": basis,
                  "y_sensitivity": z_sens[:self.system.dae.m],
                  "zero_x_sensitivity": z_sens[self.system.dae.m:],
                  "mask": self.measurement_mask(), "native": True}
        self._last_linearization = result
        return result

    def linearize(self, dt: float | None = None) -> dict[str, Any]:
        """Return local native A/B/H, fixing algebraic gauge by tangent flow."""
        h = self.dt if dt is None else float(dt)
        if h <= 0 or not np.isfinite(h):
            raise ValueError("linearization interval must be positive and finite")
        self._update_jacobians()
        dae = self.system.dae
        (fxa, fya, Gx, Gz), _, z, eig = self._folded_jacobians()
        N = self._gauge_basis
        audit = self._constraint_audit
        C, Sx, lu, piv = self._projection_tangent(Gx, Gz)
        if C.shape[0] != 20 or N.shape[1] != 20:
            raise RuntimeError(f"native constraint/gauge chart changed: C={C.shape}, N={N.shape}")

        # Hold the QR-selected coordinate chart fixed over time.
        free, dependent = self._free, self._dependent
        active_cols = self._aug_active_cols
        basis = np.zeros((self._ndiff, len(free)))
        basis[free, np.arange(len(free))] = 1.
        basis[dependent] = Sx[:len(dependent)]
        zpart_x = np.zeros((Gz.shape[1], len(free)))
        zpart_x[active_cols] = Sx[len(dependent):]
        alg_error = float(np.max(np.abs(Gx @ basis + Gz @ zpart_x)))
        chart_error = float(np.max(np.abs(C @ basis)))
        if alg_error > 2e-7 or chart_error > 2e-7:
            raise RuntimeError(
                "native algebraic tangent is inconsistent "
                f"(GxR+GzZ_inf={alg_error:.6g}, CR_inf={chart_error:.6g}, "
                f"||C||F={np.linalg.norm(C):.6g}, ||R||F={np.linalg.norm(basis):.6g}, "
                f"||Gx||F={np.linalg.norm(Gx):.6g}, ||Gz||F={np.linalg.norm(Gz):.6g})")

        fx, fy, _, _ = self._dense_jacobian_cache
        nonzero = self._nonzero_x
        tf = np.asarray(dae.Tf, dtype=float)[nonzero]
        invtf = 1/tf
        Mx = fx[nonzero][:, nonzero]
        Mz = np.concatenate((fy[nonzero], fx[nonzero][:, z]), axis=1)
        gauge_flow = invtf[:, None] * (Mz @ N)
        K = C @ gauge_flow
        if np.linalg.matrix_rank(K) != 20:
            raise RuntimeError("native tangent-flow gauge matrix is rank deficient")
        flow_part_x = invtf[:, None] * (Mx @ basis + Mz @ zpart_x)
        eta_x = np.linalg.solve(K, -(C @ flow_part_x))
        z_sens_x = zpart_x + N @ eta_x
        flow_x = flow_part_x + gauge_flow @ eta_x
        A = flow_x[free]

        gen = self.system.GENROU
        gu0 = np.zeros((dae.m, gen.n), dtype=float)
        # ``a`` addresses global DAE residuals. ``ae`` is the model's internal
        # equation layout and differs here; using it excites another equation.
        for k, row in enumerate(np.asarray(gen.tm.a, dtype=int)):
            gu0[row, k] = 1.
        gu_aug = np.vstack((gu0, np.zeros((len(z), gen.n))))
        Su = lu_solve((lu, piv), -gu_aug, check_finite=False)
        zpart_u = np.zeros((Gz.shape[1], gen.n))
        zpart_u[active_cols] = Su[len(dependent):]
        input_error = float(np.max(np.abs(Gx[:, dependent] @ Su[:len(dependent)] +
                                          Gz @ zpart_u + gu_aug)))
        if input_error > 2e-7:
            raise RuntimeError(f"native torque algebraic sensitivity is inconsistent ({input_error:g})")
        xpart_u = np.zeros((self._ndiff, gen.n))
        xpart_u[dependent] = Su[:len(dependent)]
        flow_part_u = invtf[:, None] * (Mx @ xpart_u + Mz @ zpart_u)
        eta_u = np.linalg.solve(K, -(C @ flow_part_u))
        z_sens_u = zpart_u + N @ eta_u
        B = (flow_part_u + gauge_flow @ eta_u)[free]
        measurement_jacobian = self._measurement_y_jacobian()
        H = measurement_jacobian @ z_sens_x[:dae.m]
        measurement_input = measurement_jacobian @ z_sens_u[:dae.m]

        aug = np.zeros((A.shape[0]+B.shape[1], A.shape[0]+B.shape[1]))
        aug[:A.shape[0], :A.shape[1]] = A
        aug[:A.shape[0], A.shape[1]:] = B
        discrete = expm(aug*h)
        transition = discrete[:A.shape[0], :A.shape[1]]
        gamma = discrete[:A.shape[0], A.shape[1]:]
        result = {"A": A, "B": B, "B_torque": B, "H": H, "F": transition,
                  "Gamma": gamma, "physical_mean": self.measurement(), "h": h,
                  "state_names": np.asarray(dae.x_name).astype(str)[nonzero][free],
                  "state_basis": basis, "y_sensitivity": z_sens_x[:dae.m],
                  "zero_x_sensitivity": z_sens_x[dae.m:],
                  "zero_x_input_sensitivity": z_sens_u[dae.m:],
                  "measurement_input_sensitivity": measurement_input,
                  "free_indices": free, "dependent_indices": dependent,
                  "x_nonzero_indices": nonzero.copy(), "mask": self.measurement_mask(),
                  "state": self.state(), "time": float(dae.t),
                  "condition": {"load_scale": self.load_scale}, "native": True,
                  "constraint_audit": {**audit, "state_dimension": len(free),
                    "gauge_condition_number": float(np.linalg.cond(K)),
                    "constraint_chart_norm": float(np.linalg.norm(C)),
                    "algebraic_sensitivity_residual_inf": alg_error,
                    "torque_sensitivity_residual_inf": input_error}}
        self._last_linearization = result
        return result

    def apply_electrical(self, code: int, site: str | int, active: bool = True,
                         amplitude: float = 0.) -> None:
        """Apply/clear a native fault (1), line opening (2), or load step (4)."""
        s = self.system
        code = int(code)
        if code == 1:
            bus = int(str(site).replace("BUS", ""))
            if bus not in self._fault_by_bus:
                raise ValueError(f"unknown fault bus {site}")
            k = self._fault_by_bus[bus]
            t = float(s.dae.t)
            s.Fault.tf.v[k] = t if active else 1e8
            s.Fault.tc.v[k] = 1e8 if active else t
            self._fault_active[k] = bool(active)
            s.Fault.uf.v[k] = float(active)
        elif code == 2:
            ids = np.asarray(s.Line.idx.v).astype(str)
            found = np.flatnonzero(ids == str(site))
            if not len(found) and str(site).upper().startswith("LINE") and "-" in str(site):
                try:
                    a, b = (int(x) for x in str(site)[4:].split("-", 1))
                except ValueError:
                    a = b = -1
                found = np.asarray([k for k, (u, v) in enumerate(zip(s.Line.bus1.v, s.Line.bus2.v))
                                    if {int(u), int(v)} == {a, b}], dtype=int)
            if not len(found):
                raise ValueError(f"unknown native line {site}")
            s.Line.u.v[int(found[0])] = 0. if active else 1.
        elif code == 4:
            found = np.flatnonzero(np.asarray(s.PQ.idx.v).astype(str) == str(site))
            if not len(found) and str(site).upper().startswith("BUS"):
                bus = int(str(site)[3:])
                found = np.flatnonzero(np.asarray(s.PQ.bus.v, dtype=int) == bus)
            if not len(found):
                raise ValueError(f"unknown native PQ load {site}")
            if len(found) > 1:
                raise ValueError(f"load source {site} is ambiguous; use a native PQ identifier")
            k = int(found[0])
            scale = 1 + float(amplitude) if active else 1.
            if scale <= 0 or not np.isfinite(scale):
                raise ValueError("load-step amplitude must leave a positive load scale")
            s.PQ.Ppf.v[k] = self._p0[k] * scale
            s.PQ.Qpf.v[k] = self._q0[k] * scale
        else:
            raise ValueError("native electrical controls support codes 1, 2, and 4")
        s.TDS.custom_event = True
        s.TDS._last_switch_t = float(s.dae.t)
        self._last_linearization = None

    def advance(self, dt: float, torque10=None) -> None:
        """Advance the native DAE with a constant 10-generator torque input.

        The interval is subdivided so no ITM step exceeds 1/128 s.  The input
        is held throughout this call and remains active afterward.
        """
        dt = float(dt)
        torque = self._torque.copy() if torque10 is None else np.asarray(torque10, dtype=float)
        if torque.shape != (self.system.GENROU.n,) or not np.all(np.isfinite(torque)):
            raise ValueError(f"torque10 must be a finite vector of shape ({self.system.GENROU.n},)")
        if not np.isfinite(dt) or dt <= 0:
            raise ValueError("advance interval must be positive and finite")
        nstep = int(np.ceil(dt/(1/128) - 1e-12))
        h = dt/nstep
        tds, dae = self.system.TDS, self.system.dae
        if not np.array_equal(torque, self._torque):
            self.set_torque(torque)
        tds.config.tstep = h
        self._torque[:] = torque
        try:
            for _ in range(nstep):
                tds.h = h
                dae.t += h
                if not tds.itm_step():
                    raise RuntimeError(f"native ANDES ITM failed at t={dae.t:.9f}s")
                # TDS.run clears this one-step refresh request too. Keeping it
                # set forever forces a new factorization on every substep.
                tds.custom_event = False
            self._update_fg()
        except Exception:
            raise
        self._last_linearization = None

    def set_torque(self, torque10) -> None:
        """Set the persistent additive GENROU torque vector used by later steps."""
        torque = np.asarray(torque10, dtype=float)
        if torque.shape != (self.system.GENROU.n,) or not np.all(np.isfinite(torque)):
            raise ValueError(f"torque10 must be a finite vector of shape ({self.system.GENROU.n},)")
        if np.array_equal(torque, self._torque):
            return
        self._torque[:] = torque
        self._project_constraints()
        self.system.TDS.custom_event = True
        self.system.TDS._last_switch_t = float(self.system.dae.t)
        self._last_linearization = None

    def clear_torque(self) -> None:
        """Clear the persistent torque input."""
        self.set_torque(np.zeros(self.system.GENROU.n))

    def snapshot(self) -> dict[str, Any]:
        """Capture native continuous/discrete plant state for replay or rollback."""
        s = self.system
        return {"x": np.asarray(s.dae.x, float).copy(), "y": np.asarray(s.dae.y, float).copy(),
                "time": float(s.dae.t), "line_u": np.asarray(s.Line.u.v, float).copy(),
                "fault_tf": np.asarray(s.Fault.tf.v, float).copy(),
                "fault_tc": np.asarray(s.Fault.tc.v, float).copy(),
                "fault_uf": np.asarray(s.Fault.uf.v, float).copy(),
                "fault_active": self._fault_active.copy(),
                "load_p": np.asarray(s.PQ.Ppf.v, float).copy(),
                "load_q": np.asarray(s.PQ.Qpf.v, float).copy(),
                "torque": self._torque.copy()}

    def restore(self, snapshot: dict[str, Any]) -> None:
        """Restore a snapshot created by this instance and refresh native residuals."""
        s = self.system
        for key, target in (("x", s.dae.x), ("y", s.dae.y), ("line_u", s.Line.u.v),
                            ("fault_tf", s.Fault.tf.v), ("fault_tc", s.Fault.tc.v),
                            ("load_p", s.PQ.Ppf.v), ("load_q", s.PQ.Qpf.v)):
            arr = np.asarray(snapshot[key], dtype=float)
            if arr.shape != target.shape:
                raise ValueError(f"snapshot field {key} has incompatible shape")
            target[:] = arr
        s.dae.t = float(snapshot["time"])
        active = np.asarray(snapshot.get("fault_active", np.zeros(s.Fault.n)), dtype=bool)
        if active.shape != self._fault_active.shape:
            raise ValueError("snapshot fault activation vector has incompatible shape")
        self._fault_active[:] = active
        if "fault_uf" in snapshot:
            fault_uf = np.asarray(snapshot["fault_uf"], dtype=float)
            if fault_uf.shape != s.Fault.uf.v.shape:
                raise ValueError("snapshot fault service vector has incompatible shape")
            s.Fault.uf.v[:] = fault_uf
        torque = np.asarray(snapshot.get("torque", np.zeros(s.GENROU.n)), dtype=float)
        if torque.shape != (s.GENROU.n,):
            raise ValueError("snapshot torque vector has incompatible shape")
        self._torque[:] = torque
        s.TDS.custom_event = True
        s.TDS._last_switch_t = float(s.dae.t)
        self._update_fg()
        self._last_linearization = None

    def close(self) -> None:
        """Restore the GENROU callback installed by this wrapper."""
        if not self._closed:
            self.system.GENROU.g_update = self._gen_update
            self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()

