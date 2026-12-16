"""Lock before sampling, publish calls, and only then grade complete records."""
import hashlib
import io
import json
import sys
import tempfile
import zipfile
from pathlib import Path
from cli import prefix_fit as fit
from simulators.prefix_shift import WORK,BLOCKS

old,pc,model,base,ROOT,OUT,np = fit.old,fit.pc,fit.model,fit.base,fit.ROOT,fit.OUT,fit.np
ref,t = old.ref,old.t
LOCK,DRAW,SEAL,PRED,RESULT = (OUT/n for n in
                            ("protocol.json","draw.json","seal.json","calls.json","results.json"))
PRIMARY = ("scaled","trees","trees_plus","gnn","multiscale")
ARMS = ("prefix",*PRIMARY,"temporal","pooled","shared","original_cut","cut_only","trees_location")


def source():
    paths = [ROOT/p for p in ("cli/prefix_shift.py","cli/prefix_fit.py","models/prefix_recovery.py",
                              "simulators/prefix_shift.py","models/physical_profile.py",
                              "models/seven_contrast.py","models/seven_windows.py")]
    paths += [fit.ACTIVE,fit.EXTRA,fit.FIT,old.LOCK,old.SEAL,old.OUT/"joint.zip"]
    return {**old.source(),**t.files(),**{p.relative_to(ROOT).as_posix():base.digest(p) for p in paths}}


def freeze():
    if WORK.exists() or any(p.exists() for p in (LOCK,DRAW,SEAL,PRED,RESULT,OUT/"joint.zip")):
        raise RuntimeError("requires an undrawn study")
    old.s.check()
    old.check()
    f = base.read(fit.FIT)
    assert f["forest"]==base.digest(fit.EXTRA) and f["cov"]==base.digest(fit.ACTIVE)
    assert f["prior_panel"]==base.digest(old.OUT/"joint.zip")
    base.write(LOCK,dict(source=source(),primary=PRIMARY,arms=ARMS,blocks=BLOCKS,
        parent=base.read(old.LOCK)["conditions"],training=f,
        design="24 fresh blocks, combined parameter changes only. Locked transfer schedule and eight "
        "PMUs. 216 ANDES trajectories with retained retries, 312 records, 336 events. No redraws. "
        "Within-block common noise and schedules. Four measurement variants derived per block.",
        method="Read preceding 11 current-angle increments at each candidate onset, forecast 14 "
        "increments with the Schur gain. RMS >= 0.6 selects the recovery covariance fitted from "
        "48 previous switch, fault and load records in blocks 0-15. Other prefixes retain the nominal "
        "bank. Freeze the law for removal and ranking. Torque threshold 5.5. Prior panel was inspected. "
        "No BUS36 torque traces in fitting or cut selection. Full-record scoring and masks, no online claim.",
        controls="Original scaled P07 and archived classifiers unchanged. ExtraTrees+ refitted with "
        "the 48 additional examples and the old thresholds. Pooled always uses the active law. "
        "Shared keeps old localization. Original_cut keeps old cutoff in prefix. Cut_only uses old "
        "P07 with new cutoff alone. Trees_location applies new location to original ExtraTrees calls.",
        decision="Joint F1 is 2 exact / (scheduled + calls). Match times first within 8 reports. "
        "Require lower endpoint above zero and no more unmatched calls per primary comparison. "
        "50,000 paired block bootstrap replicates with fixed fits and 99% percentile intervals "
        "over five primary comparisons (Bonferroni). Overall win requires all five. Separately report "
        "if all extras eliminated, extras and exact changes vs previous scaled reader on this draw, "
        "per-class, quiet, BUS35/36, line context and descriptive ablations."))
    print(base.digest(LOCK))


def guard():
    old.check()
    old.s.check()
    if base.read(LOCK)["source"]!=source():
        raise RuntimeError("frozen dependency changed")
    seal = base.read(SEAL)
    assert seal["lock"]==base.read(DRAW)["lock"]==base.digest(LOCK)
    assert seal["draw"]==base.digest(DRAW)
    assert seal["arms"]["joint"]["archive"]==base.digest(OUT/"joint.zip")


