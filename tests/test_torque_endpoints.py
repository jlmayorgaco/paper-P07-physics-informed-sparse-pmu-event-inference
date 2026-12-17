"""Direct checks of the two-time loss, AC dictionary and masked conditional estimates."""
import numpy as np
import pytest
from cli import edge_read
from models import torque_endpoints as ep


def test_exact_rectangular_action_including_corners():
    rng = np.random.default_rng(8901)
    # Compare against independently enumerating ALL admissible time pairs.
    w = rng.exponential(size=(len(ep.START),len(ep.D),3))
    w /= w.sum()
    i,d,j,q = ep.best(w)
    brute = np.zeros_like(w)
    for t,begin in enumerate(ep.START):
        for k,end in enumerate(ep.STOP[t]):
            ok = (np.abs(ep.START[:,None]-begin)<=8)&(np.abs(ep.STOP-end)<=8)
            brute[t,k] = w[ok].sum(0)
    assert (i,d,j)==np.unravel_index(brute.argmax(),brute.shape)
    assert q==pytest.approx(brute.max(),abs=1.e-12)
    w[:] = 0
    w[0,0,0] = .51
    w[-1,-1,0] = .49
    assert ep.best(w)[:3]==(0,0,0)
    assert ep.best(w)[3]==pytest.approx(.51)


def test_correlated_endpoints_are_not_independent_marginals():
    # Two valid input times with the same end. Both fit the square centered between them.
    w = np.zeros((74,44,10))
    w[0,20,7],w[16,4,7],w[55,3,8] = .31,.30,.39
    i,d,j,q = ep.best(w)
    assert i==8 and j==7 and q==pytest.approx(.61)
    assert abs(ep.STOP[i,d]-ep.STOP[0,20])<=8


def test_rejections_are_not_alarms():
    z = np.zeros((74,44,10))
    amp = np.full_like(z,.1)
    assert ep.decide(z,amp,(z,amp),70)[1]["reason"]=="score"
    z[0,0,9] = 17.
    assert ep.decide(z,amp,(-z,amp),70)[1]["reason"]=="inconsistent"
    call,info = ep.decide(z,amp,(z,amp),70)
    # Finite off-peak scores carry positive weight. At a corner the optimal
    # tolerance rectangle can move inward while still covering the mode.
    assert (call["code"],call["i"],call["j"],call["pmu"])==(3,39,39,0)
    assert abs(call["onset"]-92)<=8 and abs(call["end"]-117)<=8
    w = ep.weights(z,amp)
    i = call["onset"]-70-ep.START[0]
    k = call["end"]-call["onset"]-ep.D[0]
    assert ep.best(w)[:3]==(i,k,9)
    assert info["site_mass"]<=info["support"]+1.e-10
    z[60,42,9] = 17.
    assert ep.decide(z,amp,(z,amp),70)[1]["reason"]=="support"


def test_new_line_is_derived_and_measured_bank_is_unchanged():
    with edge_read.parent.threadpool_limits(1):
        old = edge_read.before.model().previous.engine.reader.old
        bank = ep.expand(old,edge_read.OUT.parent/"iekf/grid.json")
    prev = {tuple(k) for k in old["step_keys"] if k[0]==2}
    all_lines = {tuple(k) for k in bank["step_keys"] if k[0]==2}
    assert len(prev)==8 and len(all_lines)==46
    assert (2,8,9) in all_lines-prev
    np.testing.assert_array_equal(bank["step"][:len(old["step"])],old["step"])
    assert np.isfinite(bank["step"]).all()
    for archive in edge_read.doc("protocol.json")["exclusion"]["archives"].values():
        assert "LINE8-9" not in archive["lines"]


def test_two_covariances_match_independent_solve():
    with edge_read.parent.threadpool_limits(1):
        model = edge_read.model()
        joint = model.joint
        mask = (True,False,True,True,True,True,False,True)
        keep = np.tile(mask,ep.motion.LENGTH)
        # Construct an exact finite pulse at an interpolated operating point.
        step = .6*joint.steps[1]+.4*joint.steps[2]
        t,d,j = 26,19,5
        s = (step[(ep.motion.TIME-ep.START[t]).clip(0)]-
             step[(ep.motion.TIME-ep.STOP[t,d]).clip(0)])[:,:,j].ravel()[keep]
        y = .86*s
        for scale,bank in ((1.,joint.bank(mask,True)),(.1,model.alt(mask))):
            cov = (scale*joint.K+joint.R)[np.ix_(keep,keep)]
            z,amp = bank.profile(y,(1,.4))
            v = s@np.linalg.solve(cov,s)
            assert amp[t,d,j]==pytest.approx(.086,rel=2.e-6)
            assert z[t,d,j]==pytest.approx(.86*np.sqrt(v),rel=2.e-6)
