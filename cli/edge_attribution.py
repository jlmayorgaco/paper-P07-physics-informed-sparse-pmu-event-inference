"""Diagnostic only. Supply scheduled line starts to bypass admission, never true torque times."""
from collections import Counter
import json
import numpy as np
from cli import edge_shift as s
from cli.edge_report import save
from models import torque_endpoints as ep


def diagnose():
    s.guard()
    doc,score = s.base.read(s.PRED),s.base.read(s.RESULT)
    assert score["predictions"]==s.base.digest(s.PRED)
    m = s.edge_read.model()
    pb = ep.motion.path.pr.pb
    previous = m.joint.previous.engine.reader
    threshold = previous.cuts[2]
    out = []
    for panel in ("challenge","joint"):
        labels = json.loads(s.member(panel,"labels.json"))["rows"]
        for i,(a,r,p) in enumerate(zip(s.data(panel),labels,doc["calls"][panel],strict=True)):
            if panel=="joint" and r["family"] not in ("line35","line36"):
                continue
            e = r["truth"][0]
            t = e["onset"]
            # Scores from PMUs, inspected at the true opening after grading.
            bank = previous.old
            pack = pb.scores(a,bank)
            keys,front,paired,_ = pack
            site, = np.flatnonzero((keys[2]==(2,8,9)).all(1))
            win = slice(t-8,t+9)
            u = paired[2][win].max(0)
            high = float(u.max())
            declared = next((x for x in p["path"] if x["code"]==2),None)
            line = "missing" if declared is None else ("correct" if (declared["i"],declared["j"])==(8,9) else "wrong")
            # Supply just the start of the line operation, never a pulse or the return.
            origin,mask,y = ep.motion.interval(a,dict(onset=t))
            point = ep.motion.path.pr.tr.operating_point(a,previous.eq)
            z,amp = m.joint.bank(mask,True).profile(y,point)
            alt = m.alt(mask).profile(y,point)
            call,info = ep.decide(z,amp,alt,origin)
            target = r["truth"][1] if len(r["truth"])>1 else None
            outcome,dt,de = "rejected","",""
            if call:
                if target:
                    dt,de = call["onset"]-target["onset"],call["end"]-target["end"]
                    outcome = ("onset" if abs(dt)>8 else "site" if call["i"]!=target["bus"]
                               else "end" if abs(de)>8 else "both")
                else:
                    outcome = "spurious"
            out.append(dict(panel=panel,row=i,block=r["block"],family=r["family"],line=line,
                demand=r["condition"]["load_scale"],cut=threshold,
                opening_fit=float(front[2][win,site].max()),paired_fit=float(u[site]),
                best_fit=high,best_site=str(tuple(map(int,keys[2][u.argmax(),1:]))),
                anchor_error=origin-3-e["end"],oracle_gate=info["reason"],
                oracle_site=info.get("site",""),oracle_score=info["peak"],
                oracle_outcome=outcome,oracle_dt=dt,oracle_de=de))
    assert len(out)==144
    save("attribution.csv",sorted(out,key=lambda r:(r["block"],r["family"])))
    print("Line cutoff",threshold)
    for f in ("switch","line39","line35","line36"):
        rows = [r for r in out if r["family"]==f]
        print(f,Counter((r["line"],r["oracle_outcome"]) for r in rows))
        if f=="line39":
            print("return error",Counter(r["anchor_error"] for r in rows))
            for k in ("correct","wrong","missing"):
                seq = [r for r in rows if r["line"]==k]
                if seq:
                    print(k,[(name,np.round(np.percentile([r[name] for r in seq],[0,50,100]),3))
                             for name in ("demand","opening_fit","paired_fit","best_fit")])
                    print("below",sum(r["best_fit"]<threshold for r in seq))


if __name__=="__main__":
    with s.motion_read.parent.threadpool_limits(1):
        diagnose()
