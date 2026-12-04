"""Incremental evidence for a rolling bank of independent scalar inputs.

The bank reuses a caller's causal null-filter innovation, covariance, and gain.
Each source/onset remains a separate scalar-amplitude hypothesis. No plant or
event labels are inferred here; accepted branches should begin a new epoch.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.special import log_ndtr

from models.dynamic_gaussian import _truncated_normal_moments


@dataclass(frozen=True)
class StreamingInputBankResult:
    """Duck-typed candidate result suitable for the tracker's commit_birth."""
    labels: tuple
    log_bayes_factors: np.ndarray
    amplitude_means: np.ndarray
    amplitude_variances: np.ndarray
    state_means: np.ndarray
    final_sensitivities: np.ndarray
    q_statistics: np.ndarray
    d_statistics: np.ndarray
    _base_covariance: np.ndarray

    def posterior_state(self, candidate_index):
        """Return state mean/covariance for one accepted scalar hypothesis."""
        k = int(candidate_index)
        if k < 0 or k >= len(self.labels):
            raise IndexError("candidate_index out of range")
        u = self.final_sensitivities[:, k]
        covariance = self._base_covariance+self.amplitude_variances[k]*np.outer(u, u)
        return self.state_means[k].copy(), covariance


@dataclass(frozen=True)
class StreamingRemovalResult:
    """Candidate end-time posterior moments relative to continuation."""
    labels: tuple
    log_bayes_factors_vs_continuation: np.ndarray
    continuation_log_bayes_factor: float
    amplitude_means: np.ndarray
    amplitude_variances: np.ndarray
    state_means: np.ndarray
    final_sensitivities: np.ndarray
    _base_mean: np.ndarray
    _base_covariance: np.ndarray
    _continuation_mean: float
    _continuation_variance: float
    _continuation_sensitivity: np.ndarray

    def posterior_augmented_state(self, candidate_index):
        k = int(candidate_index)
        if k < 0 or k >= len(self.labels):
            raise IndexError("candidate_index out of range")
        u = self.final_sensitivities[:, k]
        var = self.amplitude_variances[k]
        mean = np.r_[self.state_means[k], self.amplitude_means[k]]
        cov = np.empty((len(mean), len(mean)))
        cov[:-1, :-1] = self._base_covariance+var*np.outer(u, u)
        cov[:-1, -1] = u*var
        cov[-1, :-1] = u*var
        cov[-1, -1] = var
        return mean, cov


