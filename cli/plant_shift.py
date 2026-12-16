"""Freeze, infer and score independently of the ANDES process."""
import hashlib
import io
import json
import sys
import zipfile
from simulators.plant_shift import ROOT,OUT,LOCK,DRAW,SIZES,base,np
from cli import student_trial as s

t,ref = s.t,s.ref
SEAL,PRED,RESULT = (OUT/k for k in ("seal.json","calls.json","results.json"))
PRIMARY = ("trees","gnn","multiscale")
ARMS = ("scaled",*PRIMARY,"temporal","profile","fixed")
REPS = 50000


def source():
    files = [ROOT/p for p in ("cli/plant_shift.py","simulators/plant_shift.py",
                               "cli/transfer_read.py","cli/student_trial.py","models/student_transfer.py",
                               "cli/transfer_panel.py","cli/paired_controls.py","cli/boundary_trial.py",
                               "models/transfer_36.py","models/paired_boundaries.py","cli/transfer_trial.py",
                               "simulators/blind_panel.py","cli/iekf_trial.py","cli/score7030.py")]
    files += [s.LOCK,t.LOCK,ref.LOCK,t.OUT/"controls.zip",t.OUT/"equilibria.npz",s.PRED,
              base.RUNTIME/"src/bayes_v2/plants.py",base.RUNTIME/"src/bayes_v3/andes_solver.py"]
    return {p.relative_to(ROOT).as_posix():base.digest(p) for p in files}


def freeze():
    s.check()
    if OUT.exists() or (ROOT/"output/plant_shift").exists():
        raise ValueError("new experiment directory required")
    OUT.mkdir()
    base.write(LOCK,dict(source=source(),parent="dd4b96a",sizes=SIZES,arms=ARMS,
        primary=PRIMARY,reps=REPS,
        conditions="Per operating block draw 10 independent signs and magnitudes U(.10,.20) per "
        "parameter group and multiply by 1+signed magnitude. Groups GENROU M, TGOV1N R, "
        "TGOV1N T1/T3, IEEEX1 TA/TE, IEEEX1 KA, IEEEST KS. Draw a common ZIP law for P and Q "
        "with Z fraction U(.2,.4), I U(.1,.2), P the balance. Scale and restore all six services "
        "in demand events. Equilibrium demand follows the previous uniform .94 to 1.06 design.",
        panel="Fresh 24-block schedules from transfer_panel.plan. Per block original vs all three "
        "changes on identical events, disturbances, masks, gains, initial demand and noise seeds. "
        "First eight paired blocks also isolate inertia, controls and load law one at a time. "
        "Retry only the identical simulation with the inherited integration policy. No replacements. "
        "Mixed, bias and loss variants inherit parent trajectories. Only 24 independent draws. "
        "Post-training BUS36 exclusion, historical exposure. Same topology and PMU mapping.",
        inference="No training or threshold changes. Eight PMUs, 30 Hz, 720 reports. Previously "
        "frozen proposal models with common estimated-load paired location. No labels, plant "
        "parameters, arm-specific adaptation or matched partners supplied. Seal calls before grading.",
        decision="Primary joint F1 in the combined mismatch arm. One-to-one assignment within 8 "
        "reports before checking class and all assets. Win against each primary comparator requires "
        "strictly positive paired percentile lower endpoint and no more temporally unmatched calls. "
        "Use two-sided Bonferroni intervals over three primary comparisons with 95% family target "
        "and 50000 paired whole-block bootstrap draws conditional on fits. Report every arm, "
        "per-class and per-site counts, extras, quiet records, macro class F1 and exact recall. "
        "Paired change vs nominal and isolated effects are descriptive; use identical blocks. "
        "No online, different-grid or state-of-the-art claim."))


def check():
    if source()!=base.read(LOCK)["source"] or t.files()!=base.read(t.LOCK)["files"] or s.files()!=base.read(s.LOCK)["files"]:
        raise ValueError("seal mismatch")
    original = base.read(ref.LOCK)["inputs"]["code_data"]
    for name,v in original.items():
        if not name.startswith("output/") and base.digest(ROOT/name)!=v:
            raise ValueError(name)


def member(arm,name):
    seal = base.read(SEAL)
    assert seal["lock"]==base.digest(LOCK)==base.read(DRAW)["lock"]
    assert seal["draw"]==base.digest(DRAW)
    entry = seal["arms"][arm]
    path = OUT/(arm+".zip")
    if entry["archive"]!=base.digest(path):
        raise ValueError(arm)
    with zipfile.ZipFile(path) as z:
        b = z.read(name)
    if hashlib.sha256(b).hexdigest()!=entry["files"][name]:
        raise ValueError(name)
    return b


def read(x):
    cuts = t.cutmap(base.read(t.LOCK))
    new = {int(k):v for k,v in base.read(s.LOCK)["cuts"].items()}
    readers,net = t.banks(),t.graph.network()
    rows = []
    for a,prob in zip(x,ref.learned(x),strict=True):
        calls,_ = t.decide(a,readers,cuts,net,prob)
        calls["scaled"] = s.scaled(a,readers,new)
        rows.append({k:calls[k] for k in ARMS})
    return rows


