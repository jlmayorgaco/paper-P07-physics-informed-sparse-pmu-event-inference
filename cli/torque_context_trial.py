"""Prospective check of a PMU-only prior-switch guard on spectral source publication."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import io
from pathlib import Path
import sys
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cli import spectral_torque_trial as spec
from models.iekf_reader import diff
from models.physical_profile import CHANNEL_SCALE
import numpy as np

DEST=ROOT/"reproducibility/torque_context_20261211"
LOCK=DEST/"freeze.json"
ARCHIVE=DEST/"observations.zip"
GEN=DEST/"generation.json"
PRED=DEST/"predictions.json"


def switching_score(report):
    before=report[122:279]
    if before.shape!=(157,8,5) or not (before[:,:,4]==1).all():
        return None
    raw=before[:,:,:4].astype(float).reshape(-1,32)
    values=diff(raw,raw[0])/CHANNEL_SCALE
    smoothed=np.median(np.lib.stride_tricks.sliding_window_view(values,3,axis=0),axis=-1)
    return float(np.linalg.norm(smoothed[3:]-smoothed[:-3],axis=1).max())


def freeze():
    from cli import forensic_stress as native
    spec.checked()
    old={r["id"]:r for r in spec.read(spec.plant.DESIGN)["records"]}
    scores={False:[],True:[]}
    for split in ("train","cal"):
        for rid,report in spec.first.records(split):
            if report is not None:
                val=switching_score(report)
                if val is not None:
                    scores[old[rid]["prior_line"]].append(val)
    quiet=max(scores[False]); line=min(scores[True])
    threshold=float(np.sqrt(line*quiet) if quiet<line else .95*line)
    plant=native.base.Plant(spec.RUNTIME)
    rows=[]
    seed=519604217
    rng=np.random.default_rng(seed)
    for block,line_present in enumerate(rng.permutation([False]*12+[True]*12).tolist()):
        onset=int(rng.integers(325,385)); duration=int(rng.choice(spec.pair.DURATIONS))
        dose=float(rng.uniform(.075,.125)); inertia=float(rng.uniform(.95,1.22))
        noise=float(rng.uniform(.0005,.0015)); nuisance=rng.uniform(-.006,.006,2).tolist()
        parent_seed=int(rng.integers(1,2**29)); prior_onset=onset-int(rng.integers(145,186))
        for bus in rng.permutation(spec.pair.BUSES).tolist():
            rid=rng.bytes(12).hex()
            events=[(prior_onset,2,"LINE16-17",1.)] if line_present else []
            events.append((onset,3,f"BUS{bus}",dose))
            parent=native.nominal_parent(plant,(rid,nuisance,events,[]),parent_seed)
            for entries in (parent["physical"],parent["truth"]):
                for e in entries:
                    if e["code"]==3:
                        e.update(end=onset+duration,duration=duration)
            rows.append(dict(id=rid,block=block,bus=bus,prior_line=line_present,
                             inertia=inertia,noise_rms=noise,parent=parent))
    DEST.mkdir(parents=True,exist_ok=True)
    spec.write(LOCK,dict(seed=seed,rows=rows,sources=spec.plant.code_hash(
        ("cli/torque_context_trial.py",*spec.read(spec.SPEC)["sources"])),spectral_fit=spec.digest(spec.FIT),
        spectral_model=spec.digest(spec.MODEL),case=plant.case_hash,runtime=plant.runtime_hashes,
        versions={k:spec.version(k) for k in ("andes","scipy","numpy")},threshold=threshold,
        training=dict(n_line=len(scores[True]),n_isolated=len(scores[False]),
                      largest_isolated=quiet,smallest_line=line),
        protocol="Follow-up prompted by four wrong singleton calls in the second panel, all after "
        "a prior line opening. Learn prefix threshold from first study train/cal only; original "
        "spectral ranking and conformal threshold unchanged. If pre-event 3-frame median jump norm "
        "exceeds threshold, or prefix is unavailable, expand the published set to both buses. "
        "No context label, schedule or paired twin is passed to the reader. Compare unguarded and "
        "guarded coverage, singleton count and wrong singletons on 12 new isolated and 12 new "
        "prior-line pairs, stratified by design. Retain generation and inference failures."))


def check():
    lock=spec.read(LOCK)
    if (lock["sources"]!=spec.plant.code_hash(lock["sources"]) or
            lock["spectral_fit"]!=spec.digest(spec.FIT) or lock["spectral_model"]!=spec.digest(spec.MODEL)):
        raise ValueError("changed guard or source model")
    return lock


def generate(workers):
    from cli import forensic_stress as native
    lock=check()
    plant=native.base.Plant(spec.RUNTIME)
    if (lock["runtime"]!=plant.runtime_hashes or lock["case"]!=plant.case_hash or
            lock["versions"]!={k:spec.version(k) for k in lock["versions"]}):
        raise ValueError("native runtime differs from freeze")
    folder=spec.WORK/"context_check"
    folder.mkdir(parents=True,exist_ok=True)
    rows=sorted(lock["rows"],key=lambda r:r["id"])
    if ARCHIVE.exists():
        raise FileExistsError(ARCHIVE)
    with ProcessPoolExecutor(workers,initializer=native.init_worker,initargs=(spec.RUNTIME,)) as pool:
        receipts=list(pool.map(spec.generation_worker,(("context_check",r) for r in rows)))
    with zipfile.ZipFile(ARCHIVE,"x") as z:
        for r in receipts:
            if "failure" not in r:
                file=folder/(r["id"]+".npy")
                if spec.digest(file)!=r["sha256"]:
                    raise ValueError("changed PMU data")
                spec.add_entry(z,file.name,file.read_bytes())
    spec.write(GEN,dict(freeze=spec.digest(LOCK),archive=spec.digest(ARCHIVE),records=receipts))


def predict():
    lock=check()
    spec.first.forbid_plant()
    g=spec.read(GEN)
    if g["freeze"]!=spec.digest(LOCK) or g["archive"]!=spec.digest(ARCHIVE):
        raise ValueError("generation seal")
    fit=spec.read(spec.FIT); name=fit["primary"]
    with np.load(spec.MODEL,allow_pickle=False) as model:
        w,b=model[name],float(model[name+"_offset"])
    rows=[]
    with zipfile.ZipFile(ARCHIVE) as z:
        for rec in g["records"]:
            rid=rec["id"]
            if "failure" in rec:
                rows.append(dict(id=rid,failure=rec["failure"]))
                continue
            raw=z.read(rid+".npy")
            if sha256(raw).hexdigest()!=rec["sha256"]:
                raise ValueError("PMU receipt mismatch")
            report=np.load(io.BytesIO(raw),allow_pickle=False)
            try:
                odds=float(w@spec.spectral.representations(spec.pair.window(report,spec.pair.START))[name]+b)
                sites=spec.first.location_set(odds,fit["thresholds"][name])
                prefix=switching_score(report)
                flagged=prefix is None or prefix>=lock["threshold"]
                rows.append(dict(id=rid,odds=odds,rank=35 if odds>=0 else 36,prefix_score=prefix,
                                 flagged=flagged,spectral=sites,guarded=[35,36] if flagged else sites))
            except ValueError as error:
                rows.append(dict(id=rid,failure=str(error)))
    spec.write(PRED,dict(generation=spec.digest(GEN),freeze=spec.digest(LOCK),rows=rows))


def grade():
    lock=check()
    preds=spec.read(PRED)
    truth={r["id"]:r for r in lock["rows"]}
    if (preds["generation"]!=spec.digest(GEN) or preds["freeze"]!=spec.digest(LOCK)
            or sorted(truth)!=sorted(r["id"] for r in preds["rows"])):
        raise ValueError("invalid prediction set")
    result={}
    for context in (False,True):
        records=[p for p in preds["rows"] if truth[p["id"]]["prior_line"]==context]
        valid=[p for p in records if "failure" not in p]
        row=dict(n=len(records),failures=len(records)-len(valid),flagged=sum(r["flagged"] for r in valid),
                 rank_correct=sum(r["rank"]==truth[r["id"]]["bus"] for r in valid))
        for arm in ("spectral","guarded"):
            coverage={}
            for p in records:
                t=truth[p["id"]]
                coverage[t["block"]]=coverage.get(t["block"],True) and t["bus"] in p.get(arm,[])
            row[arm]=dict(single=sum(len(p[arm])==1 for p in valid),
                          wrong_single=sum(len(p[arm])==1 and truth[p["id"]]["bus"] not in p[arm] for p in valid),
                          covered=sum(truth[p["id"]]["bus"] in p[arm] for p in valid),
                          both_covered=sum(coverage.values()))
        result["prior_line" if context else "isolated"]=row
    spec.write(DEST/"results.json",dict(predictions=spec.digest(PRED),strata=result))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage",choices=("freeze","generate","predict","grade"))
    parser.add_argument("--workers",type=int,default=6)
    args=parser.parse_args()
    if args.stage=="generate":
        generate(args.workers)
    else:
        {"freeze":freeze,"predict":predict,"grade":grade}[args.stage]()
