"""Forensic estimation on one shared post-reclosure window. No plant or label inputs."""
import numpy as np
from functools import lru_cache
from scipy.ndimage import uniform_filter
from models import joint_motion as motion
from models import duration_average
from models.iekf_grid import Grid, NORMAL
from models.physical_profile import CHANNEL_SCALE
from models.seven_contrast import SCALE

START, STOP = motion.START, motion.STOP
D = motion.path.pr.tr.D
RADIUS = 8
TEMP = .04
CUT = 10.5
SUPPORT = .65
METHODS = ("endpoints","joint","average","path")


def expand(old, case):
    """Add the switch response of each absent branch, using the nominal AC operating point."""
    grid = Grid(case)
    y = grid.measure(grid.x0, grid.mode(NORMAL))[0]
    seen = set(map(tuple, old["step_keys"]))
    extra, steps = [], []
    for i,j in sorted(grid.stamps):
        key = (2,i,j)
        if key in seen:
            continue
        post = grid.measure(grid.x0,grid.mode(key))[0]
        delta = (post-y)/CHANNEL_SCALE/np.tile(SCALE,8)
        # Same two curvature rows and terminal-39 convention as paired_boundaries.
        delta[-1] = 0.
        extra.append(key)
        steps.append(np.r_[-.5*delta,delta])
    if not extra:
        return old
    return dict(old,step_keys=np.vstack((old["step_keys"],extra)),
                step=np.vstack((old["step"],steps)))


def weights(z,amp):
    """Normalized profile weights on (start, duration, machine) with a soft amplitude prior."""
    top = float(z.max())
    if not np.isfinite(top) or top<=0:
        return None
    logw = (z/top-1)/TEMP - .5*((amp-.10)/.025)**2
    w = np.exp(logw-logw.max())
    return w/w.sum()


def best(w):
    """Maximize mass for same machine AND both times within tolerance. No wrapping at edges."""
    h = 2*RADIUS+1
    a = np.zeros((len(START),STOP.max()+1,w.shape[2]))
    ix = np.arange(len(START))[:,None]
    a[ix,STOP,:] = w
    # Score only admissible actions (start, end, machine).
    q = uniform_filter(a,(h,h,1),mode="constant")[ix,STOP,:]*h*h
    # Among numerical ties prefer the best local fit, even for near-point masses.
    k = np.argmax(np.where(q>=q.max()-1.e-10,w,-1.))
    t,d,j = np.unravel_index(k,w.shape)
    return int(t),int(d),int(j),float(q[t,d,j])


def decide(z,amp,alternate,origin):
    top = float(z.max())
    if top<CUT:
        return None,dict(peak=top,reason="score")
    # Model averaging over two preassigned nuisance strengths. Same PMU samples.
    alt = weights(*alternate)
    if alt is None:
        return None,dict(peak=top,reason="inconsistent")
    w = .5*(weights(z,amp)+alt)
    t,d,j,mass = best(w)
    selected = ((abs(START[:,None]-START[t])<=RADIUS)&(abs(STOP-STOP[t,d])<=RADIUS))
    support = float(w[selected].sum())
    t0,t1 = int(origin+START[t]),int(origin+STOP[t,d])
    info = dict(peak=top,support=support,site_mass=mass,site=30+j,start=t0,end=t1,
                amplitude=float(amp[t,d,j]))
    if support<SUPPORT:
        return None,dict(info,reason="support")
    if not .055<=amp[t,d,j]<=.15:
        return None,dict(info,reason="amplitude")
    call = dict(code=3,onset=t0,end=t1,i=30+j,j=30+j,pmu=0)
    return call,dict(info,reason="accepted")


class Reader:
    def __init__(self,joint,case):
        engine = joint.previous.engine.reader
        engine.old = expand(engine.old,case)
        self.joint = joint
        self.alt = lru_cache(maxsize=2)(lambda mask:motion.Bank(
            joint.steps,.1*joint.K+joint.R,mask))
        self.controls = duration_average.Reader(joint)

    def read(self,a,controls=False):
        cmp = self.controls.read(a,True) if controls else {}
        path = cmp["path"] if controls else self.joint.previous.read(a)
        out,log = list(path),[]
        for line in path:
            if line["code"]!=2:
                continue
            interval = motion.interval(a,line)
            if interval is None:
                log.append(dict(reason="coverage"))
                continue
            origin,mask,y = interval
            other = [p for p in path if p is not line and
                     origin-12<=p["onset"]<origin+motion.LENGTH]
            if any(p["code"]!=3 for p in other) or len(other)>1:
                log.append(dict(reason="competing"))
                continue
            point = motion.path.pr.tr.operating_point(a,self.joint.previous.engine.reader.eq)
            z,amp = self.joint.bank(mask,True).profile(y,point)
            alt = self.alt(mask).profile(y,point)
            call,info = decide(z,amp,alt,origin)
            if other:
                # Preserve independently admitted pulses. Refit both times and machine only
                # for a compatible declaration. A fallback lacking an end cannot score both.
                if call is None or abs(other[0]["onset"]-call["onset"])>RADIUS:
                    call = None
                    info["fallback"] = True
                else:
                    out.remove(other[0])
            if call is not None and all(abs(c["onset"]-call["onset"])>36 for c in out):
                out.append(call)
            log.append(dict(info,origin=origin))
        out.sort(key=lambda p:p["onset"])
        return dict(**cmp,endpoints=out,trace=log) if controls else out
