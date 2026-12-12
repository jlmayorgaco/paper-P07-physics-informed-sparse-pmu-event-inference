"""Successor diagnostic: retain amplitude support in the common-window decision."""
import numpy as np
from scipy.special import log_ndtr, logsumexp

from models import seven_contrast as method
from models.seven_windows import CLOCK, phasors


def support_logs(u,v):
    """Full and in-support log evidence, with the same N(1,0.3²) prior."""
    precision = 1/.3**2
    h = v+precision
    mean = (u+precision)/h
    full = .5*(h*mean**2-precision-np.log1p(v/precision))
    a,b = (.45-mean)*np.sqrt(h), (1.65-mean)*np.sqrt(h)
    # For positive tails use survival probabilities to avoid cancellation.
    lo,hi = np.where(a>0,-b,a),np.where(a>0,-a,b)
    log_hi = log_ndtr(hi)
    log_mass = log_hi+np.log(-np.expm1(log_ndtr(lo)-log_hi))
    return full,full+log_mass


def locate_supported(report,bank,threshold):
    """Compare all durations, shifts and buses, including rival amplitudes."""
    y,m = phasors(report)
    calls,candidates = method.infer(y,m,bank,refine=False)
    kept = []
    for c in candidates:
        if c["score"]<threshold:
            continue
        center = c["onset"]
        if center not in CLOCK:
            raise ValueError("unexpected coarse time")
        absent = np.flatnonzero(~m[center-24:center+96].all(axis=0))
        if len(absent)>1:
            raise ValueError("unsupported candidate mask")
        p = int(absent[0]) if len(absent) else 8
        x = method.torque(y,[center])[0]
        full,inside = support_logs(bank["weights"][p]@x,bank["v"][p])
        probability = float(np.exp(logsumexp(inside)-logsumexp(full)))
        # Equal loss for retaining an incompatible pulse or discarding a compatible one.
        if probability<=.5:
            continue
        table = inside.reshape(3,2,-1)
        marginal = logsumexp(table,axis=(0,2))
        b = int(marginal.argmax())
        d,h = np.unravel_index(table[:,b].argmax(),table[:,b].shape)
        margin = float(marginal[b]-marginal[1-b])
        i = method.BUSES[b]
        kept.append(dict(c,onset=int(center+method.SHIFTS[h]),i=i,j=i,
                         duration=method.DURATIONS[d],margin=margin,
                         source_set=[i] if margin>=np.log(19.) else method.BUSES,
                         support=min(1.,probability)))
    return method.decide((calls,kept),threshold)
