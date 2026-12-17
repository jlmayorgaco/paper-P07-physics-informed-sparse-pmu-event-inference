"""One follow-up. Condition opening signatures on startup currents and preserve admitted sites."""
import numpy as np
from models import torque_endpoints as ep
from models import joint_motion as jm


class OperatingGrid(ep.Grid):
    def __init__(self,case,demand):
        self.demand = demand
        super().__init__(case)

    def power_flow(self,case):
        self.load *= self.demand
        return super().power_flow(case)


def dictionary(case,old,levels):
    seen = set(map(tuple,old["step_keys"]))
    curves = []
    keys = None
    for level in levels:
        grid = OperatingGrid(case,float(level))
        pre = grid.measure(grid.x0,grid.mode(ep.NORMAL))[0]
        steps = list(old["step"])
        labels = list(old["step_keys"])
        for i,j in sorted(grid.stamps):
            key = (2,i,j)
            if key in seen:
                continue
            post = grid.measure(grid.x0,grid.mode(key))[0]
            v = (post-pre)/ep.CHANNEL_SCALE/np.tile(ep.SCALE,8)
            v[-1] = 0.
            steps.append(np.r_[-.5*v,v])
            labels.append(key)
        if keys is not None:
            np.testing.assert_array_equal(keys,labels)
        keys = np.asarray(labels)
        curves.append(steps)
    return keys,np.asarray(curves)


def operating(a,eq,curves):
    i,w = jm.path.pr.tr.operating_point(a,eq)
    return (1-w)*curves[i]+w*curves[i+1]


def estimate(full,small,origin,admitted):
    z,amp = full
    peak,other = float(z.max()),float(small[0].max())
    info = dict(peak=peak,alternate=other)
    if min(peak,other)<=0:
        return None,dict(info,reason="score")
    a,b = ep.weights(*full),ep.weights(*small)
    w = .5*(a+b)
    if admitted is not None:
        # A declared generator fixes the source but leaves a local interval of possible times.
        j = admitted["i"]-30
        p = w[:,:,j]
        q = np.zeros((len(ep.START),ep.STOP.max()+1))
        ix = np.arange(len(ep.START))[:,None]
        q[ix,ep.STOP] = p
        support = ep.uniform_filter(q,17,mode="constant")[ix,ep.STOP]*289
        select = abs(origin+ep.START-admitted["onset"])<=4
        if not select.any():
            return None,dict(info,reason="outside")
        score = np.where(select[:,None],support,-1.)
        t,d = np.unravel_index(np.where(score>=score.max()-1e-10,p,-1.).argmax(),p.shape)
        mass = float(support[t,d])
    else:
        if peak<ep.CUT or (peak<14 and other<20):
            return None,dict(info,reason="score")
        t,d,j,mass = ep.best(w)
        x,y = ep.best(a),ep.best(b)
        if (x[2]!=y[2] or abs(x[0]-y[0])>8 or abs(ep.STOP[x[:2]]-ep.STOP[y[:2]])>8):
            return None,dict(info,reason="unstable")
    t0,t1 = int(origin+ep.START[t]),int(origin+ep.STOP[t,d])
    keep = (abs(ep.START[:,None]-ep.START[t])<=8)&(abs(ep.STOP-ep.STOP[t,d])<=8)
    support = float(w[keep].sum())
    info.update(support=support,site_mass=mass,site=30+j,start=t0,end=t1,
                amplitude=float(amp[t,d,j]))
    if admitted is None and (support<.55 or not .055<=amp[t,d,j]<=.15):
        return None,dict(info,reason="support")
    if admitted is not None and mass<.05:
        return None,dict(info,reason="support")
    return dict(code=3,onset=t0,end=t1,i=30+j,j=30+j,pmu=0),dict(info,reason="accepted")


class Reader(ep.Reader):
    """One sequential record at a time. Interpolate the 38 analytical line signatures."""
    def __init__(self,joint,case):
        engine = joint.previous.engine.reader
        self.keys,self.curves = dictionary(case,engine.old,engine.eq["load"])
        super().__init__(joint,case)
        np.testing.assert_array_equal(engine.old["step_keys"],self.keys)

    def read(self,a,controls=False):
        engine = self.joint.previous.engine.reader
        engine.old["step"] = operating(a,engine.eq,self.curves)
        cmp = self.controls.read(a,True) if controls else {}
        path = cmp["path"] if controls else self.joint.previous.read(a)
        out,log = list(path),[]
        for line in path:
            if line["code"]!=2:
                continue
            item = jm.interval(a,line)
            if item is None:
                log.append(dict(reason="coverage"))
                continue
            origin,mask,y = item
            others = [p for p in path if p is not line and origin-12<=p["onset"]<origin+jm.LENGTH]
            if len(others)>1 or any(p["code"]!=3 for p in others):
                log.append(dict(reason="competing"))
                continue
            admitted = others[0] if others else None
            point = jm.path.pr.tr.operating_point(a,engine.eq)
            full = self.joint.bank(mask,True).profile(y,point)
            alt = self.alt(mask).profile(y,point)
            call,info = estimate(full,alt,origin,admitted)
            if call and all(p is admitted or abs(p["onset"]-call["onset"])>36 for p in out):
                if admitted is not None:
                    out.remove(admitted)
                out.append(call)
            log.append(dict(info,origin=origin,fallback=bool(others and not call)))
        out.sort(key=lambda p:p["onset"])
        return dict(**cmp,endpoints=out,trace=log) if controls else out
