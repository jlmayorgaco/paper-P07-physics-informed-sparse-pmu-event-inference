"""Independent check of both new- and fixed-catalogue calls on the second draw."""
import csv
from hashlib import sha256
import json
from collections import Counter
from unittest.mock import patch

from cli import edge_transfer as trial
from cli import edge_report, edge_figure
from cli.split_audit import classify

s,OUT,base = trial.study,trial.OUT,trial.base


def report():
    s.guard()
    scores = base.read(s.RESULT)
    doc = base.read(s.PRED)
    audit = base.read(OUT/"audit.json")
    assert scores["predictions"]==audit["predictions"]==base.digest(s.PRED)
    assert audit["trace"]==base.digest(OUT/"events.csv")
    assert audit["results"]==base.digest(s.RESULT)
    fixed = base.read(OUT/"fixed_calls.json")
    assert fixed["seal"]==doc["seal"] and fixed["lock"]==doc["lock"]
    assert trial.base.read(s.DRAW)["seed"]!=trial.base.read(trial.INITIAL/"draw.json")["seed"]
    ledger = []
    metrics = {}
    for panel in s.PANELS:
        labels = json.loads(s.member(panel,"labels.json"))["rows"]
        metrics[panel] = {}
        for name,preds in (("nominal",fixed["calls"][panel]),
                           ("conditioned",[r["endpoints"] for r in doc["calls"][panel]])):
            cases = []
            cm = s.np.zeros((8,5),int)
            for i,(r,calls) in enumerate(zip(labels,preds,strict=True)):
                stats,events,extra = classify(r,calls)
                cm += stats
                assert stats[:,4].sum()==len(extra)
                for e,status,call in events:
                    post = e["code"]==3 and r["family"] in ("line35","line36","line39")
                    dt = call["onset"]-e["onset"] if call else ""
                    de = call["end"]-e["end"] if "end" in call else ""
                    both = int(status=="exact" and de!="" and abs(de)<=8)
                    cases.append(dict(panel=panel,row=i,block=r["block"],family=r["family"],rule=name,
                             code=e["code"],source=e["source"],status=status,dt=dt,de=de,
                             post=int(post),both=both if post else "",site=call.get("i",""),
                             second=call.get("j","")))
            ledger.extend(cases)
            n,h,c,e,f = map(int,cm.sum(0))
            peaks = [r for r in cases if r["post"]]
            out = dict(n=n,matched=h,correct=c,exact=e,extra=f,
                       f1=2*e/(n+h+f),line_exact=int(cm[2,3]),line_hits=int(cm[2,1]),
                       pulses=len(peaks),pulse_exact=sum(r["status"]=="exact" for r in peaks),
                       both=sum(r["both"] for r in peaks))
            if name=="conditioned":
                m = audit["summary"][panel]["endpoints"]
                assert (n,h,c,e,f)==tuple(m[k] for k in ("scheduled","matched","correct","exact","extra"))
                assert scores["edges"][panel]==dict(n=len(peaks),exact=out["pulse_exact"],both=out["both"])
            metrics[panel][name] = out
            print(panel,name,out)
    class_rows = []
    families = ("Fault","Line opening","Torque","Load","PMU loss","Mixed","Bias")
    for name in s.ARMS:
        for j,label in enumerate(families,1):
            class_rows.append(dict(method=name,family=label,**scores["metrics"][name]["by_class"][str(j)]))
    with patch.object(edge_report,"OUT",OUT):
        edge_report.save("fixed_comparison.csv",ledger)
        edge_report.save("classes.csv",class_rows)
    result = dict(fixed=base.digest(OUT/"fixed_calls.json"),predictions=base.digest(s.PRED),
                  ledger=base.digest(OUT/"fixed_comparison.csv"),panels=metrics)
    target = OUT/"paired.json"
    if not target.exists():
        base.write(target,result)
    assert base.read(target)==result
    with patch.object(edge_figure,"OUT",OUT):
        edge_figure.make()
    reasons = Counter(t["reason"] for p in doc["calls"]["challenge"] for t in p["trace"])
    print("Challenge gates",reasons)


if __name__=="__main__":
    with trial.scope():
        report()
