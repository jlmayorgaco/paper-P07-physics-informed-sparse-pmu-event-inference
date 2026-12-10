"""Prospective site x impedance x duration correction and calibrated location sets."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import io
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch
import zipfile

for key in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ[key] = "1"
import numpy as np
from threadpoolctl import threadpool_limits

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import iekf_trial as base
from cli import research_site_atlas as atlas
from cli.research_recovery_plant import add_entry
from models.iekf_reader import diff
from models.minimax_sites import PlantModes
from models.research_corotating_grid import CorotatingGrid

DEST = ROOT / "reproducibility/joint_discrepancy_20261210"
WORK = ROOT / "output/joint_discrepancy_20261210"
SCALES = (.5, 1., 2.)
DURATIONS = (9, 15, 24)
SOURCES = ("cli/research_joint_discrepancy.py", *atlas.SOURCE,
           "models/research_corotating_grid.py", "models/minimax_sites.py")


def sources():
    return {p: hashlib.sha256((ROOT/p).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            for p in SOURCES}


def freeze():
    from cli import forensic_stress as native
    plant = native.base.Plant(base.RUNTIME)
    rng = np.random.default_rng(202612107)
    records = []
    def add(stage, block, bus, scale, duration, context, clock, nuisance, dose, inertia, noise):
        rid = rng.bytes(12).hex()
        events = [(clock-135, 4, "BUS8", dose)] if context == "bus8" else []
        if bus:
            events.append((clock, 1, f"BUS{bus}", 1.))
        parent = native.nominal_parent(plant, (rid, nuisance, events, ()), noise)
        records.append(dict(id=rid, stage=stage, block=block, bus=bus, scale=float(scale),
                            duration=int(duration), context=context, inertia=inertia, rho=.001,
                            parent=parent))
    for bus in range(1,40,2):
        for scale in (.5,2.):
            for duration in (9,24):
                add("train", len(records), bus, scale, duration, "isolated", 380,
                    rng.uniform(-.006,.006,2).tolist(), .1, 1., int(rng.integers(1,2**30)))
    for stage, count in (("calibration",19),("test",12)):
        for block in range(count):
            bus = int(rng.choice(np.arange(2,40,2)))
            scale, duration = float(rng.uniform(.6,1.8)), int(rng.integers(10,24))
            clock = int(rng.integers(350,411))
            nuisance = rng.uniform(-.006,.006,2).tolist()
            dose, inertia = float(rng.uniform(.08,.12)), float(rng.uniform(.95,1.2))
            noise = int(rng.integers(1,2**30))
            for context in ("isolated","bus8"):
                add(stage,block,bus,scale,duration,context,clock,nuisance,dose,inertia,noise)
            add(stage,block,0,scale,duration,"bus8",clock,nuisance,dose,inertia,noise)
    DEST.mkdir(parents=True,exist_ok=False)
    base.write(DEST/"protocol.json", dict(sources=sources(), records=records,
        native=plant.runtime_hashes, case=plant.case_hash,
        alpha=.1, calibration_blocks=19, test_blocks=12,
        scope="One shunt among 39 buses. Training only odd buses at four scale-duration corners. "
        "Cal/test blocks IID even-bus draws, uniform scale .6..1.8 and integer duration 10..23. "
        "Each block includes isolated and prior BUS8 contexts plus a BUS8-only control. "
        "Use observed two boundaries, three active and six recovery means, duration penalty .01 per squared frame. "
        "Unit-weight graph product with normalized electrical Laplacian and three-node path Laplacians. "
        "Profile nine nuisance conditions at each bus, calibrate score gap using maximum over paired contexts. "
        "Missed/generation/feature failure has infinite calibration score and empty test call. "
        "Quantile rank ceil((19+1)*.9)=18. Report coverage including misses, singletons, wrong singletons, sizes, controls. "
        "Scores are distances; output is a calibrated candidate tensor, not Bayesian probabilities."))


def checked():
    doc = base.read(DEST/"protocol.json")
    if doc["sources"] != sources():
        raise ValueError("frozen sources changed")
    return doc


def simulate_one(row):
    from andes.system import System
    from cli import forensic_stress as native
    captured = []
    original = System.add
    def amended(system, name, param_dict=None, **parameters):
        if name == "Fault" and str(parameters.get("idx", "")).startswith("V2F"):
            if parameters["bus"] != row["bus"]:
                raise ValueError("unexpected fault site")
            parameters["rf"] *= row["scale"]
            parameters["xf"] *= row["scale"]
            parameters["tc"] = parameters["tf"] + row["duration"]/30
            captured.append((system,parameters["idx"]))
        return original(system,name,param_dict,**parameters)
    try:
        with patch.object(System,"add",amended):
            raw, audit = native.generate_native(row["parent"],row["inertia"])
        if len(captured) != int(row["bus"]>0):
            raise ValueError("wrong native event count")
        realized = []
        for system, idx in captured:
            r = {k:float(system.Fault.get(src=k,idx=idx)) for k in ("rf","xf","tf","tc","bus")}
            if not np.allclose([r["rf"],r["xf"],r["tc"]-r["tf"],r["bus"]],
                               [.01*row["scale"],.1*row["scale"],row["duration"]/30,row["bus"]],rtol=1e-10):
                raise ValueError("unrealized intervention")
            realized.append(r)
        config = base.read(base.RUNTIME/"data/andes_reference/stochastic_model.json")
        center = np.array(config["families"]["current_magnitude"]["normalization_center"])
        y, rms = native.add_error(raw,row["rho"],row["parent"]["added_noise_seed"],center)
        y[:native.START] = 0
        path = WORK/(row["id"]+".npy")
        np.save(path,y,allow_pickle=False)
        return dict(id=row["id"],sha=base.digest(path),realized=realized,noise_rms=rms)
    except Exception as exc:
        return dict(id=row["id"],failure=repr(exc))


def generate(stage, workers):
    from cli import forensic_stress as native
    doc = checked()
    if stage == "test":
        seal = base.read(DEST/"calibration.json")
        if seal["model"] != base.digest(DEST/"models.npz"):
            raise ValueError("calibrated model changed")
    plant = native.base.Plant(base.RUNTIME)
    if plant.case_hash != doc["case"] or plant.runtime_hashes != doc["native"]:
        raise ValueError("plant changed")
    WORK.mkdir(parents=True,exist_ok=True)
    rows = [r for r in doc["records"] if r["stage"]==stage]
    with ProcessPoolExecutor(workers,initializer=native.init_worker,initargs=(base.RUNTIME,)) as pool:
        audit = list(pool.map(simulate_one,rows))
    with zipfile.ZipFile(DEST/(stage+".zip"),"x") as archive:
        for r in audit:
            if "failure" not in r:
                add_entry(archive,"pmu/"+r["id"]+".npy",(WORK/(r["id"]+".npy")).read_bytes())
        add_entry(archive,"index.json",json.dumps(audit).encode())
    base.write(DEST/(stage+"_generation.json"),dict(protocol=base.digest(DEST/"protocol.json"),records=audit,
               archive=base.digest(DEST/(stage+".zip"))))


def features(report, start, end):
    if start<12 or end<=start or end+60>len(report):
        raise ValueError("empty or incomplete phase")
    window = report[start-12:end+60]
    if not (window[:,:,4]==1).all():
        raise ValueError("incomplete PMUs")
    values = window[:,:,:4].reshape(-1,32).astype(float)
    z = diff(values,values[11])
    z = (z-np.median(z[:12],axis=0))/np.tile([.0025,.003,6.,.35],8)
    active = np.array_split(z[12:12+end-start],3)
    recovery = np.split(z[12+end-start:],6)
    return np.concatenate([v.mean(axis=0) for v in (*active,*recovery)])


def physical(grid,bus,scale,duration):
    modes = PlantModes(grid,bus,np.array([0.,0.,np.log(scale)/.2,np.log(scale)/.2]))
    report = np.ones((12+duration+60,8,5))
    x = grid.x0.copy()
    for k in range(len(report)):
        mode = modes.fault if 12<=k<12+duration else modes.normal
        report[k,:,:4] = grid.measure(x,mode)[0].reshape(8,4)
        x = grid.step(x,mode)[0]
    return features(report,12,12+duration)


def fit():
    doc = checked()
    switch = atlas.blind_switch()
    grid = CorotatingGrid(atlas.CASE)
    conditions = [(s,d) for s in SCALES for d in DURATIONS]
    physics = np.stack([physical(grid,b,s,d) for b in range(1,40) for s,d in conditions])
    weight = .5*(abs(grid.y)+abs(grid.y.T))
    np.fill_diagonal(weight,0.)
    le = np.diag(weight.sum(axis=1))-weight
    le /= np.mean(np.diag(le))
    path = np.array([[1.,-1.,0.],[-1.,2.,-1.],[0.,-1.,1.]])
    lc = np.kron(path,np.eye(3))+np.kron(np.eye(3),path)
    lap = np.kron(le,np.eye(9))+np.kron(np.eye(39),lc)
    labels = {r["id"]:r for r in doc["records"] if r["stage"]=="train"}
    anchors, residuals, missing = [],[],[]
    with zipfile.ZipFile(DEST/"train.zip") as archive:
        for rid,report in atlas.observed(archive):
            if report is None:
                missing.append(rid)
                continue
            row = labels[rid]
            call = switch.read(report)
            if "start" not in call or "end" not in call:
                raise ValueError("training boundaries unavailable")
            index = (row["bus"]-1)*9+conditions.index((row["scale"],row["duration"]))
            anchors.append(index)
            residuals.append(features(report,call["start"],call["end"])-physics[index])
    a = np.array(anchors)
    u = np.setdiff1d(np.arange(351),a)
    correction = np.empty_like(physics)
    correction[a] = residuals
    correction[u] = np.linalg.solve(lap[np.ix_(u,u)],-lap[np.ix_(u,a)]@correction[a])
    with (DEST/"models.npz").open("xb") as stream:
        np.savez_compressed(stream,joint=(physics+correction).reshape(39,9,-1),
                            physics=physics.reshape(39,9,-1),conditions=np.array(conditions))
    base.write(DEST/"fit.json",dict(protocol=base.digest(DEST/"protocol.json"),
        training=base.digest(DEST/"train.zip"),model=base.digest(DEST/"models.npz"),anchors=anchors,
        missing_training_ids=missing,
        harmonic_residual=float(np.linalg.norm(lap[np.ix_(u,np.arange(351))]@correction))))


def predict(stage):
    checked()
    fitdoc = base.read(DEST/"fit.json")
    if fitdoc["model"] != base.digest(DEST/"models.npz") or fitdoc["protocol"] != base.digest(DEST/"protocol.json"):
        raise ValueError("changed fit")
    switch = atlas.blind_switch()
    rows = []
    with np.load(DEST/"models.npz",allow_pickle=False) as bank, zipfile.ZipFile(DEST/(stage+".zip")) as archive:
        for rid,report in atlas.observed(archive):
            row = dict(id=rid,detected=False)
            rows.append(row)
            if report is None:
                row["failure"] = "generation failure"
                continue
            call = switch.read(report)
            row["detected"] = call["detected"]
            if not call["detected"]:
                continue
            try:
                z = features(report,call["start"],call["end"])
                row.update(start=call["start"],end=call["end"])
                for method in ("joint","physics"):
                    delta = bank[method]-z
                    loss = np.mean(delta[:,:,:96]**2,axis=2)+np.mean(delta[:,:,96:]**2,axis=2)
                    loss += .01*(bank["conditions"][:,1]-(call["end"]-call["start"]))**2
                    row[method] = loss.min(axis=1).tolist()
                    row[method+"_tensor"] = loss.tolist()
            except ValueError as exc:
                row["failure"] = str(exc)
    base.write(DEST/(stage+"_predictions.json"),dict(model=base.digest(DEST/"models.npz"),
        observations=base.digest(DEST/(stage+".zip")),rows=rows))


def calibrate():
    doc = checked()
    predictions = base.read(DEST/"calibration_predictions.json")
    if predictions["model"] != base.digest(DEST/"models.npz") or predictions["observations"] != base.digest(DEST/"calibration.zip"):
        raise ValueError("calibration binding changed")
    rows = {r["id"]:r for r in predictions["rows"]}
    expected = {r["id"] for r in doc["records"] if r["stage"]=="calibration"}
    if set(rows) != expected or len(rows) != len(predictions["rows"]):
        raise ValueError("calibration records differ from schedule")
    output = {}
    for method in ("joint","physics"):
        scores = np.zeros(19)
        for r in doc["records"]:
            if r["stage"]!="calibration" or not r["bus"]:
                continue
            p = rows[r["id"]]
            value = np.inf
            if method in p:
                loss = np.array(p[method])
                value = loss[r["bus"]-1]-loss.min()
            scores[r["block"]] = max(scores[r["block"]],value)
        q = float(np.sort(scores)[17])
        output[method] = dict(q=q if np.isfinite(q) else None,block_scores=[v if np.isfinite(v) else None for v in scores])
    base.write(DEST/"calibration.json",dict(model=base.digest(DEST/"models.npz"),
        predictions=base.digest(DEST/"calibration_predictions.json"),methods=output,
        rule="score <= min score + q; q=null means infinity. Missing detection emits no location."))


def grade():
    doc = checked()
    calibration = base.read(DEST/"calibration.json")
    pred = base.read(DEST/"test_predictions.json")
    if calibration["model"] != pred["model"] or pred["observations"]!=base.digest(DEST/"test.zip"):
        raise ValueError("changed model or observations")
    labels = {r["id"]:r for r in doc["records"] if r["stage"]=="test"}
    if len(pred["rows"]) != len(labels) or {r["id"] for r in pred["rows"]} != set(labels):
        raise ValueError("test records differ from schedule")
    results, details = {},[]
    for method in ("joint","physics"):
        counts = dict(faults=0,detected=0,top1=0,covered=0,singletons=0,wrong_singletons=0,
                      multiple=0,total_set_size=0,controls=0,false_alarms=0,covered_blocks=0)
        blocks = {i:True for i in range(12)}
        q = calibration["methods"][method]["q"]
        q = np.inf if q is None else q
        for p in pred["rows"]:
            truth = labels[p["id"]]
            if not truth["bus"]:
                counts["controls"]+=1
                counts["false_alarms"]+=int(p["detected"])
                continue
            counts["faults"]+=1
            counts["detected"]+=int(p["detected"])
            sites, top = [],None
            if method in p:
                loss = np.array(p[method])
                top = int(np.argmin(loss)+1)
                sites = (np.flatnonzero(loss<=loss.min()+q)+1).tolist()
            covered = truth["bus"] in sites
            counts["top1"]+=int(top==truth["bus"])
            counts["covered"]+=int(covered)
            counts["singletons"]+=int(len(sites)==1)
            counts["wrong_singletons"]+=int(len(sites)==1 and not covered)
            counts["multiple"]+=int(len(sites)>1)
            counts["total_set_size"]+=len(sites)
            blocks[truth["block"]] &= covered
            details.append(dict(id=p["id"],method=method,bus=truth["bus"],scale=truth["scale"],
                duration=truth["duration"],context=truth["context"],top1=top,sites=sites))
        counts["covered_blocks"] = sum(blocks.values())
        results[method] = counts
    base.write(DEST/"results.json",dict(calibration=base.digest(DEST/"calibration.json"),
        predictions=base.digest(DEST/"test_predictions.json"),summary=results,records=details))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("freeze","generate","fit","predict","calibrate","grade"))
    parser.add_argument("--stage",choices=("train","calibration","test"),default="test")
    parser.add_argument("--workers",type=int,default=4)
    args = parser.parse_args()
    with threadpool_limits(limits=1):
        if args.action=="generate":
            generate(args.stage,args.workers)
        elif args.action=="predict":
            predict(args.stage)
        else:
            {"freeze":freeze,"fit":fit,"calibrate":calibrate,"grade":grade}[args.action]()
