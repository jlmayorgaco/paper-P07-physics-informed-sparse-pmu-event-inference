"""Verify the paired plants, interventions, observations, calls and all event counts after grading."""
from collections import Counter
import csv
import json
from cli import edge_shift as s
from cli import edge_controls as controls
from cli import split_audit as old

np,base,OUT = s.np,s.base,s.OUT
TRACE,AUDIT = OUT/"events.csv",OUT/"audit.json"


def inspect_plant(x,meta,z,paired):
    labels = meta["rows"]
    idx = {(r["block"],r["family"]):i for i,r in enumerate(labels)}
    assert len(idx)==len(labels)==s.BLOCKS*13
    assert len(meta["parameters"])==s.BLOCKS
    nominal = old.earlier.previous.labeled("nominal")[0][0,"quiet"][1]
    previous = json.loads(s.first.member("joint","labels.json"))["rows"]
    previous += json.loads(s.prior.member("challenge","labels.json"))["rows"]
    old_seeds = {r["noise"] for r in previous if "noise" in r}
    rows = paired["rows"]
    by = {(r["block"],r["family"]):i for i,r in enumerate(rows)}
    assert len(by)==len(rows)==2*s.PAIRS
    assert len(paired["parameters"])==s.PAIRS
    seeds = [rows[by[b,"switch"]]["noise"] for b in range(s.PAIRS)]
    assert len(set(seeds))==s.PAIRS and not old_seeds.intersection(seeds)
    overlap = []
    for b in range(s.PAIRS):
        j,k = by[b,"switch"],by[b,"line39"]
        switch,line = rows[j],rows[k]
        assert line["truth"][:-1]==switch["truth"]
        assert switch["truth"][0]["source"]==s.HELD
        assert paired["parameters"][b]==meta["parameters"][b]
        for family in ("line35","line36"):
            pulse = labels[idx[b,family]]
            assert pulse["truth"][0]==switch["truth"][0]
            assert dict(pulse["truth"][1],bus=39,source="BUS39")==line["truth"][1]
        assert line["truth"][-1]["source"]=="BUS39" and line["truth"][-1]["code"]==3
        assert switch["condition"]==line["condition"] and line["noise"]==seeds[b]
        for i in (j,k):
            assert (z[i,:,:,4]==1).all()
            old.earlier.physical(rows[i],paired["parameters"][b],nominal)
        if b<s.BLOCKS:
            i = idx[b,"switch"]
            np.testing.assert_array_equal(x[i],z[j])
            assert labels[i]==switch
            overlap.append((i,j))
    assert len(overlap)==s.BLOCKS
    for i,r in enumerate(labels):
        b = r["block"]
        if "parent" in r:
            value = x[idx[b,r["parent"]]].copy()
            e = r["truth"][0]
            view = value[e["onset"]:e["end"],r["channel"]]
            if e["code"]==7:
                view[:,0] += .015*e["strength"]
                view[:,2] += 25*e["strength"]
            else:
                view[:] = 0.
            np.testing.assert_array_equal(value,x[i])
        else:
            assert r["noise"]==seeds[b] and (x[i,:,:,4]==1).all()
            old.earlier.physical(r,meta["parameters"][b],nominal)
    assert sum("parent" not in r for r in labels)==9*s.BLOCKS
    return overlap


