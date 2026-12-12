"""Forensic source scores from paired interventions and free recovery controls.

No simulator, test metadata, other records or oracle times enter infer().
"""
import numpy as np
from scipy.linalg import solve
from scipy.special import logsumexp

from models.iekf_grid import DURATION, PMUS
from models.seven_windows import CLOCK, suppress

SCALE = np.array([.65,.55,.75,.06])
BUSES = [35,36]
DURATIONS = [24,30,36]
SHIFTS = np.arange(-18,19)


def increments(y,m):
    dy = np.diff(y,axis=0,prepend=y[:1])/SCALE
    return dy*(m & np.roll(m,1,axis=0))[...,None]


def edges(dy,t,d):
    off = np.array([0,1,2,d,d+1,d+2])
    return dy[np.asarray(t)[:,None]+off].reshape(len(t),-1)


def torque(x,t):
    v = (x[np.asarray(t)[:,None]+np.arange(-24,96)]/SCALE)
    a = v.reshape(len(t),40,3,8,4).mean(2)
    a -= a[:,:6].mean(1,keepdims=True)
    return (a[:,1:]-.82*a[:,:-1]).reshape(len(t),-1)


def fit(records,W,*,recovery=True):
    # Paired controls are available only at training time.
    paired = {(b,f):y for b,f,y,m,events in records}
    pulses, steps, background = {}, {}, []
    for b,f,y,m,events in records:
        for e in events:
            t,c = e["onset"],e["code"]
            if c in (1,2,4):
                i,j = sorted((e["a"],e["b"])) if c==2 else (e["bus"],)*2
                steps.setdefault((c,i,j),[]).append(edges(increments(y,m),[t],DURATION[c])[0])
            if c==3 and f in ("line35","line36"):
                pulses.setdefault((e["duration"],e["bus"]),[]).append(
                    torque(y-paired[b,"line_only"],t-SHIFTS)/(e["strength"]/.1))
        if f=="quiet" or (recovery and f in ("line_only","isolated_fault","load_fault","mechanical_load")):
            first = events[-1]["end"]+27 if events else 69
            times = np.arange(first,625,4)
            if len(times):
                background.append(torque(y,times))
    keys = sorted(steps)
    mu = np.array([np.median(steps[k],axis=0) for k in keys])
    s = np.array([np.mean(pulses[d,i],axis=0) for d in DURATIONS for i in BUSES])
    B = np.concatenate(background)
    # Regularized precision on complete PMU paths. Separate solves for one missing terminal.
    C = B.T@B/len(B)
    rank = np.arange(len(C)).reshape(-1,8,4)
    graph_penalty = np.kron(np.eye(len(rank)),np.kron(np.eye(8)-W,np.eye(4)))
    C += .35*np.eye(len(C)) + .1*graph_penalty
    s = s.reshape(-1,len(C))
    weights = np.zeros((9,*s.shape))
    for absent in range(9):
        keep = rank[:,np.arange(8)!=absent].ravel()
        weights[absent][:,keep] = solve(C[np.ix_(keep,keep)],s[:,keep].T,assume_a="pos").T
    return dict(keys=np.array(keys), step=mu, weights=weights, v=(weights*s).sum(2))


