"""Full-record windows, PMU masks, graph reduction and engineered features."""
import numpy as np

from models.iekf_reader import diff
from models.iekf_grid import PMUS
from models.physical_profile import CHANNEL_SCALE

CLOCK = np.arange(69, 625, 3)
ASSETS = [(0, 0, 0)] + [(1, i, i) for i in (12, 20, 23, 35)] + [
    (2, 6, 7), (2, 16, 17), (2, 21, 22), (2, 28, 29),
    (3, 35, 35), (3, 36, 36), (4, 8, 8), (4, 21, 21), (4, 27, 27),
    (5, 0, 0), (6, 35, 35), (6, 36, 36), (7, 0, 0)]
CLASSES = np.array([a[0] for a in ASSETS])


def graph(case):
    # Real branch susceptance Laplacian. Eliminate the 31 uninstrumented buses.
    L = np.zeros((39, 39))
    for e in case["Line"]:
        a, b = e["bus1"]-1, e["bus2"]-1
        v = np.eye(39)[a]-np.eye(39)[b]
        L += np.outer(v, v) / (e["x"]*e["tap"])
    p = np.array(PMUS)-1
    u = np.setdiff1d(np.arange(39), p)
    K = L[np.ix_(p,p)] - L[np.ix_(p,u)] @ np.linalg.solve(L[np.ix_(u,u)], L[np.ix_(u,p)])
    W = np.diag(np.diag(K))-K
    D = np.sqrt(W.sum(axis=1))
    return .5*(np.eye(8)+W/np.outer(D,D))


def phasors(report):
    if report.shape != (720, 8, 5):
        raise ValueError("expected a complete 24 s record")
    m = report[:,:,4] == 1
    # Prevent simulator-specific 33 vs 34 frame dropout length from leaking class.
    edges = np.argwhere(m[:-1] & ~m[1:])+[1,0]
    for t, p in edges:
        m[t:t+36,p] = False
    raw = np.where(m[:,:,None], report[:,:,:4], 0.).astype(float).reshape(-1,32)
    if not np.isfinite(raw).all():
        raise ValueError("bad valid measurement")
    first = np.repeat(np.argmax(m, axis=0), 4)
    y = (diff(raw, raw[first, np.arange(32)])/CHANNEL_SCALE).reshape(-1,8,4)
    return np.where(m[...,None], y, 0.), m


def windows(y, m):
    idx = CLOCK[:,None] + np.arange(-18, 72)
    a = y[idx]
    seen = m[idx, :, None]
    baseline = a[:,:15].sum(1) / np.maximum(seen[:,:15].sum(1), 1)
    rel = (a-baseline[:,None]) * seen
    dz = np.diff(a, axis=1, prepend=a[:,:1])
    dz *= seen & np.roll(seen, 1, axis=1)
    dz /= np.array([.65, .55, .75, .06])
    def pool(v):
        return v.reshape(len(idx),30,3,8,-1).mean(2)
    return np.concatenate((np.arcsinh(pool(rel)), np.arcsinh(pool(dz)),
                           3*pool(1.-seen)), axis=-1).astype("float32")


def features(x, W):
    # Time course, edge, release, graph residual, multiband energy and variability.
    rel, change = x[:,:,:,:4], x[:,:,:,4:8]
    residual = np.einsum("ij,btjc->btic", np.eye(8)-W, rel, optimize=True)
    band = np.abs(np.fft.rfft(rel,axis=1))
    parts = [x[:,[5,6,7,9,13,16,19,24]], change[:,5:8].max(1), change[:,5:8].min(1),
             rel.std(1), rel.max(1), rel.min(1), x[:,:,:,8].max(1)]
    for lo, hi in [(0,5),(6,10),(10,15),(16,21),(21,30)]:
        parts.extend((rel[:,lo:hi].mean(1), change[:,lo:hi].std(1), residual[:,lo:hi].mean(1)))
    for lo, hi in [(1,4),(4,9),(9,16)]:
        parts.append(np.linalg.norm(band[:,lo:hi], axis=1))
    return np.concatenate([v.reshape(len(x),-1) for v in parts],1).astype("float32")


def labels(events):
    out = np.zeros(len(CLOCK), dtype=int)
    for e in events:
        code = e["code"]
        i, j = sorted((e["a"], e["b"])) if code == 2 else (e.get("bus",0),)*2
        out[abs(CLOCK-e["onset"])<=5] = ASSETS.index((code,i,j))
    return out


def suppress(calls, radius=60):
    kept = []
    for c in sorted(calls, key=lambda q: -q["score"]):
        if all(abs(c["onset"]-k["onset"])>radius for k in kept):
            kept.append(c)
    return sorted(kept, key=lambda q:q["onset"])


def sensor(y, m, t, code):
    if code in (5,6):
        loss = np.argwhere(m[:-1] & ~m[1:])+[1,0]
        if len(loss):
            return PMUS[loss[abs(loss[:,0]-t).argmin(),1]]
        return 0
    # Isolated upward shift in both voltage and current magnitude.
    v = y[t+6:t+27].mean(0)-y[t-15:t-6].mean(0)
    return PMUS[(v[:,0]+v[:,2]).argmax()]


def decode(prob, y, m):
    cls = prob @ np.eye(8)[CLASSES]
    calls = []
    for k, t in enumerate(CLOCK):
        c = int(np.argmax(cls[k,1:])+1)
        if cls[k,c]<.01:
            continue
        _, i, j = ASSETS[np.where(CLASSES==c, prob[k], -1).argmax()]
        pmu = 0
        if c in (5,6,7):
            pmu = sensor(y,m,t,c)
            if c != 6:
                i = j = pmu
        calls.append(dict(onset=int(t), code=c, i=i, j=j, pmu=pmu, score=float(cls[k,c])))
    return suppress(calls)
