"""Gaussian marginal evidence for physical trajectories with OU recovery torque."""
import numpy as np
from scipy.linalg import solve_triangular
from scipy.special import logsumexp

from models.iekf_reader import diff
from models.minimax_sites import PlantModes
from models.physical_profile import ARRIVAL_SCALE,CHANNEL_SCALE

DIMENSION=192
WINDOW=87
TAU=.6
SIGMA=.005
KNOT=5


def aggregate(values):
    centered=values-values[:12].mean(axis=0)
    parts=(*np.split(centered[12:27],3),*np.split(centered[27:87],3))
    return np.concatenate([part.mean(axis=0) for part in parts])


def observation(report,onset):
    window=report[onset-12:onset+75]
    if onset<12 or len(window)!=WINDOW or not (window[:,:,4]==1).all():
        raise ValueError("incomplete fixed onset window")
    values=window[:,:,:4].reshape(WINDOW,32).astype(float)
    return aggregate(diff(values,values[11])/CHANNEL_SCALE)/np.sqrt(96.)


def generator_basis(grid):
    weights=.5*(abs(grid.y)+abs(grid.y.T))
    np.fill_diagonal(weights,0.)
    lap=np.diag(weights.sum(axis=1))-weights
    hidden=np.setdiff1d(np.arange(grid.n),grid.gb)
    reduced=lap[np.ix_(grid.gb,grid.gb)]-lap[np.ix_(grid.gb,hidden)]@np.linalg.solve(
        lap[np.ix_(hidden,hidden)],lap[np.ix_(hidden,grid.gb)])
    _,vectors=np.linalg.eigh(reduced)
    return vectors[:,:4]


def correction_curve(profile,bus,logs,duration):
    # The frozen discrepancy bank contains phase averages. Reconstruct its piecewise
    # constant time curve before applying the same fixed-window observation operator.
    summary=profile.discrepancy(bus,logs,duration).reshape(9,32)
    curve=np.zeros((WINDOW,32))
    for k in range(75):
        if k<duration:
            index=min(2,int(3*k/duration))
        else:
            index=3+min(5,(k-duration)//10)
        curve[k+12]=summary[index]
    return aggregate(curve)/np.sqrt(96.)


def conditional_model(grid,profile,basis,bus,rscale,xscale,duration):
    logs=np.log([rscale,xscale])
    modes=PlantModes(grid,bus,np.r_[0.,0.,logs/.2])
    # 40 arrival and 10 clearance coordinates, then four stationary OU coordinates
    # and four innovations per recovery knot. All coordinates have N(0,I) priors.
    knots=(WINDOW-(12+duration)+KNOT-1)//KNOT
    columns=50+4*(1+knots)
    sensitivity=np.zeros((40,columns))
    sensitivity[:,:40]=np.diag(ARRIVAL_SCALE)
    eta=np.zeros((4,columns))
    eta[:,50:54]=SIGMA*np.eye(4)
    state=grid.x0.copy()
    values,derivatives=[],[]
    decay=np.exp(-KNOT/(30*TAU))
    innovation=SIGMA*np.sqrt(1-decay**2)
    knot=0
    for k in range(WINDOW):
        if k==12+duration:
            sensitivity[30:40,40:50]=.03*np.eye(10)
        mode=modes.fault if 12<=k<12+duration else modes.normal
        value,jac=grid.measure(state,mode)
        values.append(value)
        derivatives.append((jac@sensitivity)/CHANNEL_SCALE[:,None])
        state,transition=grid.step(state,mode)
        sensitivity=transition@sensitivity
        if k>=12+duration:
            # A piecewise-constant stochastic torque drives the linearized swing
            # equation. Propagation of its state response uses the model Jacobian.
            sensitivity[10:20]+=basis@eta/(30*grid.mass[:,None])
            if (k-(12+duration)+1)%KNOT==0:
                eta*=decay
                start=54+4*knot
                eta[:,start:start+4]+=innovation*np.eye(4)
                knot+=1
    mean=aggregate(diff(np.array(values),values[11])/CHANNEL_SCALE)/np.sqrt(96.)
    mean+=correction_curve(profile,bus,logs,duration)
    response=aggregate(np.array(derivatives))/np.sqrt(96.)
    deterministic=np.eye(DIMENSION)+response[:,:50]@response[:,:50].T
    stochastic=deterministic+response[:,50:]@response[:,50:].T
    return mean,np.linalg.cholesky(deterministic),np.linalg.cholesky(stochastic)


def log_likelihood(means,factors,observation):
    values=[]
    for mean,factor in zip(means,factors,strict=True):
        residual=solve_triangular(factor,observation-mean,lower=True,check_finite=False)
        values.append(-.5*(residual@residual+2*np.log(np.diag(factor)).sum()+DIMENSION*np.log(2*np.pi)))
    return np.array(values)


def tensor_posterior(log_likelihoods,log_prior):
    joint=np.asarray(log_likelihoods)+np.asarray(log_prior)
    normalizer=logsumexp(joint)
    return np.exp(joint-normalizer),float(normalizer)


def location_set(probabilities,q,minimum_singleton=.95):
    if q is None:
        return list(range(1,40))
    sites=(np.flatnonzero(-np.log(np.maximum(probabilities,1e-300))<=q)+1).tolist()
    if len(sites)==1 and probabilities[sites[0]-1]<minimum_singleton:
        sites=sorted(set(sites)|set((np.argsort(-probabilities,kind="stable")[:2]+1).tolist()))
    return sites
