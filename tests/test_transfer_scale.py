import numpy as np
import pytest
from cli.transfer_read import Reader, pb, student
from threadpoolctl import threadpool_limits


@pytest.fixture(scope="module")
def reader():
    with threadpool_limits(1):
        yield Reader()


def test_one_window_against_direct_weighted_projection(reader):
    rng = np.random.default_rng(431)
    a = np.ones((720,8,5))
    a[:,:,3] = np.cumsum(rng.normal(0,.025,(720,8)),axis=0)
    a[:,5,:] = 0
    b = reader.fixed
    basic = pb.scores(a,b)
    scaled = student(a,b,basic)
    t = 290
    keep = np.tile(np.arange(7)!=5,len(pb.TAU))
    x = pb.observations(a)[3][t,keep]
    w = np.linalg.inv(b["cov"][np.ix_(keep,keep)])
    signal = b["signals"][:,keep]
    alpha = (signal@w@x)/np.sum(signal*(signal@w),axis=1)
    remainder = x-signal*alpha[:,None]
    var = np.sum(remainder*(remainder@w),axis=1)/(len(x)-1)
    assert var.max()>1.
    expected = basic[1][3][t]/np.sqrt(np.maximum(1.,var))
    assert expected.max()>0
    np.testing.assert_allclose(scaled[1][3][t],expected,atol=1.e-7)
    assert np.all(scaled[2][3]<=basic[2][3]+1.e-9)


def test_quiet_flags_and_absent_prefix(reader):
    a = np.ones((720,8,5))
    assert reader.read(a)==[]
    a[100:135,0,:] = 0
    assert reader.read(a)==[dict(code=5,onset=100,i=2,j=2,pmu=2)]
    a[:30,:,:] = 0
    with pytest.raises(ValueError,match="startup"):
        reader.read(a)