class StreamingScalarRemovalBank:
    """Online end-time alternatives for one accepted static scalar input.

    The caller runs one conditional base filter for ``w | a`` during this
    input's scoring epoch and supplies its masked innovations and gains. The
    bank maintains the active-input continuation and clones its sufficient
    statistics when each candidate endpoint is proposed. Candidate end
    branches then use zero direct/transition input after their endpoint.
    """
    def __init__(self, source_label, amplitude_mean, amplitude_variance,
                 initial_sensitivity, *, window=24, end_observation_delay=0):
        self.source_label = source_label
        self.window = int(window)
        self.end_observation_delay = int(end_observation_delay)
        if self.window < 1 or self.end_observation_delay not in (0, 1):
            raise ValueError("window must be positive and end_observation_delay must be 0 or 1")
        self.amplitude_mean = float(amplitude_mean)
        self.amplitude_variance = float(amplitude_variance)
        if (not np.isfinite(self.amplitude_mean) or not np.isfinite(self.amplitude_variance)
                or self.amplitude_variance <= 0):
            raise ValueError("removal scoring requires a finite Gaussian amplitude with positive variance")
        self.initial_sensitivity = np.asarray(initial_sensitivity, dtype=float).copy()
        if self.initial_sensitivity.ndim != 1 or not np.isfinite(self.initial_sensitivity).all():
            raise ValueError("initial_sensitivity must be a finite vector")
        self.reset()

    def reset(self, *, initial_sensitivity=None, amplitude_mean=None, amplitude_variance=None):
        """Start a fresh epoch after a branch/state-model change."""
        if initial_sensitivity is not None:
            self.initial_sensitivity = np.asarray(initial_sensitivity, dtype=float).copy()
        if amplitude_mean is not None:
            self.amplitude_mean = float(amplitude_mean)
        if amplitude_variance is not None:
            self.amplitude_variance = float(amplitude_variance)
        if self.initial_sensitivity.ndim != 1 or not np.isfinite(self.initial_sensitivity).all():
            raise ValueError("initial_sensitivity must be a finite vector")
        if (not np.isfinite(self.amplitude_mean) or not np.isfinite(self.amplitude_variance)
                or self.amplitude_variance <= 0):
            raise ValueError("amplitude prior must be finite with positive variance")
        self._continuation_q = 0.
        self._continuation_d = 0.
        self._continuation_u = self.initial_sensitivity.copy()
        self._ends = {}
        self._last_index = None
        self.state_dimension = len(self.initial_sensitivity)

    def _logbf_amp(self, q, d):
        mu, var = self.amplitude_mean, self.amplitude_variance
        post_var = 1./(1./var+d)
        post_mean = post_var*(mu/var+q)
        logbf = (-.5*np.log1p(var*d)
                 +.5*((q+mu/var)**2*post_var-mu*mu/var))
        return logbf, post_mean, post_var

    @staticmethod
    def _label(source_label, endpoint):
        if isinstance(source_label, tuple):
            return (*source_label, int(endpoint))
        return (source_label, int(endpoint))

    def step(self, index, F, H, innovation, S, gain, B_in, D_templates,
             base_mean, base_cov):
        """Update continuation and all endpoint hypotheses at one report.

        Matrices and vectors for ``H``, ``innovation``, ``S``, ``gain``, and
        ``D_templates`` are already selected by the observation mask. ``F``
        and ``B_in`` describe the transition entering this report. The current
        endpoint's incoming transition is still active; its direct measurement
        template is retained at the endpoint only when
        ``end_observation_delay=1``. `base_mean/base_cov` are the posterior
        moments from the caller's conditional no-input filter after this row.
        """
        index = int(index)
        if self._last_index is not None and index != self._last_index+1:
            raise ValueError("report indices must be consecutive within an epoch")
        n = self.state_dimension
        h = np.asarray(H, float); e = np.asarray(innovation, float)
        s = np.asarray(S, float); k_gain = np.asarray(gain, float)
        b = np.asarray(B_in, float); d_template = np.asarray(D_templates, float)
        base_m = np.asarray(base_mean, float); base_p = np.asarray(base_cov, float)
        m = len(e)
        if base_m.shape != (n,) or base_p.shape != (n,n):
            raise ValueError("conditional base posterior dimension mismatch")
        if (h.shape != (m,n) or s.shape != (m,m) or k_gain.shape != (n,m)
                or b.shape != (n,) or d_template.shape != (m,)):
            raise ValueError("selected observation and input dimensions disagree")
        arrays = (h,e,s,k_gain,b,d_template,base_m,base_p)
        if not all(np.isfinite(a).all() for a in arrays):
            raise ValueError("filter quantities and templates must be finite")
        if not np.allclose(base_p,base_p.T,rtol=1e-10,atol=1e-12):
            raise ValueError("base covariance must be symmetric")
        f = None if F is None else np.asarray(F,float)
        if self._last_index is not None and f is None:
            raise ValueError("F required after first report")
        if f is not None and (f.shape != (n,n) or not np.isfinite(f).all()):
            raise ValueError("F must be finite with shape (n,n)")
        if m:
            if not np.allclose(s,s.T,rtol=1e-10,atol=1e-12):
                raise ValueError("innovation covariance must be symmetric")
            chol=np.linalg.cholesky(s)
            white_e=np.linalg.solve(chol,e)
        else:
            chol=np.empty((0,0)); white_e=np.empty(0)

        if f is None:
            u_cont_pred=self._continuation_u.copy()
            if np.any(b):
                raise ValueError("B_in must be zero when no incoming F is supplied")
        else:
            u_cont_pred=f@self._continuation_u+b

        def assimilate(q0,d0,u_pred,d_direct):
            response=h@u_pred+d_direct
            if m:
                white=np.linalg.solve(chol,response)
                q1=q0+float(white@white_e)
                d1=d0+float(white@white)
                u_post=u_pred-k_gain@response
            else:
                q1,d1,u_post=q0,d0,u_pred
            return q1,d1,u_post

        # Existing endpoints have already ended: no B or direct D is present.
        self._ends={tau: val for tau,val in self._ends.items()
                    if index-tau < self.window}
        updated={}
        for tau,(q0,d0,u0) in self._ends.items():
            u_pred=(f@u0) if f is not None else u0.copy()
            updated[tau]=assimilate(q0,d0,u_pred,np.zeros(m))

        # A newly proposed endpoint shares the continuation history through
        # the previous report, then diverges only in the current D response.
        q_new,d_new,u_new=assimilate(
            self._continuation_q,self._continuation_d,u_cont_pred,
            d_template if self.end_observation_delay==1 else np.zeros(m))
        updated[index]=(q_new,d_new,u_new)

        q_cont,d_cont,u_cont=assimilate(
            self._continuation_q,self._continuation_d,u_cont_pred,d_template)
        self._continuation_q,self._continuation_d,self._continuation_u=q_cont,d_cont,u_cont
        self._ends=updated
        ordered=sorted(updated)
        end_bf=[]; amp_means=[]; amp_vars=[]; sensitivities=[]; state_means=[]
        logbf_cont,amp_cont,var_cont=self._logbf_amp(q_cont,d_cont)
        for tau in ordered:
            qv,dv,u=updated[tau]
            logbf,amp,var=self._logbf_amp(qv,dv)
            end_bf.append(logbf-logbf_cont)
            amp_means.append(amp); amp_vars.append(var)
            sensitivities.append(u); state_means.append(base_m+u*amp)
        sensitivity_matrix=np.column_stack(sensitivities)
        result=StreamingRemovalResult(
            labels=tuple(self._label(self.source_label,tau) for tau in ordered),
            log_bayes_factors_vs_continuation=np.asarray(end_bf),
            continuation_log_bayes_factor=float(logbf_cont),
            amplitude_means=np.asarray(amp_means), amplitude_variances=np.asarray(amp_vars),
            state_means=np.asarray(state_means), final_sensitivities=sensitivity_matrix,
            _base_mean=base_m.copy(), _base_covariance=base_p.copy(),
            _continuation_mean=float(amp_cont), _continuation_variance=float(var_cont),
            _continuation_sensitivity=u_cont.copy())
        self._last_index=index
        return result

    def continuation_posterior_augmented_state(self):
        u = self._continuation_sensitivity
        var = self._continuation_variance
        mean = np.r_[self._base_mean+u*self._continuation_mean, self._continuation_mean]
        cov = np.empty((len(mean), len(mean)))
        cov[:-1, :-1] = self._base_covariance+var*np.outer(u, u)
        cov[:-1, -1] = u*var
        cov[-1, :-1] = u*var
        cov[-1, -1] = var
        return mean, cov


