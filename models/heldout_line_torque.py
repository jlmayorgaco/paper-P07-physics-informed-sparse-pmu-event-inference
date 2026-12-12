"""Masked conditional likelihood for BUS35/BUS36 torque following an untrained switch."""
from copy import copy

import numpy as np
from scipy.signal import savgol_filter
from scipy.special import logsumexp

from models.iekf_grid import NORMAL, PMUS
from models.iekf_reader import diff
from models.physical_profile import CHANNEL_SCALE

START = 300
CLOCKS = np.arange(START, 406, 3)
LENGTH = 96
STOP = int(CLOCKS[-1])+LENGTH
REC = STOP-144+1
DURATIONS = (24, 30, 36)
BUSES = (35, 36)
LINES = ((16,17), (21,22), (28,29), (6,7))
MASSES = np.array([.95, 1.085, 1.22])
DOSES = np.array([.75, 1., 1.25])
AR = .65
ARMS = ("references","physical_background","physical_torque","hybrid")


def coordinates(report):
    if report.ndim != 3 or report.shape[1:] != (8,5) or len(report)<STOP:
        raise ValueError("incomplete PMU study horizon")
    mask = np.repeat(report[:,:,4]==1,4,axis=1)
    data = report[:,:,:4].astype(float).reshape(-1,32)
    if not np.isfinite(data[mask]).all():
        raise ValueError("nonfinite reported channel")
    clean = np.where(mask,data,0.)
    # One observed reference per channel; an entirely absent channel never enters a solve.
    first = np.argmax(mask,axis=0)
    y = diff(clean,clean[first,np.arange(32)])/CHANNEL_SCALE
    return np.where(mask,y,0.),mask


def centered(values, mask, base):
    counts=mask[base].sum(axis=0)
    mean=(values[base]*mask[base]).sum(axis=0)/np.maximum(counts,1)
    return values-mean


def switch(report_y,mask):
    delta=report_y[1:]-report_y[:-1]
    valid=mask[1:] & mask[:-1]
    jump=np.sqrt((delta**2*valid).sum(axis=1)*32/np.maximum(valid.sum(axis=1),1))
    starts=np.arange(120,255)
    score=np.minimum(jump[starts-1],jump[starts+23])
    ix=int(np.argmax(score))
    return int(starts[ix]),float(score[ix])


def native_curve(grid, mode, duration, length):
    normal=grid.mode(NORMAL)
    state=grid.x0.copy()
    initial=grid.measure(state,normal)[0]
    values=[]
    for t in range(length):
        active=mode if t<duration else normal
        values.append(diff(grid.measure(state,active)[0],initial)/CHANNEL_SCALE)
        state,_=grid.step(state,active)
    return np.asarray(values)


def physics(grid):
    pulses, recoveries, jumps=[],[],[]
    for m in MASSES:
        g=copy(grid)
        g.mass=grid.mass*m
        pulses.append([[native_curve(g,g.mode((3,b,b)),d,LENGTH) for d in DURATIONS] for b in BUSES])
        curves=[native_curve(g,g.mode((2,*line)),24,24+REC) for line in LINES]
        recoveries.append([c[24:] for c in curves])
        jumps.append([c[0] for c in curves])
    return np.asarray(pulses),np.asarray(recoveries).swapaxes(0,1),np.asarray(jumps)[1]


def fit(grid, training):
    """Each training triplet has a switch/quiet twin, BUS35, BUS36, and their metadata."""
    prior,phys_bg,jumps=physics(grid)
    curves=[]
    samples={(b,d):[] for b in BUSES for d in DURATIONS}
    noise=[]
    switches={False:[],True:[]}
    for meta,control,pair in training:
        y,mask=coordinates(control)
        opening,score=switch(y,mask)
        line=meta["context"]!="quiet"
        switches[line].append(score)
        if line:
            rel=opening+24
            path=y[rel:rel+REC]
            path=path-y[opening-18:opening].mean(axis=0)
            curves.append(savgol_filter(path,7,2,axis=0))
        quiet=y[55:115]-y[55:115].mean(axis=0)
        noise.extend(quiet[1:]-AR*quiet[:-1])
        t,d=meta["onset"],meta["duration"]
        for b,report in zip(BUSES,pair,strict=True):
            # Matched control is available for identification in training only.
            change=diff(report[t:t+LENGTH,:,:4].astype(float).reshape(-1,32),
                        control[t:t+LENGTH,:,:4].astype(float).reshape(-1,32))/CHANNEL_SCALE
            samples[b,d].append(((meta["inertia"]-MASSES[1])/.135,change*.1/meta["dose"]))
    values=np.sort(np.unique(switches[False]+switches[True]))
    candidates=(values[1:]+values[:-1])/2
    errors=[sum(np.asarray(switches[False])>v)+sum(np.asarray(switches[True])<=v) for v in candidates]
    threshold=candidates[int(np.argmin(errors))]
    curves=np.array(curves)
    curves-=curves[:,:18].mean(axis=1,keepdims=True)
    _,scale,directions=np.linalg.svd(curves.reshape(len(curves),-1),full_matrices=False)
    bg=(directions[:8]*(scale[:8]/np.sqrt(len(curves)))[:,None]).reshape(-1,REC,32)
    banks=np.empty((2,2,3,3,LENGTH,32))
    for i,b in enumerate(BUSES):
        for j,d in enumerate(DURATIONS):
            xs,ys=zip(*samples[b,d],strict=True)
            x=np.asarray(xs)
            Y=np.asarray(ys)
            xc=x-x.mean()
            data_slope=np.einsum("n,ntc->tc",xc,Y)
            phys_slope=(prior[2,i,j]-prior[0,i,j])/2
            # Identical ridge strength and data in both regressions. Only its prior center changes.
            for k,center in enumerate((0.,phys_slope)):
                slope=(data_slope+3.*center)/(xc@xc+3.)
                for m,xnew in enumerate((-1.,0.,1.)):
                    banks[k,i,j,m]=Y.mean(axis=0)+(xnew-x.mean())*slope
    banks[:,:,:,:,-12:]*=np.linspace(1.,0.,12)[None,None,None,None,:,None]
    cov=np.cov(np.array(noise).T)
    cov=.85*cov+.15*np.diag(np.diag(cov))+.01*np.eye(32)
    return dict(bg=bg,phys_bg=phys_bg,jumps=jumps,torque=banks,cov=cov,switch_threshold=threshold)


