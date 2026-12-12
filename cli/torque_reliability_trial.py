"""Independent confirmation of channel-wise physical reliability after reclosure."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import io
from pathlib import Path
import sys
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cli import torque_separation_trial as previous
from models.reclosure_reliability import reliable_trajectory
import numpy as np

spec=previous.spec
DEST=ROOT/"reproducibility/torque_reliability_20261211"
LOCK=DEST/"freeze.json"
MODEL=DEST/"bank.npz"
FIT=DEST/"fit.json"
ARMS=(*previous.ARMS,"reliable")


def fit_bank():
    previous.check()
    spec.first.forbid_plant()
    truth={r["id"]:r for r in spec.read(previous.design.DESIGN)["rows"] if r["split"]=="reference"}
    records=[(truth[rid]["inertia"],x) for rid,x in previous.observations("reference") if x is not None]
    with np.load(previous.MODEL,allow_pickle=False) as old:
        z,w,c,e=reliable_trajectory(previous.design.KNOTS,old["physical"],records)
    DEST.mkdir(parents=True,exist_ok=True)
    with MODEL.open("xb") as f:
        np.savez_compressed(f,reliable=z,weights=w,cross=c,energy=e)


def freeze():
    from cli import forensic_stress as native
    old=previous.check()
    plant=native.base.Plant(spec.RUNTIME)
    seed=290183447
    rng=np.random.default_rng(seed)
    rows=[]
    for split,count in (("cal",19),("test",24)):
        for block in range(count):
            onset=int(rng.integers(325,385)); line=onset-int(rng.integers(145,186))
            inertia=float(rng.uniform(.95,1.22)); duration=int(rng.choice(spec.pair.DURATIONS))
            dose=float(rng.uniform(.075,.125)); noise=float(rng.uniform(.0005,.0015))
            nuisance=rng.uniform(-.006,.006,2).tolist()
            gen_seed=int(rng.integers(1,2**29))
            sites=[35,36] if split=="cal" else [35,36,0]
            for bus in rng.permutation(sites).tolist():
                rid=rng.bytes(12).hex()
                events=[(line,2,"LINE16-17",1.)]
                if bus:
                    events.append((onset,3,f"BUS{bus}",dose))
                parent=native.nominal_parent(plant,(rid,nuisance,events,[]),gen_seed)
                for records in (parent["truth"],parent["physical"]):
                    for event in records:
                        if event["code"]==3:
                            event.update(end=onset+duration,duration=duration)
                rows.append(dict(id=rid,split=split,block=block,bus=bus,inertia=inertia,line_clock=line,
                                 torque_clock=onset,duration=duration,dose=dose,noise_rms=noise,parent=parent))
    former=[spec.read(previous.design.DESIGN)["rows"],spec.read(previous.design.context.LOCK)["rows"],
            spec.read(spec.SPEC)["rows"],spec.read(spec.plant.DESIGN)["records"]]
    seeds={r["parent"]["native_seed"] for r in rows}
    if len(seeds)!=43 or seeds & {r["parent"]["native_seed"] for f in former for r in f}:
        raise ValueError("seeds must be new")
    paths=("cli/torque_reliability_trial.py","models/reclosure_reliability.py",*old["sources"])
    spec.write(LOCK,dict(seed=seed,rows=rows,sources=spec.plant.code_hash(paths),case=plant.case_hash,
        runtime=plant.runtime_hashes,versions={k:spec.version(k) for k in ("numpy","scipy","andes")},
        parent_training=spec.digest(previous.TRAIN),model=spec.digest(MODEL),primary="reliable",
        motivation="Fixed physical shrinkage versus reference-only disparity on first CAL (24/38 vs 35/38). "
        "Primary revision estimates one bounded physical weight per PMU channel by squared error of "
        "leave-one-reference-out no-torque forecasts at seven inertia knots. Estimated on same 21 "
        "reference records. Same physical curvature between knots, same spectral classifier, prefix "
        "clock/gain/inertia fitting. Compare with original permanently guarded reader, rethresholded raw, "
        "physics only, reference only, and fixed hybrid. No test examples used to fit the weights.",
        decision="19 fresh matched pairs for worst-pair rank-18 calibration, then another 24 "
        "independent triplets for blind evaluation. Same uncertainty and no-torque controls as first "
        "panel. Publish per-arm rank, singleton risk, coverage, and counterfactual forecast error."))


def checked():
    f=spec.read(LOCK)
    previous.check()
    if (f["sources"]!=spec.plant.code_hash(f["sources"]) or f["model"]!=spec.digest(MODEL)
            or f["parent_training"]!=spec.digest(previous.TRAIN)):
        raise ValueError("reliability freeze changed")
    return f


def generate(split,workers):
    from cli import forensic_stress as native
    f=checked()
    gen=native.base.Plant(spec.RUNTIME)
    if (f["runtime"]!=gen.runtime_hashes or f["case"]!=gen.case_hash or
            f["versions"]!={k:spec.version(k) for k in f["versions"]}):
        raise ValueError("plant changed")
    fit_hash=None
    if split=="test":
        if spec.read(FIT)["freeze"]!=spec.digest(LOCK):
            raise ValueError("threshold freeze does not match model")
        fit_hash=spec.digest(FIT)
    scratch="reliability_"+split
    folder=previous.design.WORK/scratch
    folder.mkdir(parents=True,exist_ok=True)
    archive=DEST/f"{split}.zip"
    if archive.exists():
        raise FileExistsError(archive)
    rows=sorted((r for r in f["rows"] if r["split"]==split),key=lambda r:r["id"])
    with ProcessPoolExecutor(workers,initializer=native.init_worker,initargs=(spec.RUNTIME,)) as pool:
        receipts=list(pool.map(previous.design.worker,((scratch,r) for r in rows)))
    with zipfile.ZipFile(archive,"x") as z:
        for r in receipts:
            if "failure" not in r:
                file=folder/(r["id"]+".npy")
                if spec.digest(file)!=r["sha256"]:
                    raise ValueError("changed native report")
                spec.add_entry(z,file.name,file.read_bytes())
    spec.write(DEST/f"{split}_generation.json",dict(freeze=spec.digest(LOCK),fit=fit_hash,
               archive=spec.digest(archive),records=receipts))


def reports(split):
    receipt=spec.read(DEST/f"{split}_generation.json")
    name=DEST/f"{split}.zip"
    if (receipt["archive"]!=spec.digest(name) or receipt["freeze"]!=spec.digest(LOCK)
            or receipt["fit"]!=(spec.digest(FIT) if split=="test" else None)):
        raise ValueError("generation seal")
    with zipfile.ZipFile(name) as z:
        for r in receipt["records"]:
            if "failure" in r:
                yield r["id"],None
                continue
            raw=z.read(r["id"]+".npy")
            if sha256(raw).hexdigest()!=r["sha256"]:
                raise ValueError("anonymous record receipt mismatch")
            yield r["id"],np.load(io.BytesIO(raw),allow_pickle=False)


def predict(split):
    checked()
    spec.first.forbid_plant()
    q=spec.read(FIT)["thresholds"] if split=="test" else None
    base=previous.Reader()
    with np.load(MODEL,allow_pickle=False) as f:
        bank=f["reliable"]
    rows=[]
    for rid,report in reports(split):
        out=dict(id=rid); rows.append(out)
        if report is None:
            out["failure"]="generation"; continue
        try:
            out.update(base.predict(report,q))
            fc,est=previous.separation.forecast(report,bank,out["release"])
            out["estimates"]["reliable"]=est
            score=base.score(spec.pair.window(report,spec.pair.START)-fc)
            out["scores"]["reliable"]=score
            if q is not None:
                out["sites"]["reliable"]=spec.first.location_set(score,q["reliable"])
        except (ValueError,ArithmeticError,np.linalg.LinAlgError) as e:
            out["failure"]=str(e)
    spec.write(DEST/f"{split}_predictions.json",dict(freeze=spec.digest(LOCK),
               fit=spec.digest(FIT) if split=="test" else None,
               generation=spec.digest(DEST/f"{split}_generation.json"),rows=rows))


def grade(split):
    f=checked()
    truth={r["id"]:r for r in f["rows"] if r["split"]==split}
    path=DEST/f"{split}_predictions.json"
    pred=spec.read(path)
    rows=pred["rows"]
    if (pred["generation"]!=spec.digest(DEST/f"{split}_generation.json") or pred["freeze"]!=spec.digest(LOCK)
            or pred["fit"]!=(spec.digest(FIT) if split=="test" else None)
            or sorted(truth)!=sorted(r["id"] for r in rows)):
        raise ValueError("incomplete predictions or seal mismatch")
    if split=="cal":
        q={}
        for arm in ARMS:
            losses={}
            for r in rows:
                t=truth[r["id"]]
                loss=np.inf if "failure" in r else r["scores"][arm]*(-1 if t["bus"]==35 else 1)
                losses[t["block"]]=max(loss,losses.get(t["block"],-np.inf))
            if len(losses)!=19:
                raise ValueError("expected nineteen calibration blocks")
            value=sorted(losses.values())[17]
            q[arm]=float(value) if np.isfinite(value) else None
        spec.write(FIT,dict(freeze=spec.digest(LOCK),calibration=spec.digest(path),thresholds=q))
        return
    arrays=dict(reports("test"))
    curves={k:spec.pair.window(x,spec.pair.START) for k,x in arrays.items() if x is not None}
    nulls={t["block"]:curves[k] for k,t in truth.items() if t["bus"]==0 and k in curves}
    reader=previous.Reader()
    with np.load(MODEL,allow_pickle=False) as z:
        reader.bank["reliable"]=z["reliable"]
    diag=[]
    for r in rows:
        t=truth[r["id"]]
        if t["bus"]==0 or "failure" in r or t["block"] not in nulls:
            continue
        actual=nulls[t["block"]]; measured=curves[r["id"]]; torque=measured-actual
        entry=dict(id=r["id"],bus=t["bus"],oracle=reader.score(torque),arms={})
        for arm in ARMS:
            fc=np.zeros_like(actual)
            if arm!="raw":
                fc,est=previous.separation.forecast(arrays[r["id"]][:300],reader.bank[arm],r["release"])
                if est!=r["estimates"][arm]:
                    raise ArithmeticError("prefix-only replay differs from sealed fitted state")
            error=actual-fc
            entry["arms"][arm]=dict(background_fraction=float(np.linalg.norm(error)/np.linalg.norm(actual)),
                error_over_torque=float(np.linalg.norm(error)/np.linalg.norm(torque)),
                retained_torque_gain=float(np.vdot(measured-fc,torque)/np.vdot(torque,torque)))
        diag.append(entry)
    spec.write(DEST/"results.json",dict(primary="reliable",predictions=spec.digest(path),
        summary={a:previous.summarize(truth,rows,a) for a in ("old_guard",*ARMS)},diagnostics=diag))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage",choices=["fit-bank","freeze","generate","predict","grade"])
    parser.add_argument("--split",choices=["cal","test"],default="cal")
    parser.add_argument("--workers",type=int,default=6)
    args=parser.parse_args()
    if args.stage=="generate":
        generate(args.split,args.workers)
    elif args.stage in ("predict","grade"):
        {"predict":predict,"grade":grade}[args.stage](args.split)
    else:
        {"fit-bank":fit_bank,"freeze":freeze}[args.stage]()
