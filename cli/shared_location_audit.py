"""Post-hoc source-only intervention on frozen P07 and learned calls. No refitting."""
from pathlib import Path

import numpy as np
from threadpoolctl import threadpool_limits

from cli.score7030 import population, summarize, RESULT
from cli.trial7030 import ATLAS, ARMS, DEST, PANEL, FREEZE, base, sw, data
from models.seven_contrast import increments, SCALE
from models.transfer7030 import broad_templates
from models.physical_profile import CHANNEL_SCALE

OUT = Path(__file__).resolve().parents[1]/"reproducibility/shared_location_20261214"
OFFSETS = np.arange(-8,9)
WINDOW = np.arange(-20,25)
DESIGN = np.stack((np.ones(len(WINDOW)),WINDOW),axis=1)
PROJECT = np.eye(len(WINDOW))-DESIGN@np.linalg.pinv(DESIGN)


def library(path):
    keys,steps = broad_templates(path)
    with np.load(path,allow_pickle=False) as archive:
        generators = archive["keys_2"]
        responses = archive["direct_2"].transpose(2,0,1)/CHANNEL_SCALE/np.tile(SCALE,8)
    lag = WINDOW[None,:]-OFFSETS[:,None]
    pulse = responses[:,np.maximum(lag,0),:]*(lag>=0)[None,:,:,None]
    detrended = PROJECT@pulse
    return keys,steps,generators,detrended


def gain(x,s):
    dot = (x*s).sum(axis=-1)
    energy = (s*s).sum(axis=-1)
    return np.maximum(dot,0.)**2 / np.maximum(energy,1e-12)


def source(call,y,m,dy,bank,include_torque):
    """Use predicted onset only. Nuisance shifts do not change the emitted time."""
    c,t = call["code"],call["onset"]
    keys,steps,gens,pulse = bank
    if c in (1,2,4):
        starts = t+OFFSETS
        starts = starts[(starts>=1)&(starts+3<len(y))]
        if not len(starts):
            return call
        active = m[starts[:,None]+np.arange(-1,4)].all(1)
        use = keys[:,0]==c
        possible = keys[use]
        mask = np.tile(np.repeat(active,4,axis=1),(1,4))
        x = dy[starts[:,None]+np.arange(4)].reshape(len(starts),-1)
        scores = gain(x[None,:,:],steps[use,None,:]*mask[None,:,:])
    elif include_torque and c in (3,6) and t+WINDOW[0]>=0 and t+WINDOW[-1]<len(y):
        active = np.repeat(m[t+WINDOW].all(0),4)
        x = PROJECT@((y[t+WINDOW]/SCALE).reshape(len(WINDOW),-1)*active)
        scores = gain(x.ravel(),(pulse*active).reshape(len(gens),len(OFFSETS),-1))
        possible = gens
    else:
        return call
    if scores.max()<=0:
        return call
    _,i,j = possible[scores.max(1).argmax()]
    # Only the proposed point is scored. Do not propagate old probabilities or sets.
    return dict(code=c,onset=t,i=int(i),j=int(j),pmu=call.get("pmu",0))


def audit(view,bank):
    paths = base.read(FREEZE)
    original = base.read(RESULT)[view]
    path = DEST/f"calls_{view}.json"
    if base.digest(path)!=original["seal"]:
        raise ValueError("call file differs from seal")
    pred = base.read(path)["rows"]
    meta = population(view)
    if view=="andes555":
        for name in ("pmu.npy","design.json"):
            if base.digest(PANEL/name)!=paths["andes555"][name]:
                raise ValueError("historical files changed")
        archive = np.load(PANEL/"pmu.npy",mmap_mode="r",allow_pickle=False)
        files = ((str(k),a) for k,a in enumerate(archive))
    else:
        files = data("test")
    rows = {arm:{method:[] for method in ("published_calls","shared_steps","shared_all")} for arm in ARMS}
    seen = set()
    for rid,array in files:
        if rid in seen or array is None:
            raise ValueError("duplicate or missing trajectory")
        seen.add(rid)
        y,m = sw.phasors(array)
        dy = increments(y,m)
        for arm in ARMS:
            calls = pred[rid][arm]
            for method in rows[arm]:
                reranked = calls if method=="published_calls" else [
                    source(c,y,m,dy,bank,method=="shared_all") for c in calls]
                for a,b in zip(calls,reranked,strict=True):
                    assert (a["onset"],a["code"],a.get("pmu",0))==(b["onset"],b["code"],b.get("pmu",0))
                events,extras = base.score(meta[rid]["truth"],reranked)
                rows[arm][method].append(dict(events=events,extra=extras,failed=False,
                                                family=meta[rid]["family"],block=meta[rid]["block"]))
    if seen!=set(meta) or seen!=set(pred):
        raise ValueError("changed panel coverage")
    out = {}
    for arm,methods in rows.items():
        out[arm] = {}
        ref = original["metrics"][arm]
        for method,raw in methods.items():
            m = summarize(raw)
            fields = ("scheduled","matched","correct_class","extra","calls")
            assert all(m[k]==ref[k] for k in fields)
            if method=="published_calls":
                assert m["exact"]==ref["exact"]
            out[arm][method] = {k:m[k] for k in (*fields,"exact","wrong_asset","f1_observed","by_class")}
            out[arm][method]["block_hits"] = [
                sum(e["exact"] for r in raw if r["block"]==b for e in r["events"])
                for b in sorted({r["block"] for r in raw})]
        print(view,arm,ref["matched"],ref["correct_class"],
              *(r["exact"] for r in out[arm].values()),ref["extra"])
    return out


def run():
    if base.digest(ATLAS)!=base.read(FREEZE)["inputs"][ATLAS.relative_to(DEST.parents[1]).as_posix()]:
        raise ValueError("reference bank changed")
    bank = library(ATLAS)
    results = dict(status="Retrospective source-ranking ablation, no model selection or new test population",
                   original=base.digest(RESULT),references=base.digest(ATLAS),
                   test=audit("test",bank),andes555=audit("andes555",bank))
    OUT.mkdir(exist_ok=True)
    path = OUT/"results.json"
    if path.exists():
        if base.read(path)!=results:
            raise ValueError("replay mismatch")
    else:
        base.write(path,results)


if __name__=="__main__":
    with threadpool_limits(limits=1):
        run()
