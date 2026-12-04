import copy
import json
from types import SimpleNamespace

import numpy as np

from models.native_candidate_projection import (
    _affine_centered_prediction, _append_dummy_input, _candidate_templates,
    refine_candidate)


def test_affine_centering_is_independent_of_native_a_and_phase_anchor():
    H=np.array([[1.,2.,-.5],[.3,-1.,4.]])
    y0=np.array([.4,-.2]); mnull=np.array([.1,.2,-.3])
    anchor0=np.array([0.,0.,0.])
    expected=y0+H@mnull
    for a,b in ((.2,-.01),(.9,.03),(1.7,-.025)):
        refmean=anchor0+np.array([a,b,.4*a])
        # A native reference response at (a,b) is removed by the affine
        # intercept; adding it back in the tangent intercept recovers the
        # same Gaussian null prediction for every native anchor.
        yref=y0+H@refmean
        actual=_affine_centered_prediction(yref,H,mnull,refmean)
        assert np.allclose(actual,expected,atol=2e-15,rtol=2e-15)


class _Filter:
    def __init__(self,mean,cov):
        self.mean=np.asarray(mean,float)
        self.covariance=np.asarray(cov,float)
        self.log_evidence=0.
        self.report_count=0


class _Plant:
    def __init__(self):
        self.dt=.1
        self.load_buses=np.array([10])
        self.system=SimpleNamespace(GENROU=SimpleNamespace(bus=SimpleNamespace(v=np.array([1]))))
        self.x=np.array([0.])
    def state(self): return self.x.copy()
    def set_state(self,x): self.x=np.asarray(x,float).copy()


class _FakeCaller:
    def __init__(self): self.state={"sentinel":np.array([4.,5.])}
    def snapshot(self): return copy.deepcopy(self.state)
    def restore(self,snapshot): self.state=copy.deepcopy(snapshot)


class _FakeReference:
    def __init__(self):
        self.plant=_Plant(); self.np=1; self.nn=0; self.n=1
        self.filter=_Filter(np.array([0.]),np.array([[.2]]))
        self.index=0; self.inputs=[]; self.input_anchor_overrides={}
        self._native_amp_anchor=np.zeros(0); self.Q=np.array([[1e-5]])
        self._batch_lin={"B_torque":np.array([[.2]]),"Gamma_load":np.array([[.1]])}
        self.flush_calls=0
        self.refresh_calls=0
    def flush(self): self.flush_calls+=1
    def restore(self, checkpoint):
        self.index=int(checkpoint["index"])
        self.filter.mean=np.asarray(checkpoint.get("mean",[0.]),float).copy()
        self.filter.covariance=np.asarray(checkpoint.get("covariance",[[.2]]),float).copy()
        self.filter.log_evidence=float(checkpoint.get("log_evidence",0.))
        self.filter.report_count=int(checkpoint.get("report_count",0))
        self.inputs=copy.deepcopy(checkpoint.get("inputs",[]))
        self.n=len(self.filter.mean)
        self._native_amp_anchor=np.asarray(checkpoint.get("native_amp_anchor",[]),float).copy()
        self.input_anchor_overrides=copy.deepcopy(checkpoint.get("input_anchor_overrides",{}))
        self._batch_lin={"B_torque":np.array([[.2]]),"Gamma_load":np.array([[.1]])}
    def _refresh_tangent(self):
        self.refresh_calls+=1
        self._batch_lin={"B_torque":np.array([[.2]]),"Gamma_load":np.array([[.1]])}
    def _sync_native_input(self): pass
    def step(self,report,*,current_readout=None):
        self.index+=1
        if self.index>0:
            self.filter.mean[0]=.9*self.filter.mean[0]+.01
        H=np.zeros((32,len(self.filter.mean))); H[0,0]=1.
        if len(self.filter.mean)>1: H[0,-1]=.2
        innovation=np.zeros(32); innovation[0]=float(report[0,0])
        S=np.eye(32)*.5
        prior=self.filter.covariance.copy()
        gain=prior@H.T@np.linalg.inv(S)
        self.filter.mean+=gain@innovation
        self.filter.covariance=prior-gain@H@prior
        self.filter.log_evidence-=.5*float(innovation@np.linalg.solve(S,innovation))
        self.filter.report_count+=1
        self._batch_lin={"B_torque":np.array([[.2]]),"Gamma_load":np.array([[.1]])}
        return {"index":self.index,"F":np.eye(len(self.filter.mean)),"H":H,
            "innovation":innovation,"innovation_covariance":S,"mask":np.ones(32,bool),
            "prior_cov":prior,"D_load_current":np.zeros((32,1)),
            "Gamma_in":np.array([[.2]]),"Gamma_load_in":np.array([[.1]]),
            "B_torque_out":np.array([[.2]])}


