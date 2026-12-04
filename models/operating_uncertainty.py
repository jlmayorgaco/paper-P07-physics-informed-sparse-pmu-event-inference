"""First-order operating-point nuisance built from the seven-point PF bank.

This module supplies a static gamma coordinate and its local baseline
sensitivities. It does not alter the native plant or claim to differentiate
the switched DAE away from its operating point.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

import numpy as np
from scipy.interpolate import CubicSpline


@dataclass(frozen=True)
class OperatingPointNuisance:
    """Conditional Gaussian uncertainty in the common PF multiplier gamma."""
    gamma_mean: float
    gamma_variance: float
    physical_state_sensitivity: np.ndarray
    current_magnitude_sensitivity_A: np.ndarray
    baseline_observation_sensitivity: np.ndarray
    state_indices: np.ndarray
    provenance: str = "seven_point_native_PF_TDS_init_cubic_spline"

    def augment_arrival(self, mean, intrinsic_covariance):
        """Append static delta-gamma without duplicating its state covariance.

        `intrinsic_covariance` is the state covariance excluding the gamma
        contribution. The returned top-left block adds `var_gamma vv.T`, and
        the cross block is `var_gamma v`, so the same latent variable explains
        both physical-state and gamma uncertainty.
        """
        m = np.asarray(mean, dtype=float)
        p = np.asarray(intrinsic_covariance, dtype=float)
        if m.ndim != 1 or p.shape != (len(m), len(m)) or not np.isfinite(m).all():
            raise ValueError("mean/covariance dimensions are invalid")
        if len(self.physical_state_sensitivity) > len(m):
            raise ValueError("state vector is shorter than physical sensitivity")
        if (not np.isfinite(p).all() or not np.allclose(p,p.T,rtol=1e-10,atol=1e-12)
                or np.linalg.eigvalsh(0.5*(p+p.T))[0] < -1e-10*max(1.,np.linalg.norm(p,2))):
            raise ValueError("intrinsic covariance must be symmetric positive semidefinite")
        v = np.zeros(len(m), dtype=float)
        v[:len(self.physical_state_sensitivity)] = self.physical_state_sensitivity
        out_mean = np.r_[m, 0.]
        out_cov = np.zeros((len(m)+1,len(m)+1),dtype=float)
        out_cov[:-1,:-1] = p+self.gamma_variance*np.outer(v,v)
        out_cov[:-1,-1] = self.gamma_variance*v
        out_cov[-1,:-1] = self.gamma_variance*v
        out_cov[-1,-1] = self.gamma_variance
        return out_mean,out_cov

    def equilibrium_transition_loading(self, F_physical, *, total_state_dimension=None):
        """Return the static-gamma column enforcing the PF fixed-point tangent.

        At the operating equilibrium, for discrete local transition map
        `x+ = Phi_gamma(x)`, its fixed point satisfies
        `v = F v + d Phi/d gamma`; hence this local loading is `(I-F)v`.
        It is exact to first order at that fixed point for the supplied F. On
        transients it is only a baseline-manifold approximation, not the true
        parameter derivative of the switched DAE map.
        """
        f = np.asarray(F_physical,dtype=float)
        v = self.physical_state_sensitivity
        if f.shape != (len(v),len(v)) or not np.isfinite(f).all():
            raise ValueError("F_physical must be finite and match physical-state dimension")
        n = len(v) if total_state_dimension is None else int(total_state_dimension)
        if n < len(v):
            raise ValueError("total_state_dimension is smaller than physical state")
        loading=np.zeros(n,dtype=float)
        loading[:len(v)]=(np.eye(len(v))-f)@v
        return loading

    def observation_loading(self, H_physical, *, measurement_indices=None):
        """Direct delta-gamma observation column at the nominal equilibrium.

        `H_physical @ dx/dgamma` accounts for the state displacement along the
        bank. Subtracting it from the baseline-output derivative avoids
        counting that displacement twice. The baseline derivative is zero for
        relative V magnitude/angle and relative current angle; only the
        current-magnitude channel retains the absolute PF-current slope after
        the runtime's fixed channel center and nominal-current subtraction.
        """
        h=np.asarray(H_physical,dtype=float)
        if h.ndim!=2 or h.shape[1]!=len(self.physical_state_sensitivity) or not np.isfinite(h).all():
            raise ValueError("H_physical must be finite with one column per physical state")
        ids=np.arange(32) if measurement_indices is None else np.asarray(measurement_indices,dtype=int)
        if ids.ndim!=1 or np.any(ids<0) or np.any(ids>=32) or h.shape[0]!=len(ids):
            raise ValueError("measurement_indices must match H rows and lie in [0,31]")
        return self.baseline_observation_sensitivity[ids]-h@self.physical_state_sensitivity


def from_operating_point_bank(bank: Mapping, estimate: Mapping, state_indices,
                              feature_scale, *, expected_x_names=None) -> OperatingPointNuisance:
    """Differentiate natural-cubic PF-bank state/current references at gamma.

    `state_indices` select the free native differential coordinates from the
    bank's 220-vector `base_dae_x220`; callers should pass the current plant's
    `nonzero_x[free]` indices. Optional `expected_x_names` guards ordering.
    Boundary estimates are rejected because their conditional GLS variance is
    not the variance of an unconstrained Gaussian static nuisance.
    """
    required={"gamma","base_dae_x220","current_magnitude_A"}
    missing=required-set(bank)
    if missing:
        raise ValueError(f"operating-point bank lacks {sorted(missing)}")
    if "gamma" not in estimate or "conditional_variance" not in estimate:
        raise ValueError("estimate must contain gamma and conditional_variance")
    gamma=np.asarray(bank["gamma"],float)
    states=np.asarray(bank["base_dae_x220"],float)
    currents=np.asarray(bank["current_magnitude_A"],float)
    idx=np.asarray(state_indices,dtype=int)
    gamma_mean=float(estimate["gamma"])
    gamma_var=float(estimate["conditional_variance"])
    if (gamma.shape!=(7,) or states.shape!=(7,220) or currents.shape!=(7,8)
            or idx.ndim!=1 or len(idx)<1 or np.any(idx<0) or np.any(idx>=220)
            or len(np.unique(idx))!=len(idx)):
        raise ValueError("bank/state-index geometry is invalid")
    if not all(np.isfinite(a).all() for a in (gamma,states,currents)):
        raise ValueError("bank arrays must be finite")
    if not np.isfinite(gamma_mean) or not np.isfinite(gamma_var) or gamma_var<=0:
        raise ValueError("gamma mean and positive conditional variance are required")
    if bool(estimate.get("at_grid_boundary",False)):
        raise ValueError("boundary GLS estimate needs a truncated gamma prior, not Gaussian variance")
    if not gamma[0] < gamma_mean < gamma[-1]:
        raise ValueError("gamma estimate must lie inside the bank interpolation interval")
    if expected_x_names is not None:
        if "x_names" not in bank:
            raise ValueError("bank has no x_names for requested ordering validation")
        bank_names=np.asarray(bank["x_names"]).astype(str)
        expected=np.asarray(expected_x_names).astype(str)
        if bank_names.shape!=(220,) or expected.shape!=(220,) or not np.array_equal(bank_names,expected):
            raise ValueError("native DAE state ordering differs from operating-point bank")
    scale=np.asarray(feature_scale,dtype=float)
    if scale.shape==(4,):
        scale=np.tile(scale,8)
    if scale.shape!=(32,) or not np.isfinite(scale).all() or np.any(scale<=0):
        raise ValueError("feature_scale must be four positive values or 32 positive values")

    state_curve=CubicSpline(gamma,states[:,idx],axis=0,bc_type="natural",extrapolate=False)
    current_curve=CubicSpline(gamma,currents,axis=0,bc_type="natural",extrapolate=False)
    dx=np.asarray(state_curve(gamma_mean,1),float)
    di=np.asarray(current_curve(gamma_mean,1),float)
    baseline=np.zeros(32,dtype=float)
    baseline[np.arange(2,32,4)]=di/scale[np.arange(2,32,4)]
    return OperatingPointNuisance(gamma_mean,gamma_var,dx,di,baseline,idx.copy())
