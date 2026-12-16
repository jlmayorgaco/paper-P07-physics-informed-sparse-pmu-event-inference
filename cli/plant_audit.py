"""Independent checks of the paired interventions, all calls, and a conditional gate radius."""
from collections import Counter
import io
import json
from pathlib import Path
import sys
import zipfile
import tempfile
from scipy.linalg import cholesky,solve_triangular
from cli import plant_shift as study
from simulators import plant_shift as panel

np,base,t,s = study.np,study.base,study.t,study.s
OUT = study.OUT
AUDIT = OUT/"audit.json"
DIAG = OUT/"gate.json"


def stamped(path,value):
    if not path.exists():
        base.write(path,value)
    if base.read(path)!=value:
        raise ValueError(f"changed audit {path}")


def frame(arm):
    return np.load(io.BytesIO(study.member(arm,"pmu.npy")),allow_pickle=False)


def labeled(arm):
    meta = json.loads(study.member(arm,"labels.json"))
    rows = {(r["block"],r["family"]):(i,r) for i,r in enumerate(meta["rows"])}
    assert len(rows)==study.SIZES[arm]*13
    return rows,meta["parameters"]


def match(row,call):
    """Independent time-first tally. True onsets are over sixteen reports apart."""
    used = set()
    stats = np.zeros((8,5),dtype=int)
    outcomes = []
    turns = [e["onset"] for e in row["truth"]]
    if len(turns)>1:
        assert min(np.diff(turns))>16
    for e in row["truth"]:
        c = e["code"]
        stats[c,0] += 1
        eligible = [(abs(e["onset"]-p["onset"]),j) for j,p in enumerate(call)
                    if j not in used and abs(e["onset"]-p["onset"])<=8]
        if not eligible:
            outcomes.append("miss")
            continue
        j = min(eligible)[1]
        used.add(j)
        p = call[j]
        stats[c,1] += 1
        if c!=p["code"]:
            outcomes.append("family")
            continue
        stats[c,2] += 1
        if c==2:
            place = "LINE%d-%d"%tuple(sorted((p["i"],p["j"])))
        else:
            place = ("PMU" if c in (5,7) else "BUS")+str(p["i"])
            assert p["i"]==p["j"]
        if place!=e["source"] or (c==6 and "PMU"+str(p["pmu"])!=e["pmu"]):
            outcomes.append("asset")
            continue
        stats[c,3] += 1
        outcomes.append("exact")
    for i,p in enumerate(call):
        if i not in used:
            stats[p["code"],4] += 1
    return stats,outcomes


def verify_parameters(row,orig,theta,arm):
    """Compare the actual post-conversion coefficients, not just requested case values."""
    assert row["seed"]==orig["seed"] and row["noise"]==orig["noise"]
    assert row["condition"]==orig["condition"]
    audit = row["audit"]
    assert audit["event_count"]==len(row["truth"]) and audit["report_samples"]==720
    assert audit["integrator_step_s"] in (1/128,1/256,1/512)
    assert audit["pflow"] and audit["load_restored"] and audit["branches_reconnected"] and audit["faults_cleared"]
    assert abs(audit["tds_end_s"]-24)<1.e-8
    assert audit["case_sha256"]==base.read(t.OUT/"export.json")["sha256"]["case"]
    assert abs(audit["load_scale"]-orig["audit"]["load_scale"])<1.e-10
    for name,group in panel.FIELDS.items():
        gain = np.asarray(theta[group])
        assert len(gain)==10 and np.all((abs(gain-1)>=.1)&(abs(gain-1)<=.2))
        active = arm=="joint" or (arm=="inertia" and group=="mass") or (arm=="control" and group!="mass")
        for part in ("input","effective"):
            p,q = [np.array(rec["plant"][part][name]) for rec in (row,orig)]
            np.testing.assert_allclose(p/q,gain if active else np.ones(10),rtol=1.e-9,atol=1.e-11)
    zip3 = theta["zip"] if arm in ("load","joint") else [1.,0.,0.]
    assert abs(sum(zip3)-1.)<1.e-12
    if arm in ("load","joint"):
        assert .2<=zip3[2]<=.4 and .1<=zip3[1]<=.2
    np.testing.assert_allclose(row["plant"]["zip"],zip3*2,rtol=0,atol=1.e-12)
    if row["family"]=="load":
        actions = audit["load_alter_actions"]
        fields = panel.ALTER if arm in ("load","joint") else panel.ALTER[:2]
        assert len(actions)==2*len(fields)
        e = row["truth"][0]
        for key in fields:
            operations = sorted((a["time_s"],a["value"]) for a in actions if a["source"]==key)
            start,stop = operations
            np.testing.assert_allclose([start[0]*30,stop[0]*30],[e["onset"],e["end"]],atol=1.e-5)
            np.testing.assert_allclose(start[1],(1+e["strength"])*stop[1],rtol=1.e-9,atol=1.e-9)
            np.testing.assert_allclose(stop[1],orig["plant"]["at_load"][key],rtol=1.e-9,atol=1.e-9)


