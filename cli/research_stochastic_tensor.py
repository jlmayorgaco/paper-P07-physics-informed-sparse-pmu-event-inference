"""Prospective OU-recovery marginal tensor versus frozen physical profiling."""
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
from numpy.polynomial.legendre import leggauss
from threadpoolctl import threadpool_limits

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cli import iekf_trial as base
from cli import research_physical_profile as predecessor
from cli import research_joint_discrepancy as bank_source
from cli import research_site_atlas as atlas
from cli.research_recovery_plant import add_entry
from models.physical_profile import PhysicalProfile
from models.research_corotating_grid import CorotatingGrid
from models.stochastic_evidence import (conditional_model,generator_basis,log_likelihood,
    tensor_posterior,location_set,observation,DIMENSION,TAU,SIGMA,KNOT)

DEST=ROOT/"reproducibility/stochastic_tensor_20261210"
WORK=ROOT/"output/stochastic_tensor_20261210"
SOURCES=("cli/research_stochastic_tensor.py","models/stochastic_evidence.py",*predecessor.SOURCES)
DURATIONS=(9,14,19)
METHODS=("profile","gaussian","stochastic","stochastic_groups")


def hashes():
    return {p:hashlib.sha256((ROOT/p).read_bytes().replace(b"\r\n",b"\n")).hexdigest() for p in SOURCES}


def freeze():
    from cli import forensic_stress as native
    plant=native.base.Plant(base.RUNTIME)
    rng=np.random.default_rng(202612111)
    rows=[]
    for stage,count in (("calibration",19),("test",12)):
        for block in range(count):
            bus=int(rng.choice(np.arange(2,40,2)))
            rscale,xscale=rng.uniform(.7,1.6,2)
            duration=int(rng.choice(DURATIONS))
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
    base.write(DEST/"protocol.json",dict(sources=hashes(),rows=rows,native=plant.runtime_hashes,
        case=plant.case_hash,bank=base.digest(bank_source.DEST/"models.npz"),
        recovery=dict(tau_seconds=TAU,stationary_torque_sd=SIGMA,knot_reports=KNOT,graph_modes=4),
        design="19 calibration and12 test IID blocks; paired isolated/BUS8 faults plus BUS8-only control. "
        "Even-site truth, R/X independent uniform .7..1.6, duration uniform discrete9,14,19. All39 sites compete.",
        inference="Onset from unchanged SwitchLocation. Fixed window12 pre+75 post, three5-frame and three20-frame "
        "bins independent of observed clearance. Gaussian measurement/model-summary covariance I after channel "
        "and sqrt96 scaling. Exact Gaussian integration of linearized arrival40, clearance10 and stationary "
        "four-mode OU torque switched on at clearance. Stationary OU evolves every5 reports, held between knots. "
        "Nonlinear mean at3x3 Gauss-Legendre R/X nodes and all3 durations. Uniform normalized R/X and duration "
        "priors, uniform39-source prior. Learned discrepancy reconstructed piecewise from frozen previous bank. "
        "Conditional state Gaussian approximation; finite quadrature; posterior scoped to one detected shunt. "
        "Compare same Gaussian model without OU to isolate stochastic component. PhysicalProfile predecessor "
        "also evaluated unchanged on each file. No site screening. No simulator at inference.",
        decision="Calibrate each score by block max, rank18 of19. Profile uses true cost minus minimum cost. "
        "Evidence methods use minus log true site posterior. Location set includes all sites below threshold. "
        "If a singleton has model posterior <.95 enlarge to top2. Group variant closes by static projector "
        "equivalence at1e-9. Missing detection/record: empty set and infinite cal score. Numerical likelihood "
        "failure: all39 with explicit error. Report conditional and scheduled coverage, singleton errors, sizes, "
        "controls. Calibration and posterior mass are different guarantees."))


def checked():
    doc=base.read(DEST/"protocol.json")
    if doc["sources"]!=hashes() or doc["bank"]!=base.digest(bank_source.DEST/"models.npz"):
        raise ValueError("frozen method changed")
    return doc


def fit():
    checked()
    atlas.blind_switch()
    grid=CorotatingGrid(atlas.CASE)
    basis=generator_basis(grid)
    nodes,weights=leggauss(3)
    scales=.45*nodes+1.15
    weights=weights/2
    packed=np.tril_indices(DIMENSION)
    shards=[]
    with np.load(bank_source.DEST/"models.npz",allow_pickle=False) as source:
        reader=PhysicalProfile(grid,source)
        for duration in DURATIONS:
            means,det,stochastic,cells,prior=[],[],[],[],[]
            for bus in range(1,40):
                for i,r in enumerate(scales):
                    for j,x in enumerate(scales):
                        mean,a,b=conditional_model(grid,reader,basis,bus,r,x,duration)
                        means.append(mean)
                        det.append(a[packed].astype(np.float32))
                        stochastic.append(b[packed].astype(np.float32))
                        cells.append([bus,float(r),float(x),duration])
                        prior.append(np.log(weights[i]*weights[j]/(39*3)))
            file=DEST/f"model_{duration}.npz"
            with file.open("xb") as stream:
                np.savez_compressed(stream,means=means,gaussian=det,stochastic=stochastic,
                    cells=cells,log_prior=prior,basis=basis)
            shards.append(dict(file=file.name,sha=base.digest(file)))
    base.write(DEST/"fit.json",dict(protocol=base.digest(DEST/"protocol.json"),shards=shards,
        storage="Packed lower Cholesky factors float32; means and normalized log priors float64"))


