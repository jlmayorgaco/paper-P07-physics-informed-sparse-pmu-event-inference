"""Secondary audit after the prediction seal. Paired trajectories never enter the reader."""
from collections import Counter
import json
from cli import prefix_shift as s
from cli import plant_audit as previous
from simulators.plant_shift import ALTER,FIELDS

base,OUT,np = s.base,s.OUT,s.np
AUDIT = OUT/"audit.json"


def physical(row,theta,nominal):
    # The former nominal metadata supply the case constants, never a PMU history.
    log = row["audit"]
    assert log["case_sha256"]==nominal["audit"]["case_sha256"]
    assert log["pflow"] and log["event_count"]==len(row["truth"]) and log["report_samples"]==720
    assert log["load_restored"] and log["faults_cleared"] and log["branches_reconnected"]
    assert abs(log["tds_end_s"]-24)<1.e-8 and log["integrator_step_s"] in (1/128,1/256,1/512)
    assert .94<=log["load_scale"]<=1.06
    for name,group in FIELDS.items():
        gain = np.asarray(theta[group])
        assert len(gain)==10 and np.all((abs(gain-1)>=.1)&(abs(gain-1)<=.2))
        for label in ("input","effective"):
            values = np.array(row["plant"][label][name])
            ref = np.array(nominal["plant"][label][name])
            np.testing.assert_allclose(values/ref,gain,rtol=1.e-8)
    p,i,z = theta["zip"]
    assert .1<=i<=.2 and .2<=z<=.4 and abs(p+i+z-1)<1.e-10
    np.testing.assert_allclose(row["plant"]["zip"],[p,i,z]*2,rtol=1.e-10)
    if row["family"]=="load":
        e = row["truth"][0]
        actions = log["load_alter_actions"]
        assert len(actions)==12
        for k in ALTER:
            start,stop = sorted((a["time_s"],a["value"]) for a in actions if a["source"]==k)
            v = row["plant"]["at_load"][k]
            np.testing.assert_allclose([start[0]*30,stop[0]*30,start[1],stop[1]],
                    [e["onset"],e["end"],v*(1+e["strength"]),v],atol=1.e-6)


def check():
    s.guard()
    data = s.panel()
    labels = json.loads(s.member("labels.json"))
    rows = labels["rows"]
    idx = {(r["block"],r["family"]):i for i,r in enumerate(rows)}
    assert len(idx)==len(rows)==s.BLOCKS*13
    old,_ = previous.labeled("nominal")
    nominal = old[0,"quiet"][1]
    noise = [rows[idx[b,"quiet"]]["noise"] for b in range(s.BLOCKS)]
    assert len(set(noise))==s.BLOCKS and not set(noise).intersection(r["noise"] for _,r in old.values() if "noise" in r)
    calls,results = base.read(s.PRED),base.read(s.RESULT)
    assert results["predictions"]==base.digest(s.PRED)
    assert calls["seal"]==base.digest(s.SEAL)
    counts = {k:np.zeros((s.BLOCKS,8,5),int) for k in s.ARMS}
    logs = {k:{} for k in s.ARMS}
    extra = {k:Counter() for k in s.ARMS}
    loc = {k:Counter() for k in s.ARMS}
    by_line = {k:Counter() for k in s.ARMS}
    rates = Counter()
    for i,(r,pred) in enumerate(zip(rows,calls["calls"],strict=True)):
        b,f = r["block"],r["family"]
        if "parent" in r:
            v = data[idx[b,r["parent"]]].copy()
            e = r["truth"][0]
            segment = v[e["onset"]:e["end"],r["channel"]]
            if e["code"]==7:
                segment[:,0] += .015*e["strength"]
                segment[:,2] += 25*e["strength"]
            else:
                segment[:] = 0.
            np.testing.assert_array_equal(v,data[i])
        else:
            assert r["noise"]==noise[b]
            assert (data[i,:,:,4]==1).all()
            physical(r,labels["parameters"][b],nominal)
            rates[str(round(1/r["audit"]["integrator_step_s"]))]+=1
        for k,v in pred.items():
            a,status = previous.match(r,v)
            counts[k][b] += a
            group = r["truth"][0]["source"] if f in ("switch","line35","line36") else f
            if a[:,4].sum():
                extra[k][group] += int(a[:,4].sum())
            for j,u in enumerate(status):
                logs[k][b,f,j] = u
                if u=="asset":
                    e = r["truth"][j]
                    match = min(v,key=lambda p:abs(e["onset"]-p["onset"]))
                    loc[k][e["source"]+" to "+str(match["i"])] += 1
                if f in ("line35","line36") and j==1:
                    by_line[k][group+" "+u] += 1
    changes = {}
    for k,z in counts.items():
        m = results["metrics"][k]
        for c in range(1,8):
            v = m["by_class"][str(c)]
            assert z[:,c,:].sum(0).tolist()==[v[j] for j in ("n","hit","correct","exact","extra")]
        n,h,_,e,a = z.sum(1).T
        np.testing.assert_array_equal(np.column_stack([e,n,h+a,a]),m["blocks"])
        assert abs(2*e.sum()/(n.sum()+h.sum()+a.sum())-m["f1_observed"])<1.e-12
        transitions = Counter((logs[k][j]=="exact",v=="exact") for j,v in logs["prefix"].items())
        changes[k] = dict(gained=transitions[False,True],lost=transitions[True,False],
                          retained=transitions[True,True],neither=transitions[False,False])
    assert sum(rates.values())==216
    f = s.model.Forecaster(s.fit.Reader(),np.load(s.fit.ACTIVE,allow_pickle=False)["active"])
    forecasts = []
    for b in range(s.BLOCKS):
        i = idx[b,"switch"]
        line = rows[i]["truth"][0]["source"]
        j = idx[b,"line35"]
        h = idx[b,"line36"]
        t = rows[j]["truth"][-1]["onset"]
        assert t==rows[h]["truth"][-1]["onset"] and rows[j]["truth"][0]==rows[i]["truth"][0]
        # Forecast before the pulse. Its target is the 14-report line-only continuation.
        # There is only one distinct prefix per operating block.
        k,mu,_ = f.forecast(data[j])
        truth = s.model.pb.observations(data[i])[3][t,s.model.N:]
        prefix,_,_ = s.model.past(data[j])
        def err(v):
            return float(np.linalg.norm(truth-v))
        def fixed(regime):
            _,gain,_ = f.condition(regime,(True,)*7)
            return err(gain@prefix[t])
        forecasts.append(dict(block=b,line=line,regime=int(k[t]),zero=err(0),
                              nominal=fixed(0),pooled=fixed(1),prefix=err(mu[t])))
    scores = {}
    for line in ("LINE21-22","LINE7-8"):
        part = [r for r in forecasts if r["line"]==line]
        scores[line] = dict(n=len(part),active=sum(r["regime"] for r in part),
            median={k:float(np.median([r[k] for r in part])) for k in ("nominal","prefix","pooled","zero")})
    doc = dict(results=base.digest(s.RESULT),rates=dict(rates),changes=changes,extras=extra,
               locations=loc,post_switch=by_line,prediction_error=scores,forecasts=forecasts)
    previous.stamped(AUDIT,doc)
    for k in ("scaled","prefix","trees","trees_plus","pooled"):
        print(k,changes[k],dict(extra[k]),dict(by_line[k]),dict(loc[k]))
    print(scores)


if __name__=="__main__":
    with s.ref.threadpool_limits(limits=1):
        check()
