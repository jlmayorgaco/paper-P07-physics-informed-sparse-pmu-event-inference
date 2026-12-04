import numpy as np
import pytest
from types import SimpleNamespace
from scipy.special import logsumexp

from models.dynamic_gaussian import compare_input_bank
from models.source_moments import source_moments


def _bank(seed=82):
    rng = np.random.default_rng(seed)
    n, m, T, K = 5, 3, 5, 6
    F = np.eye(n)*.9
    H = rng.normal(scale=.3,size=(m,n))
    Q = np.diag(np.linspace(.01,.03,n))
    R = np.array([[.4,.04,0.],[.04,.3,.02],[0.,.02,.5]])
    Y = rng.normal(size=(T,m))
    B = rng.normal(scale=.08,size=(T-1,n,K))
    D = rng.normal(scale=.04,size=(T,m,K))
    return compare_input_bank(F,H,Q,R,Y,B,D,arrival_covariance=np.diag(np.linspace(.2,.5,n)),
                              amplitude_means=np.linspace(.2,.7,K),
                              amplitude_variances=np.linspace(.1,.6,K))


def _candidate(bank, k):
    n = len(bank.null.final_mean)
    mean = np.r_[bank.state_means[k],bank.amplitude_means[k]]
    u = bank.final_sensitivities[:,k]
    v = bank.amplitude_variances[k]
    cov = np.empty((n+1,n+1))
    cov[:-1,:-1]=bank.null.final_covariance+v*np.outer(u,u)
    if getattr(bank,"extra_state_factors",None) is not None:
        e=np.asarray(bank.extra_state_factors)[:,k]
        cov[:-1,:-1]+=np.outer(e,e)
    cov[:-1,-1]=v*u
    cov[-1,:-1]=v*u
    cov[-1,-1]=v
    return mean,cov


def _explicit(means,covs,weights):
    mu=weights@means
    cov=np.zeros_like(covs[0])
    for w,m,c in zip(weights,means,covs,strict=True):
        d=m-mu
        cov+=w*(c+np.outer(d,d))
    return mu,cov


def test_source_moments_matches_explicit_onset_mixture_and_evidence():
    bank=_bank()
    ids=np.array([0,2,3,5])
    out=source_moments(bank,ids)
    scores=bank.log_bayes_factors[ids]
    weights=np.exp(scores-logsumexp(scores))
    components=[_candidate(bank,int(i)) for i in ids]
    mean,cov=_explicit(np.stack([x[0] for x in components]),
                       [x[1] for x in components],weights)
    np.testing.assert_allclose(out["mean_aug"],mean,rtol=1e-12,atol=1e-12)
    np.testing.assert_allclose(out["cov_aug"],cov,rtol=2e-11,atol=2e-12)
    np.testing.assert_allclose(out["weights"],weights)
    assert out["log_evidence_ratio"] == pytest.approx(logsumexp(scores)-np.log(len(ids)))
    assert out["map_index"] == int(ids[np.argmax(scores)])


def test_onset_uncertainty_adds_between_component_covariance():
    bank=_bank()
    ids=np.arange(4)
    out=source_moments(bank,ids)
    weights=out["weights"]
    within=np.zeros_like(out["cov_aug"])
    means=[]
    for i,k in enumerate(ids):
        mean,cov=_candidate(bank,int(k))
        means.append(mean)
        within+=weights[i]*cov
    assert np.trace(out["cov_aug"]-within)>0.
    assert np.linalg.eigvalsh(out["cov_aug"]).min()>-1e-10


def test_single_onset_equals_candidate_and_adapter_matches_birth_contract():
    bank=_bank()
    out=source_moments(bank,[3])
    mean,cov=_candidate(bank,3)
    np.testing.assert_allclose(out["mean_aug"],mean)
    np.testing.assert_allclose(out["cov_aug"],cov)
    adapter=out["comparison"]
    state_mean,state_cov=adapter.posterior_state(0)
    np.testing.assert_allclose(state_mean,mean[:-1])
    np.testing.assert_allclose(state_cov,cov[:-1,:-1])
    assert adapter.amplitude_means[0]>0
    assert adapter.amplitude_variances[0]>0
    cross=adapter.final_sensitivities[:,0]*adapter.amplitude_variances[0]
    np.testing.assert_allclose(cross,cov[:-1,-1])
    assert adapter.log_bayes_factors[0]==pytest.approx(out["log_evidence_ratio"])


