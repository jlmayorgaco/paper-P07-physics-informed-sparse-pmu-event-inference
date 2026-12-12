"""Audit the fresh split, angular projection, paired decisions and historical transfer."""
import importlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from cli import relative_line_trial as study
import numpy as np
from threadpoolctl import threadpool_limits


def background_error(reader, records, data):
    m=study.base.method
    controls={(t["block"],t["context"],t["view"]):data[r["id"]] for t,r in records if not t["bus"]}
    groups={}
    metric={}
    for t,r in records:
        twin=controls[t["block"],t["context"],t["view"]]
        if "failure" in r or not t["bus"] or twin is None:
            continue
        y,mask=m.coordinates(data[r["id"]])
        c,_=m.coordinates(twin)
        sl=slice(m.START-1,m.STOP)
        pre=slice(m.START-18,m.START)
        control=m.centered(c,mask,pre)[sl]
        torque=m.centered(y,mask,pre)[sl]-control
        forecasts,_=m.backgrounds(reader.model,y,mask)
        wave=np.stack([torque,control-forecasts[0],control-forecasts[1]])
        wave=wave[:,1:]-m.AR*wave[:,:-1]
        avail=mask[sl][1:]&mask[sl][:-1]
        norm2=np.zeros(3)
        for active in np.unique(avail,axis=0):
            key=active.tobytes()
            if key not in metric:
                W=np.linalg.inv(reader.model["cov"][np.ix_(active,active)])
                q=(np.tile([0.,1.,0.,180/np.pi],8)/m.CHANNEL_SCALE)[active]
                v=W@q
                metric[key]=W-np.outer(v,v)/(q@v)
            z=wave[:,np.all(avail==active,axis=1)][:,:,active]
            norm2+=np.einsum("btc,cd,btd->b",z,metric[key],z,optimize=True)
        groups.setdefault(t["context"]+"_"+t["view"],[]).append(np.sqrt(norm2[1:]/norm2[0]))
    return {k:np.median(v,axis=0).tolist() for k,v in groups.items()}


def validate():
    study.base.block_plant()
    reader=study.check()
    limits=study.limits()
    doc=study.plant.read(study.LOCK)
    plans=doc["rows"]
    assert len({r["parent"]["native_seed"] for r in plans})==43
    assert not {r["parent"]["native_seed"] for r in plans}.intersection(
        r["parent"]["native_seed"] for r in study.plant.read(study.plant.PLAN)["rows"])
    m=study.base.method
    valid_counts={}
    for split in ("cal","test"):
        arcs=dict(study.reports(split))
        rs=[t for t in plans if t["split"]==split]
        contexts={r["context"] for r in rs if r["context"]!="quiet"}
        assert contexts==({study.plant.TARGET} if split=="test" else set(study.plant.TRAIN_LINES))
        assert len(arcs)==2*len(rs)
        pred={r["id"]:r for t,r in study.joined(split)}
        n=0
        for t in rs:
            full,masked=arcs[t["id"]],arcs[t["masked"]]
            if full is None:
                assert masked is None
                continue
            missing=np.zeros(full.shape[:2],dtype=bool)
            missing[t["gap"]:t["gap"]+t["width"],m.PMUS.index(29)]=True
            assert (full[missing,4]==1).all() and (masked[missing,4]==0).all()
            np.testing.assert_array_equal(full[~missing],masked[~missing])
            n+=1
            if split=="test":
                poisoned=masked.copy()
                poisoned[:,:,:4][poisoned[:,:,4]==0]=np.nan
                got=reader.read(poisoned)
                original=pred[t["masked"]]
                assert got["state"]==original["state"]
                for a,v in got["arms"].items():
                    assert study.base.publish(v,limits[a]["gap"])==original["arms"][a]
        valid_counts[split]=dict(trajectories=n,scheduled=len(rs),views=2*n)
    saved=study.plant.read(study.DEST/"results.json")
    assert json.loads(json.dumps(study.grade()))==saved
    original=importlib.import_module("reproducibility.torque_line_holdout_20261211.audit")
    transfer=original.historical(reader,limits)
    # Additional same-record contrast of the angular metric on the identical fitted coefficients.
    primary=[(t,r) for t,r in study.joined("test")
             if (t["context"]==study.plant.TARGET and t["view"]=="full")
             or (t["context"]=="quiet" and t["view"]=="gap")]
    remap=[]
    for t,r in primary:
        if "failure" in r:
            remap.append((t,r))
        else:
            remap.append((t,dict(r,arms=dict(references=r["arms"]["absolute_hybrid"],hybrid=r["arms"]["hybrid"]))))
    return dict(results=study.plant.digest(study.DEST/"results.json"),cohorts=valid_counts,
                primary_angular_contrast=study.base.paired(remap),historical_errors=transfer,
                projected_background_error_over_torque=background_error(reader,list(study.joined("test")),arcs))


if __name__=="__main__":
    with threadpool_limits(limits=1):
        data=validate()
        target=study.DEST/"audit.json"
        if target.exists():
            assert data==study.plant.read(target)
        else:
            study.plant.write(target,data)
        print("Verified fresh seeds, held-out line, actual masks, paired grading and historical errors.")
