"""Verify the paired plants, interventions, observations, calls and all event counts after grading."""
from collections import Counter
import csv
import json
from cli import motion_shift as s
from cli.trajectory_audit import inspect_plant
from cli import split_audit as old

np,base,OUT = s.np,s.base,s.OUT
TRACE,AUDIT = OUT/"events.csv",OUT/"audit.json"


def check():
    s.guard()
    doc,results = base.read(s.PRED),base.read(s.RESULT)
    assert doc["seal"]==base.digest(s.SEAL) and doc["lock"]==base.digest(s.LOCK)
    assert results["predictions"]==base.digest(s.PRED)
    labels = {p:json.loads(s.member(p,"labels.json")) for p in s.PANELS}
    overlap = inspect_plant(s.data("joint"),labels["joint"],s.data("challenge"),labels["challenge"]["rows"])
    previous = json.loads(s.prior.member("joint","labels.json"))["rows"]
    seeds = {r["noise"] for r in labels["joint"]["rows"] if "noise" in r}
    assert not seeds.intersection(r["noise"] for r in previous if "noise" in r)
    for i,j in overlap:
        assert doc["calls"]["joint"][i]==doc["calls"]["challenge"][j]
    ledger,extras,changes = [],[],{}
    for panel in s.PANELS:
        totals = {k:np.zeros((s.BLOCKS,8,5),int) for k in s.ARMS}
        cases = {k:{} for k in s.ARMS}
        by_family = Counter()
        for i,(r,pred) in enumerate(zip(labels[panel]["rows"],doc["calls"][panel],strict=True)):
            assert set(pred)==set(s.ARMS)
            family = r.get("family_id",r["family"])
            for method,calls in pred.items():
                if method!="path":
                    assert all(event in calls for event in pred["path"])
                    for event in calls:
                        if event not in pred["path"]:
                            assert event["code"]==3 and any(e["code"]==2 for e in pred["path"])
                stats,truth,unmatched = old.classify(r,calls)
                totals[method][r["block"]] += stats
                info = dict(panel=panel,row=i,block=r["block"],family=family,method=method)
                extras.extend(dict(**info,call=p) for p in unmatched)
                for j,(e,status,p) in enumerate(truth):
                    cases[method][i,j] = status
                    ledger.append(dict(**info,event=e["code"],truth=e["source"],truth_pmu=e.get("pmu",""),
                            onset=e["onset"],status=status,report=p.get("onset",""),code=p.get("code",""),
                            site=p.get("i",""),second=p.get("j",""),pmu=p.get("pmu","")))
                    if method=="joint" and e["code"] in (3,6):
                        by_family[family+"."+status] += 1
        for k,counts in totals.items():
            if panel=="joint":
                m = results["metrics"][k]
                for code in range(1,8):
                    v = m["by_class"][str(code)]
                    np.testing.assert_array_equal(counts[:,code].sum(0),
                                [v[f] for f in ("n","hit","correct","exact","extra")])
                n,h,c,e,a = counts.sum(1).T
                np.testing.assert_array_equal(np.column_stack([e,n,h+a,a]),m["blocks"])
                assert abs(2*e.sum()/(n.sum()+h.sum()+a.sum())-m["f1_observed"])<1.e-13
            else:
                for family,v in results["challenge"][k].items():
                    outcome = Counter(q["status"] for q in ledger if q["panel"]==panel and
                                      q["method"]==k and q["family"]==family and q["event"] in (3,6))
                    extra = sum(q["panel"]==panel and q["method"]==k and q["family"]==family for q in extras)
                    assert v==dict(n=s.BLOCKS,hit=s.BLOCKS-outcome["miss"],
                                   correct=outcome["exact"]+outcome["asset"],exact=outcome["exact"],extra=extra)
        changes[panel] = {}
        for k in ("path","peak","smooth"):
            c = Counter((cases[k][key],value) for key,value in cases["joint"].items())
            changes[panel][k] = {a+"->"+b:n for (a,b),n in c.items()}
        changes[panel]["physical"] = dict(by_family)
    assert len(ledger)==(504+144)*len(s.ARMS)
    assert results["zero_extras"]==(not any(e["method"]=="joint" for e in extras))
    with TRACE.open("w",encoding="utf8",newline="") as fp:
        w = csv.DictWriter(fp,fieldnames=ledger[0].keys(),lineterminator="\n")
        w.writeheader()
        w.writerows(ledger)
    audit = dict(predictions=base.digest(s.PRED),results=base.digest(s.RESULT),trace=base.digest(TRACE),
                 overlap=overlap,changes=changes,extras=extras)
    if not AUDIT.exists():
        base.write(AUDIT,audit)
    assert base.read(AUDIT)==json.loads(json.dumps(audit))
    print(changes,"unmatched",Counter(e["method"] for e in extras))


if __name__=="__main__":
    with s.previous.ref.threadpool_limits(1):
        check()
