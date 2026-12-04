import numpy as np

from models.dynamic_gaussian import (StreamingGaussianFilter, compare_input_bank,
                                     compare_removal_bank, filter_sequence)
from models.streaming_input_bank import (StreamingScalarInputBank,
                                         StreamingScalarRemovalBank)


def test_streaming_birth_bank_matches_batch_bank_with_masks_and_incoming_templates():
    rng = np.random.default_rng(4112)
    T, n, m, J = 7, 34, 5, 4
    labels = [(3, 35), (3, 36), (7, 2), (4, "load-A")]
    F = np.stack([np.eye(n)*(.91+.006*t) for t in range(T-1)])
    F[:, :2, :2] += rng.normal(scale=.002, size=(T-1,2,2))
    Q = np.stack([np.diag(np.linspace(.001,.02,n)) for _ in range(T-1)])
    H = rng.normal(scale=.1, size=(T,m,n))
    R = np.stack([np.eye(m)*(.3+.01*t)+.025*(np.ones((m,m))-np.eye(m))
                  for t in range(T)])
    Y = rng.normal(size=(T,m))
    mask = rng.random((T,m))>.25
    transition_offset = rng.normal(scale=.02,size=(T-1,n))
    observation_offset = rng.normal(scale=.02,size=(T,m))
    Bsrc = rng.normal(scale=.03,size=(T-1,n,J))
    Dsrc = rng.normal(scale=.025,size=(T,m,J))
    Dnew = Dsrc.copy()
    # Mimic an input whose measurement effect begins after the birth report.
    Dnew[:, :, 3] = 0.
    means = np.array([1., .8, .4, .5])
    variances = np.array([.5,.7,.3,.4])
    bank = StreamingScalarInputBank(labels,means,variances,window=T)
    stream = StreamingGaussianFilter(np.zeros(n),np.diag(np.linspace(.2,.8,n)))
    live_rows=[]
    for t in range(T):
        if t:
            stream.predict(F[t-1],Q[t-1],transition_offset[t-1])
        live=np.flatnonzero(mask[t])
        h=H[t,live]
        rt=R[t][np.ix_(live,live)]
        e=Y[t,live]-h@stream.mean-observation_offset[t,live]
        s=h@stream.covariance@h.T+rt
        gain=np.linalg.solve(s,h@stream.covariance).T
        stream.update(Y[t],H[t],R[t],mask[t],observation_offset[t])
        b_in=np.zeros((n,J)) if t==0 else Bsrc[t-1]
        result=bank.step(t,None if t==0 else F[t-1],h,e,s,gain,b_in,
                         Dsrc[t,live],stream.mean,stream.covariance,
                         new_observation_templates=Dnew[t,live])
        live_rows.append(live)

    # Recreate every (source,onset) as a separate static-amplitude column.
    combos=[(source,onset) for onset in range(T) for source in range(J)]
    B=np.zeros((T-1,n,len(combos)))
    D=np.zeros((T,m,len(combos)))
    prior_mu=[]; prior_var=[]
    for col,(source,onset) in enumerate(combos):
        for t in range(T-1):
            if t>=onset:
                B[t,:,col]=Bsrc[t,:,source]
        for t in range(T):
            if t>onset:
                D[t,:,col]=Dsrc[t,:,source]
            elif t==onset:
                D[t,:,col]=Dnew[t,:,source]
        prior_mu.append(means[source]); prior_var.append(variances[source])
    batch=compare_input_bank(F,H,Q,R,Y,B,D,mask,arrival_mean=np.zeros(n),
                             arrival_covariance=np.diag(np.linspace(.2,.8,n)),
                             transition_offset=transition_offset,
                             observation_offset=observation_offset,
                             amplitude_means=np.asarray(prior_mu),
                             amplitude_variances=np.asarray(prior_var),
                             positive_amplitude=True)
    assert result.labels == tuple((*labels[s],onset) for s,onset in combos)
    assert np.allclose(result.log_bayes_factors,batch.log_bayes_factors,atol=2e-9,rtol=2e-9)
    assert np.allclose(result.amplitude_means,batch.amplitude_means,atol=2e-9,rtol=2e-9)
    assert np.allclose(result.amplitude_variances,batch.amplitude_variances,atol=2e-9,rtol=2e-9)
    assert np.allclose(result.final_sensitivities,batch.final_sensitivities,atol=2e-9,rtol=2e-9)
    for k in (0, 7, len(combos)-1):
        mean1,cov1=result.posterior_state(k)
        mean2,cov2=batch.posterior_state(k)
        assert np.allclose(mean1,mean2,atol=2e-9,rtol=2e-9)
        assert np.allclose(cov1,cov2,atol=2e-9,rtol=2e-9)


def test_birth_bank_prunes_old_onsets_and_reset_starts_new_epoch():
    sources=[(3,35),(7,2)]
    bank=StreamingScalarInputBank(sources,1.,.2,window=24)
    mean=np.zeros(3); cov=np.eye(3)
    h=np.empty((0,3)); e=np.empty(0); s=np.empty((0,0)); gain=np.empty((3,0))
    B=np.zeros((3,2)); D=np.empty((0,2))
    result=None
    for t in range(30):
        result=bank.step(t,None if t==0 else np.eye(3),h,e,s,gain,B,D,mean,cov)
    assert len(result.labels)==48
    assert min(label[-1] for label in result.labels)==6
    assert max(label[-1] for label in result.labels)==29
    assert all(np.isclose(v,0.) for v in result.log_bayes_factors)
    bank.reset()
    after=bank.step(100,None,h,e,s,gain,B,D,mean,cov)
    assert after.labels==((3,35,100),(7,2,100))


