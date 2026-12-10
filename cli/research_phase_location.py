"""Isolate source-signature error and phase-amplitude coupling on new ANDES records."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import sys
import zipfile

for key in ("OPENBLAS_NUM_THREADS","MKL_NUM_THREADS","OMP_NUM_THREADS"):
    os.environ[key]="1"
import numpy as np
from threadpoolctl import threadpool_limits

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cli import iekf_trial as base
from cli import research_site_atlas as atlas
from cli import research_stochastic_tensor as previous
from cli import research_physical_profile as plant_reader
from cli import research_joint_discrepancy as old_bank
from cli.research_recovery_plant import add_entry
from models.phase_signature import signature,score,positive_projection
from models.research_corotating_grid import CorotatingGrid
from models.stochastic_evidence import log_likelihood,tensor_posterior,observation,DIMENSION

DEST=ROOT/"reproducibility/phase_location_20261210"
WORK=ROOT/"output/phase_location_20261210"
METHODS=("physics_split","native_fixed","native_shared","native_split","native_guarded","stochastic")
SOURCES=("cli/research_phase_location.py","models/phase_signature.py",*previous.SOURCES)


def hashes():
    return {p:hashlib.sha256((ROOT/p).read_bytes().replace(b"\r\n",b"\n")).hexdigest() for p in SOURCES}


def freeze():
    from cli import forensic_stress as native
    plant=native.base.Plant(base.RUNTIME)
    rng=np.random.default_rng(202612113)
    rows=[]
    for stage,count in (("calibration",19),("test",12)):
        for block in range(count):
            bus=int(rng.choice(np.arange(2,40,2)))
            rscale,xscale=rng.uniform(.7,1.6,2)
            duration=int(rng.choice((9,14,19)))
            clock=int(rng.integers(350,411))
            noise=int(rng.integers(1,2**30))
            nuisance=rng.uniform(-.006,.006,2).tolist()
            dose=float(rng.uniform(.08,.12))
            inertia=float(rng.uniform(.95,1.2))
            for context,b in (("isolated",bus),("bus8",bus),("bus8",0)):
                rid=rng.bytes(12).hex()
                events=[(clock-135,4,"BUS8",dose)] if context=="bus8" else []
                if b:
                    events.append((clock,1,f"BUS{b}",1.))
                parent=native.nominal_parent(plant,(rid,nuisance,events,()),noise)
                rows.append(dict(id=rid,stage=stage,block=block,bus=b,rscale=float(rscale),
                    xscale=float(xscale),duration=duration,context=context,inertia=inertia,parent=parent))
    DEST.mkdir(parents=True,exist_ok=False)
    base.write(DEST/"protocol.json",dict(sources=hashes(),rows=rows,native=plant.runtime_hashes,case=plant.case_hash,
        reference=base.digest(atlas.DEST/"reference.zip"),labels=base.digest(atlas.DEST/"reference_labels.json"),
        stochastic_fit=base.digest(previous.DEST/"fit.json"),
        inference="Same8PMUs and unchanged voltage-edge detector. Three duration-normalized active bins and "
        "six10-frame recovery bins, same channel scales; divide phase by sqrt coordinate count. "
        "Physical nominal source bank and one independent native nominal isolated reference per39 source sites. "
        "Compare physical and native under identical split-amplitude projection. Native fixed/shared/split "
        "comparisons isolate coupling of amplitudes. Split has exact positive amplitude per phase. All39 compete. "
        "Full39 references increase site-label access relative to old odd-bus graph residual; do not claim unseen-site "
        "transfer. Source-calibrated signatures equal physical signature plus measured site discrepancy. "
        "No test-derived templates or hyperparameters. Read raw fasors only, no plant at inference. "
        "Previous stochastic tensor evaluated unchanged as reference on same files.",
        decision="19 independent calibration blocks, score gap of truth, worst paired context, order18. "
        "Stochastic method uses minus log true probability and previous .95 singleton rule. "
        "Native_guarded uses native_split set, and if singleton conflicts with either phase winner adds "
        "phase winners. Primary exact localization is native_split top1, measured on all scheduled faults. "
        "Report controls, calibration set coverage, singleton errors, sizes and numerical/generation failures.",
        development="Last stochastic test and previous calibration archives may be analyzed retrospectively; "
        "never pooled with new test. Development indicated full-native references and independent phase "
        "amplitudes can recover information missed by reduced model. Instantaneous group equivalence "
        "does not establish indistinguishability of full transient under these priors."))


def checked():
    doc=base.read(DEST/"protocol.json")
    if doc["sources"]!=hashes() or doc["reference"]!=base.digest(atlas.DEST/"reference.zip"):
        raise ValueError("frozen method changed")
    if doc["labels"]!=base.digest(atlas.DEST/"reference_labels.json") or doc["stochastic_fit"]!=base.digest(previous.DEST/"fit.json"):
        raise ValueError("frozen calibration changed")
    return doc


def fit():
    checked()
    switch=atlas.blind_switch()
    grid=CorotatingGrid(atlas.CASE)
    physical=[]
    for bus in range(1,40):
        value=old_bank.physical(grid,bus,1.,15)
        physical.append(np.r_[value[:96]/np.sqrt(96.),value[96:]/np.sqrt(192.)])
    native=np.zeros((39,288))
    labels=base.read(atlas.DEST/"reference_labels.json")
    with zipfile.ZipFile(atlas.DEST/"reference.zip") as archive:
        for rid,report in atlas.observed(archive):
            if report is None:
                raise ValueError("missing native reference")
            call=switch.read(report)
            native[labels[rid]-1]=signature(report,call["start"],call["end"])
    if sorted(labels.values())!=list(range(1,40)) or not np.isfinite(native).all():
        raise ValueError("incomplete source calibration")
    with (DEST/"models.npz").open("xb") as stream:
        np.savez_compressed(stream,physical=physical,native=native)
    base.write(DEST/"fit.json",dict(protocol=base.digest(DEST/"protocol.json"),
        model=base.digest(DEST/"models.npz"),reference_ids=labels))


def simulate_one(row):
    plant_reader.WORK=WORK
    return plant_reader.simulate_one(row)


def generate(stage,workers):
    from cli import forensic_stress as native
    doc=checked()
    if stage=="test":
        if base.read(DEST/"calibration.json")["fit"]!=base.digest(DEST/"fit.json"):
            raise ValueError("calibrated fit changed")
    plant=native.base.Plant(base.RUNTIME)
    assert plant.case_hash==doc["case"] and plant.runtime_hashes==doc["native"]
    WORK.mkdir(parents=True,exist_ok=True)
    with ProcessPoolExecutor(workers,initializer=native.init_worker,initargs=(base.RUNTIME,)) as pool:
        audit=list(pool.map(simulate_one,[r for r in doc["rows"] if r["stage"]==stage]))
    with zipfile.ZipFile(DEST/(stage+".zip"),"x") as archive:
        for row in audit:
            if "failure" not in row:
                add_entry(archive,"pmu/"+row["id"]+".npy",(WORK/(row["id"]+".npy")).read_bytes())
        add_entry(archive,"index.json",json.dumps(audit).encode())
    base.write(DEST/(stage+"_generation.json"),dict(protocol=base.digest(DEST/"protocol.json"),
        observations=base.digest(DEST/(stage+".zip")),rows=audit))


def read_records(records):
    switch=atlas.blind_switch()
    rows=[]
    features={}
    with np.load(DEST/"models.npz",allow_pickle=False) as bank:
        for rid,report in records:
            row=dict(id=rid,detected=False)
            rows.append(row)
            if report is None:
                row["failure"]="generation"
                continue
            call=switch.read(report)
            row["detected"]=call["detected"]
            if not call["detected"]:
                continue
            try:
                z=signature(report,call["start"],call["end"])
                features[rid]=observation(report,call["start"])
                row.update(start=call["start"],end=call["end"])
                for method,source,mode in (("physics_split","physical","split"),
                        ("native_fixed","native","fixed"),("native_shared","native","shared"),
                        ("native_split","native","split")):
                    loss,amplitudes=score(bank[source],z,mode)
                    row[method]=loss.tolist()
                    row[method+"_amplitudes"]=amplitudes.tolist()
                active,_=positive_projection(bank["native"][:,:96],z[:96])
                recovery,_=positive_projection(bank["native"][:,96:],z[96:])
                row["phase_winners"]=[int(active.argmin()+1),int(recovery.argmin()+1)]
            except (ArithmeticError,ValueError) as exc:
                row["failure"]=str(exc)
    # Reuse the exact frozen OU evidence without re-fitting or changing its priors.
    fitdoc=base.read(previous.DEST/"fit.json")
    likelihoods={rid:[] for rid in features}
    priors,cells=[],[]
    packed=np.tril_indices(DIMENSION)
    for shard in fitdoc["shards"]:
        file=previous.DEST/shard["file"]
        if base.digest(file)!=shard["sha"]:
            raise ValueError("stochastic coefficient changed")
        with np.load(file,allow_pickle=False) as bank:
            priors.extend(bank["log_prior"])
            cells.extend(bank["cells"].tolist())
            factors=np.zeros((len(bank["means"]),DIMENSION,DIMENSION))
            factors[:,packed[0],packed[1]]=bank["stochastic"]
            for rid,z in features.items():
                likelihoods[rid].extend(log_likelihood(bank["means"],factors,z).tolist())
    cells=np.array(cells)
    for row in rows:
        if row["id"] not in features:
            continue
        tensor,evidence=tensor_posterior(likelihoods[row["id"]],priors)
        row["stochastic"]=[float(tensor[cells[:,0]==bus].sum()) for bus in range(1,40)]
        row["stochastic_log_evidence"]=evidence
    return rows


def predict(stage):
    checked()
    fitdoc=base.read(DEST/"fit.json")
    if fitdoc["model"]!=base.digest(DEST/"models.npz") or fitdoc["protocol"]!=base.digest(DEST/"protocol.json"):
        raise ValueError("coefficient mismatch")
    with zipfile.ZipFile(DEST/(stage+".zip")) as archive:
        rows=read_records(list(atlas.observed(archive)))
    base.write(DEST/(stage+"_predictions.json"),dict(fit=base.digest(DEST/"fit.json"),
        observations=base.digest(DEST/(stage+".zip")),rows=rows))


def calibrate():
    doc=checked()
    pred=base.read(DEST/"calibration_predictions.json")
    assert pred["fit"]==base.digest(DEST/"fit.json")
    index={r["id"]:r for r in pred["rows"]}
    thresholds={}
    for method in METHODS:
        if method=="native_guarded":
            continue
        scores=np.zeros(19)
        for truth in doc["rows"]:
            if truth["stage"]!="calibration" or not truth["bus"]:
                continue
            row=index[truth["id"]]
            value=np.inf
            if method in row:
                value=(-np.log(max(row[method][truth["bus"]-1],1e-300)) if method=="stochastic"
                    else row[method][truth["bus"]-1]-min(row[method]))
            scores[truth["block"]]=max(scores[truth["block"]],value)
        q=sorted(scores)[17]
        thresholds[method]=dict(q=float(q) if np.isfinite(q) else None,
            scores=[float(s) if np.isfinite(s) else None for s in scores])
    base.write(DEST/"calibration.json",dict(fit=base.digest(DEST/"fit.json"),
        predictions=base.digest(DEST/"calibration_predictions.json"),thresholds=thresholds))


def grade():
    from models.stochastic_evidence import location_set
    doc=checked()
    cal=base.read(DEST/"calibration.json")
    pred=base.read(DEST/"test_predictions.json")
    assert pred["fit"]==cal["fit"]==base.digest(DEST/"fit.json")
    assert pred["observations"]==base.digest(DEST/"test.zip")
    truth={r["id"]:r for r in doc["rows"] if r["stage"]=="test"}
    assert set(truth)=={r["id"] for r in pred["rows"]} and len(truth)==len(pred["rows"])
    details=[]
    for row in pred["rows"]:
        meta=truth[row["id"]]
        for method in METHODS:
            source="native_split" if method=="native_guarded" else method
            sites,top=[],None
            if source in row:
                q=cal["thresholds"][source]["q"]
                if source=="stochastic":
                    probability=np.array(row[source])
                    sites=location_set(probability,q)
                    top=int(probability.argmax()+1)
                else:
                    values=np.array(row[source])
                    sites=(np.flatnonzero(values-values.min()<=(np.inf if q is None else q))+1).tolist()
                    top=int(values.argmin()+1)
                    if method=="native_guarded" and len(sites)==1:
                        sites=sorted(set(sites)|set(row["phase_winners"]))
            details.append(dict(id=row["id"],method=method,bus=meta["bus"],block=meta["block"],
                context=meta["context"],sites=sites,top1=top,detected=row["detected"]))
    summary={}
    for method in METHODS:
        faults=[r for r in details if r["method"]==method and r["bus"]]
        controls=[r for r in details if r["method"]==method and not r["bus"]]
        summary[method]=dict(faults=len(faults),detected=sum(r["detected"] for r in faults),
            top1=sum(r["top1"]==r["bus"] for r in faults),covered=sum(r["bus"] in r["sites"] for r in faults),
            singletons=sum(len(r["sites"])==1 for r in faults),
            wrong_singletons=sum(len(r["sites"])==1 and r["bus"] not in r["sites"] for r in faults),
            total_set_size=sum(len(r["sites"]) for r in faults),controls=len(controls),
            false_alarms=sum(r["detected"] for r in controls))
    base.write(DEST/"results.json",dict(predictions=base.digest(DEST/"test_predictions.json"),
        calibration=base.digest(DEST/"calibration.json"),summary=summary,records=details))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("freeze","fit","generate","predict","calibrate","grade"))
    parser.add_argument("--stage",choices=("calibration","test"),default="test")
    parser.add_argument("--workers",type=int,default=4)
    args=parser.parse_args()
    with threadpool_limits(limits=1):
        if args.action=="generate":
            generate(args.stage,args.workers)
        elif args.action=="predict":
            predict(args.stage)
        else:
            {"freeze":freeze,"fit":fit,"calibrate":calibrate,"grade":grade}[args.action]()
