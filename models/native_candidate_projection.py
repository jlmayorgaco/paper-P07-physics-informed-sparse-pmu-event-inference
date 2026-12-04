"""Iterated native-reference projection for one physical input candidate.

This is a local-affine conditional replay, not a nonlinear global hypothesis
test. The positive amplitude and bounded timing coefficient are integrated
jointly by :class:`StreamingTimedInputBank`; each iteration keeps the original
amplitude prior and changes only the native trajectory used as the reference.
"""
from __future__ import annotations

import copy
from dataclasses import replace

import numpy as np
from scipy.linalg import block_diag

from models.cached_gaussian import CachedGaussianFilter
from models.physical_input_tracker import PhysicalInputTracker
from models.streaming_timed_input_bank import StreamingTimedInputBank
from models.native_input_refinement import (_normalise_controls,
    _apply_controls_before_step)


def _affine_centered_prediction(reference_prediction, H, null_mean, reference_mean):
    """Express a local observation model at the Gaussian null coordinates."""
    return np.asarray(reference_prediction, float) + np.asarray(H, float) @ (
        np.asarray(null_mean, float)-np.asarray(reference_mean, float))


class _ReferenceTracker(PhysicalInputTracker):
    """Tracker clone whose plant follows a fixed native reference trajectory."""
    def _refresh_tangent(self):
        # Native state and amplitudes remain at their explicit reference anchors;
        # the Gaussian posterior is updated separately and never projected back.
        if self.inputs:
            self._sync_native_input()
        if not hasattr(self, "_native_amp_anchor") or len(self._native_amp_anchor) != len(self.inputs):
            self._native_amp_anchor = np.array([
                self.input_anchor_overrides.get((item["code"], item["site"]),
                    self.filter.mean[self.np+self.nn+j])
                for j,item in enumerate(self.inputs)],float)
        self._batch_lin = self.plant.linearize()
        self.previous_linearization = self._batch_lin
        self._batch_count = 0

    def _measurement_model(self, lin, D):
        original_mean = self.filter.mean
        reference_mean = np.r_[self.plant.state(), self._noise_anchor,
                               self._native_amp_anchor]
        if reference_mean.shape != original_mean.shape:
            raise RuntimeError("native reference and Gaussian state dimensions differ")
        try:
            self.filter.mean = reference_mean
            H, yref = super()._measurement_model(lin, D)
        finally:
            self.filter.mean = original_mean
        predicted = _affine_centered_prediction(yref,H,original_mean,reference_mean)
        return H,predicted

    def step(self, report, *, current_readout=None):
        if current_readout is not None:
            site, closed = current_readout
            with self.plant.current_readout(site, closed=closed):
                self._refresh_tangent()
                return self.step(report)
        if self.index >= 0:
            self._noise_anchor = self.noise["F"]@self._noise_anchor
        return super().step(report)


def _new_reference(tracker, checkpoint, amplitude_anchor, *, refresh=True):
    ref = copy.copy(tracker)
    ref.__class__ = _ReferenceTracker
    # These objects must not be shared with the caller across a failed replay.
    ref.pending_electrical=[]; ref.pending_after_observation=[]; ref.timings=[]
    ref.restore(checkpoint)
    if not ref.assimilate:
        raise ValueError("candidate projection requires an assimilating tracker")
    start = ref.np+ref.nn
    ref._noise_anchor=ref.filter.mean[ref.np:ref.np+ref.nn].copy()
    ref.input_anchor_overrides=copy.deepcopy(checkpoint.get("input_anchor_overrides",{}))
    old_anchors=np.asarray(checkpoint.get("native_amp_anchor",
                                         ref.filter.mean[start:start+len(ref.inputs)]),float)
    if old_anchors.shape != (len(ref.inputs),):
        raise ValueError("checkpoint native amplitude anchors have invalid shape")
    for item,anchor in zip(ref.inputs,old_anchors,strict=True):
        ref.input_anchor_overrides.setdefault((item["code"],item["site"]),float(anchor))
    ref._native_amp_anchor=old_anchors.copy()
    if refresh:
        ref._refresh_tangent()
    return ref


