"""Verify plant parameters, predictions and attribution for the two-by-two covariance trial."""
from collections import Counter
import csv
import json
from cli import split_shift as s
from cli import prefix_audit as earlier

base,np,OUT = s.base,s.np,s.OUT
AUDIT = OUT/"audit.json"
TRACE = OUT/"events.csv"


def physical_panel(x,meta):
    labels = meta["rows"]
    idx = {(r["block"],r["family"]):i for i,r in enumerate(labels)}
    assert len(idx)==len(labels)==s.BLOCKS*13
    assert len(meta["parameters"])==s.BLOCKS
    fixed,_ = earlier.previous.labeled("nominal")
    former = json.loads(s.parent.member("labels.json"))["rows"]
    past = {r["noise"] for r in former if "noise" in r}
    past.update(r["noise"] for _,r in fixed.values() if "noise" in r)
    seeds = [labels[idx[b,"quiet"]]["noise"] for b in range(s.BLOCKS)]
    assert len(set(seeds))==s.BLOCKS and not set(seeds).intersection(past)
    rates = Counter()
    for i,r in enumerate(labels):
        b = r["block"]
        if "parent" in r:
            v = x[idx[b,r["parent"]]].copy()
            e = r["truth"][0]
            mask = v[e["onset"]:e["end"],r["channel"]]
            if e["code"]==7:
                mask[:,0] += .015*e["strength"]
                mask[:,2] += 25*e["strength"]
            else:
                mask[:] = 0.
            np.testing.assert_array_equal(v,x[i])
        else:
            assert r["noise"]==seeds[b] and (x[i,:,:,4]==1).all()
            earlier.physical(r,meta["parameters"][b],fixed[0,"quiet"][1])
            rates[str(round(1/r["audit"]["integrator_step_s"]))]+=1
    assert sum(rates.values())==9*s.BLOCKS
    return rates


def classify(r,declared):
    stats,status = earlier.previous.match(r,declared)
    remaining = set(range(len(declared)))
    out = []
    for e,result in zip(r["truth"],status,strict=True):
        if result=="miss":
            p = {}
        else:
            j = min(remaining,key=lambda i:(abs(e["onset"]-declared[i]["onset"]),i))
            remaining.remove(j)
            p = declared[j]
            assert abs(p["onset"]-e["onset"])<=8
        out.append((e,result,p))
    assert len(remaining)==stats[:,4].sum()
    return stats,out,[declared[i] for i in sorted(remaining)]


def structure(calls):
    return [(p["onset"],p["code"],p["pmu"],
             None if p["code"] in (3,6) else (p["i"],p["j"])) for p in calls]


def check():
    s.guard()
    predictions,results = base.read(s.PRED),base.read(s.RESULT)
    assert results["predictions"]==base.digest(s.PRED)
    assert predictions["seal"]==base.digest(s.SEAL)
    assert predictions["lock"]==base.digest(s.LOCK)
    x,meta = s.panel(),json.loads(s.member("labels.json"))
    rates = physical_panel(x,meta)
    counts = {k:np.zeros((s.BLOCKS,8,5),int) for k in s.ARMS}
    ledger = {k:{} for k in s.ARMS}
    confusion = {k:Counter() for k in s.ARMS}
    lines = {k:Counter() for k in s.ARMS}
    extras,trace = [],[]
    changed = Counter()
    for i,(r,pred) in enumerate(zip(meta["rows"],predictions["calls"],strict=True)):
        b,family = r["block"],r["family"]
        assert set(pred)==set(s.ARMS)
        for u,v in [("AF","AA"),("FF","FA")]+[(k,k+"_F") for k in s.LEARNED]:
            assert structure(pred[u])==structure(pred[v])
            changed[u] += sum(a!=z for a,z in zip(pred[u],pred[v],strict=True))
        line = r["truth"][0]["source"] if family in ("switch","line35","line36") else ""
        row_info = dict(row=i,block=b,family=family,line=line)
        for k in s.ARMS:
            a,out,unmatched = classify(r,pred[k])
            counts[k][b] += a
            for j,(event,status,call) in enumerate(out):
                ledger[k][b,family,j] = status
                if event["code"] in (3,6):
                    if line:
                        lines[k][line+" "+status] += 1
                    if status=="asset":
                        confusion[k][event["source"]+" to BUS"+str(call["i"])] += 1
                if k in s.split.CELLS:
                    trace.append(dict(**row_info,method=k,event=event["code"],onset=event["onset"],
                         truth=event["source"],truth_pmu=event.get("pmu",""),status=status,
                         predicted=call.get("code",""),report=call.get("onset",""),
                         i=call.get("i",""),j=call.get("j",""),pmu=call.get("pmu","")))
            extras.extend(dict(**row_info,method=k,call=p) for p in unmatched)
    movement = {}
    for k,by_block in counts.items():
        m = results["metrics"][k]
        for code in range(1,8):
            v = m["by_class"][str(code)]
            np.testing.assert_array_equal(by_block[:,code,:].sum(0),
                    [v[j] for j in ("n","hit","correct","exact","extra")])
        n,h,c,e,a = by_block.sum(1).T
        np.testing.assert_array_equal(np.column_stack([e,n,h+a,a]),m["blocks"])
        assert abs(2*e.sum()/(n.sum()+h.sum()+a.sum())-m["f1_observed"])<1.e-13
        assert a.sum()==sum(q["method"]==k for q in extras)
        tally = Counter((ledger[k][key]=="exact",v=="exact") for key,v in ledger["AF"].items())
        movement[k] = dict(gained=tally[False,True],lost=tally[True,False],
                           retained=tally[True,True],neither=tally[False,False])
        movement[k]["blocks_with_extra"] = int((a>0).sum())
        if k in s.split.CELLS:
            print(k,movement[k],dict(confusion[k]),dict(lines[k]))
    assert len(trace)==4*14*s.BLOCKS
    with TRACE.open("w",encoding="utf8",newline="") as fp:
        csv_out = csv.DictWriter(fp,list(trace[0]),lineterminator="\n")
        csv_out.writeheader()
        csv_out.writerows(trace)
    audit = dict(results=base.digest(s.RESULT),trace=base.digest(TRACE),rates=dict(rates),
                 movement=movement,confusion=confusion,post_switch=lines,extras=extras,
                 changed_site=changed)
    earlier.previous.stamped(AUDIT,audit)
    print("locations changed",changed)
    print("extra AF",[z for z in extras if z["method"]=="AF"])


if __name__=="__main__":
    with s.ref.threadpool_limits(limits=1):
        check()