def check():
    s.guard()
    doc,results = base.read(s.PRED),base.read(s.RESULT)
    assert doc["seal"]==base.digest(s.SEAL) and doc["lock"]==base.digest(s.LOCK)
    assert results["predictions"]==base.digest(s.PRED)
    labels = {p:json.loads(s.member(p,"labels.json")) for p in s.PANELS}
    overlap = inspect_plant(s.data("joint"),labels["joint"],s.data("challenge"),labels["challenge"])
    for i,j in overlap:
        assert doc["calls"]["joint"][i]==doc["calls"]["challenge"][j]
    sec = base.read(controls.PRED)
    assert sec["registered"]==base.digest(s.PRED) and sec["secondary"]==base.digest(controls.LOCK)
    assert base.read(controls.LOCK)["inputs"]==controls.inputs()
    assert s.exclusion()==base.read(s.LOCK)["exclusion"]
    for i,j in overlap:
        assert sec["calls"]["joint"][i]==sec["calls"]["challenge"][j]
    methods = (*s.ARMS,"original")
    ledger,extras,summary = [],[],{}
    for panel in s.PANELS:
        totals = {k:np.zeros((s.BLOCKS,8,5),int) for k in methods}
        rows = labels[panel]["rows"]
        assert len(rows)==s.PANELS[panel]
        for i,(r,pred,ref) in enumerate(zip(rows,doc["calls"][panel],sec["calls"][panel],strict=True)):
            assert set(pred)==set(s.ARMS)|{"trace"}
            assert set(ref)=={"original","joint","average"}
            for key in ("joint","average"):
                assert [{k:v for k,v in p.items() if k!="end"} for p in ref[key]]==pred[key]
            for method in methods:
                calls = ref[method] if method in ref else pred[method]
                if method=="endpoints":
                    for p in calls:
                        if p not in pred["path"]:
                            assert p["code"]==3 and 25<=p["end"]-p["onset"]<=68
                            assert any(q["code"]==2 for q in pred["path"])
                            assert any(t["reason"]=="accepted" and t["site"]==p["i"] and
                                t["start"]==p["onset"] and t["end"]==p["end"] for t in pred["trace"])
                stats,truth,unmatched = old.classify(r,calls)
                totals[method][r["block"]] += stats
                info = dict(panel=panel,row=i,block=r["block"],family=r["family"],method=method)
                extras.extend(dict(**info,call=p) for p in unmatched)
                for e,status,p in truth:
                    post = r["family"] in ("line35","line36","line39") and e["code"]==3
                    delay = p["onset"]-e["onset"] if p else ""
                    delta = p["end"]-e["end"] if "end" in p else ""
                    both = int(status=="exact" and delta!="" and abs(delta)<=8)
                    ledger.append(dict(**info,event=e["code"],truth=e["source"],truth_pmu=e.get("pmu",""),
                        onset=e["onset"],end=e.get("end",""),status=status,report=p.get("onset",""),
                        removal=p.get("end",""),dt=delay,de=delta,post=int(post),both=both if post else "",
                        code=p.get("code",""),site=p.get("i",""),second=p.get("j",""),pmu=p.get("pmu","")))
        summary[panel] = {}
        for k,counts in totals.items():
            n,h,c,e,a = counts.sum(1).T
            report = summary[panel][k] = dict(scheduled=int(n.sum()),matched=int(h.sum()),
                correct=int(c.sum()),exact=int(e.sum()),extra=int(a.sum()),by_family={})
            if k in s.ARMS:
                if panel=="joint":
                    m = results["metrics"][k]
                    for code in range(1,8):
                        v = m["by_class"][str(code)]
                        np.testing.assert_array_equal(counts[:,code].sum(0),
                                    [v[f] for f in ("n","hit","correct","exact","extra")])
                    np.testing.assert_array_equal(np.column_stack([e,n,h+a,a]),m["blocks"])
                    assert abs(2*e.sum()/(n.sum()+h.sum()+a.sum())-m["f1_observed"])<1.e-13
                else:
                    _,hit,_,exact,_ = counts[:,3].sum(0)
                    switch = sum(x["method"]==k and x["panel"]==panel and x["family"]=="switch"
                                 for x in extras)
                    assert results["challenge"][k]==dict(n=s.PAIRS,exact=exact,hit=hit,
                        extra=counts[:,:,4].sum(),switch_extra=switch,lines=counts[:,2,3].sum())
            post = [x for x in ledger if x["panel"]==panel and x["method"]==k and x["post"]]
            assert len(post)==(72 if panel=="joint" else 36)
            for family in sorted({x["family"] for x in post}):
                seq = [x for x in post if x["family"]==family]
                report["by_family"][family] = dict(n=len(seq),matched=sum(x["dt"]!="" for x in seq),
                     exact=sum(x["status"]=="exact" for x in seq),both=sum(x["both"] for x in seq),
                     ends=sum(x["de"]!="" for x in seq))
            if k=="endpoints":
                assert results["edges"][panel]==dict(n=len(post),exact=sum(x["status"]=="exact" for x in post),
                                                    both=sum(x["both"] for x in post))
            print(panel,k,report["exact"],report["extra"],report["by_family"])
    assert len(ledger)==(504+108)*len(methods)
    with TRACE.open("w",encoding="utf8",newline="") as fp:
        w = csv.DictWriter(fp,fieldnames=ledger[0].keys(),lineterminator="\n")
        w.writeheader()
        w.writerows(ledger)
    audit = dict(predictions=base.digest(s.PRED),secondary=base.digest(controls.PRED),
                 results=base.digest(s.RESULT),trace=base.digest(TRACE),
                 overlap=overlap,summary=summary,extras=extras)
    if not AUDIT.exists():
        base.write(AUDIT,audit)
    assert base.read(AUDIT)==json.loads(json.dumps(audit))
    print("unmatched",Counter(e["method"] for e in extras))


if __name__=="__main__":
    with s.motion_read.parent.threadpool_limits(1):
        check()
