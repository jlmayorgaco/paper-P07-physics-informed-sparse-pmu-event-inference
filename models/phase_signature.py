"""Duration-aligned signatures with exact positive-amplitude variable projection."""
import numpy as np

from models.iekf_reader import diff
from models.physical_profile import CHANNEL_SCALE


def signature(report,start,end):
    window=report[start-12:end+60]
    if start<12 or end<=start or len(window)!=12+end-start+60 or not (window[:,:,4]==1).all():
        raise ValueError("incomplete observed-boundary signature")
    values=window[:,:,:4].reshape(-1,32).astype(float)
    values=diff(values,values[11])/CHANNEL_SCALE
    values-=values[:12].mean(axis=0)
    active=np.concatenate([part.mean(axis=0) for part in np.array_split(values[12:12+end-start],3)])
    recovery=np.concatenate([part.mean(axis=0) for part in np.split(values[12+end-start:],6)])
    return np.r_[active/np.sqrt(96.),recovery/np.sqrt(192.)]


def positive_projection(bank,observed):
    energy=np.sum(bank*bank,axis=1)
    if np.any(energy<=0):
        raise ValueError("zero-energy calibrated signature")
    amplitude=np.maximum(0.,bank@observed/energy)
    residual=bank*amplitude[:,None]-observed
    return np.sum(residual*residual,axis=1),amplitude


def score(bank,observed,mode):
    if mode=="fixed":
        return np.sum((bank-observed)**2,axis=1),np.ones((len(bank),1))
    if mode=="shared":
        loss,amplitude=positive_projection(bank,observed)
        return loss,amplitude[:,None]
    if mode!="split":
        raise ValueError("unknown amplitude model")
    active,a=positive_projection(bank[:,:96],observed[:96])
    recovery,r=positive_projection(bank[:,96:],observed[96:])
    return active+recovery,np.column_stack((a,r))
