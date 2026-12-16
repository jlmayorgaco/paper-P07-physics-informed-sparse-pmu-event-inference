"""Offline finite interventions. Fit signatures and recovery covariance on development only."""
import numpy as np
from scipy.ndimage import maximum_filter1d
from scipy.linalg import solve
from models.seven_contrast import increments
from models import seven_windows as sw

SITES = sw.PMUS
TAU = np.arange(-11, 14)
RANGES = {1:(7, 56), 2:(22, 68), 3:(22, 68), 4:(22, 68), 7:(17, 64)}


def observations(a):
    y, live = sw.phasors(a)
    dy = increments(y, live)
    # Two adjacent curvature rows include the branch-status and voltage updates.
    v = dy.copy()
    v[:, -1, 3] = 0
    curvature = v-.5*(np.roll(v, 1, axis=0)+np.roll(v, -1, axis=0))
    step = np.concatenate([curvature, np.roll(curvature, -1, axis=0)], axis=1).reshape(len(v), -1)
    # A mechanical window uses only current angles at continuously available terminals.
    pulse = dy[np.clip(np.arange(len(v))[:, None]+TAU, 0, len(v)-1), :7, 3].reshape(len(v), -1)
    pulse *= np.tile(live[:, :7].all(0), len(TAU))
    return y, live, step, pulse


def train(examples):
    steps, torques, null = {}, {}, []
    for a, truth in examples:
        _, live, step, pulse = observations(a)
        if not live.all():
            continue
        for e in truth:
            c, t = e["code"], e["onset"]
            if c in (1, 2, 4):
                i, j = sorted((e["a"], e["b"])) if c == 2 else (e["bus"],)*2
                steps.setdefault((c, i, j), []).append(step[t])
            if c == 3 and len(truth) == 1:
                torques.setdefault((c, e["bus"], e["bus"]), []).append(pulse[t]*.1/e["strength"])
        if not truth:
            null.append(pulse[60:690:6])
        for i, e in enumerate(truth):
            if e["code"] in (1, 2, 4):
                stop = truth[i+1]["onset"]-14 if i+1 < len(truth) else 695
                null.append(pulse[e["end"]+16:stop:3])
    background = np.concatenate(null)
    cov = background.T@background/len(background)
    cov += .0002*np.eye(len(cov))
    sites = np.array(sorted(torques))
    signals = np.stack([np.mean(torques[tuple(s)], axis=0) for s in sites])
    weights = np.zeros((8, *signals.shape))
    for absent in range(8):
        keep = np.tile(np.arange(7) != absent, len(TAU))
        weights[absent][:, keep] = solve(cov[np.ix_(keep, keep)], signals[:, keep].T, assume_a="pos").T
    return dict(step_keys=np.array(sorted(steps)), step=np.stack([np.median(steps[k], axis=0)
                for k in sorted(steps)]), sites=sites, signals=signals, weights=weights, cov=cov)


