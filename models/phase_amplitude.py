"""Vectorized marginal integration over uniform phase and positive amplitude."""
from __future__ import annotations

from functools import lru_cache

import numpy as np
from numpy.polynomial.legendre import leggauss
from scipy.special import log_ndtr



def _positive_log_evidence(q, d, mean, variance):
    """Allocation-light broadcast form of normalized positive-Gaussian evidence."""
    out=np.empty(np.broadcast_shapes(np.shape(q),np.shape(d),np.shape(mean),np.shape(variance)))
    q,d,mean,variance=np.broadcast_arrays(q,d,mean,variance)
    deterministic=variance==0.
    if np.any(deterministic):
        amp=np.maximum(mean[deterministic],0.)
        out[deterministic]=amp*q[deterministic]-.5*d[deterministic]*amp*amp
    random=~deterministic
    if np.any(random):
        qr,dr,mr,vr=q[random],d[random],mean[random],variance[random]
        den=1.+vr*dr
        post_var=vr/den
        post_mean=(mr+vr*qr)/den
        completed=(vr*qr*qr+2*mr*qr-mr*mr*dr)/den
        out[random]=(-.5*np.log1p(vr*dr)+.5*completed
                     +log_ndtr(post_mean/np.sqrt(post_var))-log_ndtr(mr/np.sqrt(vr)))
    return out


@lru_cache(maxsize=16)
def _legendre_rule(order):
    nodes, weights = leggauss(int(order))
    nodes.setflags(write=False)
    weights.setflags(write=False)
    return nodes, weights


def _positive_amplitude_moments(q, d, mean, variance):
    """Vectorized moments of an N(mean,var)|a>=0 posterior for q,d stats."""
    q, d, mean, variance = np.broadcast_arrays(q, d, mean, variance)
    amp_mean = np.empty_like(q)
    amp_var = np.empty_like(q)
    deterministic = variance == 0.
    amp_mean[deterministic] = np.maximum(mean[deterministic], 0.)
    amp_var[deterministic] = 0.
    random = ~deterministic
    if np.any(random):
        vr, dr, mr, qr = variance[random], d[random], mean[random], q[random]
        post_var = vr/(1.+vr*dr)
        post_mean = (mr+vr*qr)/(1.+vr*dr)
        sd = np.sqrt(post_var)
        z = post_mean/sd
        log_mills = -.5*z*z-.5*np.log(2*np.pi)-log_ndtr(z)
        mills = np.exp(np.clip(log_mills,-745.,700.))
        m = post_mean+sd*mills
        vf = np.maximum(1.-mills*(mills+z),0.)
        v = post_var*vf
        tail = z < -10.
        if np.any(tail):
            x=-z[tail]
            m[tail]=sd[tail]*(1/x-2/x**3+10/x**5-74/x**7+706/x**9)
            v[tail]=post_var[tail]*np.maximum(
                1/x**2-6/x**4+50/x**6-518/x**8+6354/x**10,0.)
        amp_mean[random]=m
        amp_var[random]=v
    return amp_mean,amp_var


