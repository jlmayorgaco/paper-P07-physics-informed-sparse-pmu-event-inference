import numpy as np
import copy

from models.streaming_input_bank import StreamingScalarInputBank
from models.streaming_timed_input_bank import StreamingTimedInputBank


def _stream_inputs(T=7, *, impulse_scale=0.0):
    rng = np.random.default_rng(1862)
    n, m, J = 5, 3, 2
    F = np.stack([np.eye(n)*(.88+.01*t) for t in range(T-1)])
    F[:, :2, :2] += rng.normal(scale=.004, size=(T-1,2,2))
    H = rng.normal(scale=.15, size=(T,m,n))
    R = np.stack([np.eye(m)*(.5+.03*t)+.04*(np.ones((m,m))-np.eye(m))
                  for t in range(T)])
    Y = rng.normal(scale=.5,size=(T,m))
    masks = rng.random((T,m))>.27
    B = rng.normal(scale=.04,size=(T-1,n,J))
    D = rng.normal(scale=.03,size=(T,m,J))
    impulse=np.zeros((T,n,J))
    impulse[2,:,0]=impulse_scale*np.array([1.,-.4,.2,.1,-.2])
    mu=np.array([.7,.4]); var=np.array([.3,.5])
    return F,H,R,Y,masks,B,D,impulse,mu,var


def _feed(bank, data):
    F,H,R,Y,masks,B,D,impulse,_,_=data
    n=F.shape[1]; base_m=np.zeros(n); base_P=np.eye(n)*.7
    # The caller's null filter is kept intentionally minimal; use each row's
    # fixed Gaussian innovation system so bank arithmetic is independently testable.
    output=None
    for t in range(len(Y)):
        live=np.flatnonzero(masks[t]); h=H[t,live]
        s=h@base_P@h.T+R[t][np.ix_(live,live)]
        e=Y[t,live]-h@base_m
        K=np.linalg.solve(s,h@base_P).T if len(live) else np.empty((n,0))
        if len(live):
            base_m=base_m+K@e
            base_P=base_P-K@h@base_P
            base_P=(base_P+base_P.T)/2
        args=(t,None if t==0 else F[t-1],h,e,s,K,
              np.zeros((n,B.shape[2])) if t==0 else B[t-1],D[t,live],
              base_m,base_P)
        if isinstance(bank,StreamingTimedInputBank):
            output=bank.step(*args,birth_impulses=impulse[t])
        else:
            output=bank.step(*args)
        if t<len(Y)-1:
            base_m=F[t]@base_m
            base_P=F[t]@base_P@F[t].T+np.eye(n)*.02
    return output


def test_zero_phase_matches_scalar_streaming_bank_exactly():
    data=_stream_inputs()
    _,_,_,_,_,_,_,_,mu,var=data
    labels=((3,31),(4,"load"))
    scalar=StreamingScalarInputBank(labels,mu,var,window=8)
    timed=StreamingTimedInputBank(labels,mu,var,phase_halfwidths=0.,window=8,phase_nodes=5)
    a=_feed(scalar,data); b=_feed(timed,data)
    assert a.labels==b.labels
    assert np.allclose(a.log_bayes_factors,b.log_bayes_factors,atol=2e-11,rtol=2e-11)
    assert np.allclose(a.amplitude_means,b.amplitude_means,atol=2e-11,rtol=2e-11)
    assert np.allclose(a.amplitude_variances,b.amplitude_variances,atol=2e-11,rtol=2e-11)
    assert np.allclose(a.state_means,b.state_means,atol=2e-11,rtol=2e-11)
    assert np.allclose(a.final_sensitivities,b.final_sensitivities,atol=2e-11,rtol=2e-11)
    for k in (0,5,len(a.labels)-1):
        ma,pa=a.posterior_state(k); mb,pb=b.posterior_state(k)
        assert np.allclose(ma,mb,atol=2e-11,rtol=2e-11)
        assert np.allclose(pa,pb,atol=2e-11,rtol=2e-11)


