"""One-sided Gaussian recovery forecast, then a retrospective two-edge torque test."""
from functools import lru_cache
import numpy as np
from scipy.linalg import solve, cholesky, solve_triangular
from scipy.ndimage import maximum_filter1d
from models import transfer_36 as tr
from models.physical_profile import CHANNEL_SCALE
from models.seven_contrast import SCALE

pb = tr.pb
PRE = 11
M = 7
N = PRE*M
BOUND = .6
RIDGE = .0002
SHRINK = .1
CUT = 5.5
ANGLE_UNIT = CHANNEL_SCALE[3]*SCALE[3]


def past(a):
    """At row t use raw reports t-12..t-1. No phasor, flag or offset at t or later."""
    t = np.arange(len(a))[:,None]
    take = np.maximum(0,t+np.arange(-PRE-1,0))
    valid = a[:,:M,4]==1
    v = np.where(valid,a[:,:M,3],0.).astype(float)
    available = valid[take].all(1)
    p = (np.diff(v[take],axis=1)+180.)%360.-180.
    p = (p/ANGLE_UNIT)*available[:,None,:]
    energy = np.sum(p*p,axis=(1,2))/(PRE*np.maximum(1,available.sum(1)))
    return p.reshape(len(a),N),available,(energy>=BOUND**2).astype(int)


def quiet_enough(step):
    # Same exclusion around switching discontinuities as the predecessor, for evidence only.
    peak = maximum_filter1d(np.linalg.norm(step[:,3::4],axis=1),size=39,origin=2)
    ok = peak<=10.
    ok[:12]=ok[-13:]=False
    return ok


def fit(examples,prior):
    """Second moment from archived torque-free trajectories, never from a trial companion."""
    selected = []
    for a in examples:
        _,live,step,x = pb.observations(a)
        assert live.all()
        active = past(a)[2]
        k = np.arange(len(x))
        selected.append(x[(active==1)&quiet_enough(step)&(k>=45)&(k<=696)])
    z = np.vstack(selected)
    if not len(z):
        raise ValueError("no active recovery data")
    return z.T@z/len(z)+SHRINK*prior+RIDGE*np.eye(z.shape[1]),len(z)


def project(x,cov,signal):
    l = cholesky(cov,lower=True)
    u = solve_triangular(l,signal.T,lower=True)
    u /= np.maximum(np.linalg.norm(u,axis=0),1.e-12)
    y = solve_triangular(l,x.T,lower=True).T
    z = y@u
    residual = (y*y).sum(1,keepdims=True)-z*z
    return z/np.sqrt(np.maximum(1.,residual/(y.shape[1]-1)))


class Forecaster:
    def __init__(self,reader,active):
        self.reader = reader
        self.covs = reader.old["cov"],active
        self.fixed = reader.fixed
        self.condition = lru_cache(maxsize=64)(self._condition)

    def _condition(self,k,mask):
        cov = self.covs[k]
        keep = np.tile(mask,PRE)
        pp = cov[:N,:N][np.ix_(keep,keep)]
        pf = cov[:N,N:][keep]
        gain = solve(pp,pf,assume_a="pos").T
        schur = cov[N:,N:]-gain@pf
        return keep,gain,(schur+schur.T)/2

    def forecast(self,a,pooled=False):
        p,valid,regime = past(a)
        if pooled:
            regime[:] = 1
        mean = np.zeros((len(a),len(pb.TAU)*M-N))
        states = {}
        key = np.column_stack([regime,valid])
        codes,ids = np.unique(key,axis=0,return_inverse=True)
        for idx,(k,*mask) in enumerate(codes):
            if not any(mask):
                continue
            rows = np.flatnonzero(ids.reshape(-1)==idx)
            keep,gain,schur = self.condition(int(k),tuple(map(bool,mask)))
            mean[rows] = p[rows][:,keep]@gain.T
            states[idx] = (int(k),rows,schur)
        return regime,mean,states

    def proposals(self,a,pack,pooled=False):
        regime,mean,states = self.forecast(a,pooled)
        _,live,step,x = pb.observations(a)
        keep = np.tile(live[:,:M].all(0),len(pb.TAU))
        f = keep[N:]
        admissible = quiet_enough(step)
        keys,front,joined,gaps = pack
        start = np.zeros_like(front[3])
        both = start.copy()
        if keep.any():
            for k in np.unique(regime):
                # Hold the onset's noise law fixed at every possible removal.
                back = -project(x[:,keep],self.covs[k][np.ix_(keep,keep)],self.fixed["signals"][:,keep])
                back[~admissible] = 0.
                z = np.zeros_like(start)
                for mode,rows,s in states.values():
                    if mode!=k:
                        continue
                    innovation = x[rows,N:]-mean[rows]
                    z[rows] = project(innovation[:,f],s[np.ix_(f,f)],self.fixed["signals"][:,N:][:,f])
                z[~admissible] = 0.
                start += z.clip(min=0.)
                both += pb.pair(z.clip(min=0.),back.clip(min=0.),3)
        return pb.propose((keys,{**front,3:start},{**joined,3:both},gaps)),regime

    def locate(self,a,calls,regime,bank,pack):
        result = []
        for k in (0,1):
            subset = [v for v in calls if regime[v["onset"]]==k]
            if not subset:
                continue
            if k and any(v["code"] in (3,6) for v in subset):
                reg = tr.transfer(dict(bank,cov=self.covs[k]),bank["signals"])
                result += tr.profile(a,reg,pb.scores(a,reg),subset)
            else:
                result += tr.profile(a,bank,pack,subset)
        return sorted(result,key=lambda e:e["onset"])

    def read(self,a,controls=False):
        point = tr.operating_point(a,self.reader.eq)
        bank = tr.physical(self.reader.old,self.reader.obs,point)
        pack = pb.scores(a,bank)
        cuts = {**self.reader.cuts,3:CUT}
        raw,regime = self.proposals(a,pack)
        proposals = pb.output(pack,raw,cuts)
        output = self.locate(a,proposals,regime,bank,pack)
        if not controls:
            return output
        pooled,always = self.proposals(a,pack,True)
        return dict(prefix=output,shared=tr.profile(a,bank,pack,proposals),
                    pooled=self.locate(a,pb.output(pack,pooled,cuts),always,bank,pack),
                    original_cut=self.locate(a,pb.output(pack,raw,self.reader.cuts),regime,bank,pack))