def _candidate_templates(ref, code, site, row, onset, phase_halfwidth):
    n=ref.n
    B=np.zeros((n,1)); D=np.zeros((32,1)); impulse=np.zeros((n,1))
    if code == 3:
        generators={int(bus):j for j,bus in enumerate(ref.plant.system.GENROU.bus.v)}
        gen=generators[int(site)]
        incoming=row.get("Gamma_in")
        if int(row["index"])>int(onset):
            if incoming is None:
                raise RuntimeError("native row has no incoming torque response")
            B[:ref.np,0]=np.asarray(incoming)[:,gen]*.1
        if int(row["index"])==int(onset) and phase_halfwidth>0:
            impulse_out=row.get("B_torque_out")
            if impulse_out is None:
                raise RuntimeError("native row has no torque birth impulse response")
            impulse[:ref.np,0]=np.asarray(impulse_out)[:,gen]*.1
    elif code == 4:
        loads={int(bus):j for j,bus in enumerate(ref.plant.load_buses)}
        load=loads[int(site)]
        incoming=row.get("Gamma_load_in")
        if int(row["index"])>int(onset):
            if incoming is None:
                raise RuntimeError("native row has no incoming load response")
            B[:ref.np,0]=np.asarray(incoming)[:,load]
            current=row.get("D_load_current")
            if current is None:
                raise RuntimeError("tracker row is missing the current load observation map")
            D[:,0]=np.asarray(current)[:,load]
    else:
        raise ValueError("candidate projection supports torque code 3 and load code 4")
    return B,D,impulse


def _append_dummy_input(ref, code, site, onset, unit, anchor):
    key=(int(code),int(site))
    if any((int(item["code"]),int(item["site"]))==key for item in ref.inputs):
        raise ValueError("a same-code/site input is already active in the checkpoint")
    old=ref.filter
    typ=old.__class__
    ref.filter=typ(np.r_[old.mean,0.],block_diag(old.covariance,np.zeros((1,1))))
    ref.filter.log_evidence=old.log_evidence
    ref.filter.report_count=old.report_count
    ref.inputs.append(dict(code=int(code),site=int(site),onset=int(onset),unit=float(unit)))
    ref.n+=1
    ref.Q=block_diag(ref.Q,np.zeros((1,1)))
    ref.input_anchor_overrides[key]=float(anchor)
    ref._native_amp_anchor=np.r_[ref._native_amp_anchor,float(anchor)]
    ref._refresh_tangent()


def _retain_onset(bank, onset):
    keep=bank._onsets==int(onset)
    if np.count_nonzero(keep)!=1:
        raise RuntimeError("target onset was not uniquely retained in the timed bank")
    for name in ("_sources","_onsets","_qa","_qb","_daa","_dab","_dbb"):
        setattr(bank,name,getattr(bank,name)[keep])
    bank._ua=bank._ua[:,keep]; bank._ub=bank._ub[:,keep]


def _append_zero_bank_coordinate(bank):
    bank._ua=np.vstack((bank._ua,np.zeros((1,bank._ua.shape[1]))))
    bank._ub=np.vstack((bank._ub,np.zeros((1,bank._ub.shape[1]))))
    bank.state_dimension+=1


def _row_update(row):
    live=np.flatnonzero(row["mask"])
    H=np.asarray(row["H"])[live]
    innovation=np.asarray(row["innovation"],float)
    S=np.asarray(row["innovation_covariance"],float)
    prior=np.asarray(row["prior_cov"],float)
    if len(live):
        gain=prior@H.T@np.linalg.solve(S,np.eye(len(live)))
    else:
        gain=np.zeros((len(prior),0))
    return live,H,innovation,S,gain


