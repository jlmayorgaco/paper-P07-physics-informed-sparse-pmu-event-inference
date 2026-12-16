"""Prospective factorial comparison, sealed before sampling and before grading."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import zipfile

from cli import prefix_shift as parent
from cli import prefix_read
from models import split_recovery as split
from simulators.split_shift import OUT,WORK,BLOCKS

base,ROOT,np,ref,old,pc = parent.base,parent.ROOT,parent.np,parent.ref,parent.old,parent.pc
LOCK,DRAW,SEAL,PRED,RESULT = (OUT/n for n in
                            ("protocol.json","draw.json","seal.json","calls.json","results.json"))
PRIMARY = ("AA","FF")
LEARNED = ("trees","trees_plus","gnn","multiscale","temporal")
ARMS = (*split.CELLS,"scaled",*LEARNED,*(k+"_F" for k in LEARNED))


def source():
    files = [ROOT/p for p in ("models/split_recovery.py","cli/split_shift.py","cli/prefix_read.py",
                            "simulators/split_shift.py","cli/iekf_read.py")]
    files += [parent.LOCK,parent.PRED,parent.RESULT]
    return {**parent.source(),**{p.relative_to(ROOT).as_posix():base.digest(p) for p in files}}


def freeze():
    parent.guard()
    if WORK.exists() or OUT.exists():
        raise ValueError("requires a fresh undrawn trial")
    OUT.mkdir()
    base.write(LOCK,dict(source=source(),blocks=BLOCKS,arms=ARMS,primary=PRIMARY,
        plant=base.read(old.LOCK)["conditions"],parent=base.digest(parent.LOCK),
        choice="AF is primary because previous AA detected more pulses in mixed events, while "
        "FF interchanged BUS35 and BUS36 less often. Previous trial examined. A selects C0 or C1 "
        "on the preceding 11 increments with RMS cut 0.6. F always uses learned recovery C1. "
        "First letter controls detection and removal, second controls the common-amplitude location "
        "profile only. Same threshold 5.5, covariance matrices, mask rule, proposal times and fits. "
        "No alarm cancellation by localization. No training or recalibration on the trial.",
        panel="Fresh combined plant changes. 36 operating blocks with identical observations for every "
        "reader. 324 ANDES trajectories, 468 records and 504 labels. Eight streams, 30 Hz for 24 s. "
        "Variants share physical parents. Seven classes. No resampling failed trials or dropping blocks. "
        "Known IEEE39 topology and runtime. BUS36 previously examined but absent from fitting.",
        outcomes="Co-primary operational requirement: zero time-unmatched AF calls on the full panel. "
        "Score complete events by one-to-one timing within eight reports then class and all assets. "
        "Joint F1=2 exact/(calls+scheduled). For superiority against AA and FF separately use positive "
        "lower endpoint for AF minus that control and zero AF extras. Bonferroni two-sided 97.5% "
        "percentile intervals from 50000 paired whole-block resamples, seed 161239, fixed fits. "
        "Require both comparisons for an overall win. Always report all cells, zero extras separately, "
        "per-class counts, quiet, BUS35/36 swaps and switch-specific errors.",
        secondary="FA, original scaled P07, frozen classifiers using their original localizer and "
        "with C1 location. Descriptive 95% paired intervals. Include within-factor contrasts. "
        "No deployment or different-grid claim."))
    print(base.digest(LOCK))


def guard():
    parent.guard()
    if source()!=base.read(LOCK)["source"]:
        raise ValueError("frozen dependency changed")
    seal = base.read(SEAL)
    assert seal["lock"]==base.read(DRAW)["lock"]==base.digest(LOCK)
    assert seal["draw"]==base.digest(DRAW) and base.read(DRAW)["seed"]!=base.read(parent.DRAW)["seed"]
    assert seal["arms"]["joint"]["archive"]==base.digest(OUT/"joint.zip")


def member(name):
    with zipfile.ZipFile(OUT/"joint.zip") as z:
        blob = z.read(name)
    assert hashlib.sha256(blob).hexdigest()==base.read(SEAL)["arms"]["joint"]["files"][name]
    return blob


def panel():
    x = np.load(io.BytesIO(member("pmu.npy")),allow_pickle=False)
    assert x.shape==(BLOCKS*13,720,8,5) and np.isfinite(x).all()
    return x


def read(x):
    f = prefix_read.load()
    engine = f.reader
    model = parent.model
    forest = parent.fit.joblib.load(parent.fit.EXTRA)
    cuts = parent.t.cutmap(base.read(parent.t.LOCK))
    out = []
    for i,(a,probs) in enumerate(zip(x,ref.learned(x),strict=True)):
        row = split.read(a,f,True)
        row["scaled"] = engine.read(a)
        point = model.tr.operating_point(a,engine.eq)
        bank = model.tr.physical(engine.old,engine.obs,point)
        pack = model.pb.scores(a,bank)
        probs["trees_plus"] = forest.predict_proba(pc.sw.features(pc.windows(a),pc.W))
        for key,p in probs.items():
            cut = cuts["trees" if key=="trees_plus" else key]
            calls = model.pb.output(pack,ref.decode(p),cut)
            row[key] = model.tr.profile(a,bank,pack,calls)
            row[key+"_F"] = f.locate(a,calls,np.ones(len(a),int),bank,pack)
            assert split.events(row[key])==split.events(row[key+"_F"])
        assert set(row)==set(ARMS)
        out.append(row)
        if (i+1)%52==0:
            print(i+1,flush=True)
    return out


def predict(replay=False):
    guard()
    weights = base.read(ref.LOCK)["inputs"]["weights"]
    with tempfile.TemporaryDirectory() as folder:
        pc.WORK = Path(folder)
        with zipfile.ZipFile(parent.t.OUT/"controls.zip") as z:
            for name in ("trees.joblib","gnn.npz","temporal.npz","multiscale.npz"):
                blob = z.read(name)
                assert hashlib.sha256(blob).hexdigest()==weights[name]
                (pc.WORK/name).write_bytes(blob)
        doc = dict(lock=base.digest(LOCK),seal=base.digest(SEAL),calls=read(panel()))
    if replay:
        assert base.read(PRED)==doc
    else:
        base.write(PRED,doc)


def grade():
    guard()
    doc = base.read(PRED)
    assert doc["seal"]==base.digest(SEAL) and doc["lock"]==base.digest(LOCK)
    labels = json.loads(member("labels.json"))["rows"]
    m = {}
    for key in ARMS:
        rows = [dict(ref.score_one(r["truth"],pred[key],r["block"]),family=r["family"])
                for r,pred in zip(labels,doc["calls"],strict=True)]
        v = m[key] = old.totals(rows,BLOCKS)
        print(key,v["matched"],v["correct_class"],v["exact"],v["extra"],round(v["f1_observed"],6))
    zero = m["AF"]["extra"]==0
    contrasts = {}
    for k in ARMS:
        if k=="AF":
            continue
        c = old.contrast(m["AF"],m[k],len(PRIMARY) if k in PRIMARY else 1)
        c.pop("win")
        if k in PRIMARY:
            c["win"] = zero and c["lo"]>0
            print(k,c)
        contrasts[k] = c
    other = {}
    for x,y in (("FF","FA"),("AA","FA")):
        v = old.contrast(m[x],m[y])
        v.pop("win")
        other[x+"-"+y] = v
    result = dict(predictions=base.digest(PRED),metrics=m,contrasts=contrasts,other=other,
                  zero_extras=zero,passed=all(contrasts[k]["win"] for k in PRIMARY))
    if not RESULT.exists():
        base.write(RESULT,result)
    assert base.read(RESULT)==result


if __name__=="__main__":
    if ref.NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("simulator loaded")
    sys.meta_path.insert(0,ref.NoPlant())
    parent.t.torch.set_num_threads(4)
    with ref.threadpool_limits(limits=1,user_api="blas"):
        {"freeze":freeze,"predict":predict,"replay":lambda:predict(True),"grade":grade}[sys.argv[1]]()