def test_streaming_removal_bank_matches_full_augmented_filters_with_correlated_arrival():
    rng=np.random.default_rng(515)
    T,nw,m=6,33,4
    n=nw+1
    F=np.zeros((T-1,n,n)); Q=np.zeros((T-1,n,n))
    for t in range(T-1):
        F[t,:nw,:nw]=np.eye(nw)*(.9+.006*t)
        F[t,:3,:3]+=rng.normal(scale=.002,size=(3,3))
        F[t,:nw,-1]=rng.normal(scale=.03,size=nw)
        F[t,-1,-1]=1.
        Q[t,:nw,:nw]=np.diag(np.linspace(.002,.02,nw))
    H=rng.normal(scale=.08,size=(T,m,n))
    R=np.stack([np.eye(m)*(.3+.01*t)+.02*(np.ones((m,m))-np.eye(m))
                for t in range(T)])
    A=rng.normal(size=(n,n)); P0=A@A.T/(n*8)+np.eye(n)*.1
    m0=rng.normal(scale=.1,size=n)
    Y=rng.normal(size=(T,m)); mask=rng.random((T,m))>.2
    c=rng.normal(scale=.015,size=(T-1,n)); c[:,-1]=0.
    d=rng.normal(scale=.02,size=(T,m))
    endpoints=np.arange(T)
    batch=compare_removal_bank(F,H,Q,R,Y,endpoints,mask,arrival_mean=m0,
                               arrival_covariance=P0,transition_offset=c,
                               observation_offset=d)

    pa=P0[-1,-1]; K=P0[:nw,-1]/pa
    Pcond=P0[:nw,:nw]-np.outer(P0[:nw,-1],P0[-1,:nw])/pa
    mcond=m0[:nw]-K*m0[-1]
    base=StreamingGaussianFilter(mcond,Pcond)
    stream=StreamingScalarRemovalBank((3,35),m0[-1],pa,K,window=T,end_observation_delay=0)
    delayed=StreamingScalarRemovalBank((4,"load"),m0[-1],pa,K,window=T,end_observation_delay=1)
    results=[]
    delayed_results=[]
    for t in range(T):
        if t:
            base.predict(F[t-1,:nw,:nw],Q[t-1,:nw,:nw],c[t-1,:nw])
        live=np.flatnonzero(mask[t]); h=H[t,live,:nw]
        rt=R[t][np.ix_(live,live)]
        e=Y[t,live]-h@base.mean-d[t,live]
        S=h@base.covariance@h.T+rt
        gain=np.linalg.solve(S,h@base.covariance).T
        base.update(Y[t],H[t,:,:nw],R[t],mask[t],d[t])
        F_in=None if t==0 else F[t-1,:nw,:nw]
        B_in=np.zeros(nw) if t==0 else F[t-1,:nw,-1]
        result=stream.step(t,F_in,h,e,S,gain,B_in,H[t,live,-1],base.mean,base.covariance)
        results.append(result)
        delayed_result=delayed.step(t,F_in,h,e,S,gain,B_in,H[t,live,-1],
                                    base.mean,base.covariance)
        delayed_results.append(delayed_result)
    result=results[-1]
    assert result.labels==tuple((3,35,int(t)) for t in endpoints)
    assert np.allclose(result.log_bayes_factors_vs_continuation,
                       batch.log_bayes_factors_vs_continuation,atol=2e-9,rtol=2e-9)
    assert np.isclose(result.continuation_log_bayes_factor,
                      batch.continuation_log_evidence-base.log_evidence,atol=2e-9,rtol=2e-9)
    for k,tau in enumerate(endpoints):
        F_tau=F.copy(); H_tau=H.copy()
        F_tau[tau:,:nw,-1]=0.
        H_tau[tau:,:,-1]=0.
        full=filter_sequence(F_tau,H_tau,Q,R,Y,mask,arrival_mean=m0,
                             arrival_covariance=P0,transition_offset=c,
                             observation_offset=d)
        mean,cov=result.posterior_augmented_state(k)
        assert np.allclose(mean,full.final_mean,atol=3e-9,rtol=3e-9)
        assert np.allclose(cov,full.final_covariance,atol=3e-9,rtol=3e-9)

        # Delayed end keeps the direct load observation through report tau,
        # then switches it off starting at tau+1.
        H_delayed=H.copy()
        H_delayed[tau+1:,:,-1]=0.
        delayed_full=filter_sequence(F_tau,H_delayed,Q,R,Y,mask,arrival_mean=m0,
                                     arrival_covariance=P0,transition_offset=c,
                                     observation_offset=d)
        dm,dc=delayed_results[-1].posterior_augmented_state(k)
        assert np.allclose(dm,delayed_full.final_mean,atol=3e-9,rtol=3e-9)
        assert np.allclose(dc,delayed_full.final_covariance,atol=3e-9,rtol=3e-9)