def simulate_one(row):
    predecessor.WORK=WORK
    return predecessor.simulate_one(row)


def generate(stage,workers):
    from cli import forensic_stress as native
    doc=checked()
    if stage=="test":
        calibration=base.read(DEST/"calibration.json")
        if calibration["fit"]!=base.digest(DEST/"fit.json"):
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


def predict(stage,workers):
    checked()
    fitdoc=base.read(DEST/"fit.json")
    if fitdoc["protocol"]!=base.digest(DEST/"protocol.json"):
        raise ValueError("fit specification changed")
    with zipfile.ZipFile(DEST/(stage+".zip")) as archive:
        records=list(atlas.observed(archive))
    with ProcessPoolExecutor(workers) as pool:
        rows=list(pool.map(predecessor.predict_one,records))
    lookup=dict(records)
    pieces={r["id"]:{m:[] for m in ("gaussian","stochastic")} for r in rows if r["detected"]}
    priors=[]
    cells=[]
    packed=np.tril_indices(DIMENSION)
    for shard in fitdoc["shards"]:
        file=DEST/shard["file"]
        if base.digest(file)!=shard["sha"]:
            raise ValueError("coefficient shard changed")
        with np.load(file,allow_pickle=False) as bank:
            priors.extend(bank["log_prior"])
            cells.extend(bank["cells"].tolist())
            for method in ("gaussian","stochastic"):
                factors=np.zeros((len(bank["means"]),DIMENSION,DIMENSION))
                factors[:,packed[0],packed[1]]=bank[method]
                for row in rows:
                    if not row["detected"]:
                        continue
                    z=observation(lookup[row["id"]],row["start"])
                    values=log_likelihood(bank["means"],factors,z)
                    pieces[row["id"]][method].extend(values.tolist())
    for row in rows:
        if not row["detected"]:
            continue
        for method in ("gaussian","stochastic"):
            values=np.array(pieces[row["id"]][method])
            if not np.isfinite(values).all():
                row[method+"_failure"]="nonfinite likelihood"
                continue
            posterior,evidence=tensor_posterior(values,np.array(priors))
            site=np.zeros(39)
            for cell,probability in zip(cells,posterior,strict=True):
                site[int(cell[0])-1]+=probability
            row[method]=site.tolist()
            row[method+"_tensor"]=posterior.tolist()
            row[method+"_log_likelihood"]=values.tolist()
            row[method+"_log_evidence"]=evidence
    base.write(DEST/(stage+"_predictions.json"),dict(fit=base.digest(DEST/"fit.json"),
        protocol=base.digest(DEST/"protocol.json"),observations=base.digest(DEST/(stage+".zip")),
        cells=cells,log_prior=priors,rows=rows))


def calibrate():
    doc=checked()
    pred=base.read(DEST/"calibration_predictions.json")
    assert pred["fit"]==base.digest(DEST/"fit.json")
    index={r["id"]:r for r in pred["rows"]}
    out={}
    for method in ("profile","gaussian","stochastic"):
        scores=np.zeros(19)
        for truth in doc["rows"]:
            if truth["stage"]!="calibration" or not truth["bus"]:
                continue
            row=index[truth["id"]]
            value=np.inf
            if method in row:
                if method=="profile":
                    value=row[method][truth["bus"]-1]-min(row[method])
                else:
                    value=-np.log(max(row[method][truth["bus"]-1],1e-300))
            scores[truth["block"]]=max(scores[truth["block"]],value)
        q=sorted(scores)[17]
        out[method]=dict(q=float(q) if np.isfinite(q) else None,
            scores=[float(s) if np.isfinite(s) else None for s in scores])
    base.write(DEST/"calibration.json",dict(fit=base.digest(DEST/"fit.json"),
        predictions=base.digest(DEST/"calibration_predictions.json"),thresholds=out))


def grade():
    doc=checked()
    pred=base.read(DEST/"test_predictions.json")
    cal=base.read(DEST/"calibration.json")
    assert pred["fit"]==cal["fit"]==base.digest(DEST/"fit.json")
    assert pred["observations"]==base.digest(DEST/"test.zip")
    truth={r["id"]:r for r in doc["rows"] if r["stage"]=="test"}
    assert len(pred["rows"])==len(truth) and {r["id"] for r in pred["rows"]}==set(truth)
    details=[]
    for row in pred["rows"]:
        target=truth[row["id"]]
        for method in METHODS:
            source="stochastic" if method=="stochastic_groups" else method
            sites=[]
            top=None
            if source in row:
                q=cal["thresholds"][source]["q"]
                if source=="profile":
                    costs=np.array(row[source])
                    top=int(np.argmin(costs)+1)
                    sites=(np.flatnonzero(costs<=costs.min()+(np.inf if q is None else q))+1).tolist()
                    if row["numerical_failure"]:
                        sites=list(range(1,40))
                else:
                    probability=np.array(row[source])
                    top=int(np.argmax(probability)+1)
                    sites=location_set(probability,q)
                    if method=="stochastic_groups":
                        sites=sorted({b for i in sites for b in row["groups"][i-1]})
            elif row.get(source+"_failure"):
                sites=list(range(1,40))
            details.append(dict(id=row["id"],method=method,bus=target["bus"],block=target["block"],
                context=target["context"],detected=row["detected"],top1=top,sites=sites))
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
            predict(args.stage,args.workers)
        else:
            {"freeze":freeze,"fit":fit,"calibrate":calibrate,"grade":grade}[args.action]()
