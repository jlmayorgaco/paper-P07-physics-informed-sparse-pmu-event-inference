import numpy as np

from models.native_mode_proposals import NativeModeProposer


def _synthetic_bank(proposer_runtime):
    codes=np.array([1,2,4,1,2,4])
    sites=np.array(["BUS35","LINE_A","LOAD_A"]*2)
    pre,post=proposer_runtime.PRE,proposer_runtime.POST
    window=proposer_runtime.WINDOW
    templates=np.zeros((6,window,8,4))
    for offset in range(2):
        for family,pmu in ((1,0),(2,1),(4,2)):
            raw=np.zeros((window,8,4))
            # A clear, localized voltage-magnitude step survives quadratic
            # detrending and crosses the lightweight discontinuity pretest.
            raw[pre:,pmu,0]=30.
            row=offset*3+({1:0,2:1,4:2}[family])
            templates[row]=np.einsum("ij,jpc->ipc",proposer_runtime.PROJECT,raw)
    return codes,sites,templates


def _reports(runtime, T=11):
    raw=np.zeros((T,8,5),float)
    raw[:,:,4]=1.
    return raw


def _add_step(raw, pmu, runtime, value=30., start=7):
    out=raw.copy()
    out[start:,pmu,0]=value*runtime.SCALE[0]
    return out


def _proposer(**kwargs):
    base=NativeModeProposer(**kwargs)
    base.codes,base.sites,base.templates=_synthetic_bank(base.runtime)
    base.bank_per_offset=3
    return base


def test_causal_proposals_include_best_fault_and_line_but_never_load():
    proposer=_proposer(terminal_branches={})
    raw=_reports(proposer.runtime)
    raw=_add_step(raw,0,proposer.runtime,35.)
    raw=_add_step(raw,1,proposer.runtime,34.)
    assert proposer.update(raw[:10])==[]
    proposals=proposer.update(raw)
    assert {p["code"] for p in proposals}=={1,2}
    assert all(p["proposed_at"]==10 for p in proposals)
    assert all(p["onset"]==7 for p in proposals)
    assert all(p["code"]!=4 for p in proposals)
    assert all({"code","site","onset","closing","proposed_at"} <= set(p)
               for p in proposals)
    assert proposer.active=={}


def test_accept_and_reject_are_explicit_and_reject_does_not_gate_future_candidates():
    proposer=_proposer(terminal_branches={})
    raw=_add_step(_reports(proposer.runtime),0,proposer.runtime,35.)
    proposal=proposer.update(raw)[0]
    before_cursor=proposer.cursor
    before_transition=proposer.last_transition
    proposer.reject(proposal)
    assert proposer.active=={}
    assert proposer.cursor==before_cursor
    assert proposer.last_transition==before_transition
    proposer.accept(proposal)
    assert (1,"BUS35") in proposer.active
    assert proposer.last_transition==proposal["onset"]

    # A later, distinct line change remains proposable after the accepted
    # branch's spacing gate has elapsed.
    extended=np.concatenate((raw,np.zeros((5,8,5))),axis=0)
    extended[11:,:,4]=1.
    extended=_add_step(extended,1,proposer.runtime,45.,start=11)
    future=proposer.update(extended)
    assert any(p["code"]==2 and p["site"]=="LINE_A" for p in future)


def test_closure_requires_matching_active_key_and_only_accept_removes_it():
    proposer=_proposer(terminal_branches={})
    raw=_reports(proposer.runtime)
    raw=_add_step(raw,1,proposer.runtime,-35.)
    assert proposer.update(raw)==[]  # no inactive line may be proposed as a close

    active=_proposer(terminal_branches={})
    active.accept({"code":2,"site":"LINE_A","onset":0,"closing":False})
    closing=active.update(raw)
    line=[p for p in closing if p["code"]==2]
    assert line and line[0]["closing"] and line[0]["site"]=="LINE_A"
    active.reject(line[0])
    assert (2,"LINE_A") in active.active
    active2=_proposer(terminal_branches={})
    active2.accept({"code":2,"site":"LINE_A","onset":0,"closing":False})
    line2=[p for p in active2.update(raw) if p["code"]==2 and p["closing"]]
    active2.accept(line2[0])
    assert (2,"LINE_A") not in active2.active


def test_monitored_branch_breaker_remains_a_line_proposal():
    proposer=_proposer(terminal_branches={"LINE_A":np.array([0])})
    raw=_reports(proposer.runtime)
    raw[:7,0,2]=100.
    raw[7:,0,2]=0.
    raw[7:,2,0]=.02
    proposals=proposer.update(raw)
    line=[p for p in proposals if p["code"]==2]
    assert line
    assert line[0]["site"]=="LINE_A"
    assert line[0]["proposal_kind"]=="monitored_branch_breaker"


def test_native_active_end_is_emitted_before_energy_and_template_screen(monkeypatch):
    proposer=_proposer(terminal_branches={},native_end_proposals=True,
                       profile_gain_threshold=1e12,matched_fraction_threshold=2.)
    proposer.accept({"code":1,"site":"BUS35","onset":0,"closing":False})
    before={k:(v["onset"],v["baseline_current"].copy()) for k,v in proposer.active.items()}
    before_transition=proposer.last_transition
    raw=_add_step(_reports(proposer.runtime),0,proposer.runtime,value=6.,start=7)
    segment=raw[-proposer.window:]
    assert proposer._pretest(segment)
    # This discontinuity passes the real raw pretest, while the residual
    # energy is deliberately zero to exercise the earlier native-end path.
    monkeypatch.setattr(proposer.runtime,"coordinates",
                        lambda value: np.zeros((len(value),8,4),dtype=float))
    monkeypatch.setattr(proposer,"_catalog",
                        lambda mask: (_ for _ in ()).throw(AssertionError("template bank reached")))
    proposals=proposer.update(raw)
    assert len(proposals)==1
    item=proposals[0]
    assert item["proposal_kind"]=="native_active_mode_end"
    assert item["code"]==1 and item["site"]=="BUS35"
    assert item["closing"] is True and item["onset"]==7 and item["proposed_at"]==10
    assert item["profile_gain"]==0. and item["matched_fraction"] is None
    assert "_baseline_current" in item
    assert set(proposer.active)==set(before)
    for key, (onset, current) in before.items():
        assert proposer.active[key]["onset"]==onset
        np.testing.assert_array_equal(proposer.active[key]["baseline_current"],current)
    assert proposer.last_transition==before_transition


def test_native_end_bypasses_profile_gain_and_matched_fraction_but_legacy_is_unchanged():
    seed=_proposer(terminal_branches={})
    raw=_add_step(_reports(seed.runtime),0,seed.runtime,value=35.,start=7)
    enabled=_proposer(terminal_branches={},native_end_proposals=True,
                      profile_gain_threshold=1e12,matched_fraction_threshold=2.)
    enabled.accept({"code":1,"site":"BUS35","onset":0,"closing":False})
    new=enabled.update(raw)
    assert [p["proposal_kind"] for p in new]==["native_active_mode_end"]
    assert new[0]["matched_fraction"] is None and new[0]["profile_gain"]==0.
    assert (1,"BUS35") in enabled.active  # proposals never mutate accepted modes

    legacy=_proposer(terminal_branches={},profile_gain_threshold=1e12,
                     matched_fraction_threshold=2.)
    legacy.accept({"code":1,"site":"BUS35","onset":0,"closing":False})
    assert legacy.update(raw)==[]
    assert legacy.native_end_proposals is False
    assert (1,"BUS35") in legacy.active
