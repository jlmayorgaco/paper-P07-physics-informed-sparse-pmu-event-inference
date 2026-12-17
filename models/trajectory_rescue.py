"""Retrospective finite-input test for a weak mechanical response after a stable prefix."""
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from models import prefix_recovery as pr
from models import split_recovery as split

PRE, LENGTH = 18, 90
T = np.arange(LENGTH)
DELAY = np.maximum(T[None,:] - pr.tr.D[:,None], 0)
WEIGHT = np.exp(-T / 48.)
# Conservative scales (degrees), with a separate scale for the weak terminal current.
SIGMA = np.array([.005]*7+[.020])
MAX_ERROR = .125


def step_bank(eq, angle39):
    """Current angles in degrees for a sustained 0.1 pu torque, at five equilibria."""
    H = np.concatenate([eq["H"]*pr.ANGLE_UNIT,angle39[:,None]],axis=1)
    v = eq["Gamma"]
    h = [np.zeros((len(v),8,10))]
    for _ in T[1:]:
        h.append(h[-1]+.1*(H@v))
        v = eq["F"]@v
    return np.stack(h, axis=1)


def candidates(a, calls, live):
    """No prior motion, no unresolved switching jumps and no competing event nearby."""
    theta = np.unwrap(np.where(live,a[:,:,3],0.).astype(float),period=360.,axis=0)
    scan = np.arange(45,len(a)-LENGTH+1)
    for event in calls:
        if event["code"]!=5:
            scan = scan[(event["onset"]<scan-PRE)|(event["onset"]>=scan+LENGTH)]
    if not len(scan):
        return
    jump = np.linalg.norm(pr.pb.observations(a)[2][:,3::4],axis=1)
    scan = scan[sliding_window_view(jump,PRE+LENGTH)[scan-PRE].max(1)<=10.]
    if not len(scan):
        return
    valid = sliding_window_view(live,PRE+LENGTH,axis=0)[scan-PRE].all(-1)
    for mask in np.unique(valid,axis=0):
        if mask.sum()<5:
            continue
        rows = scan[np.all(valid==mask,axis=1)]
        windows = sliding_window_view(theta[:,mask],PRE+LENGTH,axis=0)[rows-PRE].transpose(0,2,1)
        pre = windows[:,:PRE]
        stable = (np.ptp(pre,axis=1)<8*SIGMA[mask]).all(1)
        y = (windows[:,PRE:]-pre.mean(1,keepdims=True))/SIGMA[mask]
        stable &= np.max(abs(y[:,:25]),axis=(1,2))>=8.
        if stable.any():
            yield rows[stable],mask,y[stable]


def search(a, calls, step, include39=True):
    live = pr.pb.sw.phasors(a)[1]
    if not include39:
        live[:,7] = False
    proposals = []
    for rows,mask,y in candidates(a,calls,live):
        h = step[:,mask]/SIGMA[None,mask,None]
        signal = (h[None]-h[DELAY])*WEIGHT[None,:,None,None]
        s = signal.transpose(0,3,1,2).reshape(len(pr.tr.D)*10,-1)
        x = (y*WEIGHT[None,:,None]).reshape(len(rows),-1)
        v = (s*s).sum(1)
        u = x@s.T
        alpha = np.maximum(u,0)/np.maximum(v,1.e-16)
        loss = 1-alpha*u/(x*x).sum(1,keepdims=True)
        for n,t in enumerate(rows):
            idx = loss[n].argmin()
            duration,machine = divmod(idx,10)
            proposals.append((float(np.sqrt(max(0.,loss[n,idx]))),int(t),int(pr.tr.J[machine]),
                              float(.1*alpha[n,idx]),int(pr.tr.D[duration])))
    return sorted(proposals)


def augment(calls, proposals):
    out = [dict(c) for c in calls]
    for error,t,j,amp,d in proposals:
        if error>MAX_ERROR or not .04<=amp<=.20:
            continue
        if any(abs(t-c["onset"])<LENGTH and c["code"]!=5 for c in out):
            continue
        gaps = [c for c in out if c["code"]==5 and abs(c["onset"]-t)<=12]
        if gaps:
            gaps[0].update(code=6,onset=min(t,gaps[0]["onset"]),i=j,j=j)
        else:
            out.append(dict(code=3,onset=t,i=j,j=j,pmu=0))
    return sorted(out,key=lambda e:e["onset"])


class Reader:
    def __init__(self,engine,angle39):
        self.engine = engine
        self.steps = step_bank(engine.reader.eq,angle39)

    def step(self,a):
        k,w = pr.tr.operating_point(a,self.engine.reader.eq)
        return (1-w)*self.steps[k]+w*self.steps[k+1]

    def read(self,a,controls=False):
        calls = split.read(a,self.engine)
        step = self.step(a)
        full = augment(calls,search(a,calls,step))
        if controls:
            return dict(path=full,AF=calls,seven=augment(calls,search(a,calls,step,False)))
        return full
