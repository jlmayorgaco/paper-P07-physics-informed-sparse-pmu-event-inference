from contextlib import contextmanager
import copy

import numpy as np

from models.native_topology_end import compare_instant_end


class FakeParam:
    def __init__(self, values): self.v=np.asarray(values)


class FakeLineModel:
    idx = FakeParam(["LINE_A"])
    bus1 = FakeParam([2])
    bus2 = FakeParam([30])


class FakeSystem:
    Line = FakeLineModel()
    def __init__(self):
        self.dae=type("Dae",(),{})()
        self.dae.x=np.zeros(4); self.dae.y=np.zeros(2)


class FakePlant:
    def __init__(self, monitored=True):
        self.x=np.array([0.,0.]); self.line_open=True; self.fault_active=True
        self.readout_closed=None; self.system=FakeSystem(); self._last_linearization=None
        self._terminal_lines=np.array([0] if monitored else [8],dtype=int)
        self.discrete_memory={"limiter": [1.25], "relay": {"armed": True}}
    def snapshot(self):
        return {"x":self.x.copy(),"dae_x":self.system.dae.x.copy(),"dae_y":self.system.dae.y.copy(),
                "line_open":self.line_open,
                "fault_active":self.fault_active,"readout_closed":self.readout_closed,
                "discrete_memory":copy.deepcopy(self.discrete_memory)}
    def restore(self,s):
        self.x=s["x"].copy(); self.system.dae.x=s["dae_x"].copy(); self.system.dae.y=s["dae_y"].copy()
        self.line_open=s["line_open"]
        self.fault_active=s["fault_active"]; self.readout_closed=s["readout_closed"]
        self.discrete_memory=copy.deepcopy(s["discrete_memory"])
    def set_state(self,x):
        self.x=np.asarray(x,float).copy(); self.system.dae.x[:2]=self.x
    def _update_fg(self): pass
    def apply_electrical(self,code,site,active):
        if code==2: self.line_open=bool(active)
        elif code==1: self.fault_active=bool(active)
        else: raise ValueError
    @contextmanager
    def current_readout(self,site,*,closed):
        old=self.readout_closed; self.readout_closed=bool(closed)
        try: yield
        finally: self.readout_closed=old
    def observation_model(self):
        read_closed=(not self.line_open) if self.readout_closed is None else self.readout_closed
        H=np.array([[1.,.2],[.3,-.7],[2.,.5],[-.4,1.1]]) if read_closed else np.array(
            [[1.4,-.1],[-.3,.8],[4.,-1.2],[.6,.2]])
        return {"H":H}
    def state(self): return self.x.copy()


class FakeTracker:
    np=2
    def __init__(self,monitored=True):
        self.plant=FakePlant(monitored)
        self.filter=type("F",(),{})()
        self.filter.mean=np.array([.2,-.1,.3])
        self.filter.covariance=np.diag([1.,.5,.25])
        self.filter.log_evidence=-4.; self.filter.report_count=12
        self.index=12; self.inputs=[]; self.R=np.array([
            [.4,.1,0.,0.],[.1,.7,.2,0.],[0.,.2,.5,.05],[0.,0.,.05,.6]])
        self.extra={"queued":[]}; self._last_physical_output_map=np.eye(4)*2
    def snapshot(self):
        return {"native":self.plant.snapshot(),"mean":self.filter.mean.copy(),
                "cov":self.filter.covariance.copy(),"log_evidence":self.filter.log_evidence,
                "report_count":self.filter.report_count,"index":self.index,
                "extra":copy.deepcopy(self.extra)}
    def restore(self,s):
        self.plant.restore(s["native"]); self.filter=type("F",(),{})()
        self.filter.mean=s["mean"].copy(); self.filter.covariance=s["cov"].copy()
        self.filter.log_evidence=s["log_evidence"]; self.filter.report_count=s["report_count"]
        self.index=s["index"]; self.extra=copy.deepcopy(s["extra"])
    def _input_maps(self,lin): return None,np.zeros((4,0))
    def observation_input_map(self,lin):
        D=np.zeros((4,len(self.inputs)))
        for j,item in enumerate(self.inputs):
            if item['code']==4: D[0,j]=.25
        return D
    def _measurement_model(self,lin,D):
        h=lin["H"]; H=np.column_stack((h,np.zeros(4)))
        current_closed=self.plant.readout_closed is True or not self.plant.line_open
        offset=np.array([.1,-.2,.05,-.15]) if current_closed else np.array([-.3,.4,.1,.2])
        amp=self.filter.mean[-len(self.inputs):] if self.inputs else np.empty(0)
        return H,h@self.filter.mean[:2]+offset+D@amp


def _gaussian(y,mask,H,d,mean,cov,R):
    live=np.flatnonzero(mask); h=H[live]; r=R[np.ix_(live,live)]
    innovation=y[live]-h@mean-d[live]
    S=h@cov@h.T+r; K=cov@h.T@np.linalg.inv(S)
    post=mean+K@innovation; left=np.eye(len(mean))-K@h
    P=left@cov@left.T+K@r@K.T
    ll=-.5*(len(live)*np.log(2*np.pi)+np.linalg.slogdet(S)[1]+innovation@np.linalg.solve(S,innovation))
    return post,(P+P.T)*.5,ll


def _row(tracker):
    H=np.array([[.6,-.2,.1],[1.4,.2,0.],[3.2,-1.7,.5],[-.4,1.1,0.]])
    d=np.array([.15,-.07,.22,-.11]); mean=np.array([.4,-.2,.1])
    P=np.array([[.8,.2,.1],[.2,.5,-.05],[.1,-.05,.3]])
    y=np.array([.7,1000.,-.2,.4]); mask=np.array([True,False,True,True])
    _,_,ll=_gaussian(y,mask,H,d,mean,P,tracker.R)
    return {"index":12,"prior_mean":mean,"prior_cov":P,"Y":y,"mask":mask,
            "H":H,"d":d,"R":tracker.R,"log_evidence":float(ll)}