def test_phase_marginal_matches_enumerated_scalar_filters_with_postreport_impulse():
    data=_stream_inputs(impulse_scale=.16)
    F,H,R,Y,masks,B,D,I,mu,var=data
    labels=((3,31),(4,"load")); halfwidth=np.array([.12,0.])
    timed=StreamingTimedInputBank(labels,mu,var,phase_halfwidths=halfwidth,
                                  window=8,phase_nodes=33)
    result=_feed(timed,data)
    nodes,weights=np.polynomial.legendre.leggauss(257); weights=weights/2
    phi=halfwidth[0]*nodes
    scalar_results=[]
    for phase in phi:
        b_eff=B.copy()
        # The phase component is born after report 2, so its first influence
        # is F_2 times that impulse at report 3; no future signal leaks into 2.
        b_eff[2,:,0]+=phase*F[2]@I[2,:,0]
        scalar=StreamingScalarInputBank(labels,mu,var,window=8)
        scalar_results.append(_feed(scalar,(F,H,R,Y,masks,b_eff,D,
                                             np.zeros_like(I),mu,var)))
    # At the birth report, no impulse phase has entered the observations yet.
    prefix=(F[:2],H[:3],R[:3],Y[:3],masks[:3],B[:2],D[:3],I[:3],mu,var)
    birth=_feed(StreamingTimedInputBank(labels,mu,var,phase_halfwidths=halfwidth,
        window=8,phase_nodes=33),prefix)
    birth_idx=birth.labels.index((3,31,2))
    assert abs(birth.phase_means[birth_idx])<2e-12
    idx=result.labels.index((3,31,2))
    # Compare the same onset's exact quadrature mixture of scalar posteriors.
    scalar_idx=scalar_results[0].labels.index((3,31,2))
    logs=np.array([r.log_bayes_factors[scalar_idx] for r in scalar_results])
    logw=logs+np.log(weights)
    postw=np.exp(logw-np.logaddexp.reduce(logw))
    means=np.array([r.amplitude_means[scalar_idx] for r in scalar_results])
    vars_=np.array([r.amplitude_variances[scalar_idx] for r in scalar_results])
    # Candidate states have each phase-specific sensitivity; use total mixture moments.
    base=result._base_mean
    state_means=np.stack([base+r.final_sensitivities[:,scalar_idx]*means[k]
                          for k,r in enumerate(scalar_results)])
    expected_state=postw@state_means
    k=idx
    assert np.isclose(result.log_bayes_factors[k],np.logaddexp.reduce(logw),atol=2e-7)
    assert np.isclose(result.amplitude_means[k],postw@means,atol=2e-7)
    assert np.isclose(result.amplitude_variances[k],
        postw@(vars_+(means-postw@means)**2),atol=2e-7)
    assert np.allclose(result.state_means[k],expected_state,atol=2e-7)
    covariances=[]
    for j,r in enumerate(scalar_results):
        _,cov=r.posterior_state(scalar_idx)
        covariances.append(cov+np.outer(state_means[j]-expected_state,
                                        state_means[j]-expected_state))
    _, actual_cov=result.posterior_state(k)
    assert np.allclose(actual_cov,np.sum(postw[:,None,None]*np.stack(covariances),axis=0),
                       atol=2e-7,rtol=2e-7)


def test_birth_impulse_has_no_coincident_observation_response_and_masked_rows_work():
    data=_stream_inputs(T=3,impulse_scale=100.)
    F,H,R,Y,masks,B,D,I,mu,var=data
    # The direct birth-report effect is zero; a huge post-report impulse must
    # not leak into this coincident observation.
    D[:,:,0]=0.
    bank=StreamingTimedInputBank(((3,31),(4,"load")),mu,var,
        phase_halfwidths=[.2,0.],window=5,phase_nodes=3)
    result=_feed(bank,(F,H,R,Y,masks,B,D,I,mu,var))
    k=result.labels.index((3,31,2))
    assert np.isfinite(result.log_bayes_factors).all()
    assert np.allclose(result.q_statistics[k],0.)
    assert np.isfinite(result.phase_means[k])