def validate():
    study.check()
    results = base.read(study.RESULT)
    assert results["prediction_hash"]==base.digest(study.PRED)
    forecasts = base.read(study.PRED)["calls"]
    reference,ref_theta = labeled("nominal")
    original = frame("nominal")
    out = dict(predictions=base.digest(study.PRED),results=base.digest(study.RESULT),arms={})
    seen = {}
    noise = [reference[b,"quiet"][1]["noise"] for b in range(24)]
    assert len(set(noise))==24
    for arm,n in study.SIZES.items():
        labels,theta = labeled(arm)
        assert theta==ref_theta[:n]
        x = frame(arm)
        assert x.shape==(13*n,720,8,5) and np.isfinite(x).all()
        assert len(forecasts[arm])==len(x)
        by_method = {k:np.zeros((n,8,5),dtype=int) for k in study.ARMS}
        ledger = {k:{} for k in study.ARMS}
        changed,rates = Counter(),Counter()
        for key,(i,r) in labels.items():
            b,family = key
            src,orig = reference[key]
            assert r["truth"]==orig["truth"]
            if "parent" in r:
                assert r==orig
                y = x[labels[b,r["parent"]][0]].copy()
                e = r["truth"][0]
                segment = y[e["onset"]:e["end"],r["channel"]]
                if e["code"]==7:
                    segment[:,0] += .015*e["strength"]
                    segment[:,2] += 25*e["strength"]
                else:
                    segment[:] = 0.
                np.testing.assert_array_equal(y,x[i])
            else:
                assert r["noise"]==noise[b]
                verify_parameters(r,orig,theta[b],arm)
                rates[str(round(1/r["audit"]["integrator_step_s"]))] += 1
                assert (x[i,:,:,4]==1).all()
                if not np.array_equal(x[i],original[src]):
                    changed[family]+=1
            calls = forecasts[arm][i]
            assert set(calls)==set(study.ARMS)
            for k,values in calls.items():
                count,outcomes = match(r,values)
                by_method[k][b] += count
                for j,status in enumerate(outcomes):
                    ledger[k][b,family,j] = status
        if arm!="nominal":
            assert all(changed[family]==n for family in ("line35","line36","isolated35","isolated36","other"))
        else:
            seen = ledger
        movement = {}
        for k,z in by_method.items():
            m = results["metrics"][arm][k]
            for c in range(1,8):
                vals = m["by_class"][str(c)]
                assert list(z[:,c,:].sum(0))==[vals[name] for name in ("n","hit","correct","exact","extra")]
            total,matched,correct,exact,extras = z.sum(1).T
            np.testing.assert_array_equal(np.column_stack([exact,total,matched+extras,extras]),m["blocks"])
            assert abs(2*exact.sum()/(total+matched+extras).sum()-m["f1_observed"])<1.e-12
            movement[k] = dict(Counter(seen[k][key]+"_to_"+v for key,v in ledger[k].items()))
        out["arms"][arm] = dict(rates=dict(rates),changed=dict(changed),transitions=movement)
        print("audited",arm,len(x),dict(rates),flush=True)
    stamped(AUDIT,out)


def gate(x,u,gamma):
    """Columns of x and u contain whitened windows and corresponding unit directions."""
    z = (u*x).sum(0)
    b = gamma/np.sqrt(len(x)-1)
    r = np.linalg.norm(x-u*z,axis=0)
    margin = np.minimum(z-gamma,(z-b*r)/np.sqrt(1+b*b))
    score = z/np.maximum(1.,r/np.sqrt(len(x)-1))
    return score,margin