def pair(front, back, code):
    """For each start/site take the strongest duration supported by both boundaries."""
    lo, hi = RANGES[code]
    n = hi-lo+1
    future = maximum_filter1d(back, size=n, axis=0, origin=-(n//2), mode="constant", cval=0.)
    out = np.zeros_like(front)
    if code in (1,2,4):
        # The post-switch state differs, so allow the reversal to be weaker.
        out[:-lo] = np.minimum(front[:-lo], 2.5*future[lo:])
    else:
        out[:-lo] = np.minimum(front[:-lo], future[lo:])
    return out


def mechanical(pulse, live, bank):
    absent = np.flatnonzero(~live[:, :7].all(0))
    if len(absent) <= 1:
        w = bank["weights"][absent[0] if len(absent) else 7]
    else:
        keep = np.tile(live[:, :7].all(0), len(TAU))
        w = np.zeros_like(bank["signals"])
        if keep.any():
            w[:, keep] = solve(bank["cov"][np.ix_(keep, keep)],
                               bank["signals"][:, keep].T, assume_a="pos").T
    energy = (w*bank["signals"]).sum(1)
    return pulse@w.T / np.sqrt(np.maximum(energy, 1e-12))


def scores(a, bank):
    y, m, step, pulse = observations(a)
    signed = mechanical(pulse, m, bank)
    # Weight the sharp electrical transitions by directional fit and relative amplitude.
    sig = bank["step"]*np.tile(np.repeat(m.all(0), 4), 2)
    norms = np.maximum(np.linalg.norm(sig, axis=1), 1e-9)
    dx = np.linalg.norm(step, axis=1, keepdims=True)
    coef = step@sig.T/norms
    cos = coef/np.maximum(dx, 1e-9)
    quality = cos * np.minimum(abs(coef)/(.47*norms), 1.) * np.minimum(2.*norms/np.maximum(dx, 1e-9), 1.)
    # Reject torque evidence crossing a switching jump, independent of its source.
    jump = np.linalg.norm(step[:, 3::4], axis=1)
    peak = maximum_filter1d(jump, size=39, origin=2)
    signed[peak > 10] = 0.
    signed[:12] = signed[-13:] = 0.
    # Two-channel positive magnitude bias. Compare 9 adjacent reports on each side.
    acc = np.cumsum(np.pad(y[:, :, (0, 2)], ((1,0), (0,0), (0,0))), axis=0)
    shift = np.zeros_like(y[:, :, (0, 2)])
    shift[9:-8] = (acc[18:]+acc[:-18]-2*acc[9:-9])/9
    bias = shift/[6., 25/6]
    b = np.sign(bias[:, :, 0])*np.min(abs(bias), axis=-1)*(np.prod(bias, axis=-1)>0)
    b *= np.exp(-np.abs(bias[:, :, 0]-bias[:, :, 1])*.6)
    b[peak > 10] = 0.
    b[:, ~m.all(0)] = 0.
    keys = {3:bank["sites"], 7:np.array([(7,p,p) for p in SITES])}
    values = {3:signed, 7:b}
    for c in (1, 2, 4):
        take = bank["step_keys"][:, 0] == c
        keys[c], values[c] = bank["step_keys"][take], quality[:, take]
    front = {c:np.maximum(v, 0.) for c,v in values.items()}
    joined = {c:pair(front[c], np.maximum(-v, 0.), c) for c,v in values.items()}
    gaps = [(int(t), SITES[p]) for t,p in np.argwhere(m[:-1]&~m[1:])+[1,0]]
    return keys, front, joined, gaps


def locate(keys, table, c, t):
    cc = 3 if c == 6 else c
    lo, hi = max(t-8, 0), min(t+9, len(table[cc]))
    _, i, j = keys[cc][table[cc][lo:hi].max(0).argmax()]
    return int(i), int(j)


def propose(pack, paired=True):
    keys, front, joined, gaps = pack
    raw = {}
    for c, a in (joined if paired else front).items():
        strength = a.max(1) + 1e-8*front[c].max(1)*(a.max(1)>0)
        top = maximum_filter1d(strength, size=41)
        times = np.where((strength >= top) & (strength > 0))[0]
        raw[c] = [(int(t), float(strength[t])) for t in times if 45 <= t <= 696]
    return raw


def output(pack, raw, cut, paired=True):
    keys, front, joined, gaps = pack
    table = joined if paired else front
    possible = []
    for c, peaks in raw.items():
        for t, v in peaks:
            if v >= cut[c]:
                possible.append((v/max(cut[c], 1e-8), c, t))
    out = []
    for _, c, t in sorted(possible, key=lambda q:(q[1] != 3, q[0]), reverse=True):
        if any(abs(t-e["onset"]) <= 36 for e in out):
            continue
        i,j = locate(keys, table, c, t)
        out.append(dict(code=c, onset=t, i=i, j=j, pmu=i if c==7 else 0))
    for t, p in gaps:
        near = [e for e in out if abs(e["onset"]-t) <= 12 and e["code"] == 3]
        if near:
            near[0].update(code=6, pmu=p, onset=min(t, near[0]["onset"]))
        else:
            out.append(dict(code=5, onset=t, i=p, j=p, pmu=p))
    return sorted(out, key=lambda e:e["onset"])
