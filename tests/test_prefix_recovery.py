"""Method checks independent of the new records and decisions."""
import numpy as np
from threadpoolctl import threadpool_limits
from cli.transfer_read import Reader,ROOT
from models import prefix_recovery as pr


def engine():
    cov = np.load(ROOT/"reproducibility/prefix_shift/recovery.npz",allow_pickle=False)["active"]
    return pr.Forecaster(Reader(),cov)


def example():
    r = np.random.default_rng(127)
    a = r.normal(size=(720,8,5))
    a[:,:,4] = 1
    a[:300,:,3] *= .001
    a[520:550,3,4] = 0
    return a


def test_forecast_does_not_read_candidate_or_suffix():
    with threadpool_limits(1):
        f = engine()
        a = example()
        modes,mean,_ = f.forecast(a)
        assert set(modes)=={0,1}
        for t in (45,283,313,519,520,539,605):
            corrupt = a.copy()
            corrupt[t:,:,:4] = 1.e5
            corrupt[t:,:,4] = 1.-a[t:,:,4]
            bins,y,_ = f.forecast(corrupt)
            np.testing.assert_array_equal(modes[:t+1],bins[:t+1])
            np.testing.assert_allclose(mean[:t+1],y[:t+1],atol=1.e-11,rtol=1.e-11)
            short = np.concatenate([a[:t],np.zeros((1,8,5))])
            assert f.forecast(short)[0][-1]==modes[t]
            np.testing.assert_allclose(f.forecast(short)[1][-1],mean[t],atol=1.e-11,rtol=1.e-11)


def test_prefix_fit_is_conditional_projection():
    with threadpool_limits(1):
        f = engine()
        for k,cov in enumerate(f.covs):
            for mask in [(True,)*7,(True,False,True,True,False,False,True)]:
                keep,gain,s = f.condition(k,mask)
                pp = cov[:pr.N,:pr.N][np.ix_(keep,keep)]
                cross = cov[pr.N:,:pr.N][:,keep]
                np.testing.assert_allclose(gain@pp,cross,rtol=1.e-9,atol=1.e-9)
                np.testing.assert_allclose(s+gain@cross.T,cov[pr.N:,pr.N:],atol=1.e-9)
                assert np.linalg.eigvalsh(s).min()>0.


def test_prediction_ignores_hidden_values_and_wraps_angles():
    x = example()
    x[520:550,3,3] = np.nan
    a,mask,k = pr.past(x)
    assert np.isfinite(a).all()
    assert mask[520,3] and not mask[521,3] and mask[562,3]
    x[400,2,3] += 360.
    x[520:550,3,3] = 5.
    b,valid,regime = pr.past(x)
    np.testing.assert_allclose(a,b,atol=1.e-10)
    np.testing.assert_array_equal(mask,valid)
    np.testing.assert_array_equal(k,regime)


def test_conditional_and_joint_direction_agree_before_rescaling():
    # The ideal onset signature is zero on the prefix.
    with threadpool_limits(1):
        f = engine()
        sim = np.random.default_rng(6)
        for k,cov in enumerate(f.covs):
            _,gain,s = f.condition(k,(True,)*7)
            x = sim.normal(size=len(cov))
            h = f.fixed["signals"][5]
            assert np.all(h[:pr.N]==0)
            e = x[pr.N:]-gain@x[:pr.N]
            np.testing.assert_allclose(h@np.linalg.solve(cov,x),
                    h[pr.N:]@np.linalg.solve(s,e),rtol=1.e-8)
