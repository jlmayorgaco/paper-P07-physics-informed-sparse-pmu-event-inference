import numpy as np
import pytest
from scipy.integrate import quad

from models.dynamic_gaussian import _truncated_normal_moments
from models.phase_amplitude import integrate_phase_amplitude
from models.positive_gaussian import log_evidence


def _reference(qa,qb,daa,dab,dbb,mu,var,half,mode):
    def amp_moments(phi):
        q=qa+phi*qb
        d=daa+2*phi*dab+phi*phi*dbb
        lp=float(log_evidence(q,d,mu,var))
        if var==0:
            a=max(mu,0.);av=0.
        else:
            pv=var/(1+var*d)
            pm=(mu+var*q)/(1+var*d)
            a,av,_=_truncated_normal_moments(pm,pv)
        return lp,a,av
    maxlp=amp_moments(mode)[0]
    def values(phi):
        lp,a,av=amp_moments(phi)
        scale=np.exp(lp-maxlp)
        second=av+a*a
        return np.array([scale,scale*a,scale*phi*a,
                         scale*second,scale*phi*second,
                         scale*phi*phi*second])
    integrals=[]
    for i in range(6):
        value,_=quad(lambda x: values(x)[i],-half,half,points=[mode],
                     epsabs=1e-12,epsrel=1e-10,limit=500)
        integrals.append(value)
    integrals=np.asarray(integrals)
    z=integrals[0]
    logbf=maxlp+np.log(z/(2*half))
    mean=integrals[1:3]/z
    second=np.array([[integrals[3],integrals[4]],
                     [integrals[4],integrals[5]]])/z
    cov=second-np.outer(mean,mean)
    return logbf,mean,cov


@pytest.mark.parametrize("phi0,sigma_phi,half,mu,var", [
    (.00338,1.7e-5,.01,.6,.1),
    (.0088,2e-4,.009,.4,.2),
    (-.003,8e-4,.01,-.1,.5),
])
def test_adaptive_asinh_quadrature_matches_independent_scalar_integration(
        phi0,sigma_phi,half,mu,var):
    # A narrow Gaussian mode in phi can fall between conventional phase-grid
    # quadrature nodes; the PSD Gram terms realize its local curvature.
    daa=1e8 if sigma_phi<1e-4 else 10.
    dbb=1./(max(.6,mu if mu>0 else .6)**2*sigma_phi**2)
    dab=0.
    qb=.6*dbb*phi0
    qa=(daa+1./var)*.6-mu/var if sigma_phi<1e-4 else 6.
    actual=integrate_phase_amplitude(qa,qb,daa,dab,dbb,mu,var,half,order=33)
    expected=_reference(qa,qb,daa,dab,dbb,mu,var,half,phi0)
    assert actual[0]==pytest.approx(expected[0],rel=5e-7,abs=2e-8)
    np.testing.assert_allclose(actual[1],expected[1],rtol=2e-6,atol=2e-7)
    np.testing.assert_allclose(actual[2],expected[2],rtol=5e-5,atol=2e-7)
    assert np.linalg.eigvalsh(actual[2]).min()>-1e-9


def test_null_and_broad_phase_are_normalized_with_positive_amplitude_moments():
    half=.012
    logbf,mean,cov,diag=integrate_phase_amplitude(
        np.zeros(3),np.zeros(3),np.zeros(3),np.zeros(3),np.zeros(3),
        np.array([0.,-.3,.5]),np.array([.4,.7,.2]),half,return_diagnostics=True)
    np.testing.assert_allclose(logbf,0.,atol=3e-14)
    for k,(mu,var) in enumerate(zip([0.,-.3,.5],[.4,.7,.2],strict=True)):
        am,av,_=_truncated_normal_moments(mu,var)
        np.testing.assert_allclose(mean[k],[am,0.],rtol=1e-12,atol=1e-12)
        np.testing.assert_allclose(cov[k],[[av,0.],[0.,(av+am*am)*half*half/3]],
                                   rtol=2e-6,atol=1e-10)
    assert diag["quadrature_order"]==33
    assert np.all(diag["phase_scale"]==half)


def test_zero_phase_width_reduces_to_exact_amplitude_integral():
    q,d,mu,var=1.3,2.1,-.1,.6
    logbf,mean,cov=integrate_phase_amplitude(q,9.,d,.5,4.,mu,var,0.)
    assert logbf==pytest.approx(log_evidence(q,d,mu,var),abs=1e-13)
    amp,varpost,_=_truncated_normal_moments((mu+var*q)/(1+var*d),var/(1+var*d))
    assert mean[0]==pytest.approx(amp)
    assert mean[1]==0.
    assert cov[0,0]==pytest.approx(varpost)
    assert np.allclose(cov[1],0.)


def test_vector_shapes_validation_and_diagnostics():
    result=integrate_phase_amplitude([.1,.2],[0.,.3],[1.,2.],[0.,.1],[1.,.5],
                                     .2,.3,.2,order=9,return_diagnostics=True)
    assert result[0].shape==(2,)
    assert result[1].shape==(2,2)
    assert result[2].shape==(2,2,2)
    assert result[3]["phase_center"].shape==(2,)
    with pytest.raises(ValueError,match="PSD"):
        integrate_phase_amplitude(0.,0.,1.,2.,1.,0.,1.,.1)
    with pytest.raises(ValueError,match="halfwidth"):
        integrate_phase_amplitude(0.,0.,1.,0.,1.,0.,1.,-1.)


def test_vectorized_candidate_bank_matches_independent_item_calls():
    rng=np.random.default_rng(881)
    K=11
    vectors=rng.normal(size=(K,2,7))
    gram=np.einsum("kij,klj->kil",vectors,vectors)
    qa,qb=rng.normal(size=(2,K))
    mus=rng.normal(scale=.3,size=K)
    vars=np.linspace(.1,.8,K)
    batched=integrate_phase_amplitude(qa,qb,gram[:,0,0],gram[:,0,1],
                                     gram[:,1,1],mus,vars,.015,order=17)
    individual=[integrate_phase_amplitude(qa[k],qb[k],gram[k,0,0],gram[k,0,1],
                                          gram[k,1,1],mus[k],vars[k],.015,order=17)
                for k in range(K)]
    np.testing.assert_allclose(batched[0],[x[0] for x in individual],rtol=1e-12,atol=1e-12)
    np.testing.assert_allclose(batched[1],np.stack([x[1] for x in individual]),rtol=1e-11,atol=1e-12)
    np.testing.assert_allclose(batched[2],np.stack([x[2] for x in individual]),rtol=1e-10,atol=1e-12)
