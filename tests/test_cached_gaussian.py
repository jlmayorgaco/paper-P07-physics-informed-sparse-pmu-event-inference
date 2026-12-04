import numpy as np
import pytest

from models.cached_gaussian import CachedGaussianFilter
from models.dynamic_gaussian import StreamingGaussianFilter, filter_sequence


def _spd(rng, n, floor=1e-5):
    a = rng.normal(size=(n, n))
    return a@a.T + floor*np.eye(n)


def test_matches_streaming_filter_with_time_varying_q_masks_offsets_and_gain():
    rng = np.random.default_rng(905)
    n, m, T = 34, 5, 9
    mean = rng.normal(size=n)
    p0 = _spd(rng, n, floor=1e-8)
    fast = CachedGaussianFilter(mean, p0)
    ref = StreamingGaussianFilter(mean, p0)
    ys, masks, fs, qs, obs_offsets, trans_offsets = [], [], [], [], [], []
    for t in range(T):
        F = np.eye(n)*(.91+.004*t) + rng.normal(scale=.001, size=(n,n))
        Q = _spd(rng, n, floor=1e-7)*(1+t*.03)
        H = rng.normal(scale=.1, size=(m,n))
        R = _spd(rng, m, floor=.1)
        y = rng.normal(size=m)
        mask = rng.random(m) > .25
        if t == 3:
            mask[:] = False
        offset = rng.normal(scale=.02, size=m)
        innovation_a, S_a, nis_a = fast.update(y, H, R, mask, offset)
        innovation_b, S_b, nis_b = ref.update(y, H, R, mask, offset)
        np.testing.assert_allclose(innovation_a, innovation_b)
        np.testing.assert_allclose(S_a, S_b)
        assert nis_a == pytest.approx(nis_b, nan_ok=True)
        np.testing.assert_allclose(fast.mean, ref.mean, rtol=1e-11, atol=1e-12)
        np.testing.assert_allclose(fast.covariance, ref.covariance, rtol=2e-10, atol=2e-12)
        if mask.any():
            assert fast.last_gain.shape == (n, int(mask.sum()))
        else:
            assert fast.last_gain is None
        ys.append(y); masks.append(mask); fs.append(F); qs.append(Q)
        obs_offsets.append(offset); trans_offsets.append(rng.normal(scale=.01,size=n))
        if t < T-1:
            fast.predict(F, Q, trans_offsets[-1])
            ref.predict(F, Q, trans_offsets[-1])
    assert np.isfinite(fast.log_evidence)
    # One validated immutable copy per distinct covariance; repeated values
    # reuse the cache while distinct time-varying Q matrices are validated once.
    assert len(fast._validated_process_covariances) == T-1
    assert all(not q.flags.writeable for q in fast._validated_process_covariances)


def test_ill_conditioned_psd_arrival_and_sparse_observation_noise_remain_stable():
    rng = np.random.default_rng(14)
    n, m = 34, 3
    u, _ = np.linalg.qr(rng.normal(size=(n,n)))
    p = u@np.diag(np.r_[0., 1e-13, np.geomspace(1e-10, 1., n-2)])@u.T
    mean = rng.normal(size=n)
    fast = CachedGaussianFilter(mean, p)
    ref = StreamingGaussianFilter(mean, p)
    H = rng.normal(size=(m,n))
    R = np.array([[.4,.15,0.],[.15,.5,.03],[0.,.03,.6]])
    y = rng.normal(size=m)
    mask = np.array([True, False, True])
    for f, q in ((np.eye(n), np.zeros((n,n))),
                 (np.eye(n)*.99, np.diag(np.linspace(0.,1e-5,n)))):
        fast.predict(f,q)
        ref.predict(f,q)
        fast.update(y,H,R,mask)
        ref.update(y,H,R,mask)
        np.testing.assert_allclose(fast.mean,ref.mean,rtol=1e-10,atol=1e-11)
        np.testing.assert_allclose(fast.covariance,ref.covariance,rtol=2e-8,atol=1e-10)
        assert np.linalg.eigvalsh(fast.covariance).min() > -1e-10


def test_in_place_q_mutation_is_compared_to_cache_and_invalid_change_rejected():
    n = 4
    q = np.eye(n)*.1
    f = CachedGaussianFilter(np.zeros(n), np.eye(n))
    f.predict(np.eye(n), q)
    q[0,0] = -1.
    with pytest.raises(ValueError, match="positive semidefinite"):
        f.predict(np.eye(n), q)
    # The original cache is an immutable copy, not an alias to q.
    assert len(f._validated_process_covariances) == 1
    assert np.allclose(f._validated_process_covariances[0], np.eye(n)*.1)


def test_sequence_evidence_and_posterior_equal_filter_sequence():
    rng = np.random.default_rng(77)
    n, m, T = 34, 4, 8
    mean0 = rng.normal(size=n)
    p0 = _spd(rng,n)
    F = np.stack([np.eye(n)*(.92+.003*t) for t in range(T-1)])
    Q = np.stack([np.diag(np.linspace(0.,.002*(t+1),n)) for t in range(T-1)])
    H = rng.normal(scale=.1,size=(T,m,n))
    R = np.stack([_spd(rng,m,.2) for _ in range(T)])
    Y = rng.normal(size=(T,m))
    mask = rng.random((T,m))>.2
    mask[2] = False
    obs_offset = rng.normal(scale=.02,size=(T,m))
    trans_offset = rng.normal(scale=.01,size=(T-1,n))
    result = filter_sequence(F,H,Q,R,Y,mask,arrival_mean=mean0,arrival_covariance=p0,
                             transition_offset=trans_offset,observation_offset=obs_offset)
    stream = CachedGaussianFilter(mean0,p0)
    for t in range(T):
        stream.update(Y[t],H[t],R[t],mask[t],obs_offset[t])
        if t<T-1:
            stream.predict(F[t],Q[t],trans_offset[t])
    assert stream.log_evidence == pytest.approx(result.log_evidence,rel=1e-10,abs=1e-10)
    np.testing.assert_allclose(stream.mean,result.final_mean,rtol=1e-10,atol=1e-11)
    np.testing.assert_allclose(stream.covariance,result.final_covariance,rtol=1e-9,atol=1e-10)


def test_gain_is_none_for_empty_observation_and_available_after_update():
    f = CachedGaussianFilter(np.zeros(2), np.eye(2))
    H, R = np.array([[1.,0.],[0.,1.]]), np.eye(2)*.2
    f.update([np.nan,np.nan],H,R)
    assert f.last_gain is None
    f.update([.2,-.4],H,R)
    assert f.last_gain.shape == (2,2)
    np.testing.assert_allclose(f.last_innovation_covariance, np.eye(2)*1.2)