def test_large_candidate_moments_are_lazy_and_deepcopy_preserves_aliases():
    data=_stream_inputs(T=11,impulse_scale=.2)
    F,H,R,Y,masks,B,D,I,mu,var=data
    labels=tuple((3,20+j) for j in range(24))
    # Reuse the fixture's two templates as a deterministic 24-source bank.
    # Expand only candidate axes; this checks that step() does not eagerly
    # allocate its three n-by-K posterior arrays.
    expanded=StreamingTimedInputBank(labels,np.full(24,.7),np.full(24,.3),
        phase_halfwidths=np.full(24,1/60),window=24,phase_nodes=9)
    n=F.shape[1]; output=None
    base_m=np.zeros(n); base_P=np.eye(n)*.7
    for t in range(len(Y)):
        live=np.flatnonzero(masks[t]); h=H[t,live]
        s=h@base_P@h.T+R[t][np.ix_(live,live)]
        e=Y[t,live]-h@base_m
        K=np.linalg.solve(s,h@base_P).T if len(live) else np.empty((n,0))
        if len(live):
            base_m=base_m+K@e
            base_P=base_P-K@h@base_P
            base_P=(base_P+base_P.T)/2
        B24=np.tile(B[t-1,:,0:1],(1,24)) if t else np.zeros((n,24))
        D24=np.tile(D[t,:,0:1],(1,24))
        args=(t,None if t==0 else F[t-1],h,e,s,K,B24,D24[live,:],base_m,base_P)
        output=expanded.step(*args,birth_impulses=np.tile(I[t,:,0:1],(1,24)))
        if t<len(Y)-1:
            base_m=F[t]@base_m
            base_P=F[t]@base_P@F[t].T+np.eye(n)*.02
    assert output is not None
    assert "state_means" not in output.__dict__
    assert "final_sensitivities" not in output.__dict__
    assert "extra_state_factors" not in output.__dict__

    untouched=copy.deepcopy(output)
    assert "state_means" not in untouched.__dict__
    state=output.state_means
    sens=output.final_sensitivities
    extra=output.extra_state_factors
    expected_state=(output._base_mean[None,:]
        +output._state_sensitivity_a.T*output._coefficient_means[:,0,None]
        +output._state_sensitivity_b.T*output._coefficient_means[:,1,None])
    cov=output._coefficient_covariances
    expected_sens=output._state_sensitivity_a+output._state_sensitivity_b*(
        cov[:,0,1]/np.maximum(cov[:,0,0],1e-300))[None,:]
    schur=np.maximum(cov[:,1,1]-cov[:,0,1]**2/
                     np.maximum(cov[:,0,0],1e-300),0.)
    expected_extra=output._state_sensitivity_b*np.sqrt(schur)[None,:]
    assert np.allclose(state,expected_state,atol=1e-13,rtol=1e-13)
    assert np.allclose(sens,expected_sens,atol=1e-13,rtol=1e-13)
    assert np.allclose(extra,expected_extra,atol=1e-13,rtol=1e-13)
    assert output.final_sensitivities is sens
    assert output.extra_state_factors is extra
    restored=copy.deepcopy(output)
    assert restored.final_sensitivities is restored.__dict__["final_sensitivities"]
    assert restored.state_means is not output.state_means
    assert np.array_equal(restored.state_means,output.state_means)
    assert np.allclose(untouched.state_means,expected_state,atol=1e-13,rtol=1e-13)


def test_zero_phase_lazy_sensitivity_aliases_response_and_extra_is_zero():
    result=_feed(StreamingTimedInputBank(((3,31),(4,"load")),[.7,.4],[.3,.5],
        phase_halfwidths=0.,window=8,phase_nodes=5),_stream_inputs())
    assert "state_means" not in result.__dict__
    sens=result.final_sensitivities
    assert sens is result._state_sensitivity_a
    extra=result.extra_state_factors
    assert np.array_equal(extra,np.zeros_like(result._state_sensitivity_b))
