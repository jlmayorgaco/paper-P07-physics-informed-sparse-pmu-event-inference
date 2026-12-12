"""Transfer to a broader electrical catalogue and to the SGSMA phasor format."""
import numpy as np

from models import seven_windows as sw
from models.seven_contrast import SCALE, increments
from models.physical_profile import CHANNEL_SCALE


def broad_templates(path):
    # Existing nominal references, independent of the 70/30 fit.
    keys,steps = [],[]
    with np.load(path,allow_pickle=False) as z:
        for k in (0,1,3):
            keys.extend(z[f"keys_{k}"])
            v = z[f"direct_{k}"].transpose(2,0,1)[:,:4]/CHANNEL_SCALE/np.tile(SCALE,8)
            steps.extend(np.diff(v,axis=1,prepend=0.).reshape(len(v),-1))
    return np.array(keys),np.array(steps)


def broaden(calls,y,m,atlas):
    # Extend only faults, branch openings and demand steps. Ignore the release duration.
    keys,s = atlas
    t = np.arange(68,626)
    dy = increments(y,m)
    x = dy[t[:,None]+np.arange(4)].reshape(len(t),-1)
    norm = np.linalg.norm(x,axis=1)
    # Test only possible onsets, not the middle of an oscillation.
    cand = (norm>24.) & (np.linalg.norm(dy[t+1],axis=(1,2))>.62*norm)
    proposals = []
    for k in np.where(cand)[0]:
        live = m[t[k]-1:t[k]+4].all(0)
        sig = s*np.tile(np.repeat(live,4),4)
        energy = np.maximum((sig*sig).sum(1),1e-10)
        a = sig@x[k]/energy
        cosine = a*np.sqrt(energy)/norm[k]
        score = np.where((a>=.35)&(a<=2.2),cosine,-1.)
        best = int(score.argmax())
        if score[best]<.86:
            continue
        c,i,j = map(int,keys[best])
        proposals.append(dict(onset=int(t[k]),code=c,i=i,j=j,score=float(score[best])))
    out = list(calls)
    for q in sorted(sw.suppress(proposals,96),key=lambda e:-e["score"]):
        if any(c["code"] in (1,2,4) and abs(c["onset"]-q["onset"])<100 for c in out):
            continue
        out = [c for c in out if c["code"]==5 or not -12<=c["onset"]-q["onset"]<=70]
        out.append(q)
    return sorted(out,key=lambda e:e["onset"])


def sequences(a):
    alpha = np.exp(2j*np.pi/3)
    u,v,w = a.T
    return (u+v+w)/3,(u+alpha*v+alpha**2*w)/3,(u+alpha**2*v+alpha*w)/3


def read_competition(folder):
    import pandas as pd
    clocks = None
    phasors,statistics = [],[]
    for b in sw.PMUS:
        fields = [f"BUS{b}_{k}{p}_{u}" for k in "VI" for p in "ABC" for u in ("MAG","ANG")]
        table = pd.read_csv(folder/f"Bus{b}_Competition_Data_nanmask.csv",
                            usecols=["TIMESTAMP","DATA_PRESENT",*fields])
        clock = table["TIMESTAMP"].to_numpy()
        if clocks is None:
            clocks = clock
        if not np.allclose(clock,clocks,rtol=0,atol=1e-8) or np.any(np.diff(clock)<=0):
            raise ValueError("unsynchronized records")
        a = table[fields].to_numpy().reshape(len(clock),2,3,2)
        available = (table.DATA_PRESENT.to_numpy()==1)&np.isfinite(a).all((1,2,3))
        complex_abc = a[:,:,:,0]*np.exp(1j*np.deg2rad(a[:,:,:,1]))
        pos,stats = [],[]
        for j in range(2):
            zero,positive,negative = sequences(complex_abc[:,j,:])
            energy = abs(zero)**2+abs(negative)**2
            stats.append(2*energy/max(float(np.nanmean(energy[:90])),1e-12))
            pos.append(positive)
        v,i = pos
        phasors.append(np.column_stack([np.log(np.maximum(abs(v),1e-8)),np.angle(v),abs(i),
                                         np.angle(i),available.astype(float)]))
        statistics.append(np.maximum(*stats))
    x = np.stack(phasors,axis=1)
    valid = x[:,:,4]==1
    # Remove only the common phase increment, applied to voltage and current alike.
    step = np.angle(np.exp(1j*np.diff(x[:,:,1],axis=0)))
    center = np.nanmedian(np.where(valid[:-1]&valid[1:],step,np.nan),axis=1)
    phi = np.r_[0.,np.cumsum(np.nan_to_num(center))]
    for k in (1,3):
        x[:,:,k] = np.angle(np.exp(1j*(x[:,:,k]-phi[:,None])))
    x[:,:,3] = np.rad2deg(x[:,:,3])
    x[~valid] = 0.
    if not np.isfinite(x).all():
        raise ValueError("nonfinite live data")
    return clock,x,np.column_stack(statistics)


def chunks(x):
    # Keep non-overlapping interiors, with real context at both seams.
    padded = np.pad(x,((120,720),(0,0),(0,0)),mode="edge")
    for k in range(0,len(x),480):
        yield str(k),padded[k:k+720]


def stitch(results,length):
    out = []
    for start,calls in results.items():
        for c in calls:
            t = int(start)+c["onset"]-120
            if 120<=c["onset"]<600 and t<length:
                out.append(dict(c,onset=t))
    # Collapse only duplicate calls across chunk seams.
    kept = []
    for c in sorted(out,key=lambda q:q["onset"]):
        if not any(c["onset"]-r["onset"]<=8 and c["code"]==r["code"] and c["i"]==r["i"]
                   for r in kept[-8:]):
            kept.append(c)
    return kept


def with_parity(calls,x,stat):
    # Separate ABC sensitivity. Positive-sequence methods cannot see a negative sequence alone.
    valid = x[:,:,4]==1
    alert = (stat>23.93972375)&valid
    alert[:90] = False
    local = []
    for p,b in enumerate(sw.PMUS):
        indices = np.flatnonzero(alert[:,p])
        for group in np.split(indices,np.flatnonzero(np.diff(indices)>2)+1):
            if len(group)>=3:
                local.append(dict(code=7,i=b,j=b,pmu=b,onset=int(group[0])))
    out = [c for c in calls if c["code"]!=7]
    return sorted(out+local,key=lambda c:c["onset"])