def refine_candidate(tracker, checkpoint, raw_prefix, label, prior_mean, prior_var,
                     amplitude_anchor, time_coefficient_anchor=0.,
                     max_iterations=2, controls=None, phase_halfwidth=None,
                     posterior_scaled_tolerance=1e-2,
                     checkpoint_after_onset=False) -> dict:
    """Refine one torque/load candidate from a causal pre-onset checkpoint.

    The reference plant follows ``amplitude_anchor`` and (for torque)
    ``time_coefficient_anchor``. Its Gaussian state remains an affine null
    around that forced trajectory. Every pass restores the same checkpoint and
    uses the same positive amplitude prior and uniform phase prior.

    ``raw_prefix`` contains reports indexed from zero through the current causal
    endpoint. ``checkpoint`` must be immediately after ``onset-1``. No labels,
    future samples or decoder calls are used here.
    """
    raw=np.asarray(raw_prefix,float)
    if raw.ndim!=3 or raw.shape[1:]!=(8,5) or not np.isfinite(raw).all():
        raise ValueError("raw_prefix must be finite with shape [reports,8,5]")
    if len(label)!=3: raise ValueError("label must be (code,site,onset)")
    code,site,onset=int(label[0]),int(label[1]),int(label[2])
    if code not in (3,4): raise ValueError("candidate code must be 3 (torque) or 4 (load)")
    if not np.isfinite(prior_mean) or not np.isfinite(prior_var) or prior_var<=0:
        raise ValueError("amplitude prior needs finite mean and positive variance")
    if not np.isfinite(amplitude_anchor) or amplitude_anchor<0:
        raise ValueError("amplitude_anchor must be finite and nonnegative")
    if not np.isfinite(time_coefficient_anchor):
        raise ValueError("time_coefficient_anchor must be finite")
    if (not np.isfinite(posterior_scaled_tolerance) or
            posterior_scaled_tolerance < 0):
        raise ValueError("posterior_scaled_tolerance must be finite and nonnegative")
    if code==4 and time_coefficient_anchor!=0.:
        raise ValueError("load candidates have no timing coefficient")
    if phase_halfwidth is not None and (not np.isfinite(phase_halfwidth) or phase_halfwidth<0):
        raise ValueError("phase_halfwidth must be finite and nonnegative, or None")
    if code==3 and phase_halfwidth==0. and time_coefficient_anchor!=0.:
        raise ValueError("a zero-width timing prior requires a zero time-coefficient anchor")
    if int(max_iterations)<1: raise ValueError("max_iterations must be positive")
    cpindex=int(checkpoint["index"])
    if checkpoint_after_onset:
        if cpindex!=onset or len(raw)<=onset:
            raise ValueError("post-onset checkpoint must be at onset and raw_prefix must extend beyond it")
    elif cpindex!=onset-1 or len(raw)<=onset:
        raise ValueError("checkpoint must be onset-1 and raw_prefix must include onset")
    caller=tracker.snapshot()
    anchors=[]; passes=[]; final=None
    try:
        for iteration in range(int(max_iterations)):
            anchor_a=float(amplitude_anchor if iteration==0 else final["amplitude"])
            anchor_b=float(time_coefficient_anchor if iteration==0 else final["time_coefficient"])
            if checkpoint_after_onset:
                ref=_new_reference(tracker,checkpoint,anchor_a,refresh=False)
            else:
                ref=_new_reference(tracker,checkpoint,anchor_a)
            bank=None; result=None; width=(float(ref.plant.dt)/2. if phase_halfwidth is None
                                           else float(phase_halfwidth)) if code==3 else 0.
            if checkpoint_after_onset:
                # The event starts after the shared observation at tau. Reuse
                # its posterior and create the candidate with an empty
                # observation update at tau; only its post-observation torque
                # impulse is installed before processing tau+1.
                _append_dummy_input(ref,code,site,onset,.1 if code==3 else 1.,anchor_a)
                bank=StreamingTimedInputBank(((code,site),),prior_mean,prior_var,
                    phase_halfwidths=[width],window=len(raw)+1,phase_nodes=33)
                n=len(ref.filter.mean)
                empty_H=np.zeros((0,n)); empty_B=np.zeros((n,1)); empty_D=np.zeros((0,1))
                empty_S=np.zeros((0,0)); empty_gain=np.zeros((n,0))
                impulse_row={"index":onset}
                if code==3 and width>0.:
                    if ref._batch_lin is None or "B_torque" not in ref._batch_lin:
                        raise RuntimeError("post-onset checkpoint lacks the outgoing torque impulse map")
                    impulse_row["B_torque_out"]=ref._batch_lin["B_torque"]
                _,_,birth_impulse=_candidate_templates(ref,code,site,impulse_row,onset,width)
                result=bank.step(onset,None,empty_H,np.empty(0),empty_S,empty_gain,
                    empty_B,empty_D,ref.filter.mean,ref.filter.covariance,
                    birth_impulses=birth_impulse,new_observation_templates=empty_D)
                _retain_onset(bank,onset)
            for t in range(cpindex+1,len(raw)):
                events,readout=_normalise_controls(controls,t)
                _apply_controls_before_step(ref,events,t)
                row=ref.step(raw[t],current_readout=readout)
                if t<onset:
                    outgoing=ref._batch_lin
                    continue
                live,H,innovation,S,gain=_row_update(row)
                B,D,impulse=_candidate_templates(ref,code,site,row,onset,width)
                if bank is None:
                    bank=StreamingTimedInputBank(((code,site),),prior_mean,prior_var,
                        phase_halfwidths=[width],window=len(raw)+1,phase_nodes=33)
                    F_in=None
                    B_in=np.zeros_like(B)
                    d_new=np.zeros_like(D)
                else:
                    F_in=np.asarray(row["F"],float)
                    B_in=B.copy()
                    d_new=np.zeros_like(D)
                result=bank.step(t,F_in,H,innovation,S,gain,B_in,D[live],
                    ref.filter.mean,ref.filter.covariance,birth_impulses=impulse,
                    new_observation_templates=d_new[live])
                _retain_onset(bank,onset)
                idx=result.labels.index((code,site,onset))
                if t==onset and not checkpoint_after_onset:
                    _append_dummy_input(ref,code,site,onset,.1 if code==3 else 1.,anchor_a)
                    if code==3 and anchor_b and width>0.:
                        ref.plant.set_state(ref.plant.state()+impulse[:ref.np,0]*anchor_b)
                        ref._refresh_tangent()
                    _append_zero_bank_coordinate(bank)
            if result is None or bank is None or ref.index!=len(raw)-1:
                raise RuntimeError("candidate replay did not reach its causal endpoint")
            idx=result.labels.index((code,site,onset))
            # Gaussian coordinates are affine around the forced native anchor;
            # TimedInputBank integrates the absolute (a, a*phi) coefficients.
            # Its state posterior already includes both coefficient moments.
            state_mean,state_cov=result.posterior_state(idx)
            dummy=ref.n-1
            keep=np.delete(np.arange(ref.n),dummy)
            variance=float(result.amplitude_variances[idx])
            amplitude=float(result.amplitude_means[idx])
            delta_a=abs(amplitude-anchor_a)/np.sqrt(max(variance,1e-300))
            phase_variance=float(result._coefficient_covariances[idx,1,1])
            if width>0.:
                delta_b=abs(float(result.phase_means[idx])-anchor_b)/np.sqrt(
                    max(phase_variance,1e-300))
                stopping_metric=max(delta_a,delta_b)
            else:
                # On-grid births and load changes have no phase coordinate.
                delta_b=0.
                stopping_metric=delta_a
            converged=stopping_metric<=posterior_scaled_tolerance
            cross=result.final_sensitivities[:,idx]*variance
            mean_aug=np.r_[state_mean[keep],amplitude]
            covariance_aug=np.block([[state_cov[np.ix_(keep,keep)],cross[keep,None]],
                                     [cross[None,keep],np.array([[variance]])]])
            final=dict(mean_aug=mean_aug,covariance_aug=covariance_aug,
                log_evidence_increment=float(ref.filter.log_evidence-checkpoint["log_evidence"]
                                             +result.log_bayes_factors[idx]),
                amplitude=amplitude,time_coefficient=float(result.phase_means[idx]),
                diagnostics={"iteration":iteration+1,"native_amplitude_anchor":anchor_a,
                    "native_time_coefficient_anchor":anchor_b,
                    "phase_halfwidth":width,
                    "posterior_scaled_amplitude_shift":float(delta_a),
                    "posterior_scaled_time_shift":float(delta_b),
                    "stopping_metric":float(stopping_metric),
                    "converged":bool(converged),
                    "log_bayes_factor":float(result.log_bayes_factors[idx]),
                    "reports_replayed":len(raw)-cpindex-1,
                    "target_label":(code,site,onset),"local_affine_reference":True})
            passes.append(copy.deepcopy(final["diagnostics"]))
            if converged:
                break
        final["diagnostics"]["passes"]=passes
        final["diagnostics"]["prior_mean_each_pass"]=float(prior_mean)
        final["diagnostics"]["prior_variance_each_pass"]=float(prior_var)
        final["diagnostics"]["posterior_scaled_tolerance"]=float(posterior_scaled_tolerance)
        final["diagnostics"]["iterations"]=len(passes)
        final["diagnostics"]["stopping_metric"]=passes[-1]["stopping_metric"]
        final["diagnostics"]["converged"]=passes[-1]["converged"]
        return final
    finally:
        tracker.restore(caller)