class StreamingScalarInputBank:
    """Causal rolling bank for independent source/onset scalar alternatives.

    Parameters
    ----------
    source_labels:
        Ordered labels. Tuples such as ``(3, 35)`` produce candidate labels
        ``(3, 35, onset_index)``.
    prior_means, prior_variances:
        Finite scalar or one value per source. Variances may be zero. If
        ``positive_amplitude`` is enabled, each Gaussian prior is normalized
        on the nonnegative half-line.
    window:
        Keep candidate onsets whose age in reports is strictly less than this
        value. The base filter itself is not reset by pruning.
    """
    def __init__(self, source_labels, prior_means, prior_variances, *,
                 window=24, positive_amplitude=True):
        self.source_labels = tuple(source_labels)
        if not self.source_labels:
            raise ValueError("at least one source label is required")
        if len(set(self.source_labels)) != len(self.source_labels):
            raise ValueError("source labels must be unique and hashable")
        if int(window) < 1:
            raise ValueError("window must be a positive report count")
        self.window = int(window)
        self.positive_amplitude = bool(positive_amplitude)
        self.prior_means = self._prior_vector(prior_means, "prior_means")
        self.prior_variances = self._prior_vector(prior_variances, "prior_variances")
        if np.any(self.prior_variances < 0):
            raise ValueError("prior variances must be nonnegative")
        if self.positive_amplitude and np.any((self.prior_variances == 0)
                                              & (self.prior_means < 0)):
            raise ValueError("degenerate positive-amplitude priors must be nonnegative")
        self._prior_log_positive = np.zeros(len(self.source_labels))
        if self.positive_amplitude:
            for j, (mu, var) in enumerate(zip(self.prior_means, self.prior_variances)):
                if var > 0:
                    self._prior_log_positive[j] = _truncated_normal_moments(mu, var)[2]
        self.reset()

    def _prior_vector(self, value, name):
        arr = np.asarray(value, dtype=float)
        if arr.ndim == 0:
            arr = np.full(len(self.source_labels), float(arr))
        if arr.shape != (len(self.source_labels),) or not np.isfinite(arr).all():
            raise ValueError(f"{name} must be finite scalar or one value per source")
        return arr.copy()

    def reset(self):
        """Start a new accepted-branch epoch; onset evidence starts afresh."""
        self._candidate_sources = np.empty(0, dtype=int)
        self._candidate_onsets = np.empty(0, dtype=int)
        self._candidate_q = np.empty(0, dtype=float)
        self._candidate_d = np.empty(0, dtype=float)
        self._candidate_u = np.empty((0, 0), dtype=float)
        self._last_index = None
        self.state_dimension = None

    @staticmethod
    def _candidate_label(source_label, onset):
        if isinstance(source_label, tuple):
            return (*source_label, int(onset))
        return (source_label, int(onset))

    def step(self, index, F, H, innovation, S, gain, B_templates,
             D_templates, base_mean, base_cov, *,
             new_observation_templates=None):
        """Consume one already-masked null-filter update and return candidates.

        `H`, `innovation`, `S`, `gain`, and `D_templates` must all use exactly
        the same selected observation coordinates. `base_mean` and `base_cov`
        are the null-filter posterior *after* this report. `B_templates[:,j]`
        is source j's response on the transition entering this report, paired
        with `F` from the preceding report;
        `D_templates[:,j]` is its direct observation response at this report.
        The first report of an epoch has no incoming transition and accepts
        `F=None`; later indices must be consecutive. A birth at this report
        has zero incoming sensitivity, acts through D now, and through B on
        the following report.
        """
        index = int(index)
        if self._last_index is not None and index != self._last_index+1:
            raise ValueError("report indices must be consecutive within an epoch")
        h = np.asarray(H, dtype=float)
        e = np.asarray(innovation, dtype=float)
        s = np.asarray(S, dtype=float)
        k_gain = np.asarray(gain, dtype=float)
        b = np.asarray(B_templates, dtype=float)
        d = np.asarray(D_templates, dtype=float)
        d_new = d if new_observation_templates is None else np.asarray(
            new_observation_templates, dtype=float)
        mean = np.asarray(base_mean, dtype=float)
        covariance = np.asarray(base_cov, dtype=float)
        n, m, J = len(mean), len(e), len(self.source_labels)
        if mean.shape != (n,) or not np.isfinite(mean).all():
            raise ValueError("base_mean must be finite and one-dimensional")
        if (covariance.shape != (n, n) or not np.isfinite(covariance).all()
                or not np.allclose(covariance, covariance.T, rtol=1e-10, atol=1e-12)):
            raise ValueError("base_cov must be finite, symmetric, and have shape (n,n)")
        if h.shape != (m, n) or s.shape != (m, m) or k_gain.shape != (n, m):
            raise ValueError("H, S and gain dimensions must match selected innovation")
        if b.shape != (n, J) or d.shape != (m, J) or d_new.shape != (m, J):
            raise ValueError("B/D template shapes must be (n,J) and (m,J)")
        if not all(np.isfinite(a).all() for a in (h, e, s, k_gain, b, d, d_new)):
            raise ValueError("selected filter quantities and templates must be finite")
        if m:
            if not np.allclose(s, s.T, rtol=1e-10, atol=1e-12):
                raise ValueError("innovation_covariance must be symmetric")
            chol = np.linalg.cholesky(s)
            white_e = np.linalg.solve(chol, e)
        else:
            chol = np.empty((0, 0))
            white_e = np.empty(0)
        if self.state_dimension is not None and n != self.state_dimension:
            raise ValueError("state dimension changed without starting a new epoch")
        f = None if F is None else np.asarray(F, dtype=float)
        if self._last_index is not None and f is None:
            raise ValueError("F is required for every report after the first in an epoch")
        if f is not None and (f.shape != (n, n) or not np.isfinite(f).all()):
            raise ValueError("F must be finite with shape (n,n)")

        # Retain only the causal onset horizon. An onset at the current index
        # is created below with zero pre-report sensitivity.
        keep = index-self._candidate_onsets < self.window
        old_sources = self._candidate_sources[keep]
        old_onsets = self._candidate_onsets[keep]
        old_q = self._candidate_q[keep]
        old_d = self._candidate_d[keep]
        old_u = self._candidate_u[:,keep] if self.state_dimension is not None else np.empty((n,0))
        if old_sources.size and f is None:
            raise ValueError("F is required when prior onset candidates are active")
        if old_sources.size:
            u_old_predicted = f@old_u+b[:,old_sources]
        else:
            u_old_predicted = np.empty((n,0))
        source_indices = np.r_[old_sources, np.arange(J, dtype=int)]
        onset_indices = np.r_[old_onsets, np.full(J, index, dtype=int)]
        q_values = np.r_[old_q, np.zeros(J)]
        d_values = np.r_[old_d, np.zeros(J)]
        u_predicted = np.column_stack((u_old_predicted, np.zeros((n,J))))
        direct = d[:, source_indices].copy()
        new_mask = onset_indices == index
        if np.any(new_mask):
            direct[:, new_mask] = d_new[:, source_indices[new_mask]]
        response = h@u_predicted+direct
        if m:
            white_response = np.linalg.solve(chol, response)
            q_values += white_response.T@white_e
            d_values += np.sum(white_response*white_response, axis=0)
            u_post = u_predicted-k_gain@response
        else:
            u_post = u_predicted
        self._candidate_sources = source_indices
        self._candidate_onsets = onset_indices
        self._candidate_q = q_values
        self._candidate_d = d_values
        self._candidate_u = u_post
        labels = tuple(self._candidate_label(self.source_labels[sidx], onset)
                       for sidx, onset in zip(source_indices, onset_indices, strict=True))
        sensitivities = u_post
        amp_means = np.empty(len(source_indices))
        amp_vars = np.empty(len(source_indices))
        mu = self.prior_means[source_indices]
        var = self.prior_variances[source_indices]
        log_bf = np.zeros(len(source_indices))
        deterministic = var == 0.
        if np.any(deterministic):
            amp = np.maximum(mu[deterministic], 0.) if self.positive_amplitude else mu[deterministic]
            amp_means[deterministic], amp_vars[deterministic] = amp, 0.
            log_bf[deterministic] = (q_values[deterministic]*amp
                                     -.5*d_values[deterministic]*amp*amp)
        stochastic = ~deterministic
        if np.any(stochastic):
            vs, mus = var[stochastic], mu[stochastic]
            qs, ds = q_values[stochastic], d_values[stochastic]
            post_var = 1./(1./vs+ds)
            post_mean = post_var*(mus/vs+qs)
            log_bf[stochastic] = (-.5*np.log1p(vs*ds)
                                  +.5*((qs+mus/vs)**2*post_var-mus*mus/vs))
            if self.positive_amplitude:
                sd = np.sqrt(post_var)
                z = post_mean/sd
                log_cdf = log_ndtr(z)
                log_bf[stochastic] += (log_cdf
                    -self._prior_log_positive[source_indices[stochastic]])
                log_mills = -.5*z*z-.5*np.log(2*np.pi)-log_cdf
                mills = np.exp(np.clip(log_mills,-745.,700.))
                mean_pos = post_mean+sd*mills
                var_factor = 1.-mills*(mills+z)
                tail = z < -10.
                if np.any(tail):
                    x = -z[tail]
                    mean_pos[tail] = sd[tail]*(1/x-2/x**3+10/x**5-74/x**7+706/x**9)
                    var_factor[tail] = (1/x**2-6/x**4+50/x**6-518/x**8
                                        +6354/x**10)
                post_mean = mean_pos
                post_var = post_var*np.maximum(var_factor,0.)
            amp_means[stochastic], amp_vars[stochastic] = post_mean, post_var
        state_means = mean[None, :]+sensitivities.T*amp_means[:, None]
        result = StreamingInputBankResult(
            labels=labels, log_bayes_factors=log_bf,
            amplitude_means=amp_means, amplitude_variances=amp_vars,
            state_means=state_means, final_sensitivities=sensitivities,
            q_statistics=q_values, d_statistics=d_values,
            _base_covariance=covariance.copy())
        self._last_index = index
        self.state_dimension = n
        return result
