import numpy as np
from models import paired_boundaries as pb
from cli import boundary_trial as trial
from cli.paired_controls import windows, CLOCK


def test_minimum_across_boundaries_equals_exhaustive_search():
    rng = np.random.default_rng(217)
    f, b = rng.random((2, 103, 4))
    for c,(lo,hi) in pb.RANGES.items():
        ratio = 2.5 if c in (1,2,4) else 1.
        expected = np.array([np.minimum(row, ratio*b[t+lo:t+hi+1].max(0, initial=0.))
                             for t,row in enumerate(f)])
        np.testing.assert_allclose(pb.pair(f,b,c), expected)


def test_preserve_site_across_both_edges():
    f = np.zeros((100,2))
    b = np.zeros_like(f)
    f[22,0] = b[48,1] = 10.
    assert not pb.pair(f,b,3).any()
    b[48,0] = 4.
    assert pb.pair(f,b,3)[22,0] == 4.


def test_omitted_channel_is_marginalized_before_inversion():
    signals = np.ones((1, len(pb.TAU)*7))
    cov = np.eye(signals.shape[1]) + .12
    m = np.ones((720,8), bool)
    m[300, [1,4]] = False
    bank = dict(weights=np.empty((8, *signals.shape)), signals=signals, cov=cov)
    z = pb.mechanical(signals, m, bank)
    n = 5*len(pb.TAU)
    np.testing.assert_allclose(z, [[np.sqrt(n/(1+.12*n))]])


def test_padding_is_ignored_and_masked_samples_are_never_seen():
    a = np.zeros((720,8,5))
    a[:,:,4] = 1
    a[290:336,6,4] = 0
    x = windows(a)
    u = pb.observations(a)
    a[290:336,6,:4] = 1e5
    assert x.shape == (len(CLOCK),30,8,9)
    np.testing.assert_array_equal(x, windows(a))
    for left, right in zip(u, pb.observations(a), strict=True):
        np.testing.assert_array_equal(left, right)


def test_coincident_gap_requires_both_sites():
    truth = [dict(code=6, source="BUS35", pmu="PMU29", onset=160)]
    call = dict(code=6,i=35,j=35,pmu=29,onset=168)
    assert trial.score_one(truth,[call],0)["events"][0]["exact"]
    for change in (dict(pmu=22), dict(i=36), dict(onset=169), dict(code=3)):
        assert not trial.score_one(truth,[dict(call,**change)],0)["events"][0]["exact"]


def test_joint_glr_for_nonnegative_independent_means():
    z = np.random.default_rng(723).normal(size=(100,2))
    residual = (z-z.clip(0))**2
    best_null = np.minimum(z[:,0]**2+residual[:,1], z[:,1]**2+residual[:,0])
    gain = (best_null-residual.sum(1))/2
    np.testing.assert_allclose(gain, np.min(z.clip(0),1)**2/2, atol=1e-13)


def test_prefix_and_internal_gap_are_different():
    from cli.paired_read import read, load
    a = np.zeros((720,8,5))
    a[45:,:,4] = 1.
    a[213:250,6,:] = 0.
    bank,cuts = load()
    expected = [dict(code=5,onset=213,i=29,j=29,pmu=29)]
    assert read(a, bank, cuts) == expected
    a[:45,:,:4] = -5e4
    assert read(a, bank, cuts, adapt_noise=True) == expected
    assert read(np.zeros_like(a), bank, cuts) == []


def test_rank_bound_for_common_support():
    rng = np.random.default_rng(908)
    cov = np.diag(rng.uniform(.1,3.,len(pb.TAU)*7))
    s = rng.normal(size=(3,len(cov)))
    w = np.linalg.solve(cov,s.T).T
    bank = dict(signals=s, weights=np.stack([w]*8))
    x = rng.normal(size=(200,len(cov)))
    delta = rng.normal(size=x.shape)
    delta = .1*delta / np.linalg.norm(delta / np.sqrt(cov.diagonal()),axis=1,keepdims=True)
    def scan(x):
        z = pb.mechanical(x, np.ones((200,8),bool), bank)
        return pb.pair(z.clip(0), (-z).clip(0), 3)
    assert abs(scan(x+delta)-scan(x)).max() <= .1+1.e-9