def member(name):
    with zipfile.ZipFile(OUT/"joint.zip") as z:
        b = z.read(name)
    assert hashlib.sha256(b).hexdigest()==base.read(SEAL)["arms"]["joint"]["files"][name]
    return b


def panel():
    x = np.load(io.BytesIO(member("pmu.npy")),allow_pickle=False)
    assert x.shape==(13*BLOCKS,720,8,5) and np.isfinite(x).all()
    return x


def read(x):
    new = model.Forecaster(fit.Reader(),np.load(fit.ACTIVE,allow_pickle=False)["active"])
    engine = new.reader
    forest = fit.joblib.load(fit.EXTRA)
    cuts = t.cutmap(base.read(t.LOCK))
    output = []
    for i,(a,prob) in enumerate(zip(x,ref.learned(x),strict=True)):
        row = new.read(a,True)
        row["scaled"] = engine.read(a)
        bank = model.tr.physical(engine.old,engine.obs,model.tr.operating_point(a,engine.eq))
        pack = model.pb.scores(a,bank)
        original = old.s.student(a,engine.fixed,model.pb.scores(a,engine.fixed))
        harder = model.pb.output(pack,model.pb.propose(original),{**engine.cuts,3:model.CUT})
        row["cut_only"] = model.tr.profile(a,bank,pack,harder)
        prob["trees_plus"] = forest.predict_proba(pc.sw.features(pc.windows(a),pc.W))
        for label,p in prob.items():
            cut = cuts["trees" if label=="trees_plus" else label]
            calls = model.pb.output(pack,ref.decode(p),cut)
            row[label] = model.tr.profile(a,bank,pack,calls)
            if label=="trees":
                row["trees_location"] = new.locate(a,calls,model.past(a)[2],bank,pack)
        assert set(row)==set(ARMS)
        output.append(row)
        if (i+1)%52==0:
            print(i+1,flush=True)
    return output


def predict(repeat=False):
    guard()
    # Use the same trusted local weights as the original matched trial.
    weights = base.read(ref.LOCK)["inputs"]["weights"]
    with tempfile.TemporaryDirectory() as folder:
        pc.WORK = Path(folder)
        with zipfile.ZipFile(t.OUT/"controls.zip") as z:
            for name in ("trees.joblib","gnn.npz","temporal.npz","multiscale.npz"):
                blob = z.read(name)
                assert hashlib.sha256(blob).hexdigest()==weights[name]
                (pc.WORK/name).write_bytes(blob)
        doc = dict(seal=base.digest(SEAL),lock=base.digest(LOCK),calls=read(panel()))
    if repeat:
        assert base.read(PRED)==doc
    else:
        base.write(PRED,doc)


def grade():
    guard()
    doc = base.read(PRED)
    assert doc["seal"]==base.digest(SEAL) and doc["lock"]==base.digest(LOCK)
    rows = json.loads(member("labels.json"))["rows"]
    metrics = {}
    for arm in ARMS:
        scored = [dict(ref.score_one(r["truth"],pred[arm],r["block"]),family=r["family"])
                  for r,pred in zip(rows,doc["calls"],strict=True)]
        m = metrics[arm] = old.totals(scored,BLOCKS)
        print(arm,m["matched"],m["correct_class"],m["exact"],m["extra"],round(m["f1_observed"],5))
    c = {k:old.contrast(metrics["prefix"],metrics[k],len(PRIMARY) if k in PRIMARY else 1)
         for k in ARMS if k!="prefix"}
    out = dict(predictions=base.digest(PRED),metrics=metrics,contrasts=c,
               passed=all(c[k]["win"] for k in PRIMARY),zero_extras=metrics["prefix"]["extra"]==0)
    if not RESULT.exists():
        base.write(RESULT,out)
    assert base.read(RESULT)==out
    print(out["passed"],{k:c[k] for k in PRIMARY})


if __name__=="__main__":
    if ref.NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("simulator loaded")
    sys.meta_path.insert(0,ref.NoPlant())
    t.torch.set_num_threads(4)
    with ref.threadpool_limits(limits=1,user_api="blas"):
        {"freeze":freeze,"predict":predict,"replay":lambda:predict(True),"grade":grade}[sys.argv[1]]()
