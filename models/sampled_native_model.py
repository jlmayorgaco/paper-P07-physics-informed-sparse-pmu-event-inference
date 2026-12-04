"""Augmented native observer using ITM-matched trapezoidal sample operators."""
from __future__ import annotations

import numpy as np
from scipy.linalg import lu_solve

from models.augmented_native_model import AugmentedNativeModel
from models.implicit_sampling import discretize_trapezoid
from models.native_state_model import NativeStateModel


class SampledNativeModel(AugmentedNativeModel):
    """Native A/B/H model whose discrete operators match frozen ITM substeps.

    The continuous tangent is the same constrained native DAE tangent as
    ``AugmentedNativeModel``. All ten torque and nineteen PQ-load inputs are
    discretized together by repeated trapezoidal substeps, sharing one
    projection factorization and one trapezoidal LU. This is exact for the
    frozen local A/B pair, not for nonlinear state/mode variation inside a
    full DAE trajectory.
    """

    def linearize(self, dt=None):
        h = self.dt if dt is None else float(dt)
        if h <= 0 or not np.isfinite(h):
            raise ValueError("linearization interval must be positive and finite")
        self._capture_local_factorization = True
        self._reuse_local_factorization = False
        try:
            # This obtains the same chart and PMU H as the physical native
            # observation model while retaining its one local LU for inputs.
            observed = NativeStateModel.observation_model(self)
            (fxa, fya, Gx, Gz), _, zero, eig = self._local_folded
            C, Sx, lu, piv = self._local_projection
            dae = self.system.dae
            free, dependent = self._free, self._dependent
            active_cols = self._aug_active_cols

            basis = np.zeros((self._ndiff, len(free)), dtype=float)
            basis[free, np.arange(len(free))] = 1.
            basis[dependent] = Sx[:len(dependent)]
            zpart_x = np.zeros((Gz.shape[1], len(free)), dtype=float)
            zpart_x[active_cols] = Sx[len(dependent):]
            algebraic_error = float(np.max(np.abs(Gx @ basis + Gz @ zpart_x)))
            chart_error = float(np.max(np.abs(C @ basis)))
            if algebraic_error > 2e-7 or chart_error > 2e-7:
                raise RuntimeError("native state tangent is inconsistent "
                                   f"(algebraic={algebraic_error:g}, chart={chart_error:g})")

            fx, fy, _, _ = self._dense_jacobian_cache
            nonzero = self._nonzero_x
            tf = np.asarray(dae.Tf, dtype=float)[nonzero]
            invmass = 1. / tf
            Mx = fx[np.ix_(nonzero, nonzero)]
            Mz = np.column_stack((fy[nonzero], fx[np.ix_(nonzero, zero)]))
            gauge_flow = invmass[:, None] * (Mz @ self._gauge_basis)
            K = C @ gauge_flow
            if np.linalg.matrix_rank(K) != C.shape[0]:
                raise RuntimeError("native tangent-flow gauge matrix is rank deficient")

            flow_x_part = invmass[:, None] * (Mx @ basis + Mz @ zpart_x)
            eta_x = np.linalg.solve(K, -(C @ flow_x_part))
            z_sens_x = zpart_x + self._gauge_basis @ eta_x
            A_full = flow_x_part + gauge_flow @ eta_x
            A = A_full[free]

            # Construct one global residual operator: the first columns are
            # additive GENROU torque; remaining columns are native P/Q load
            # perturbations. The same chart LU maps all 29 columns.
            gen = self.system.GENROU
            n_torque, n_load = int(gen.n), int(self.system.PQ.n)
            residual_global = np.zeros((dae.m, n_torque+n_load), dtype=float)
            for k, row in enumerate(np.asarray(gen.tm.a, dtype=int)):
                residual_global[row, k] = 1.
            residual_global[:, n_torque:] = self.load_residual_operator()
            residual_aug = np.vstack((residual_global,
                                      np.zeros((len(zero), n_torque+n_load))))
            sensitivity = lu_solve((lu, piv), -residual_aug, check_finite=False)
            xpart_u = np.zeros((self._ndiff, n_torque+n_load), dtype=float)
            xpart_u[dependent] = sensitivity[:len(dependent)]
            zpart_u = np.zeros((Gz.shape[1], n_torque+n_load), dtype=float)
            zpart_u[active_cols] = sensitivity[len(dependent):]
            input_error = float(np.max(np.abs(Gx @ xpart_u + Gz @ zpart_u + residual_aug)))
            if input_error > 2e-7:
                raise RuntimeError(f"native physical-input algebraic sensitivity is inconsistent ({input_error:g})")

            flow_u_part = invmass[:, None] * (Mx @ xpart_u + Mz @ zpart_u)
            eta_u = np.linalg.solve(K, -(C @ flow_u_part))
            z_sens_u = zpart_u + self._gauge_basis @ eta_u
            B_all = (flow_u_part + gauge_flow @ eta_u)[free]
            measurement_jacobian = self._measurement_y_jacobian()
            D_all = measurement_jacobian @ z_sens_u[:dae.m]
            F, Gamma, sample_meta = discretize_trapezoid(A, B_all, h, max_step=1/128)

            names = np.asarray(dae.x_name).astype(str)[nonzero][free]
            audit = {**self._constraint_audit,
                     "state_dimension": len(free),
                     "gauge_condition_number": float(np.linalg.cond(K)),
                     "constraint_chart_norm": float(np.linalg.norm(C)),
                     "algebraic_sensitivity_residual_inf": algebraic_error,
                     "constraint_chart_residual_inf": chart_error,
                     "input_sensitivity_residual_inf": input_error}
            result = {
                "A": A, "B": B_all[:, :n_torque], "B_torque": B_all[:, :n_torque],
                "B_load": B_all[:, n_torque:], "H": observed["H"], "F": F,
                "Gamma": Gamma[:, :n_torque], "Gamma_torque": Gamma[:, :n_torque],
                "Gamma_load": Gamma[:, n_torque:],
                "D_torque": D_all[:, :n_torque], "D_load": D_all[:, n_torque:],
                "measurement_input_sensitivity": D_all[:, :n_torque],
                "physical_mean": observed["physical_mean"], "h": h,
                "state_names": names, "state_basis": basis,
                "y_sensitivity": z_sens_x[:dae.m],
                "zero_x_sensitivity": z_sens_x[dae.m:],
                "zero_x_input_sensitivity": z_sens_u[dae.m:],
                "free_indices": free, "dependent_indices": dependent,
                "x_nonzero_indices": nonzero.copy(), "mask": observed["mask"],
                "state": self.state(), "time": float(dae.t),
                "condition": {"load_scale": self.load_scale}, "native": True,
                "load_sites": self.load_sites, "load_buses": self.load_buses,
                "load_unit": self.load_unit, "sampled_discretization": sample_meta,
                "constraint_audit": audit}
            self._last_linearization = result
            return result
        finally:
            self._capture_local_factorization = False
            self._reuse_local_factorization = False
            self._local_folded = self._local_projection = None

    def _folded_jacobians(self):
        if getattr(self, "_reuse_local_factorization", False):
            return self._local_folded
        result = super()._folded_jacobians()
        if getattr(self, "_capture_local_factorization", False):
            self._local_folded = result
        return result

    def _projection_tangent(self, Gx, Gz):
        if getattr(self, "_reuse_local_factorization", False):
            return self._local_projection
        result = super()._projection_tangent(Gx, Gz)
        if getattr(self, "_capture_local_factorization", False):
            self._local_projection = result
        return result