def test_persistent_template_uses_gamma_in_and_birth_kick_uses_torque_out():
    ref=_FakeReference()
    onset={"index":5,"Gamma_in":np.array([[9.]]),
           "Gamma_load_in":np.array([[8.]]),"B_torque_out":np.array([[.2]]),
           "D_load_current":np.ones((32,1))}
    b,d,kick=_candidate_templates(ref,3,1,onset,5,.05)
    assert np.allclose(b,0.)
    assert np.allclose(d,0.)
    assert np.allclose(kick,.02)
    later={**onset,"index":6}
    b,d,kick=_candidate_templates(ref,3,1,later,5,.05)
    assert np.allclose(b,.9)
    assert np.allclose(kick,0.)
    b,d,kick=_candidate_templates(ref,4,10,onset,5,.05)
    assert np.allclose(b,0.) and np.allclose(d,0.) and np.allclose(kick,0.)
    b,d,kick=_candidate_templates(ref,4,10,later,5,0.)
    assert np.allclose(b,8.)
    assert np.allclose(d,1.)


def test_refinement_keeps_fixed_prior_and_restores_caller(monkeypatch):
    caller=_FakeCaller()
    cp={"index":0,"log_evidence":0.,"inputs":[],"native_amp_anchor":np.zeros(0)}
    monkeypatch.setattr("models.native_candidate_projection._new_reference",
                        lambda tracker,checkpoint,anchor:_FakeReference())
    raw=np.zeros((4,8,5)); raw[1:,0,0]=[.1,.14,.15]
    out=refine_candidate(caller,cp,raw,(3,1,1),.8,.1,.75,
                         time_coefficient_anchor=.02,max_iterations=2,
                         phase_halfwidth=.05)
    assert caller.state["sentinel"].tolist()==[4.,5.]
    assert out["mean_aug"].shape==(2,)
    assert out["covariance_aug"].shape==(2,2)
    assert np.isfinite(out["log_evidence_increment"])
    assert np.isfinite(out["amplitude"]) and np.isfinite(out["time_coefficient"])
    assert out["diagnostics"]["prior_mean_each_pass"]==.8
    assert out["diagnostics"]["prior_variance_each_pass"]==.1
    assert len(out["diagnostics"]["passes"])==2
    assert out["diagnostics"]["passes"][0]["native_amplitude_anchor"]==.75
    assert out["diagnostics"]["passes"][1]["native_amplitude_anchor"]==out["amplitude"]


def test_refinement_uses_the_same_missing_pmu_mask_on_direct_input_templates(monkeypatch):
    class MissingPMUReference(_FakeReference):
        def step(self, report, *, current_readout=None):
            row = super().step(report, current_readout=current_readout)
            row['mask'] = np.repeat(np.asarray(report)[:, 4] > .5, 4)
            live = np.flatnonzero(row['mask'])
            row['innovation'] = row['innovation'][live]
            row['innovation_covariance'] = row['innovation_covariance'][np.ix_(live, live)]
            return row

    caller = _FakeCaller()
    cp = {'index': 0, 'log_evidence': 0., 'inputs': [], 'native_amp_anchor': np.zeros(0)}
    monkeypatch.setattr('models.native_candidate_projection._new_reference',
                        lambda *_args: MissingPMUReference())
    raw = np.zeros((4, 8, 5))
    raw[:, :, 4] = 1.
    raw[:, 3, 4] = 0.
    raw[1:, 0, 0] = [.1, .14, .15]
    out = refine_candidate(caller, cp, raw, (3, 1, 1), .8, .1, .75,
                           max_iterations=2, phase_halfwidth=0.)
    assert out['mean_aug'].shape == (2,)
    assert np.isfinite(out['log_evidence_increment'])
    assert caller.state['sentinel'].tolist() == [4., 5.]
    json.dumps(out["diagnostics"],allow_nan=False)


