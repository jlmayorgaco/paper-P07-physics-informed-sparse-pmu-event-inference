"""Joint recovery and positive torque fit on one common post-reclosure interval."""
from functools import lru_cache
import numpy as np
from scipy.linalg import solve_triangular, cho_solve
from models import trajectory_rescue as path

LENGTH = 180
START = np.arange(22,96)
STOP = START[:,None]+path.pr.tr.D
TIME = np.arange(LENGTH)
SIGMA = np.tile(path.SIGMA/4,LENGTH)
CUT, TEMP, TIME_MASS = 10.5, .02, .70
METHODS = ("joint","path","peak","smooth")


def angles(a):
    return np.unwrap(np.where(a[:,:,4]==1,a[:,:,3],0.).astype(float),axis=0,period=360.)


def recovery(rows):
    """Second moment of complete line-only responses, offsets 2 to 31 after closure."""
    data = []
    for a,close in rows:
        assert (a[:,:,4]==1).all()
        times = close+np.arange(2,32)[:,None]+TIME
        data.append(angles(a)[times].reshape(30,-1))
    y = np.vstack(data)
    return y.T@y/len(y)


def error_covariance():
    lag = TIME[:,None]-TIME
    k = np.exp(-.5*(lag/4.)**2)
    return np.diag(SIGMA**2)+500*np.kron(k,np.diag(SIGMA[:8]**2))


def responses(engine,phase):
    eq = engine.engine.reader.eq
    h = np.concatenate([eq["H"]*path.pr.ANGLE_UNIT,phase[:,None]],axis=1)
    v = eq["Gamma"]
    q = [np.zeros((5,8,10))]
    for _ in TIME[1:]:
        q.append(q[-1]+.1*(h@v))
        v = eq["F"]@v
    return np.stack(q,axis=1)


def interval(a,line):
    """Anchor the window on the largest phase jump in the line's return range."""
    t = line["onset"]
    y = angles(a)
    valid = path.pr.pb.sw.phasors(a)[1]
    if t+75>len(y):
        return None
    live = valid[t+17:t+75].all(0)
    if live.sum()<5:
        return None
    change = np.linalg.norm(np.diff(y[t+17:t+75,live],axis=0),axis=1)
    origin = t+18+int(change.argmax())+3
    if origin+LENGTH>len(a):
        return None
    mask = valid[origin:origin+LENGTH].all(0)
    if mask.sum()<5:
        return None
    return origin,tuple(mask),y[origin:origin+LENGTH,mask].reshape(-1)


class Bank:
    """Whiten delayed steps once. Subtract the two delayed responses algebraically."""
    def __init__(self,steps,cov,mask):
        keep = np.tile(mask,LENGTH)
        self.L = np.linalg.cholesky(cov[np.ix_(keep,keep)])
        delay = np.arange(STOP.max()+1)
        raw = np.maximum(TIME[None]-delay[:,None],0)
        s = steps[:,raw].transpose(0,1,4,2,3).reshape(5*len(delay)*10,-1)
        sw = solve_triangular(self.L,s[:,keep].T,lower=True).T.reshape(5,len(delay),10,-1)
        self.steps = np.ascontiguousarray(sw)
        by_site = np.ascontiguousarray(sw.transpose(0,2,1,3))
        g = (by_site@by_site.transpose(0,1,3,2)).transpose(0,2,3,1)
        h = (by_site[:-1]@by_site[1:].transpose(0,1,3,2)).transpose(0,2,3,1)
        def norm(x):
            return x[:,START,START][:,:,None]+x[:,STOP,STOP]-2*x[:,START[:,None],STOP]
        self.same = norm(g)
        self.cross = norm(h+h.transpose(0,2,1,3))

    def profile(self,y,point):
        i,w = point
        x = solve_triangular(self.L,y,lower=True)
        p = (self.steps[i:i+2].reshape(-1,len(y))@x).reshape(2,-1,10)
        a = (1-w)*p[0]+w*p[1]
        u = a[START,None]-a[STOP]
        v = (1-w)**2*self.same[i]+w*w*self.same[i+1]+w*(1-w)*self.cross[i]
        v = np.maximum(v,1.e-12)
        z = u/np.sqrt(v)
        err = np.maximum(1.,(x@x-z*z)/(len(x)-1))
        return z/np.sqrt(err),.1*np.maximum(u,0.)/v


def decide(z,amplitude,origin,pooled):
    """Tolerant decision under relative profile weights, not posterior probabilities."""
    peak = float(z.max())
    if peak<CUT:
        return None
    if pooled:
        weight = np.exp((z.max(1)/peak-1)/TEMP)
        windows = np.lib.stride_tricks.sliding_window_view(weight,17,axis=0).sum(-1)
        left,j = np.unravel_index(windows.argmax(),windows.shape)
        if windows[left].sum()<TIME_MASS*weight.sum():
            return None
        t = left+8
    else:
        t,_,j = np.unravel_index(z.argmax(),z.shape)
    d = z[t,:,j].argmax()
    if not .055<=amplitude[t,d,j]<=.15:
        return None
    return dict(onset=int(origin+START[t]),code=3,i=int(30+j),j=int(30+j),pmu=0)


class Reader:
    def __init__(self,previous,phase,cov):
        self.previous = previous
        self.steps = responses(previous,phase)
        self.R = error_covariance()
        self.K = cov
        self.bank = lru_cache(maxsize=2)(self._build)

    def _build(self,mask,joint):
        return Bank(self.steps,self.K+self.R if joint else self.R,mask)

    def decompose(self,y,mask,point,t,d,j):
        """Conditional estimates for one onset, duration and generator index (zero based)."""
        bank = self.bank(mask,True)
        i,w = point
        h = (1-w)*self.steps[i]+w*self.steps[i+1]
        def lag(delay):
            return h[np.maximum(TIME-delay,0)][:,mask,j].reshape(-1)
        s = lag(t)-lag(t+d)
        b = cho_solve((bank.L,True),s)
        alpha = max(0.,float(y@b)/max(float(s@b),1.e-12))
        r = cho_solve((bank.L,True),y-alpha*s)
        keep = np.tile(mask,LENGTH)
        return .1*alpha,self.K[np.ix_(keep,keep)]@r,alpha*s

    def read(self,a,controls=False):
        baseline = self.previous.read(a)
        out = {k:list(baseline) for k in METHODS}
        for line in baseline:
            if line["code"]!=2:
                continue
            item = interval(a,line)
            if item is None:
                continue
            origin,mask,y = item
            if any(c is not line and origin-12<=c["onset"]<origin+LENGTH for c in baseline):
                continue
            point = path.pr.tr.operating_point(a,self.previous.engine.reader.eq)
            for joint in ((True,False) if controls else (True,)):
                z,amp = self.bank(mask,joint).profile(y,point)
                for key in (("joint","peak") if joint else ("smooth",)):
                    p = decide(z,amp,origin,key!="peak")
                    if p and all(abs(c["onset"]-p["onset"])>36 for c in out[key]):
                        out[key].append(p)
        for seq in out.values():
            seq.sort(key=lambda e:e["onset"])
        return out if controls else out["joint"]