def predict():
    s.check()
    check()
    doc = dict(seal=base.digest(SEAL),lock=base.digest(LOCK),calls={})
    for arm,n in SIZES.items():
        x = np.load(io.BytesIO(member(arm,"pmu.npy")),allow_pickle=False)
        assert x.shape==(13*n,720,8,5)
        doc["calls"][arm] = read(x)
        print(arm,len(x),flush=True)
    base.write(PRED,doc)


def totals(rows,n):
    m = ref.summarize(rows)
    for old in ("covered_assets","exact_covered","exact_other","after_switch","classified_torque_with_set",
                "singletons","wrong_singletons","single_extras"):
        m.pop(old)
    assert m["scheduled"]==14*n and m["records"]==13*n and m["quiet_files"]==n
    cm = np.array(m["confusion"])
    m["macro_class_f1"] = float(np.mean(2*np.diag(cm)[1:]/(cm.sum(0)+cm.sum(1))[1:]))
    m["macro_joint_recall"] = float(np.mean([v["exact"]/v["n"] for v in m["by_class"].values()]))
    events = [e for row in rows for e in row["events"]]
    def counts(seq):
        return [len(seq),sum(bool(e["call"]) for e in seq),
                sum(e["code"]==e["call"].get("code") for e in seq),sum(e["exact"] for e in seq)]
    m["sites"] = {str(j):counts([e for e in events if e["code"] in (3,6) and e["i"]==j])
                  for j in range(30,40)}
    m["contexts"] = {name:counts([e for row in rows if row["family"]==name
                                for e in row["events"] if e["code"] in (3,6)])
                     for name in ("isolated35","isolated36","line35","line36","mixed35","mixed36","other")}
    m["physical_only"] = counts([e for e in events if e["code"]<=4])
    m["blocks"] = []
    for b in range(n):
        sub = [r for r in rows if r["block"]==b]
        total,hit,_,correct = counts([e for r in sub for e in r["events"]])
        extra = sum(len(r["extra"]) for r in sub)
        assert len(sub)==13 and total==14
        m["blocks"].append([correct,total,hit+extra,extra])
    return m


def contrast(one,two,k=1):
    """Columns in each block are exact, scheduled, calls and extras."""
    a,b = [np.array(x["blocks"],int) for x in (one,two)]
    assert len(a)==len(b)
    ix = np.random.default_rng(161239).integers(len(a),size=(REPS,len(a)))
    def f(v):
        x = np.vstack((v.sum(0),v[ix].sum(1)))
        return 2*x[:,0]/(x[:,1]+x[:,2])
    diff = f(a)-f(b)
    lo,hi = np.percentile(diff[1:],[2.5/k,100-2.5/k])
    return dict(delta=float(diff[0]),lo=float(lo),hi=float(hi),
                extras=int(a[:,3].sum()-b[:,3].sum()),win=bool(lo>0 and a[:,3].sum()<=b[:,3].sum()))


def evaluate():
    check()
    saved = base.read(PRED)
    assert saved["seal"]==base.digest(SEAL) and saved["lock"]==base.digest(LOCK)
    metrics,comparison,changes = {},{},{}
    for arm,n in SIZES.items():
        labels = json.loads(member(arm,"labels.json"))["rows"]
        assert len({(r["block"],r["family"]) for r in labels})==len(labels)
        scores = {}
        for k in ARMS:
            rows = [dict(ref.score_one(r["truth"],pred[k],r["block"]),family=r["family"])
                    for r,pred in zip(labels,saved["calls"][arm],strict=True)]
            scores[k] = totals(rows,n)
        metrics[arm] = scores
        comparison[arm] = {k:contrast(scores["scaled"],scores[k],len(PRIMARY) if k in PRIMARY and arm=="joint" else 1)
                           for k in ARMS if k!="scaled"}
        if arm!="nominal":
            changes[arm] = {k:contrast(scores[k],dict(blocks=metrics["nominal"][k]["blocks"][:n])) for k in ARMS}
    return dict(prediction_hash=base.digest(PRED),metrics=metrics,contrasts=comparison,changes=changes,
                passed=all(comparison["joint"][k]["win"] for k in PRIMARY))


def grade():
    r = evaluate()
    if not RESULT.exists():
        base.write(RESULT,r)
    assert base.read(RESULT)==r
    for arm,m in r["metrics"].items():
        for k,v in m.items():
            print(arm,k,v["matched"],v["correct_class"],v["exact"],v["extra"],round(v["f1_observed"],5))
    print(r["passed"],r["contrasts"]["joint"])


if __name__=="__main__":
    if ref.NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("plant imported")
    sys.meta_path.insert(0,ref.NoPlant())
    t.torch.set_num_threads(4)
    with ref.threadpool_limits(limits=1,user_api="blas"):
        {"freeze":freeze,"predict":predict,"grade":grade}[sys.argv[1]]()