def project_background(basis,y,mask,fit_times):
    # Fit a separate intercept for every observed channel under this temporal mask.
    selected=mask[fit_times]
    B=basis[:,fit_times]
    n=np.maximum(selected.sum(axis=0),1)
    means=(B*selected).sum(axis=1)/n
    X=((B-means[:,None])*selected).reshape(len(B),-1)
    offset=(y[fit_times]*selected).sum(axis=0)/n
    response=((y[fit_times]-offset)*selected).ravel()
    coef=np.linalg.solve(X@X.T+32.*np.eye(len(B)),X@response)
    return np.einsum("b,btc->tc",coef,basis-means[:,None])+offset


def backgrounds(model,y,mask):
    opening,score=switch(y[:START],mask[:START])
    if score<=model["switch_threshold"]:
        return np.zeros((2,STOP-START+1,32)),dict(line=None,opening=None,weight=0.)
    release=opening+24
    local=y[release:STOP]
    valid=mask[release:STOP]
    end=START-release
    observed=mask[opening-1]&mask[opening]
    jump=y[opening]-y[opening-1]
    atlas=model["jumps"][:,observed]
    cos=(atlas@jump[observed])/np.maximum(np.linalg.norm(atlas,axis=1),1e-9)
    line=int(cos.argmax())
    bank=model["bg"][:,:len(local)]
    extended=np.concatenate([bank,model["phys_bg"][line,:,:len(local)]/np.sqrt(3.)])
    cut=max(12,2*end//3)
    base=slice(2,cut)
    hold=slice(cut,end)
    ref=project_background(bank,local,valid,base)[hold]
    phys=project_background(extended,local,valid,base)[hold]
    direction=(phys-ref)*valid[hold]
    error=(local[hold]-ref)*valid[hold]
    weight=float(np.clip(np.vdot(direction,error)/(np.vdot(direction,direction)+32.),0.,1.))
    ref=project_background(bank,local,valid,slice(2,end))
    phys=project_background(extended,local,valid,slice(2,end))
    forecasts=[]
    for p in (ref,ref+weight*(phys-ref)):
        forecasts.append(centered(p,valid,slice(end-18,end))[end-1:])
    return np.array(forecasts),dict(line=list(LINES[line]),opening=opening,weight=weight)


class Reader:
    def __init__(self,model):
        self.model=model
        banks=model["torque"].copy().reshape(2,-1,LENGTH,32)
        banks[:,:,1:]-=AR*banks[:,:,:-1].copy()
        self.banks=banks
        self.cache={}

    def terms(self,k,active):
        key=(k,active.tobytes())
        if key not in self.cache:
            means=self.banks[k][:,:,active]
            cov=self.model["cov"][np.ix_(active,active)]
            dual=(means@np.linalg.inv(cov))
            self.cache[key]=(dual,np.sum(dual*means,axis=2))
        return self.cache[key]

    def scores(self,y,mask,k):
        # Marginal precision on present channels, recomputed when the reporting subset changes.
        clocks=CLOCKS-START
        ix=clocks[:,None]+np.arange(LENGTH)
        u=np.zeros((len(clocks),18))
        v=np.zeros_like(u)
        for active in np.unique(mask,axis=0):
            if not active.any():
                continue
            use=(mask==active).all(axis=1)
            dual,energy=self.terms(k,active)
            data=(y[:,active]*use[:,None])[ix]
            u+=np.einsum("jtc,btc->jb",data,dual,optimize=True)
            v+=use[ix]@energy.T
        likelihood=u[:,:,None]*DOSES-.5*v[:,:,None]*DOSES**2
        likelihood=likelihood.reshape(len(clocks),2,3,3,3)
        masses=logsumexp(likelihood,axis=(0,2,3,4))-np.log(len(clocks)*27)
        source=int(masses.argmax())
        clock=logsumexp(likelihood[:,source],axis=(1,2,3)).argmax()
        return dict(score=float(masses[0]-masses[1]),bus=BUSES[source],onset=int(CLOCKS[clock]),
                    detection=float(logsumexp(masses)-np.log(2.)))

    def read(self,report):
        y,mask=coordinates(report)
        forecasts,state=backgrounds(self.model,y,mask)
        curve=centered(y,mask,slice(START-18,START))[START-1:STOP]
        valid=mask[START:STOP] & mask[START-1:STOP-1]
        gaps=[]
        for i,pmu in enumerate(PMUS):
            live=mask[START-1:STOP,4*i]
            for j in np.flatnonzero(live[:-1]&~live[1:]):
                gaps.append((int(j+START),int(pmu)))
        arms={}
        for arm,bg,pulse in zip(ARMS,(0,1,0,1),(0,0,1,1),strict=True):
            residual=curve-forecasts[bg]
            row=self.scores(residual[1:]-AR*residual[:-1],valid,pulse)
            nearby=[(abs(t-row["onset"]),pmu) for t,pmu in gaps if abs(t-row["onset"])<=8]
            row["gap_pmu"]=min(nearby)[1] if nearby else None
            arms[arm]=row
        return dict(arms=arms,state=state)
