"""Local unknown variance for each mechanical edge. Reuse the ten nominal directions."""
import numpy as np
from scipy.linalg import cholesky,solve_triangular
from functools import lru_cache
from models import paired_boundaries as pb


@lru_cache(maxsize=64)
def root(key,covariance):
    ids = np.tile(key,len(pb.TAU))
    cov = np.frombuffer(covariance,dtype=np.float64).reshape(175,175)
    return cholesky(cov[np.ix_(ids,ids)],lower=True)


def student(a,bank,pack):
    keys,front,joined,gaps = pack
    _,live,_,p = pb.observations(a)
    channels = tuple(bool(v) for v in live[:,:7].all(0))
    keep = np.tile(channels,len(pb.TAU))
    if not keep.any():
        return pack
    l = root(channels,bank["cov"].astype(np.float64).tobytes())
    white = solve_triangular(l,p[:,keep].T,lower=True,check_finite=False)
    energy = np.sum(white**2,axis=0)[:,None]
    signed = pb.mechanical(p,live,bank)
    from scipy.ndimage import maximum_filter1d
    step = pb.observations(a)[2]
    jump = maximum_filter1d(np.linalg.norm(step[:,3::4],axis=1),size=39,origin=2)
    signed[jump>10] = 0.
    signed[:12] = signed[-13:] = 0.
    n = int(keep.sum())
    residual = np.maximum(energy-signed**2,0.)
    # Positive scaling leaves sign unchanged. Protect against vanishing estimated variance.
    score = signed/np.sqrt(np.maximum(residual/(n-1),1.))
    start = np.maximum(score,0.)
    return keys,{**front,3:start},{**joined,3:pb.pair(start,np.maximum(-score,0.),3)},gaps