def test_zero_phase_is_exact_on_grid_projection(monkeypatch):
    caller=_FakeCaller()
    cp={"index":0,"log_evidence":0.,"inputs":[],"native_amp_anchor":np.zeros(0)}
    monkeypatch.setattr("models.native_candidate_projection._new_reference",
                        lambda tracker,checkpoint,anchor:_FakeReference())
    raw=np.zeros((4,8,5)); raw[1:,0,0]=[.1,.14,.15]
    out=refine_candidate(caller,cp,raw,(3,1,1),.8,.1,.75,
                         time_coefficient_anchor=0.,max_iterations=1,
                         phase_halfwidth=0.)
    assert out["time_coefficient"]==0.
    assert out["diagnostics"]["phase_halfwidth"]==0.
    assert out["diagnostics"]["prior_mean_each_pass"]==.8


def test_linear_projection_converges_after_one_anchor_pass_with_same_moments(monkeypatch):
    caller=_FakeCaller()
    cp={"index":0,"log_evidence":0.,"inputs":[],"native_amp_anchor":np.zeros(0)}
    refs=[]
    def make_ref(*_args):
        ref=_FakeReference(); refs.append(ref); return ref
    monkeypatch.setattr("models.native_candidate_projection._new_reference",make_ref)
    raw=np.zeros((4,8,5)); raw[1:,0,0]=[.1,.14,.15]
    args=(caller,cp,raw,(3,1,1),.8,.1)
    first=refine_candidate(*args,amplitude_anchor=.75,max_iterations=1,
                           phase_halfwidth=0.,posterior_scaled_tolerance=0.)
    # Starting at the fixed point makes the posterior-scaled anchor shift zero.
    converged=refine_candidate(*args,amplitude_anchor=first["amplitude"],
        max_iterations=2,phase_halfwidth=0.,posterior_scaled_tolerance=1e-2)
    # A deliberately zero tolerance forces the original two-pass path from .75.
    two_pass=refine_candidate(*args,amplitude_anchor=.75,max_iterations=2,
        phase_halfwidth=0.,posterior_scaled_tolerance=0.)
    assert converged["diagnostics"]["iterations"]==1
    assert converged["diagnostics"]["stopping_metric"]<=1e-2
    assert two_pass["diagnostics"]["iterations"]==2
    np.testing.assert_allclose(converged["mean_aug"],two_pass["mean_aug"],rtol=1e-12,atol=1e-12)
    np.testing.assert_allclose(converged["covariance_aug"],two_pass["covariance_aug"],rtol=1e-12,atol=1e-12)
    np.testing.assert_allclose(converged["log_evidence_increment"],
                               two_pass["log_evidence_increment"],rtol=1e-12,atol=1e-12)
    assert all(ref.flush_calls==0 for ref in refs)


def test_nonconverged_initial_anchor_keeps_second_refinement_pass(monkeypatch):
    caller=_FakeCaller()
    cp={"index":0,"log_evidence":0.,"inputs":[],"native_amp_anchor":np.zeros(0)}
    monkeypatch.setattr("models.native_candidate_projection._new_reference",
                        lambda *_args:_FakeReference())
    raw=np.zeros((4,8,5)); raw[1:,0,0]=[.1,.14,.15]
    out=refine_candidate(caller,cp,raw,(3,1,1),.8,.1,.75,
                         max_iterations=2,phase_halfwidth=0.,
                         posterior_scaled_tolerance=1e-2)
    assert out["diagnostics"]["iterations"]==2
    assert out["diagnostics"]["passes"][0]["stopping_metric"]>1e-2
    assert out["diagnostics"]["passes"][1]["converged"]


