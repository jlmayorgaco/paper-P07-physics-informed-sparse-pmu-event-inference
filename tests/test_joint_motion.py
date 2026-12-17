"""Checks without any data or labels from the new trial."""
import numpy as np
import pytest
from scipy.linalg import cho_solve
from cli import motion_read as cli
from models import joint_motion as m


@pytest.fixture(scope="module")
def reader():
    with cli.parent.threadpool_limits(1):
        yield cli.model()


def response(reader,point,mask,offset,d,j):
    i,w = point
    step = (1-w)*reader.steps[i]+w*reader.steps[i+1]
    a = step[(m.TIME-offset).clip(min=0),:,j]
    b = step[(m.TIME-offset-d).clip(min=0),:,j]
    return (a-b)[:,mask].reshape(-1)


@pytest.mark.parametrize("point,mask,t,d,j",[
    ((2,.37),(True,)*8,43,34,9),
    ((0,.84),(True,False,True,True,True,True,True,False),22,68,5),
    ((3,1.),(True,)*8,95,25,6)])
def test_fast_score_and_joint_normal_equations(reader,point,mask,t,d,j):
    rng = np.random.default_rng(97)
    s = response(reader,point,mask,t,d,j)
    y = .84*s+.01*rng.standard_normal(len(s))
    bank = reader.bank(mask,True)
    z,amp = bank.profile(y,point)
    # A direct solve bypasses the delayed-step Gram interpolation.
    keep = np.tile(mask,m.LENGTH)
    K = reader.K[np.ix_(keep,keep)]
    R = reader.R[np.ix_(keep,keep)]
    wy,ws = np.linalg.solve(K+R,np.column_stack([y,s])).T
    u,v = s@wy,s@ws
    a,b,pulse = reader.decompose(y,mask,point,t,d,j)
    np.testing.assert_allclose(a,.1*u/v,rtol=2.e-6)
    np.testing.assert_allclose(pulse,s*a/.1,rtol=1.e-10)
    np.testing.assert_allclose(b,K@(wy-a*ws/.1),rtol=1.e-5,atol=1.e-6)
    pos = (t-22,d-25,j)
    assert amp[pos]==pytest.approx(a,rel=1.e-6)
    expected = u/np.sqrt(v*max(1.,(y@wy-u*u/v)/(len(y)-1)))
    assert z[pos]==pytest.approx(expected,rel=1.e-6)
    whitened = np.linalg.solve(R,s)
    eta = (s@ws)/(s@whitened)
    assert 0<eta<=1.+1.e-7
    # A fit of recovery to the whole record under H0 shrinks an uncorrected second fit.
    two_pass = max(0.,float(whitened@(y-K@wy)/(s@whitened)))
    assert two_pass==pytest.approx(eta*a/.1,abs=1.e-6)
    # No covariance inverse of the low-rank recovery matrix is required.
    residual = cho_solve((bank.L,True),y-pulse)
    assert abs(s@residual)<1.e-5
    np.testing.assert_allclose(b+R@residual+pulse,y,atol=1.e-6)


def test_no_positive_estimate_for_reversed_pulse(reader):
    mask = (True,)*8
    y = -response(reader,(0,.2),mask,34,50,9)
    a,_,p = reader.decompose(y,mask,(0,.2),34,50,9)
    assert a==0 and not p.any()


def test_time_decision_and_rejection():
    z = np.zeros((74,44,10))
    amp = np.full_like(z,.08)
    assert m.decide(z,amp,200,True) is None
    z[8:25,3,9] = 13
    z[8,3,9] += .01
    assert m.decide(z,amp,200,True)==dict(onset=238,code=3,i=39,j=39,pmu=0)
    assert m.decide(z,amp,200,False)["onset"]==230
    z[48:65,3,9] = 13
    assert m.decide(z,amp,200,True) is None
    assert m.decide(z,amp*3,200,False) is None


def test_interval_requires_coverage_but_allows_swinging_motion():
    a = np.zeros((720,8,5))
    a[:,:,4] = 1
    a[:,:,3] = (3*np.sin(.2*np.arange(720)))[:,None]
    a[152:,:,3] += 11.
    event = dict(onset=98)
    o,mask,y = m.interval(a,event)
    assert o==155 and all(mask) and y.size==1440
    a[212,1:4,4] = 0
    o,mask,y = m.interval(a,event)
    assert sum(mask)==5 and y.size==900
    a[212,4,4] = 0
    assert m.interval(a,event) is None
    assert m.interval(a,dict(onset=600)) is None