def abrupt(y,m,bank):
    dy = increments(y,m)
    calls = []
    for c in (1,2,4):
        take = bank["keys"][:,0]==c
        templates = bank["step"][take]*np.tile(np.repeat(m.any(0),4),6)
        keys = bank["keys"][take]
        # Scan every report for steps, including the two offsets from the common grid.
        for offset in (-1,0,1):
            z = edges(dy,CLOCK+offset,DURATION[c])
            gram = np.sum(templates**2,1)
            scale = (z@templates.T)/gram
            cosine = scale*np.sqrt(gram)/np.maximum(np.linalg.norm(z,axis=1,keepdims=True),1e-9)
            for a,b in np.argwhere((scale>.48)&(scale<1.6)&(cosine>.75)):
                _,i,j = map(int,keys[b])
                calls.append(dict(code=c,i=i,j=j,onset=int(CLOCK[a]+offset),score=float(cosine[a,b])))
    # Instrument bias is local, sustained and has no current phase step.
    idx = CLOCK[:,None] + np.arange(-15,51)
    trace = y[idx]
    delta = trace[:,18:48].mean(1)-.5*(trace[:,:12].mean(1)+trace[:,54:].mean(1))
    bias = (delta[:,:,0]/6+delta[:,:,2]/(25/6))/2
    for a,p in np.argwhere((bias>.65)&(bias<1.45)&(delta[:,:,0]>3.6)&(delta[:,:,2]>2.)
                            &(np.abs(delta[:,:,3])<1.)&m[idx].all(axis=1)):
        calls.append(dict(code=7,i=PMUS[p],j=PMUS[p],onset=int(CLOCK[a]),score=float(bias[a,p])*.5))
    return suppress(calls)


def infer(y,m,bank,*,refine=True):
    jumps = abrupt(y,m,bank)
    gaps = np.argwhere(m[:-1]&~m[1:])+[1,0]
    calls = list(jumps)
    for t,p in gaps:
        calls.append(dict(code=5,i=PMUS[p],j=PMUS[p],onset=int(t)))
    X = torque(y,CLOCK)
    absent = ~m[CLOCK[:,None]+np.arange(-24,96)].all(1)
    sweep = []
    precision = 1/.3**2
    for p in range(9):
        take = (absent.sum(1)==0) if p==8 else ((absent.sum(1)==1)&absent[:,p])
        if not take.any():
            continue
        center = np.arange(6)*len(SHIFTS)+len(SHIFTS)//2
        u = X[take]@bank["weights"][p,center].T
        v = bank["v"][p,center]
        # N(1,.3^2) amplitude prior, exact integral under the local Gaussian model.
        score = .5*((u+precision)**2/(v+precision)-precision-np.log1p(v/precision))
        for t,row,amplitudes in zip(CLOCK[take],score,(u+precision)/(v+precision),strict=True):
            if any(-96<=t-c["onset"]<=63 for c in jumps):
                continue
            best = int(row.argmax())
            if amplitudes[best]<.45 or amplitudes[best]>1.65:
                continue
            i = BUSES[best%2]
            sweep.append(dict(code=3,i=i,j=i,onset=int(t),score=float(row[best]),
                              margin=float(row[best]-row[1-best%2::2].max()),
                              duration=DURATIONS[best//2]))
    candidates = suppress(sweep,96)
    if not refine:
        return calls,candidates
    refined = []
    for candidate in candidates:
        k = int(np.searchsorted(CLOCK,candidate["onset"]))
        p = int(absent[k].argmax()) if absent[k].any() else 8
        u = bank["weights"][p]@X[k]
        v = bank["v"][p]
        score = .5*((u+precision)**2/(v+precision)-precision-np.log1p(v/precision))
        table = score.reshape(3,2,-1)
        marginal = logsumexp(table,axis=(0,2))
        b = int(marginal.argmax())
        d,h = np.unravel_index(table[:,b].argmax(),table[:,b].shape)
        margin = float(marginal[b]-marginal[1-b])
        refined.append(dict(candidate,onset=int(CLOCK[k]+SHIFTS[h]),i=BUSES[b],j=BUSES[b],
                            duration=DURATIONS[d],margin=margin,
                            source_set=[BUSES[b]] if margin>=np.log(19.) else BUSES))
    return calls,refined


def decide(output,threshold):
    calls,mechanical = output
    result = list(calls)
    for c in mechanical:
        if c["score"]<threshold:
            continue
        close = [e for e in calls if e["code"]==5 and abs(e["onset"]-c["onset"])<=8]
        if close:
            gap = close[0]
            result.remove(gap)
            c = dict(c,code=6,pmu=gap["i"],onset=min(c["onset"],gap["onset"]))
        result.append(c)
    return sorted(result,key=lambda z:z["onset"])