def test_refined_override_replaces_one_mixture_component_and_score():
    bank=_bank()
    ids=np.array([1,2,4])
    old_mean,old_cov=_candidate(bank,2)
    override_mean=old_mean+np.array([.3,-.2,.1,.15,.08,.04])
    override_cov=old_cov.copy()
    override_cov[0,0]*=1.4
    override_cov[-1,-1]*=1.8
    override={"index":2,"mean_aug":override_mean,
              "covariance_aug":override_cov,"log_bayes_factor":2.7}
    out=source_moments(bank,ids,override)
    means=[];covs=[];scores=bank.log_bayes_factors[ids].copy()
    scores[1]=2.7
    for k in ids:
        if k==2:
            means.append(override_mean);covs.append(override_cov)
        else:
            m,c=_candidate(bank,int(k));means.append(m);covs.append(c)
    weights=np.exp(scores-logsumexp(scores))
    mean,cov=_explicit(np.stack(means),covs,weights)
    np.testing.assert_allclose(out["mean_aug"],mean,rtol=1e-12,atol=1e-12)
    np.testing.assert_allclose(out["cov_aug"],cov,rtol=2e-11,atol=2e-12)
    assert out["weights"][1]==pytest.approx(weights[1])
    assert out["log_evidence_ratio"]==pytest.approx(logsumexp(scores)-np.log(len(ids)))


def test_invalid_indices_override_and_bank_variance_rejected():
    bank=_bank()
    with pytest.raises(ValueError,match="indices"):
        source_moments(bank,[])
    with pytest.raises(ValueError,match="override index"):
        source_moments(bank,[0,1],{"index":2,"mean_aug":np.zeros(6),
                                   "covariance_aug":np.eye(6),"log_bayes_factor":0.})


def test_extra_conditional_state_factors_are_marginalized_in_onset_mixture():
    base=_bank(seed=219)
    rng=np.random.default_rng(419)
    E=rng.normal(scale=.12,size=(len(base.null.final_mean),len(base.log_bayes_factors)))
    bank=SimpleNamespace(**base.__dict__,extra_state_factors=E)
    ids=np.array([0,2,3,5])
    out=source_moments(bank,ids)
    scores=bank.log_bayes_factors[ids]
    weights=np.exp(scores-logsumexp(scores))
    components=[_candidate(bank,int(i)) for i in ids]
    mean,cov=_explicit(np.stack([x[0] for x in components]),
                       [x[1] for x in components],weights)
    np.testing.assert_allclose(out["mean_aug"],mean,rtol=1e-12,atol=1e-12)
    np.testing.assert_allclose(out["cov_aug"],cov,rtol=2e-11,atol=2e-12)

    # The secondary conditional uncertainty is distinct from onset spread and
    # is added as its own weighted within-component covariance term.
    out_without=source_moments(base,ids)
    np.testing.assert_allclose(out["cov_aug"][:5,:5]-out_without["cov_aug"][:5,:5],
                               (E[:,ids]*np.sqrt(weights)[None,:]) @
                               (E[:,ids]*np.sqrt(weights)[None,:]).T,
                               rtol=2e-11,atol=2e-12)


def test_override_correction_removes_old_extra_factor_covariance():
    base=_bank(seed=13)
    rng=np.random.default_rng(25)
    E=rng.normal(scale=.08,size=(len(base.null.final_mean),len(base.log_bayes_factors)))
    bank=SimpleNamespace(**base.__dict__,extra_state_factors=E)
    ids=np.array([1,2,4])
    refined_mean,refined_cov=_candidate(bank,2)
    refined_mean=refined_mean+np.array([.2,-.1,.1,.05,-.03,.07])
    refined_cov=refined_cov.copy()
    refined_cov[:5,:5]+=np.diag(np.linspace(.01,.03,5))
    override={"index":2,"mean_aug":refined_mean,"covariance_aug":refined_cov,
              "log_bayes_factor":1.8}
    out=source_moments(bank,ids,override)
    means=[];covs=[];scores=bank.log_bayes_factors[ids].copy();scores[1]=1.8
    for k in ids:
        if k==2:
            means.append(refined_mean);covs.append(refined_cov)
        else:
            m,c=_candidate(bank,int(k));means.append(m);covs.append(c)
    weights=np.exp(scores-logsumexp(scores))
    expected_mean,expected_cov=_explicit(np.stack(means),covs,weights)
    np.testing.assert_allclose(out["mean_aug"],expected_mean,rtol=1e-12,atol=1e-12)
    np.testing.assert_allclose(out["cov_aug"],expected_cov,rtol=2e-11,atol=2e-12)
