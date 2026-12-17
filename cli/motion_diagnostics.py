"""Post-score inspection only. Paired differences are never provided to any detector."""
import csv
import io
import json
import zipfile
from collections import Counter
import numpy as np
from scipy.linalg import cho_solve
from cli import motion_read as cli
from models import joint_motion as jm

OUT = cli.OUT


def pieces(panel):
    with zipfile.ZipFile(OUT/(panel+".zip")) as z:
        return (np.load(io.BytesIO(z.read("pmu.npy")),allow_pickle=False),
                json.loads(z.read("labels.json"))["rows"])


def inspect(model,a,line,truth,control):
    origin,mask,y = jm.interval(a,line)
    point = jm.path.pr.tr.operating_point(a,model.previous.engine.reader.eq)
    bank = model.bank(mask,True)
    z,amp = bank.profile(y,point)
    peak = z.max()
    # Rebuild the maximizer for diagnostics, even if a gate failed.
    weight = np.exp((z.max(1)/max(peak,1.e-9)-1)/jm.TEMP)
    mass = np.lib.stride_tricks.sliding_window_view(weight,17,axis=0).sum(-1)
    left,j = np.unravel_index(mass.argmax(),mass.shape)
    t = left+8
    d = z[t,:,j].argmax()
    start,delay = jm.START[t],jm.path.pr.tr.D[d]
    frac = float(mass[left].sum()/weight.sum())
    reason = "accepted"
    if peak<jm.CUT:
        reason = "score"
    elif frac<jm.TIME_MASS:
        reason = "time"
    elif not .055<=amp[t,d,j]<=.15:
        reason = "amplitude"
    declare = jm.decide(z,amp,origin,True)
    assert bool(declare)==(reason=="accepted")
    out = dict(origin=origin,score=peak,time_mass=frac,candidate_site=30+j,
               candidate_time=origin+start,duration=delay,amplitude=amp[t,d,j],gate=reason)
    if truth is None:
        return out,None
    out["dt"] = int(origin+start-truth["onset"])
    out["strength"] = truth["strength"]
    # The following starts only once the independent prediction has been reconstructed.
    a_hat,r,motion = model.decompose(y,mask,point,start,delay,j)
    assert abs(a_hat-amp[t,d,j])<1.e-6
    angle = jm.angles(control)[origin:origin+jm.LENGTH,mask].reshape(-1)
    delta = (y-angle+180.)%360.-180.
    keep = np.tile(mask,jm.LENGTH)
    k = model.K[np.ix_(keep,keep)]
    background = k@cho_solve((bank.L,True),y)
    norm = np.linalg.norm
    denom = max(norm(delta),1.e-12)
    # Independent label-assisted information diagnostic at the scheduled generator and time.
    q,v = point
    step = (1-v)*model.steps[q]+v*model.steps[q+1]
    offset = jm.TIME-(truth["onset"]-origin)
    pulse = (step[offset.clip(min=0)]-step[(offset-truth["duration"]).clip(min=0)])
    s = pulse[:,mask,truth["bus"]-30].reshape(-1)
    null = model.bank(mask,False)
    eta = (s@cho_solve((bank.L,True),s))/(s@cho_solve((null.L,True),s))
    out.update(signal_rms=denom/np.sqrt(len(y)),recovery_only=norm(background-angle)/denom,
               recovery_joint=norm(r-angle)/denom,torque_error=norm(motion-delta)/denom,
               retained_information=eta)
    return out,(y,angle,r,background,delta,motion)


def main():
    seals = cli.doc("seal.json")
    assert cli.parent.digest(OUT/"results.json")==cli.doc("audit.json")["results"]
    assert cli.parent.digest(OUT/"calls.json")==cli.doc("results.json")["predictions"]
    assert all(cli.parent.digest(OUT/(k+".zip"))==v["archive"] for k,v in seals["arms"].items())
    model = cli.model()
    calls = cli.doc("calls.json")["calls"]
    x,rows = pieces("joint")
    z,labels = pieces("challenge")
    ids = {r["block"]:i for i,r in enumerate(rows) if r["family"]=="switch"}
    report = []
    for panel,data,meta in (("joint",x,rows),("challenge",z,labels)):
        for n,r in enumerate(meta):
            family = r.get("family_id",r["family"])
            if family not in ("switch","line35","line36","after_line"):
                continue
            preds = calls[panel][n]
            info = dict(panel=panel,row=n,block=r["block"],family=family,line=r["truth"][0]["source"])
            line = [e for e in preds["path"] if e["code"]==2]
            if not line or len(preds["path"])>1:
                report.append(dict(**info,gate="no_line" if not line else "already_called"))
                continue
            target = None if family=="switch" else r["truth"][-1]
            obs,trace = inspect(model,data[n],line[0],target,x[ids[r["block"]]])
            observed = [e for e in preds["joint"] if e not in preds["path"]]
            if obs["gate"]=="accepted":
                assert observed==[dict(code=3,onset=obs["candidate_time"],i=obs["candidate_site"],
                                       j=obs["candidate_site"],pmu=0)]
            else:
                assert not observed
            report.append(dict(**info,**obs))
    fields = list(dict.fromkeys(k for row in report for k in row))
    with (OUT/"diagnostics.csv").open("w",encoding="utf8",newline="") as f:
        w = csv.DictWriter(f,fieldnames=fields,lineterminator="\n")
        w.writeheader()
        w.writerows(report)
    assert len(report)==144
    for family in ("switch","line35","line36","after_line"):
        subset = [r for r in report if r["family"]==family]
        print(family,Counter(r["gate"] for r in subset))
        if family=="after_line":
            for name in ("LINE7-8","LINE21-22"):
                v = [r for r in subset if r["line"]==name and r["gate"]=="accepted"]
                fields = ("recovery_only","recovery_joint","torque_error","retained_information")
                if v:
                    print(name,len(v),{k:round(float(np.median([r[k] for r in v])),5) for k in fields})


if __name__=="__main__":
    with cli.parent.threadpool_limits(1):
        main()
