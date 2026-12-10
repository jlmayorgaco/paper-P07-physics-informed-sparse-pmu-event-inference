"""Frozen independent-R/X physical profile versus the prior product-graph reader."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch
import zipfile

for key in ("OPENBLAS_NUM_THREADS","MKL_NUM_THREADS","OMP_NUM_THREADS"):
    os.environ[key]="1"
import numpy as np
from threadpoolctl import threadpool_limits

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cli import iekf_trial as base
from cli import research_joint_discrepancy as previous
from cli import research_site_atlas as atlas
from cli.research_recovery_plant import add_entry
from models.physical_profile import PhysicalProfile,observed
from models.research_corotating_grid import CorotatingGrid

DEST=ROOT/"reproducibility/physical_profile_20261210"
WORK=ROOT/"output/physical_profile_20261210"
SOURCES=("cli/research_physical_profile.py","models/physical_profile.py",*previous.SOURCES)
METHODS=("prior","profile","profile_groups")


def hashes():
    return {p:hashlib.sha256((ROOT/p).read_bytes().replace(b"\r\n",b"\n")).hexdigest() for p in SOURCES}


def freeze():
    from cli import forensic_stress as native
    plant=native.base.Plant(base.RUNTIME)
    rng=np.random.default_rng(202612109)
    rows=[]
    for stage,count in (("calibration",19),("test",12)):
        for block in range(count):
            bus=int(rng.choice(np.arange(2,40,2)))
            rscale,xscale=rng.uniform(.7,1.6,2)
            duration=int(rng.integers(9,20))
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
    base.write(DEST/"protocol.json",dict(sources=hashes(),rows=rows,model=base.digest(previous.DEST/"models.npz"),
        native=plant.runtime_hashes,case=plant.case_hash,
        method="All 39 sites. Two bounded Gauss-Newton/Huber IRLS iterations, Schur elimination of 40 arrival "
        "and 10 clearance parameters. Independent log R/X derivatives, unit normal priors for state perturbations, "
        "log R/X prior precision .25. Backtracking alpha=1,.25. Fit at observed duration then compare "
        "adjacent integer durations at the fitted parameters with .01 squared-frame penalty. "
        "No pruning, no simulator in prediction. Learned discrepancy is prior graph-bank interpolation "
        "at geometric-mean impedance scale and observed duration. This assumption is tested with independent R/X. "
        "Two branches of same profile: raw calibrated set and its closure under exact static source-subspace "
        "equivalence at projector Frobenius distance <1e-9. Compare prior bank on same observations. "
        "Missing prediction yields empty location. Numerical site failure yields all39 and is reported. "
        "Calibrate each method score-gap independently using block max and rank18/19. "
        "Report calibration-exposure and new 12-block test separately. No tuning on new test.",
        scope="Single shunt. R and X independently uniform .7..1.6 times .01 and .10. Duration integer9..19. "
        "Even buses never used to train discrepancy. Paired isolated/BUS8 plus load-only control per block."))


def checked():
    doc=base.read(DEST/"protocol.json")
    if doc["sources"]!=hashes() or doc["model"]!=base.digest(previous.DEST/"models.npz"):
        raise ValueError("frozen method changed")
    return doc


def simulate_one(row):
    from andes.system import System
    from cli import forensic_stress as native
    original=System.add
    captured=[]
    def amended(system,name,param_dict=None,**parameters):
        if name=="Fault" and str(parameters.get("idx","")).startswith("V2F"):
            parameters["rf"]*=row["rscale"]
            parameters["xf"]*=row["xscale"]
            parameters["tc"]=parameters["tf"]+row["duration"]/30
            captured.append((system,parameters["idx"]))
        return original(system,name,param_dict,**parameters)
    try:
        with patch.object(System,"add",amended):
            raw,_=native.generate_native(row["parent"],row["inertia"])
        if len(captured)!=int(row["bus"]>0):
            raise ValueError("wrong native fault count")
        realized=[]
        for system,idx in captured:
            r={k:float(system.Fault.get(src=k,idx=idx)) for k in ("rf","xf","tf","tc","bus")}
            np.testing.assert_allclose([r["rf"],r["xf"],r["tc"]-r["tf"],r["bus"]],
                [.01*row["rscale"],.1*row["xscale"],row["duration"]/30,row["bus"]],rtol=1e-10)
            realized.append(r)
        config=base.read(base.RUNTIME/"data/andes_reference/stochastic_model.json")
        center=np.array(config["families"]["current_magnitude"]["normalization_center"])
        report,_=native.add_error(raw,.001,row["parent"]["added_noise_seed"],center)
        report[:native.START]=0
        file=WORK/(row["id"]+".npy")
        np.save(file,report,allow_pickle=False)
        return dict(id=row["id"],sha=base.digest(file),realized=realized)
    except Exception as exc:
        return dict(id=row["id"],failure=repr(exc))


def generate(stage,workers):
    from cli import forensic_stress as native
    doc=checked()
    if stage=="test":
        assert base.read(DEST/"calibration.json")["model"]==doc["model"]
    plant=native.base.Plant(base.RUNTIME)
    assert plant.case_hash==doc["case"] and plant.runtime_hashes==doc["native"]
    WORK.mkdir(parents=True,exist_ok=True)
    with ProcessPoolExecutor(workers,initializer=native.init_worker,initargs=(base.RUNTIME,)) as pool:
        audit=list(pool.map(simulate_one,[r for r in doc["rows"] if r["stage"]==stage]))
    with zipfile.ZipFile(DEST/(stage+".zip"),"x") as archive:
        for r in audit:
            if "failure" not in r:
                add_entry(archive,"pmu/"+r["id"]+".npy",(WORK/(r["id"]+".npy")).read_bytes())
        add_entry(archive,"index.json",json.dumps(audit).encode())
    base.write(DEST/(stage+"_generation.json"),dict(protocol=base.digest(DEST/"protocol.json"),
        observations=base.digest(DEST/(stage+".zip")),rows=audit))


def predict_one(item):
    rid,report=item
    row=dict(id=rid,detected=False)
    if report is None:
        return row|dict(failure="generation")
    switch=atlas.blind_switch()
    call=switch.read(report)
    row["detected"]=call["detected"]
    if not call["detected"]:
        return row
    with np.load(previous.DEST/"models.npz",allow_pickle=False) as bank:
        duration=call["end"]-call["start"]
        z=observed(report,call["start"],call["end"])
        reader=PhysicalProfile(CorotatingGrid(atlas.CASE),bank)
        oldz=previous.features(report,call["start"],call["end"])
        delta=bank["joint"]-oldz
        loss=(delta[:,:,:96]**2).mean(axis=2)+(delta[:,:,96:]**2).mean(axis=2)
        loss+=.01*(bank["conditions"][:,1]-duration)**2
        row["prior"]=loss.min(axis=1).tolist()
        fits=[]
        for bus in range(1,40):
            try:
                fit=reader.fit_site(z,bus,duration)
                fit["duration"]=duration
                for candidate in (duration-1,duration+1):
                    if candidate<6 or candidate>30:
                        continue
                    parameters=np.array(fit["parameters"])
                    value=reader.trajectory(bus,candidate,parameters,False)[0]
                    score=reader.objective((value-z)/reader.phase_scale,parameters)+.01*(candidate-duration)**2
                    if np.isfinite(score) and score<fit["cost"]:
                        fit["cost"],fit["duration"]=score,candidate
                fits.append(fit)
            except (ArithmeticError,ValueError,np.linalg.LinAlgError) as exc:
                fits.append(dict(failure=str(exc),cost=0.))
        row["fits"]=fits
        row["profile"]=[f["cost"] for f in fits]
        row["numerical_failure"]=any("failure" in f for f in fits)
        projectors=np.array([q@q.T for q in switch.bases])
        groups=[[j+1 for j in range(39) if np.linalg.norm(projectors[i]-projectors[j])<1e-9] for i in range(39)]
        row["groups"]=groups
        row["start"],row["end"]=call["start"],call["end"]
    return row


def predict(stage,workers):
    checked()
    with zipfile.ZipFile(DEST/(stage+".zip")) as archive:
        records=list(atlas.observed(archive))
    with ProcessPoolExecutor(workers) as pool:
        rows=list(pool.map(predict_one,records))
    base.write(DEST/(stage+"_predictions.json"),dict(model=base.digest(previous.DEST/"models.npz"),
        protocol=base.digest(DEST/"protocol.json"),observations=base.digest(DEST/(stage+".zip")),rows=rows))


def calibrate():
    doc=checked()
    pred=base.read(DEST/"calibration_predictions.json")
    index={r["id"]:r for r in pred["rows"]}
    out={}
    for method in ("prior","profile"):
        scores=np.zeros(19)
        for r in doc["rows"]:
            if r["stage"]!="calibration" or not r["bus"]:
                continue
            p=index[r["id"]]
            value=np.inf if method not in p else p[method][r["bus"]-1]-min(p[method])
            scores[r["block"]]=max(scores[r["block"]],value)
        q=sorted(scores)[17]
        out[method]=dict(q=float(q) if np.isfinite(q) else None,
                        scores=[float(s) if np.isfinite(s) else None for s in scores])
    base.write(DEST/"calibration.json",dict(model=doc["model"],
        predictions=base.digest(DEST/"calibration_predictions.json"),thresholds=out))


def grade():
    doc=checked()
    cal=base.read(DEST/"calibration.json")
    pred=base.read(DEST/"test_predictions.json")
    assert pred["observations"]==base.digest(DEST/"test.zip") and pred["model"]==cal["model"]
    index={r["id"]:r for r in doc["rows"] if r["stage"]=="test"}
    assert set(index)=={r["id"] for r in pred["rows"]} and len(index)==len(pred["rows"])
    details=[]
    for p in pred["rows"]:
        truth=index[p["id"]]
        for method in METHODS:
            source="profile" if method=="profile_groups" else method
            sites=[]
            if source in p:
                loss=np.array(p[source])
                q=cal["thresholds"][source]["q"]
                sites=(np.flatnonzero(loss<=loss.min()+(np.inf if q is None else q))+1).tolist()
                if source=="profile" and p["numerical_failure"]:
                    sites=list(range(1,40))
                if method=="profile_groups":
                    sites=sorted({b for i in sites for b in p["groups"][i-1]})
            details.append(dict(id=p["id"],method=method,bus=truth["bus"],block=truth["block"],
                context=truth["context"],sites=sites,detected=p["detected"],
                top1=int(np.argmin(p[source])+1) if source in p else None))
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
    parser.add_argument("action",choices=("freeze","generate","predict","calibrate","grade"))
    parser.add_argument("--stage",choices=("calibration","test"),default="test")
    parser.add_argument("--workers",type=int,default=4)
    args=parser.parse_args()
    with threadpool_limits(limits=1):
        if args.action=="generate":
            generate(args.stage,args.workers)
        elif args.action=="predict":
            predict(args.stage,args.workers)
        else:
            {"freeze":freeze,"calibrate":calibrate,"grade":grade}[args.action]()
