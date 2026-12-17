"""One follow-up timing rule. Preserve the joint detector and location; average over durations."""
import numpy as np
from models import joint_motion as jm

TEMP = .04
MIN_SUPPORT = .65
METHODS = ("average","joint","path")


def timing(z,call,origin):
    """Conditional mean time at the selected generator under relative fit weights."""
    scores = z[:,:,call["i"]-30]
    w = np.exp((scores/scores.max()-1)/TEMP).sum(axis=1)
    w /= w.sum()
    mean = int(np.rint(jm.START@w))
    if w[abs(jm.START-mean)<=8].sum()<MIN_SUPPORT:
        return None
    if abs(origin+mean-call["onset"])>8:
        return None
    return dict(call,onset=int(origin+mean))


class Reader:
    def __init__(self,joint):
        self.joint = joint

    def read(self,a,controls=False):
        joint = self.joint
        path = joint.previous.read(a)
        first,second = list(path),list(path)
        for line in path:
            if line["code"]!=2:
                continue
            item = jm.interval(a,line)
            if item is None:
                continue
            origin,mask,y = item
            if any(c is not line and origin-12<=c["onset"]<origin+jm.LENGTH for c in path):
                continue
            point = jm.path.pr.tr.operating_point(a,joint.previous.engine.reader.eq)
            z,amp = joint.bank(mask,True).profile(y,point)
            p = jm.decide(z,amp,origin,True)
            if not p or any(abs(c["onset"]-p["onset"])<=36 for c in first):
                continue
            first.append(p)
            q = timing(z,p,origin)
            if q and all(abs(c["onset"]-q["onset"])>36 for c in second):
                second.append(q)
        first.sort(key=lambda e:e["onset"])
        second.sort(key=lambda e:e["onset"])
        return dict(joint=first,average=second,path=path) if controls else second
