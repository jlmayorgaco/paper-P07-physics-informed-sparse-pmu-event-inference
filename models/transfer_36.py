"""Equilibrium-conditioned generator transfer and finite-pulse profile. No simulator."""
import numpy as np
from scipy.linalg import solve
from models import paired_boundaries as pb

D = np.arange(25,69)
J = np.arange(30,40)


def transfer(old,signals):
    weights = np.zeros((8,*signals.shape))
    for absent in range(8):
        keep = np.tile(np.arange(7)!=absent,len(pb.TAU))
        weights[absent][:,keep] = solve(old["cov"][np.ix_(keep,keep)],
                                         signals[:,keep].T,assume_a="pos").T
    return dict(old,sites=np.column_stack([3+0*J,J,J]),signals=signals,weights=weights)


def harmonic(old,edges):
    lap = np.zeros((39,39))
    for e in edges:
        v = np.eye(39)[e["bus1"]-1]-np.eye(39)[e["bus2"]-1]
        lap += np.outer(v,v)/(e["x"]*e["tap"])
    known = old["sites"][:,1]-1
    free = np.setdiff1d(np.arange(39),known)
    x = np.zeros((39,175))
    x[known] = old["signals"]
    x[free] = solve(lap[np.ix_(free,free)],-lap[np.ix_(free,known)]@x[known],assume_a="pos")
    return transfer(old,x[J-1])


def dictionary(eq):
    # Increment during report k under a unit step, starting at boundary report 0.
    v = eq["Gamma"]
    obs = [np.zeros((len(v),7,10))]
    for k in range(1,int(D[-1]+max(pb.TAU))+1):
        obs.append(eq["H"]@v)
        v = eq["F"]@v
    return np.stack(obs,axis=1)*.1


def operating_point(a,eq):
    # Project live startup terminal currents onto the piecewise-linear power-flow curve.
    keep = (a[:45,:,4]==1).all(0)
    if not keep.any():
        return 2,0.
    x = np.median(a[:45,keep,2],axis=0)
    y = eq["current"][:,keep]
    delta = np.diff(y,axis=0)
    residual = x-y[:-1]
    alpha = np.clip((delta*residual).sum(1)/np.maximum((delta**2).sum(1),1.e-12),0.,1.)
    i = int(((residual-alpha[:,None]*delta)**2).sum(1).argmin())
    return i,float(alpha[i])


def physical(old,obs,point):
    i,w = point
    h = (1-w)*obs[i]+w*obs[i+1]
    on = h[pb.TAU.clip(min=0)].reshape(-1,10)
    off = h[D[:,None]+pb.TAU].reshape(len(D),-1,10)-on
    return dict(transfer(old,on.T),off=off)


def profile(a,bank,pack,calls):
    """Re-rank accepted mechanical calls only. A common amplitude drives both edges."""
    physical_calls = [e for e in calls if e["code"] in (3,6)]
    if not physical_calls:
        return calls
    _,live,_,y = pb.observations(a)
    keep = np.tile(live[:,:7].all(0),len(pb.TAU))
    if not keep.any():
        return calls
    s = bank["signals"][:,keep]
    r = bank["off"][:,keep,:].transpose(0,2,1)
    w = solve(bank["cov"][np.ix_(keep,keep)],np.vstack((s,r.reshape(-1,len(s[0])))).T,
              assume_a="pos").T
    v = (s*w[:10]).sum(1)+(r*w[10:].reshape(r.shape)).sum(2)
    out = []
    for e in calls:
        if e["code"] not in (3,6):
            out.append(e)
            continue
        t = np.arange(max(e["onset"]-8,12),min(e["onset"]+9,len(y)-13))
        b = t[:,None]+D
        safe = np.minimum(b,len(y)-1)
        # Only proposals with admissible, signed and non-vetoed edges.
        ok = (b[:,:,None]<len(y)-13) & (pack[1][3][t,None,:]>0)
        # a nonzero negative response can be identified from its signed score and jump veto
        back = pb.mechanical(y,live,bank)
        from scipy.ndimage import maximum_filter1d
        step = pb.observations(a)[2]
        jump = maximum_filter1d(np.linalg.norm(step[:,3::4],axis=1),size=39,origin=2)
        ok &= (back[safe]<0) & (jump[safe,None]<=10)
        u = (y[t][:,keep]@w[:10].T)[:,None,:]+np.einsum(
            "tdk,djk->tdj",y[safe][:,:,keep],w[10:].reshape(r.shape))
        z = np.where(ok,u/np.sqrt(np.maximum(v,1.e-12)),-np.inf)
        if not z.size or z.max()<=0:
            out.append(e)
            continue
        _,_,k = np.unravel_index(z.argmax(),z.shape)
        out.append(dict(e,i=int(J[k]),j=int(J[k])))
    return out
