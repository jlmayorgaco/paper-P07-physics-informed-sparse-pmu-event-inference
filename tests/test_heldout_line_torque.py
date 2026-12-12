import numpy as np

from models import heldout_line_torque as m
from models.relative_line_torque import RelativeReader


def random_reader():
    rng=np.random.default_rng(5)
    A=rng.normal(size=(32,32))
    return m.Reader(dict(torque=rng.normal(size=(2,2,3,3,m.LENGTH,32))*.01,
                         cov=A@A.T+np.eye(32),switch_threshold=1e6))


def test_absent_sample_values_never_change_decisions_and_returned_pmu_is_used():
    reader=random_reader()
    report=np.random.default_rng(7).normal(size=(560,8,5))
    report[:,:,4]=1.
    report[340:373,6,4]=0.
    original=reader.read(report)
    report[340:373,6,:4]=np.nan
    assert reader.read(report)==original
    report[400:425,6,2]+=300
    assert reader.read(report)["arms"]["references"]["score"]!=original["arms"]["references"]["score"]


def test_missing_stream_uses_marginal_not_conditional_precision():
    reader=random_reader()
    active=np.ones(32,dtype=bool)
    active[24:28]=False
    dual,energy=reader.terms(0,active)
    mean=reader.banks[0,0,20,active]
    cov=reader.model["cov"][np.ix_(active,active)]
    np.testing.assert_allclose(dual[0,20],np.linalg.solve(cov,mean))
    np.testing.assert_allclose(energy[0,20],mean@np.linalg.solve(cov,mean))


def test_forecast_uses_only_prefix_even_when_later_measurements_are_changed():
    rng=np.random.default_rng(4)
    dims=(m.REC,32)
    model=dict(bg=rng.normal(size=(3,*dims)),phys_bg=rng.normal(size=(4,3,*dims)),
               jumps=rng.normal(size=(4,32)),switch_threshold=-1.)
    y=rng.normal(size=(720,32))
    mask=np.ones_like(y,dtype=bool)
    expected,state=m.backgrounds(model,y,mask)
    y[m.START:]+=1e4
    mask[m.START:,24:28]=False
    actual,new_state=m.backgrounds(model,y,mask)
    np.testing.assert_array_equal(expected,actual)
    assert state==new_state


def test_common_rotation_is_uninformative_for_each_actual_reporting_subset():
    reader=RelativeReader(random_reader().model)
    rng=np.random.default_rng(6)
    y=rng.normal(size=(m.STOP-m.START,32))
    mask=np.ones_like(y,dtype=bool)
    mask[33:71,24:28]=False
    rotation=np.tile([0.,1.,0.,180./np.pi],8)/m.CHANNEL_SCALE
    changed=y+rng.normal(size=(len(y),1))*rotation
    a,b=reader.scores(y,mask,1),reader.scores(changed,mask,1)
    assert (a["onset"],a["bus"])==(b["onset"],b["bus"])
    np.testing.assert_allclose([a["score"],a["detection"]],[b["score"],b["detection"]],atol=1e-10)
