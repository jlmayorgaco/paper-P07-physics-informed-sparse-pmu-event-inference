"""The follow-up changes only catalogue conditioning, timing gates and preservation of an admitted site."""
import numpy as np
from cli import edge_transfer as trial
from models import conditioned_endpoints as model
from models import torque_endpoints as ep


def test_banks_and_independence_of_scope():
    prior = trial.study.OUT
    assert prior==trial.INITIAL
    with trial.scope(),trial.study.motion_read.parent.threadpool_limits(1):
        assert trial.study.OUT==trial.OUT
        lock = trial.base.read(trial.LOCK)
        assert lock["exclusion"]["held"]=="LINE1-2"
        assert all("LINE1-2" not in item["lines"] for item in lock["exclusion"]["archives"].values())
        reader = trial.model()
        engine = reader.joint.previous.engine.reader
        old = trial.study.motion_read.model().previous.engine.reader.old
        ref = ep.expand(old,trial.ROOT/"reproducibility/iekf/grid.json")
        np.testing.assert_allclose(reader.curves[2],ref["step"],rtol=1.e-8,atol=1.e-8)
        for bank in reader.curves:
            np.testing.assert_array_equal(bank[:len(old["step"])],old["step"])
        which, = np.flatnonzero((reader.keys==[2,1,2]).all(1))
        assert which>=len(old["step"])
        assert np.linalg.norm(reader.curves[0,which]-reader.curves[-1,which])>0
        for k,current in enumerate(engine.eq["current"]):
            a = np.zeros((720,8,5))
            a[:,:,4] = 1
            a[:,:,2] = current
            np.testing.assert_allclose(model.operating(a,engine.eq,reader.curves),reader.curves[k],
                                       atol=1.e-7)
    assert trial.study.OUT==prior


def test_consistency_checks():
    amp = np.full((74,44,10),.10)
    a,b = np.zeros_like(amp),np.zeros_like(amp)
    a[14,15,9] = b[14,15,9] = 13
    assert model.estimate((a,amp),(b,amp),50,None)[1]["reason"]=="score"
    b[14,15,9] = 21
    p,info = model.estimate((a,amp),(b,amp),50,None)
    assert p["i"]==39 and info["reason"]=="accepted" and abs(p["onset"]-86)<=8
    b[14,15,9],b[40,15,9] = 0,21
    assert model.estimate((a,amp),(b,amp),50,None)[1]["reason"]=="unstable"


def test_previously_admitted_site_is_preserved():
    amp = np.full((74,44,10),.10)
    a = np.zeros_like(amp)
    a[17,16,5],a[17,16,6] = 20.,19.8
    original = dict(code=3,onset=90,i=36,j=36,pmu=0)
    p,_ = model.estimate((a,amp),(a,amp),50,original)
    assert p["i"]==p["j"]==36 and abs(p["onset"]-90)<=4 and p["end"]>p["onset"]
    assert model.estimate((a,amp),(a,amp),50,dict(original,onset=1))[0] is None
