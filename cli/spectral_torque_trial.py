"""Independent confirmation of a phase-invariant analytic-spectrum torque localizer."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from importlib.metadata import version
import io
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cli import paired_torque_reader as first
from cli import paired_torque_plant as plant
from cli.iekf_trial import digest, read, write, RUNTIME
from cli.research_recovery_plant import add_entry
from models import paired_torque as pair, paired_torque_spectrum as spectral
import numpy as np

DEST = ROOT/"reproducibility/torque_spectrum_20261211"
WORK = ROOT/"output/torque_spectrum_20261211"
SPEC, TRAIN, MODEL, FIT = [DEST/f for f in ("protocol.json","training.json","model.npz","fit.json")]


def freeze():
    from cli import forensic_stress as native
    first.check_fit()
    generator = native.base.Plant(RUNTIME)
    seed = 619443211
    rng = np.random.default_rng(seed)
    rows = []
    for split,n in (("cal",19),("test",16)):
        for block in range(n):
            onset = int(rng.integers(325,385))
            duration = int(rng.choice(pair.DURATIONS))
            dose = float(rng.uniform(.075,.125))
            inertia,noise = float(rng.uniform(.95,1.22)),float(rng.uniform(.0005,.0015))
            nuisance = rng.uniform(-.006,.006,2).tolist()
            native_seed = int(rng.integers(1,2**29))
            line = bool(rng.integers(2))
            prior_onset = onset-int(rng.integers(145,186))
            for bus in rng.permutation(pair.BUSES).tolist():
                rid = rng.bytes(12).hex()
                events = [(prior_onset,2,"LINE16-17",1.)] if line else []
                events.append((onset,3,f"BUS{bus}",dose))
                parent=native.nominal_parent(generator,(rid,nuisance,events,[]),native_seed)
                for entries in (parent["truth"],parent["physical"]):
                    for e in entries:
                        if e["code"]==3:
                            e.update(duration=duration,end=onset+duration)
                rows.append(dict(id=rid,split=split,block=block,bus=bus,prior_line=line,
                                 inertia=inertia,noise_rms=noise,parent=parent))
    sources=(*first.SOURCES,"cli/spectral_torque_trial.py","models/paired_torque_spectrum.py",
             *read(plant.DESIGN)["sources"])
    DEST.mkdir(parents=True,exist_ok=True)
    write(SPEC,dict(seed=seed, sources=plant.code_hash(sources),native=generator.runtime_hashes,
                    case=generator.case_hash,versions={k:version(k) for k in ("andes","numpy","scipy")},
                    first_fit=digest(first.FIT),rows=rows,
                    development="Use only the first study's 12 train and 19 calibration pairs. "
                    "Explored raw, spatial mean and median subtraction, log powers and concatenations "
                    "on development. Choose among four registered representations and three covariances "
                    "by leave-one-whole-pair-out accuracy, physics pseudo-reference per source. "
                    "For equal accuracy prefer larger ridge within arm; arm ties use registered order.",
                    calibration="19 fresh pairs, maximum true deficit per block, order 18, expand empty "
                    "set to both. Freeze threshold before generating 16 further pairs. Score Haar hybrid "
                    "with its original calibrated threshold. All failed records stay in denominators.",
                    scope="Same torque-in-window and two-source prior for all arms. Coarse bracket "
                    "and eight PMUs only. Positive-frequency spatial products and regularized "
                    "Gaussian discriminant. No empirical mode decomposition, full-catalogue or new seven-class test."))


def checked():
    doc=read(SPEC)
    if doc["sources"]!=plant.code_hash(doc["sources"]) or doc["first_fit"]!=digest(first.FIT):
        raise ValueError("spectral trial configuration changed")
    return doc


def train():
    checked()
    first.forbid_plant()
    rows={r["id"]:r for r in read(plant.DESIGN)["records"] if r["split"] in ("train","cal")}
    observations=[]; buses=[]; blocks=[]
    for split in ("train","cal"):
        for rid,report in first.records(split):
            if report is not None:
                observations.append(spectral.representations(pair.window(report,pair.START)))
                buses.append(rows[rid]["bus"])
                blocks.append(f"{split}-{rows[rid]['block']}")
    with np.load(first.MODEL,allow_pickle=False) as original:
        priors=[[spectral.representations(pair.insert(curve,t-pair.START))
                 for curve in original["physics"][i,:,1] for t in (330,354,378)] for i in range(2)]
    table={}; weights={}
    for arm in spectral.FEATURES:
        features=np.stack([obs[arm] for obs in observations])
        prior=np.stack([np.mean([sample[arm] for sample in site],axis=0) for site in priors])
        ridge,accuracy=spectral.select_ridge(features,buses,blocks,prior)
        weight,offset=spectral.train(features,buses,prior,ridge)
        table[arm]=dict(ridge=ridge,correct=accuracy)
        weights[arm]=weight
        weights[arm+"_offset"]=offset
    winner=max(spectral.FEATURES,key=lambda a:max(table[a]["correct"]))
    with MODEL.open("xb") as f:
        np.savez_compressed(f,**weights)
    write(TRAIN,dict(protocol=digest(SPEC),model=digest(MODEL),development_n=len(buses),
                     primary=winner,ridge_candidates=spectral.RIDGES,validation=table))


def generation_worker(item):
    split,row=item
    plant.generator.RUN=WORK/split
    return plant.generator.generate_one(row)


def generate(split,workers):
    from cli import forensic_stress as native
    doc=checked()
    trained=read(TRAIN)
    if trained["model"]!=digest(MODEL) or trained["protocol"]!=digest(SPEC):
        raise ValueError("unsealed model")
    fit_hash=None
    if split=="test":
        if read(FIT)["training"]!=digest(TRAIN):
            raise ValueError("unsealed thresholds")
        fit_hash=digest(FIT)
    generator=native.base.Plant(RUNTIME)
    if (doc["native"]!=generator.runtime_hashes or doc["case"]!=generator.case_hash or
            doc["versions"]!={k:version(k) for k in doc["versions"]}):
        raise ValueError("plant runtime changed")
    rows=sorted((r for r in doc["rows"] if r["split"]==split),key=lambda r:r["id"])
    folder=WORK/split
    folder.mkdir(parents=True,exist_ok=True)
    archive=DEST/f"{split}.zip"
    if archive.exists():
        raise FileExistsError(archive)
    with ProcessPoolExecutor(workers,initializer=native.init_worker,initargs=(RUNTIME,)) as pool:
        receipts=list(pool.map(generation_worker,((split,r) for r in rows)))
    with zipfile.ZipFile(archive,"x") as z:
        for r in receipts:
            if "failure" not in r:
                file=folder/(r["id"]+".npy")
                if digest(file)!=r["sha256"]:
                    raise ValueError("changed record")
                add_entry(z,file.name,file.read_bytes())
    write(DEST/f"{split}_generation.json",dict(protocol=digest(SPEC),training=digest(TRAIN),fit=fit_hash,
                                                archive=digest(archive),records=receipts))


def predict(split):
    checked()
    first.forbid_plant()
    trained=read(TRAIN)
    receipt=read(DEST/f"{split}_generation.json")
    archive=DEST/f"{split}.zip"
    if (receipt["archive"]!=digest(archive) or receipt["protocol"]!=digest(SPEC)
            or receipt["training"]!=digest(TRAIN) or trained["model"]!=digest(MODEL)):
        raise ValueError("unsealed observations or model")
    if split=="test" and receipt["fit"]!=digest(FIT):
        raise ValueError("test generated with different thresholds")
    thresholds=read(FIT)["thresholds"] if split=="test" else {}
    with np.load(first.MODEL,allow_pickle=False) as f:
        haar=pair.PairReader(dict(f))
    with np.load(MODEL,allow_pickle=False) as f:
        model=dict(f)
    rows=[]
    with zipfile.ZipFile(archive) as z:
        for r in receipt["records"]:
            out=dict(id=r["id"]); rows.append(out)
            if "failure" in r:
                out["failure"]=r["failure"]
                continue
            buf=z.read(r["id"]+".npy")
            if first.sha256(buf).hexdigest()!=r["sha256"]:
                raise ValueError("single record receipt")
            report=np.load(io.BytesIO(buf),allow_pickle=False)
            features=spectral.representations(pair.window(report,pair.START))
            scores={arm:float(model[arm]@features[arm]+model[arm+"_offset"]) for arm in spectral.FEATURES}
            original=haar.predict(report)["hybrid"]
            scores["haar"]=original["log_odds_35"][-1]
            out["scores"]=scores
            if split=="test":
                out["sites"]={a:first.location_set(v,thresholds[a]) for a,v in scores.items()}
    write(DEST/f"{split}_predictions.json",dict(training=digest(TRAIN),fit=receipt["fit"],
                                                generation=digest(DEST/f"{split}_generation.json"),rows=rows))


def score(split):
    doc=checked()
    data=read(DEST/f"{split}_predictions.json")
    labels={r["id"]:r for r in doc["rows"] if r["split"]==split}
    if (data["generation"]!=digest(DEST/f"{split}_generation.json") or data["training"]!=digest(TRAIN)
            or sorted(labels)!=sorted(r["id"] for r in data["rows"])):
        raise ValueError("prediction seal or coverage mismatch")
    if split=="test" and data["fit"]!=digest(FIT):
        raise ValueError("test threshold mismatch")
    if split=="cal":
        thresholds={"haar":read(first.FIT)["thresholds"]["hybrid"]}
        for arm in spectral.FEATURES:
            deficits={}
            for r in data["rows"]:
                meta=labels[r["id"]]
                value=np.inf if "failure" in r else r["scores"][arm]*(-1 if meta["bus"]==35 else 1)
                deficits[meta["block"]]=max(value,deficits.get(meta["block"],-np.inf))
            if len(deficits)!=19:
                raise ValueError("expected 19 independent calibration blocks")
            q=sorted(deficits.values())[17]
            thresholds[arm]=q if np.isfinite(q) else None
        write(FIT,dict(training=digest(TRAIN),calibration=digest(DEST/"cal_predictions.json"),
                       primary=read(TRAIN)["primary"],thresholds=thresholds))
        return
    result={}
    for arm in (*spectral.FEATURES,"haar"):
        stats=dict(correct=0,scheduled=len(labels),single=0,wrong_single=0,covered=0,
                   by_bus={"35":0,"36":0},failures=0)
        block_correct={}; block_coverage={}
        for r in data["rows"]:
            meta=labels[r["id"]]; b=meta["bus"]; k=str(meta["block"])
            available="scores" in r
            right=available and ((r["scores"][arm]>=0)==(b==35))
            sites=r["sites"][arm] if available else []
            stats["failures"]+=int(not available)
            stats["correct"]+=int(right);stats["by_bus"][str(b)]+=int(right)
            stats["covered"]+=int(b in sites);stats["single"]+=int(len(sites)==1)
            stats["wrong_single"]+=int(len(sites)==1 and b not in sites)
            block_correct[k]=block_correct.get(k,0)+int(right)
            block_coverage[k]=block_coverage.get(k,True) and b in sites
        result[arm]=dict(**stats,both_covered=sum(block_coverage.values()),correct_by_block=block_correct)
    write(DEST/"results.json",dict(predictions=digest(DEST/"test_predictions.json"),
                                   primary=read(FIT)["primary"],arms=result))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage",choices=("freeze","train","generate","predict","score"))
    parser.add_argument("--split",choices=("cal","test"),default="cal")
    parser.add_argument("--workers",type=int,default=4)
    args=parser.parse_args()
    if args.stage=="generate":
        generate(args.split,args.workers)
    elif args.stage in ("predict","score"):
        {"predict":predict,"score":score}[args.stage](args.split)
    else:
        {"freeze":freeze,"train":train}[args.stage]()
