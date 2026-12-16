"""Off-panel tests. No labels or PMUs from the prospective plant-shift trial."""
import numpy as np
from cli import plant_audit as au
from cli import plant_shift as exp
from simulators import plant_shift as plant


def test_independent_parameter_groups_and_bounds():
    rng = np.random.default_rng(490)
    theta = plant.sample(rng)
    for arm in plant.SIZES:
        coeff,weights = plant.factors(arm,theta)
        assert len(coeff)==8
        for key,values in coeff.items():
            changed = arm=="joint" or (arm=="inertia" and key=="GENROU.M") or (
                arm=="control" and key!="GENROU.M")
            if changed:
                assert np.all((.1<=abs(np.array(values)-1))&(abs(np.array(values)-1)<=.2))
            else:
                assert values==[1.]*10
        assert abs(sum(weights)-1.)<1.e-14
        assert (weights[1]>0)==(arm in ("joint","load"))
    assert len(set(theta["mass"]))==10
    assert theta["mass"]!=theta["droop"]


def test_gate_radius_robustness_and_boundary_attainment():
    # Cover the plane and cone as the active constraint, including the residual floor.
    rng = np.random.default_rng(111)
    n,k,gamma = 175,500,4.58
    u = rng.normal(size=(n,k))
    u /= np.linalg.norm(u,axis=0)
    v = rng.normal(size=(n,k))
    v -= u*(u*v).sum(0)
    v /= np.linalg.norm(v,axis=0)
    r = rng.uniform(0.,35.,k)
    z = gamma*np.maximum(1.,r/np.sqrt(n-1))+rng.uniform(.1,12.,k)
    x = z*u+r*v
    score,margin = au.gate(x,u,gamma)
    assert np.all(score>gamma) and np.all(margin>0)
    direction = rng.normal(size=x.shape)
    direction /= np.linalg.norm(direction,axis=0)
    assert np.all(au.gate(x+direction*(.9999*margin),u,gamma)[0]>gamma)
    plane = np.isclose(margin,z-gamma)
    assert 0<plane.sum()<k
    b = gamma/np.sqrt(n-1)
    normal = np.where(plane,u,(u-b*v)/np.sqrt(1+b*b))
    np.testing.assert_allclose(au.gate(x-normal*margin,u,gamma)[0],gamma,atol=1.e-10)
    assert np.all(au.gate(x-normal*margin*1.0001,u,gamma)[0]<gamma)


def test_class_source_gap_and_unmatched():
    truth = [dict(code=2,source="LINE7-8",a=7,b=8,onset=30),
             dict(code=6,source="BUS36",pmu="PMU2",onset=120)]
    calls = [dict(code=2,onset=38,i=7,j=8,pmu=0),dict(code=6,onset=121,i=36,j=36,pmu=22),
             dict(code=5,onset=129,i=2,j=2,pmu=2)]
    arr,seq = au.match(dict(truth=truth),calls)
    assert seq==["exact","asset"]
    assert list(arr.sum(0))==[2,2,2,1,1]
    prev = exp.ref.score_one(truth,calls,0)
    assert prev["events"][0]["exact"] and not prev["events"][1]["exact"] and len(prev["extra"])==1


def test_block_resampling_uses_ratio_of_totals():
    a,b = dict(blocks=[[1,2,1,0],[2,2,2,0]]),dict(blocks=[[0,2,0,0],[1,2,3,1]])
    gain = exp.contrast(a,b,3)
    assert abs(gain["delta"]-4/7)<1.e-12
    assert gain["win"] and gain["extras"]==-1 and gain["lo"]>0
    assert not exp.contrast(b,a,3)["win"]
    assert not exp.contrast(a,a,3)["win"]


def test_previous_measurements_give_identical_frozen_predictions():
    exp.check()
    data = exp.s.array()[:8]
    old = exp.base.read(exp.s.PRED)["full"][:8]
    with exp.ref.threadpool_limits(limits=1,user_api="blas"):
        out = exp.read(data)
    assert out==[{k:r["calls"][k] for k in exp.ARMS} for r in old]


def test_recovery_decomposition_includes_the_cross_term():
    from cli.plant_recovery import separate
    origin = np.zeros(2)
    a = np.array([1.,0.])
    z = separate(3*a,2*a,2*a,4*a,a,a,origin,origin)
    assert z["recovery"]==2. and z["pulse"]==3. and z["total"]==1.
    assert z["isolated"]==0. and z["interaction"]==3. and z["cross_term"]==-12.