def _assert_tracker_restored(tracker,before):
    np.testing.assert_array_equal(tracker.plant.x,before["native"]["x"])
    assert tracker.plant.line_open==before["native"]["line_open"]
    assert tracker.plant.fault_active==before["native"]["fault_active"]
    assert tracker.plant.readout_closed==before["native"]["readout_closed"]
    np.testing.assert_array_equal(tracker.filter.mean,before["mean"])
    np.testing.assert_array_equal(tracker.filter.covariance,before["cov"])
    assert tracker.filter.report_count==before["report_count"]
    assert tracker.extra==before["extra"]
    np.testing.assert_array_equal(tracker._last_physical_output_map,np.eye(4)*2)


def test_unmonitored_line_readout_is_exact_null_branch():
    tracker=FakeTracker(monitored=False); before=tracker.snapshot(); row=_row(tracker)
    result=compare_instant_end(tracker,row,2,"LINE_A",readout_only=True)
    assert result["log_bayes_factor_closed_vs_open"]==0.
    assert result["log_evidence_closed"]==row["log_evidence"]
    np.testing.assert_array_equal(result["posterior_mean"],before["mean"])
    np.testing.assert_array_equal(result["posterior_covariance"],before["cov"])
    assert result["native_closed_state"] is None and result["closure_projection_deferred"]
    _assert_tracker_restored(tracker,before)


def test_fault_readout_only_is_exact_null_branch():
    tracker=FakeTracker(); before=tracker.snapshot(); row=_row(tracker)
    result=compare_instant_end(tracker,row,1,"BUS2",readout_only=True)
    assert result["log_bayes_factor_closed_vs_open"]==0.
    assert result["log_evidence_closed"]==row["log_evidence"]
    np.testing.assert_array_equal(result["posterior_mean"],before["mean"])
    _assert_tracker_restored(tracker,before)


def test_monitored_line_changes_only_its_two_current_rows():
    tracker=FakeTracker(monitored=True); before=tracker.snapshot(); row=_row(tracker)
    result=compare_instant_end(tracker,row,2,"LINE_A",readout_only=True)
    assert result['native_report_prior_snapshot']['line_open'] is True
    np.testing.assert_array_equal(result['native_report_prior_snapshot']['x'], row['prior_mean'][:2])
    h_new=np.array([[1.,.2,0.],[.3,-.7,0.],[2.,.5,0.],[-.4,1.1,0.]])
    offset=np.array([.1,-.2,.05,-.15])
    expected_H=row["H"].copy(); expected_d=row["d"].copy()
    changed=np.array([2,3]); expected_H[changed]=h_new[changed]
    expected_d[changed]=offset[changed]
    expected_mean,expected_cov,expected_ll=_gaussian(row["Y"],row["mask"],expected_H,
        expected_d,row["prior_mean"],row["prior_cov"],row["R"])
    np.testing.assert_array_equal(result["changed_observation_rows"],changed)
    np.testing.assert_allclose(result["posterior_mean"],expected_mean,rtol=1e-12,atol=1e-12)
    np.testing.assert_allclose(result["posterior_covariance"],expected_cov,rtol=1e-12,atol=1e-12)
    np.testing.assert_allclose(result["log_evidence_closed"],expected_ll,rtol=1e-12,atol=1e-12)
    assert result["native_closed_state"] is None
    _assert_tracker_restored(tracker,before)


def test_preobservation_close_uses_closed_algebraic_seed_but_preserves_prior():
    tracker=FakeTracker(); before=tracker.snapshot(); row=_row(tracker)
    seed={"x":np.array([9.,8.,7.,6.]),"y":np.array([1.,2.])}
    result=compare_instant_end(tracker,row,2,"LINE_A",readout_only=False,algebraic_seed=seed)
    np.testing.assert_array_equal(result["native_seed"]["y"],seed["y"])
    np.testing.assert_array_equal(result["native_seed"]["x"][:2],row["prior_mean"][:2])
    assert result["native_closed_prior_snapshot"]["line_open"] is False
    np.testing.assert_array_equal(result["native_closed_prior_snapshot"]["x"],row["prior_mean"][:2])
    assert result["native_closed_prior_snapshot"]["discrete_memory"] == tracker.plant.discrete_memory
    assert result["closure_projection_deferred"] is True
    _assert_tracker_restored(tracker,before)


def test_instant_end_with_active_load_needs_only_observation_map():
    tracker=FakeTracker(); tracker.inputs=[dict(code=4,site=5)]
    before=tracker.snapshot(); row=_row(tracker)
    result=compare_instant_end(tracker,row,2,"LINE_A",readout_only=False)
    assert np.isfinite(result["log_bayes_factor_closed_vs_open"])
    assert result["native_closed_prior_snapshot"]["line_open"] is False
    _assert_tracker_restored(tracker,before)
    readout=compare_instant_end(tracker,row,2,"LINE_A",readout_only=True)
    assert np.isfinite(readout["log_bayes_factor_closed_vs_open"])
    assert readout["readout_only"] is True
    _assert_tracker_restored(tracker,before)


def test_non_topology_code_is_rejected_without_mutation():
    tracker=FakeTracker(); before=tracker.snapshot()
    try: compare_instant_end(tracker,{},4,"BUS3")
    except ValueError: pass
    else: raise AssertionError("non-topology source accepted")
    _assert_tracker_restored(tracker,before)
