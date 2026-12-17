"""Unit tests use only synthesized responses or the preceding (development) draw."""
import numpy as np
import pytest
from cli import trajectory_read as cli
from models import trajectory_rescue as path


@pytest.fixture(scope="module")
def reader():
    with cli.parent.threadpool_limits(1):
        yield cli.model()


def pulse(reader,j=39,t=301,d=51,amp=.091):
    a = np.zeros((720,8,5))
    a[:,:,4] = 1
    a[:,:,2] = reader.engine.reader.eq["current"][2]
    h = reader.step(a)
    a[t:t+90,:,3] = (h[:,:,j-30]-h[np.maximum(path.T-d,0),:,j-30])*amp/.1
    # The jump veto uses two reports beyond the fit. Do not insert a fictitious switch there.
    a[t+90:,:,3] = a[t+89,:,3]
    return a


def test_original_equilibrium_is_unchanged(reader):
    for i in range(5):
        np.testing.assert_allclose(np.diff(reader.steps[i,:82,:7],axis=0),
            reader.engine.reader.obs[i,1:82]*path.pr.ANGLE_UNIT,rtol=1.e-10,atol=1.e-12)


@pytest.mark.parametrize("j,d",[(30,25),(34,33),(35,62),(36,68),(39,51)])
def test_source_amplitude_and_duration(reader,j,d):
    a = pulse(reader,j,d=d)
    s,t,k,amp,dur = path.search(a,[],reader.step(a))[0]
    assert (t,k,dur)==(301,j,d)
    assert s<1.e-6 and abs(amp-.091)<1.e-10


def test_phase_ablation_and_mask(reader):
    a = pulse(reader)
    h = reader.step(a)
    one = path.search(a,[],h,False)
    a[:,7,3] += 80*np.sin(np.arange(len(a)))
    assert path.search(a,[],h,False)==one
    a[301:352,7,:] = 0
    calls = [dict(code=5,onset=301,pmu=39,i=39,j=39)]
    got = path.augment(calls,path.search(a,calls,h))
    assert got==[dict(code=6,onset=301,pmu=39,i=39,j=39)]
    assert calls[0]["code"]==5
    a[301:352,7,:4] = np.nan
    assert path.augment(calls,path.search(a,calls,h))==got
    a[:,3:,4] = 0
    assert path.search(a,[],h)==[]


def test_no_double_count_or_quiet_fit(reader):
    a = pulse(reader)
    h = reader.step(a)
    existing = [dict(code=3,onset=302,pmu=0,i=39,j=39)]
    assert path.augment(existing,path.search(a,existing,h))==existing
    a[:,:,3] = 7
    assert path.search(a,[],h)==[]
    assert reader.read(a)==[]
    with pytest.raises(ValueError):
        reader.read(a[:719])


def test_no_forced_weak_or_out_of_range_fit():
    p = [(.126,100,39,.09,53),(.02,200,36,.039,54),(.02,300,35,.21,67)]
    assert path.augment([],p)==[]
