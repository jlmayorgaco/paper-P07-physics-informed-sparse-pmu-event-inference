"""Verify the paired plants, interventions, observations, calls and all event counts after grading."""
from collections import Counter
import csv
import json
from cli import timing_shift as s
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
    ledger,extras,changes = [],[],{}
    for panel in s.PANELS:
        n_blocks = s.BLOCKS if panel=="joint" else s.PAIRS
        totals = {k:np.zeros((n_blocks,8,5),int) for k in s.ARMS}
        cases = {k:{} for k in s.ARMS}
        by_family = Counter()
        for i,(r,pred) in enumerate(zip(labels[panel]["rows"],doc["calls"][panel],strict=True)):
            assert set(pred)==set(s.ARMS)
            family = r.get("family_id",r["family"])
            assert len(pred["average"])<=len(pred["joint"])
            for a in pred["average"]:
                assert any(dict(p,onset=a["onset"])==a and abs(p["onset"]-a["onset"])<=8
                           for p in pred["joint"])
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
                    if method=="average" and e["code"] in (3,6):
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
                _,hit,_,exact,_ = counts[:,3].sum(0)
                a = sum(e["method"]==k and e["panel"]==panel and e["family"]=="switch"
                        for e in extras)
                assert results["challenge"][k]==dict(n=s.PAIRS,exact=exact,hit=hit,
                    extra=counts[:,:,4].sum(),switch_extra=a,lines=counts[:,2,3].sum())
        changes[panel] = {}
        for k in ("path","joint"):
            c = Counter((cases[k][key],value) for key,value in cases["average"].items())
            changes[panel][k] = {a+"->"+b:n for (a,b),n in c.items()}
        changes[panel]["physical"] = dict(by_family)
    assert len(ledger)==(168+108)*len(s.ARMS)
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
    with s.motion_read.parent.threadpool_limits(1):
        check()
