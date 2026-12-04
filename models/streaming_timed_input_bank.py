"""Rolling Gaussian evidence with a latent sub-report input phase.

For candidate source ``j`` and onset ``tau``, the physical input is
``a * (U_a + phi * U_b)`` with a positive Gaussian amplitude and a uniform
phase ``phi``. ``U_a`` is the usual persistent input response; ``U_b`` is a
one-time post-observation birth impulse propagated by the same null dynamics.
Only the torque family should normally receive nonzero phase half-width.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property

import numpy as np
from models.phase_amplitude import integrate_phase_amplitude


@dataclass(frozen=True)
class TimedInputBankResult:
    labels: tuple
    log_bayes_factors: np.ndarray
    amplitude_means: np.ndarray
    amplitude_variances: np.ndarray
    phase_means: np.ndarray
    q_statistics: np.ndarray
    d_statistics: np.ndarray
    _base_mean: np.ndarray
    _base_covariance: np.ndarray
    _state_sensitivity_a: np.ndarray
    _state_sensitivity_b: np.ndarray
    _coefficient_means: np.ndarray
    _coefficient_covariances: np.ndarray

    @cached_property
    def state_means(self):
        """Per-candidate posterior means, materialized only when requested."""
        return (self._base_mean[None, :]
                + self._state_sensitivity_a.T*self._coefficient_means[:, 0, None]
                + self._state_sensitivity_b.T*self._coefficient_means[:, 1, None])

    @cached_property
    def final_sensitivities(self):
        """State/amplitude regression vectors for candidate posterior moments."""
        var_a = np.maximum(self._coefficient_covariances[:, 0, 0], 0.)
        cov_ab = self._coefficient_covariances[:, 0, 1]
        if np.all(cov_ab == 0.):
            return self._state_sensitivity_a
        ratio = cov_ab/np.maximum(var_a, 1e-300)
        return self._state_sensitivity_a + self._state_sensitivity_b*ratio[None, :]

    @cached_property
    def extra_state_factors(self):
        """Residual state covariance factors after conditioning on amplitude."""
        cov = self._coefficient_covariances
        var_a = np.maximum(cov[:, 0, 0], 0.)
        schur = np.maximum(cov[:, 1, 1]-cov[:, 0, 1]**2/np.maximum(var_a, 1e-300), 0.)
        if not np.any(schur):
            return np.zeros_like(self._state_sensitivity_b)
        return self._state_sensitivity_b*np.sqrt(schur)[None, :]

    def posterior_state(self, candidate_index):
        k = int(candidate_index)
        if k < 0 or k >= len(self.labels):
            raise IndexError("candidate_index out of range")
        cov = self._coefficient_covariances[k]
        U = np.column_stack((self._state_sensitivity_a[:, k],
                             self._state_sensitivity_b[:, k]))
        return self.state_means[k].copy(), self._base_covariance + U @ cov @ U.T


class StreamingTimedInputBank:
    """Causal onset bank marginalizing a bounded sub-report torque phase.

    ``phase_halfwidths[j]`` defines ``phi ~ Uniform[-h,h]``; set it to
    zero for ordinary report-grid timing. Each report does one shared
    innovation whitening and propagates all candidate response vectors in
    matrices. Integration uses deterministic Gauss-Legendre quadrature.
    """
    def __init__(self, source_labels, prior_means, prior_variances, *,
                 phase_halfwidths=0.0, window=24, positive_amplitude=True,
                 phase_nodes=33):
        self.source_labels = tuple(source_labels)
        if not self.source_labels or len(set(self.source_labels)) != len(self.source_labels):
            raise ValueError("source labels must be nonempty and unique")
        if int(window) < 1 or int(phase_nodes) < 3:
            raise ValueError("window and phase_nodes must be positive")
        self.window = int(window)
        self.phase_nodes = int(phase_nodes)
        self.positive_amplitude = bool(positive_amplitude)
        if not self.positive_amplitude:
            raise ValueError("phase-amplitude integration currently requires a positive amplitude prior")
        J = len(self.source_labels)
        self.prior_means = self._vector(prior_means, "prior_means")
        self.prior_variances = self._vector(prior_variances, "prior_variances")
        self.phase_halfwidths = self._vector(phase_halfwidths, "phase_halfwidths")
        if np.any(self.prior_variances < 0) or np.any(self.phase_halfwidths < 0):
            raise ValueError("prior variances and phase half-widths must be nonnegative")
        if self.positive_amplitude and np.any((self.prior_variances == 0)&(self.prior_means<0)):
            raise ValueError("degenerate positive amplitude prior must be nonnegative")
        self.reset()

    def _vector(self, value, name):
        arr = np.asarray(value, dtype=float)
        if arr.ndim == 0:
            arr = np.full(len(self.source_labels), float(arr))
        if arr.shape != (len(self.source_labels),) or not np.isfinite(arr).all():
            raise ValueError(f"{name} must be finite scalar or one value per source")
        return arr.copy()

    def reset(self):
        self._sources = np.empty(0, dtype=int)
        self._onsets = np.empty(0, dtype=int)
        self._qa = np.empty(0); self._qb = np.empty(0)
        self._daa = np.empty(0); self._dab = np.empty(0); self._dbb = np.empty(0)
        self._ua = np.empty((0, 0)); self._ub = np.empty((0, 0))
        self._last_index = None
        self.state_dimension = None

    @staticmethod
    def _label(source, onset):
        return (*source, int(onset)) if isinstance(source, tuple) else (source, int(onset))

    def step(self, index, F, H, innovation, S, gain, B_templates,
             D_templates, base_mean, base_cov, *, birth_impulses=None,
             new_observation_templates=None):
        index = int(index)
        if self._last_index is not None and index != self._last_index+1:
            raise ValueError("report indices must be consecutive within an epoch")
        h = np.asarray(H, float); e = np.asarray(innovation, float)
        s = np.asarray(S, float); gain = np.asarray(gain, float)
        b = np.asarray(B_templates, float); d = np.asarray(D_templates, float)
        dn = d if new_observation_templates is None else np.asarray(new_observation_templates, float)
        mean = np.asarray(base_mean, float); P = np.asarray(base_cov, float)
        n, m, J = len(mean), len(e), len(self.source_labels)
        impulse = np.zeros((n, J)) if birth_impulses is None else np.asarray(birth_impulses, float)
        if mean.shape != (n,) or P.shape != (n,n) or h.shape != (m,n) or s.shape != (m,m) or gain.shape != (n,m):
            raise ValueError("base/filter dimensions disagree")
        if b.shape != (n,J) or impulse.shape != (n,J) or d.shape != (m,J) or dn.shape != (m,J):
            raise ValueError("template shapes must be B/birth (n,J), D (m,J)")
        if not all(np.isfinite(x).all() for x in (h,e,s,gain,b,d,dn,impulse,mean,P)):
            raise ValueError("filter values and templates must be finite")
        f = None if F is None else np.asarray(F, float)
        if self._last_index is not None and f is None:
            raise ValueError("F required after first report")
        if f is not None and (f.shape != (n,n) or not np.isfinite(f).all()):
            raise ValueError("F must be finite with shape (n,n)")
        if self.state_dimension is not None and n != self.state_dimension:
            raise ValueError("state dimension changed without reset")
        if m:
            if not np.allclose(s, s.T, rtol=1e-10, atol=1e-12):
                raise ValueError("innovation covariance must be symmetric")
            chol = np.linalg.cholesky(s)
            we = np.linalg.solve(chol, e)
        else:
            chol = np.empty((0,0)); we = np.empty(0)

        keep = index-self._onsets < self.window
        src, onset = self._sources[keep], self._onsets[keep]
        qa,qb = self._qa[keep],self._qb[keep]
        daa,dab,dbb = self._daa[keep],self._dab[keep],self._dbb[keep]
        ua = self._ua[:,keep] if self.state_dimension is not None else np.empty((n,0))
        ub = self._ub[:,keep] if self.state_dimension is not None else np.empty((n,0))
        if len(src) and f is None:
            raise ValueError("F required while candidates are active")
        old_timed = self.phase_halfwidths[src] > 0.
        if len(src):
            ua_pred = f@ua+b[:,src]
            ub_pred = np.zeros_like(ub)
            if np.any(old_timed):
                ub_pred[:,old_timed] = f@ub[:,old_timed]
        else:
            ua_pred = np.empty((n,0)); ub_pred = np.empty((n,0))
        sources = np.r_[src,np.arange(J,dtype=int)]
        onsets = np.r_[onset,np.full(J,index,dtype=int)]
        new = onsets == index
        ua_pred = np.column_stack((ua_pred,np.zeros((n,J))))
        ub_pred = np.column_stack((ub_pred,np.zeros((n,J))))
        direct = d[:,sources].copy(); direct[:,new] = dn[:,sources[new]]
        ra = h@ua_pred+direct
        active = self.phase_halfwidths[sources] > 0.
        rb = np.zeros((m,len(sources)))
        if np.any(active):
            rb[:,active] = h@ub_pred[:,active]
        if m:
            wa = np.linalg.solve(chol,ra)
            qa = np.r_[qa,np.zeros(J)] + wa.T@we
            daa = np.r_[daa,np.zeros(J)] + np.sum(wa*wa,axis=0)
            ua_post = ua_pred-gain@ra
            ub_post = ub_pred.copy()
            if np.any(active):
                wb = np.linalg.solve(chol,rb[:,active])
                qb = np.r_[qb,np.zeros(J)]
                qb[active] += wb.T@we
                dab = np.r_[dab,np.zeros(J)]
                dab[active] += np.sum(wa[:,active]*wb,axis=0)
                dbb = np.r_[dbb,np.zeros(J)]
                dbb[active] += np.sum(wb*wb,axis=0)
                ub_post[:,active] = ub_pred[:,active]-gain@rb[:,active]
            else:
                qb=np.r_[qb,np.zeros(J)]; dab=np.r_[dab,np.zeros(J)]; dbb=np.r_[dbb,np.zeros(J)]
        else:
            qa=np.r_[qa,np.zeros(J)]; qb=np.r_[qb,np.zeros(J)]
            daa=np.r_[daa,np.zeros(J)]; dab=np.r_[dab,np.zeros(J)]; dbb=np.r_[dbb,np.zeros(J)]
            ua_post,ub_post=ua_pred,ub_pred
        # The fractional birth impulse enters the state after this report's
        # observation; it cannot explain the coincident sample.
        new_timed = new & active
        ub_post[:,new_timed] += impulse[:,sources[new_timed]]

        log_marg=np.empty(len(sources)); coeff_means=np.zeros((len(sources),2))
        covs=np.zeros((len(sources),2,2))
        widths=self.phase_halfwidths[sources]
        for width in np.unique(widths):
            select=np.flatnonzero(widths==width)
            source_indices=sources[select]
            log_marg[select],coeff_means[select],covs[select]=integrate_phase_amplitude(
                qa[select],qb[select],daa[select],dab[select],dbb[select],
                self.prior_means[source_indices],self.prior_variances[source_indices],
                float(width),order=self.phase_nodes)
        amean=coeff_means[:,0]; bmean=coeff_means[:,1]
        # At h=0, phase itself is identically zero, so the matrix is singular;
        # all state and amplitude outputs still reduce exactly to the scalar bank.
        var_a=np.maximum(covs[:,0,0],0.)
        labels=tuple(self._label(self.source_labels[s],t) for s,t in zip(sources,onsets,strict=True))
        result=TimedInputBankResult(labels,log_marg,amean,var_a,bmean,
            qa,daa,mean.copy(),P.copy(),ua_post,ub_post,coeff_means,covs)
        self._sources,self._onsets=sources,onsets
        self._qa,self._qb,self._daa,self._dab,self._dbb=qa,qb,daa,dab,dbb
        self._ua,self._ub=ua_post,ub_post
        self._last_index=index; self.state_dimension=n
        return result