def window_pair(a,e,bank,gamma):
    _,live,_,p = t.pb.observations(a)
    times = [e["onset"],e["end"]]
    keep = np.tile(live[:,:7].all(0),len(t.pb.TAU))
    L = cholesky(bank["cov"][np.ix_(keep,keep)],lower=True)
    y = solve_triangular(L,p[times][:,keep].T,lower=True)
    sig = bank["signals"][e["bus"]-30,keep]
    v = solve_triangular(L,sig,lower=True)
    u = v[:,None]/np.linalg.norm(v)*[1.,-1.]
    scores,radii = gate(y,u,gamma)
    assert np.all((scores>gamma)==(radii>0.))
    return y,scores,radii


def condition():
    """Oracle candidate, before veto, temporal maximization and site re-ranking. No retuning."""
    bank = t.banks()[2]
    gamma = base.read(s.LOCK)["cuts"]["3"]
    original = frame("nominal")
    reference,_ = labeled("nominal")
    report = {}
    for arm in ("inertia","control","load","joint"):
        x = frame(arm)
        labels,_ = labeled(arm)
        pairs = []
        for key,(i,r) in labels.items():
            if not r["truth"] or r["truth"][-1]["code"] not in (3,6):
                continue
            j,_ = reference[key]
            e = r["truth"][-1]
            y0,w0,r0 = window_pair(original[j],e,bank,gamma)
            y1,w1,r1 = window_pair(x[i],e,bank,gamma)
            perturb = np.linalg.norm(y0-y1,axis=0)
            covered = bool(np.all(perturb<r0))
            if covered and not np.all(r1>0):
                raise ValueError("violated gate certificate")
            pairs.append(dict(block=key[0],context=key[1],nominal=w0.tolist(),altered=w1.tolist(),
                              radius=r0.clip(min=0).tolist(),perturbation=perturb.tolist(),covered=covered,
                              initial=bool(r0.min()>0),final=bool(r1.min()>0)))
        assert len(pairs)==study.SIZES[arm]*7
        report[arm] = dict(n=len(pairs),initial=sum(p["initial"] for p in pairs),
                           certified=sum(p["covered"] for p in pairs),
                           retained=sum(p["initial"] and p["final"] for p in pairs),pairs=pairs)
        print(arm,{k:v for k,v in report[arm].items() if k!="pairs"})
    stamped(DIAG,dict(predictions=base.digest(study.PRED),diagnostics=report))


def replay(learned):
    from cli import paired_controls as controls
    from cli.transfer_read import Reader
    study.check()
    doc = base.read(study.PRED)
    assert doc["seal"]==base.digest(study.SEAL) and doc["lock"]==base.digest(study.LOCK)
    with tempfile.TemporaryDirectory() as folder:
        reader = Reader()
        if learned:
            weights = base.read(study.ref.LOCK)["inputs"]["weights"]
            controls.WORK = Path(folder)
            with zipfile.ZipFile(t.OUT/"controls.zip") as z:
                for name in ("trees.joblib","temporal.npz","gnn.npz","multiscale.npz"):
                    blob = z.read(name)
                    if study.hashlib.sha256(blob).hexdigest()!=weights[name]:
                        raise ValueError("classifier hash mismatch")
                    (controls.WORK/name).write_bytes(blob)
        for arm in study.SIZES:
            x = frame(arm)
            saved = doc["calls"][arm]
            if learned:
                assert study.read(x)==saved
            else:
                for a,row in zip(x,saved,strict=True):
                    assert reader.read(a)==row["scaled"]
            print("replayed",arm,len(x),flush=True)


if __name__=="__main__":
    if study.ref.NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("plant module imported")
    sys.meta_path.insert(0,study.ref.NoPlant())
    t.torch.set_num_threads(4)
    with study.ref.threadpool_limits(limits=1,user_api="blas"):
        if sys.argv[1]=="audit":
            validate()
            condition()
        elif sys.argv[1]=="replay":
            replay(sys.argv[2:]==["--trusted-controls"])
        else:
            raise ValueError("expected audit or replay")