def test_post_onset_checkpoint_reuses_shared_report_and_matches_pre_onset_replay(monkeypatch):
    caller=_FakeCaller()
    raw=np.zeros((5,8,5)); raw[1:,0,0]=[.1,.14,.15,.12]
    def checkpoint(ref,index):
        return {"index":index,"log_evidence":ref.filter.log_evidence,
            "report_count":ref.filter.report_count,"mean":ref.filter.mean.copy(),
            "covariance":ref.filter.covariance.copy(),"inputs":copy.deepcopy(ref.inputs),
            "native_amp_anchor":ref._native_amp_anchor.copy(),
            "input_anchor_overrides":copy.deepcopy(ref.input_anchor_overrides)}
    before_ref=_FakeReference(); cp_before=checkpoint(before_ref,0)
    shared_ref=_FakeReference(); shared_ref.restore(cp_before)
    shared_loglik_before=shared_ref.filter.log_evidence
    shared_ref.step(raw[1])
    shared_report_loglik=shared_ref.filter.log_evidence-shared_loglik_before
    cp_after=checkpoint(shared_ref,1)

    def factory(_tracker,cp,_anchor,*,refresh=True):
        ref=_FakeReference(); ref.restore(cp)
        ref._noise_anchor=np.empty(0)
        ref._native_amp_anchor=np.asarray(cp.get("native_amp_anchor",[]),float).copy()
        if refresh:
            ref._refresh_tangent()
        return ref
    monkeypatch.setattr("models.native_candidate_projection._new_reference",factory)
    pre=refine_candidate(caller,cp_before,raw,(4,10,1),.8,.1,.75,
                         max_iterations=1,phase_halfwidth=0.)
    post=refine_candidate(caller,cp_after,raw,(4,10,1),.8,.1,.75,
        max_iterations=1,phase_halfwidth=0.,checkpoint_after_onset=True)
    np.testing.assert_allclose(pre["mean_aug"],post["mean_aug"],rtol=1e-11,atol=1e-11)
    np.testing.assert_allclose(pre["covariance_aug"],post["covariance_aug"],rtol=1e-11,atol=1e-11)
    np.testing.assert_allclose(pre["log_evidence_increment"]-shared_report_loglik,
                               post["log_evidence_increment"],rtol=1e-11,atol=1e-11)
    assert post["diagnostics"]["reports_replayed"]==len(raw)-2
    assert caller.state["sentinel"].tolist()==[4.,5.]


def test_post_onset_checkpoint_rejects_misaligned_index(monkeypatch):
    caller=_FakeCaller()
    monkeypatch.setattr("models.native_candidate_projection._new_reference",
                        lambda *_args,**_kwargs:_FakeReference())
    raw=np.zeros((4,8,5))
    try:
        refine_candidate(caller,{"index":0,"log_evidence":0.,"inputs":[],
            "native_amp_anchor":np.zeros(0)},raw,(4,10,1),.8,.1,.75,
            checkpoint_after_onset=True,phase_halfwidth=0.)
    except ValueError as exc:
        assert "post-onset checkpoint" in str(exc)
    else:
        raise AssertionError("post-onset mode must require checkpoint.index == onset")


def test_post_onset_checkpoint_carries_subreport_torque_birth_impulse(monkeypatch):
    caller=_FakeCaller()
    raw=np.zeros((5,8,5)); raw[1:,0,0]=[.10,.14,.15,.12]
    def checkpoint(ref,index):
        return {"index":index,"log_evidence":ref.filter.log_evidence,
            "report_count":ref.filter.report_count,"mean":ref.filter.mean.copy(),
            "covariance":ref.filter.covariance.copy(),"inputs":copy.deepcopy(ref.inputs),
            "native_amp_anchor":ref._native_amp_anchor.copy(),
            "input_anchor_overrides":copy.deepcopy(ref.input_anchor_overrides)}
    before_ref=_FakeReference(); cp_before=checkpoint(before_ref,0)
    shared_ref=_FakeReference(); shared_ref.restore(cp_before)
    shared_loglik_before=shared_ref.filter.log_evidence
    shared_ref.step(raw[1])
    shared_report_loglik=shared_ref.filter.log_evidence-shared_loglik_before
    cp_after=checkpoint(shared_ref,1)
    def factory(_tracker,cp,_anchor,*,refresh=True):
        ref=_FakeReference(); ref.restore(cp); ref._noise_anchor=np.empty(0)
        ref._native_amp_anchor=np.asarray(cp.get("native_amp_anchor",[]),float).copy()
        if refresh: ref._refresh_tangent()
        return ref
    monkeypatch.setattr("models.native_candidate_projection._new_reference",factory)
    kwargs=dict(prior_mean=.8,prior_var=.1,amplitude_anchor=.75,
        time_coefficient_anchor=.015,max_iterations=1,phase_halfwidth=.05)
    pre=refine_candidate(caller,cp_before,raw,(3,1,1),**kwargs)
    post=refine_candidate(caller,cp_after,raw,(3,1,1),
        checkpoint_after_onset=True,**kwargs)
    np.testing.assert_allclose(pre["mean_aug"],post["mean_aug"],rtol=1e-10,atol=1e-10)
    np.testing.assert_allclose(pre["covariance_aug"],post["covariance_aug"],rtol=1e-10,atol=1e-10)
    np.testing.assert_allclose(pre["log_evidence_increment"]-shared_report_loglik,
        post["log_evidence_increment"],rtol=1e-10,atol=1e-10)
