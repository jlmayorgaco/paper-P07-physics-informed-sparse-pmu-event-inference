"""Post-score audit of the fixed onset grid and gates. No new predictions or refitting."""
import csv
import io
import json
import zipfile
from collections import Counter
import numpy as np
from cli import timing_read as replay
from cli.motion_diagnostics import inspect
from models import joint_motion as jm
from models import duration_average as avg


def inspect_time(model,x,label,control,pred):
    line, = pred["path"]
    assert line["code"]==2
    switch,target = label["truth"]
    out,_ = inspect(model,x,line,target,control)
    origin,mask,y = jm.interval(x,line)
    point = jm.path.pr.tr.operating_point(x,model.previous.engine.reader.eq)
    z,amp = model.bank(mask,True).profile(y,point)
    call = jm.decide(z,amp,origin,True)
    assert pred["joint"]==pred["path"]+([call] if call else [])
    rel = target["onset"]-origin
    out.update(block=label["block"],line=switch["source"],reclosure=switch["end"],
               anchor_error=origin-3-switch["end"],onset=target["onset"],
               relative_time=rel,true_duration=target["duration"],
               grid=bool(rel in jm.START),midpoint=bool(rel in jm.START[8:-8]))
    gate = out["gate"]
    out.update(average_candidate="",average_support="",average_dt="")
    q = None
    if call:
        scores = z[:,:,call["i"]-30]
        w = np.exp((scores/scores.max()-1)/avg.TEMP).sum(axis=1)
        w /= w.sum()
        t = int(np.rint(w@jm.START))
        support = w[abs(jm.START-t)<=8].sum()
        gate = ("support" if support<avg.MIN_SUPPORT else
                "shift" if abs(t+origin-call["onset"])>8 else "accepted")
        q = avg.timing(z,call,origin)
        assert bool(q)==(gate=="accepted")
        out.update(average_candidate=origin+t,average_support=support,average_dt=t-rel)
    assert pred["average"]==pred["path"]+([q] if q else [])
    out["average_gate"] = gate
    return out


def audit():
    root = replay.OUT
    if replay.doc("results.json")["predictions"]!=replay.parent.digest(root/"calls.json"):
        raise ValueError("requires original graded decisions")
    calls = replay.doc("calls.json")["calls"]["challenge"]
    with zipfile.ZipFile(root/"challenge.zip") as z:
        labels = json.loads(z.read("labels.json"))["rows"]
        a = np.load(io.BytesIO(z.read("pmu.npy")),allow_pickle=False)
    controls = {r["block"]:a[i] for i,r in enumerate(labels) if r["family"]=="switch"}
    model = replay.model().joint
    records = [inspect_time(model,a[i],r,controls[r["block"]],calls[i])
               for i,r in enumerate(labels) if r["family"]=="line39"]
    assert len(records)==len(controls)==36
    records.sort(key=lambda v:v["block"])
    for i,r in enumerate(labels):
        if r["family"]!="switch":
            continue
        line, = calls[i]["path"]
        control,_ = inspect(model,a[i],line,None,None)
        assert control["gate"]!="accepted" and calls[i]["joint"]==calls[i]["path"]
        records[r["block"]].update(control_score=control["score"],
                                    control_site=control["candidate_site"],
                                    control_gate=control["gate"])
    print("Leading machine for paired switches",Counter(r["control_site"] for r in records))
    for k in ("score","control_score"):
        v = [r[k] for r in records]
        print(k,min(v),np.median(v),max(v))
    with (root/"diagnostics.csv").open("w",encoding="utf8",newline="") as fp:
        w = csv.DictWriter(fp,fieldnames=records[0].keys(),lineterminator="\n")
        w.writeheader()
        w.writerows(records)
    print({k:Counter(r[k] for r in records) for k in
           ("anchor_error","grid","midpoint","gate","average_gate")})
    for r in records:
        if r["average_gate"]!="accepted" or abs(r["average_dt"])>8:
            print({k:r[k] for k in ("block","relative_time","gate","dt","average_gate","average_dt")})


if __name__=="__main__":
    with replay.parent.threadpool_limits(1):
        audit()