def integrate_phase_amplitude(qa, qb, daa, dab, dbb, mu0, var0,
                              halfwidth, order=33, return_diagnostics=False):
    """Integrate amplitude analytically and uniform phase by adaptive quadrature.

    Sufficient statistics are vectorized over candidates: ``q(phi)=qa+phi*qb``
    and ``d(phi)=daa+2*phi*dab+phi**2*dbb``. The nonnegative Gaussian
    amplitude prior is marginalized analytically at each quadrature point. A
    local untruncated joint Gaussian mode chooses the center and scale for an
    asinh phase coordinate; this affects quadrature placement only. The
    single ``order``-point Gauss-Legendre rule is applied to the transformed
    phase interval.

    Returns ``(logBF[K], means[K,2], covariance[K,2,2])`` for ``[a,a*phi]``.
    Covariances include within-phase amplitude variance and between-phase
    dispersion. Phase remains a quadrature approximation; these are exact
    moments of that numerical mixture, not a claim that it is Gaussian.
    ``return_diagnostics=True`` appends center/scale/order metadata.
    """
    arrays=np.broadcast_arrays(*[np.asarray(v,dtype=float)
                                 for v in (qa,qb,daa,dab,dbb,mu0,var0)])
    qa_,qb_,daa_,dab_,dbb_,mu_,var_=arrays
    scalar=qa_.ndim==0
    shape=qa_.shape
    qa_,qb_,daa_,dab_,dbb_,mu_,var_=[x.reshape(-1) for x in arrays]
    if not all(np.isfinite(x).all() for x in (qa_,qb_,daa_,dab_,dbb_,mu_,var_)):
        raise ValueError("statistics and amplitude-prior parameters must be finite")
    if np.any(var_<0.):
        raise ValueError("amplitude prior variance must be nonnegative")
    if np.any(daa_<0.) or np.any(dbb_<0.):
        raise ValueError("diagonal response statistics must be nonnegative")
    gram_det=daa_*dbb_-dab_*dab_
    gram_scale=np.maximum(1.,daa_*dbb_+dab_*dab_)
    if np.any(gram_det < -1e-9*gram_scale):
        raise ValueError("response Gram statistics [[daa,dab],[dab,dbb]] must be PSD")
    half=float(halfwidth)
    nquad=int(order)
    if not np.isfinite(half) or half<0.:
        raise ValueError("halfwidth must be finite and nonnegative")
    if nquad<3 or float(order)!=nquad:
        raise ValueError("order must be an integer of at least 3")
    K=len(qa_)
    centers=np.zeros(K)
    scales=np.full(K,max(half,np.finfo(float).tiny))
    if half==0.:
        logbf=np.asarray(_positive_log_evidence(qa_,daa_,mu_,var_),float)
        amp_mean,amp_var=_positive_amplitude_moments(qa_,daa_,mu_,var_)
        means=np.column_stack((amp_mean,np.zeros(K)))
        covs=np.zeros((K,2,2)); covs[:,0,0]=amp_var
    else:
        # Closed 2x2 inverse for the mode covariance and its phase delta method.
        positive_var=var_>0.
        precision_aa=np.zeros(K)
        precision_aa[positive_var]=daa_[positive_var]+1./var_[positive_var]
        determinant=precision_aa*dbb_-dab_*dab_
        usable=positive_var & (precision_aa>0.) & (determinant>0.)
        mode_a=np.zeros(K); mode_b=np.zeros(K)
        cov_aa=np.zeros(K); cov_ab=np.zeros(K); cov_bb=np.zeros(K)
        cov_aa[usable]=dbb_[usable]/determinant[usable]
        cov_ab[usable]=-dab_[usable]/determinant[usable]
        cov_bb[usable]=precision_aa[usable]/determinant[usable]
        nat_a=np.zeros(K); nat_a[positive_var]=qa_[positive_var]+mu_[positive_var]/var_[positive_var]
        nat_b=qb_
        mode_a[usable]=cov_aa[usable]*nat_a[usable]+cov_ab[usable]*nat_b[usable]
        mode_b[usable]=cov_ab[usable]*nat_a[usable]+cov_bb[usable]*nat_b[usable]
        usable &= (mode_a>0.) & np.isfinite(mode_a) & np.isfinite(mode_b)
        raw_phase=np.zeros(K)
        raw_phase[usable]=mode_b[usable]/mode_a[usable]
        centers[usable]=np.clip(raw_phase[usable],-half,half)
        phi_var=np.zeros(K)
        phi_var[usable]=(cov_bb[usable]+centers[usable]**2*cov_aa[usable]
                         -2*centers[usable]*cov_ab[usable])/(mode_a[usable]**2)
        usable &= (phi_var>0.) & np.isfinite(phi_var)
        scales[usable]=np.minimum(np.sqrt(phi_var[usable]),half)

        # At a clipped phase boundary, use the local one-sided log-evidence
        # slope to narrow the quadrature scale when the likelihood is sharper.
        edge=usable & ((centers==-half)|(centers==half))
        if np.any(edge):
            pc=centers[edge]
            qc=qa_[edge]+pc*qb_[edge]
            dc=daa_[edge]+2*pc*dab_[edge]+pc*pc*dbb_[edge]
            am,av=_positive_amplitude_moments(qc,dc,mu_[edge],var_[edge])
            deriv=am*qb_[edge]-(av+am*am)*(dab_[edge]+pc*dbb_[edge])
            good=np.isfinite(deriv)&(np.abs(deriv)>0.)
            edge_ids=np.flatnonzero(edge)
            scales[edge_ids[good]]=np.minimum(scales[edge_ids[good]],1./np.abs(deriv[good]))
        scales=np.maximum(scales,np.finfo(float).tiny)

        nodes,legendre_w=_legendre_rule(nquad)
        u_lo=np.arcsinh((-half-centers)/scales)
        u_hi=np.arcsinh((half-centers)/scales)
        # One 33-node rule spans the transformed interval. Centering and
        # scaling place a narrow likelihood mode near the dense central nodes.
        u=.5*(u_hi-u_lo)[:,None]*nodes[None,:]+.5*(u_hi+u_lo)[:,None]
        quadrature_w=.5*(u_hi-u_lo)[:,None]*legendre_w[None,:]
        phase=centers[:,None]+scales[:,None]*np.sinh(u)
        abs_u=np.abs(u)
        log_jac=np.log(scales)[:,None]+abs_u-np.log(2.)+np.log1p(np.exp(-2*abs_u))
        qphi=qa_[:,None]+phase*qb_[:,None]
        dphi=daa_[:,None]+2*phase*dab_[:,None]+phase*phase*dbb_[:,None]
        tol=1e-9*np.maximum(1.,daa_[:,None]+np.abs(2*phase*dab_[:,None])
                             +phase*phase*dbb_[:,None])
        if np.any(dphi < -tol):
            raise ValueError("phase-dependent response energy became negative")
        dphi=np.maximum(dphi,0.)
        log_bf_phi=_positive_log_evidence(qphi,dphi,mu_[:,None],var_[:,None])
        log_quad=np.full_like(quadrature_w,-np.inf)
        positive_w=quadrature_w>0.
        log_quad[positive_w]=np.log(quadrature_w[positive_w])
        log_integrand=log_quad+log_jac-np.log(2*half)+log_bf_phi
        row_max=np.max(log_integrand,axis=1)
        logbf=row_max+np.log(np.sum(np.exp(log_integrand-row_max[:,None]),axis=1))
        posterior_w=np.exp(log_integrand-logbf[:,None])

        amp_mean,amp_var=_positive_amplitude_moments(qphi,dphi,mu_[:,None],var_[:,None])
        component=np.stack((amp_mean,phase*amp_mean),axis=-1)
        means=np.einsum("kn,kni->ki",posterior_w,component)
        centered=component-means[:,None,:]
        second_factor=np.stack((np.ones_like(phase),phase,phase,phase*phase),axis=-1).reshape(K,nquad,2,2)
        within=amp_var[:,:,None,None]*second_factor
        covs=np.einsum("kn,knij->kij",posterior_w,
                       within+centered[:,:,:,None]*centered[:,:,None,:])
        covs=.5*(covs+np.swapaxes(covs,1,2))

    result=(logbf.reshape(shape),means.reshape(shape+(2,)),covs.reshape(shape+(2,2)))
    if scalar:
        result=(float(result[0]),result[1].reshape(2),result[2].reshape(2,2))
    if return_diagnostics:
        diagnostics={"phase_center":centers.reshape(shape),"phase_scale":scales.reshape(shape),
                     "quadrature_order":nquad,"quadrature_panels":1,"phase_halfwidth":half}
        if scalar:
            diagnostics={k:(float(v) if np.ndim(v)==0 else np.asarray(v).reshape(()).item())
                         for k,v in diagnostics.items()}
        return (*result,diagnostics)
    return result
