"""Frozen 39-site empirical shunt reference on the eight P07 PMUs."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import zipfile
from importlib.metadata import version

for option in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ[option] = "1"
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli.iekf_trial import RUNTIME, digest, read, write
from cli.iekf_read import NoPlant
from cli.research_recovery_plant import add_entry
from models.fault_site_certificate import phase_features
from models.iekf_grid import Grid
from models.research_switch_location import SwitchLocation

CASE = ROOT / "reproducibility/iekf/grid.json"
DEST = ROOT / "reproducibility/recovery_site_atlas_20261210"
WORK = ROOT / "output/recovery_site_atlas_20261210"
FREEZE = DEST / "freeze.json"
SOURCE = ("cli/research_site_atlas.py", "cli/research_recovery_plant.py", "cli/iekf_read.py",
          "cli/iekf_trial.py", "cli/forensic_andes.py", "cli/forensic_topology.py",
          "cli/forensic_stress.py", "cli/fault_site_trial.py", "models/research_switch_location.py",
          "models/iekf_grid.py", "models/fault_site_certificate.py", "reproducibility/iekf/grid.json")


def sources():
    return {file: hashlib.sha256((ROOT/file).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            for file in SOURCE}


def freeze():
    from cli import forensic_stress as plant
    simulator = plant.base.Plant(RUNTIME)
    seed = 202612105
    rng = np.random.default_rng(seed)
    sites = rng.permutation(np.arange(1, 40)).tolist()
    records = []
    def add(stage, block, candidates, parent_seed, inertia, rho):
        clock = int(rng.integers(340, 421))
        gap = int(rng.integers(90, 161))
        nuisance = rng.uniform(-.006, .006, 2).tolist()
        dose = float(rng.uniform(.08, .12))
        for context in (("isolated",) if stage == "reference" else ("isolated", "bus8")):
            for bus in candidates:
                rid = rng.bytes(12).hex()
                events = [(clock-gap, 4, "BUS8", dose)] if context == "bus8" else []
                if bus:
                    events.append((clock, 1, f"BUS{bus}", 1.))
                parent = plant.nominal_parent(simulator, (rid, nuisance, events, ()), parent_seed)
                records.append(dict(id=rid, stage=stage, block=block, context=context,
                                    bus=bus, fault_order=clock if bus else None,
                                    inertia=inertia, rho=rho, parent=parent))
    for bus in range(1, 40):
        add("reference", bus, [bus], 280961000+bus, 1., 0.)
    for block in range(4):
        add("test", block, [*sites[block::4], 0], 280962000+block,
            (1., 1.2)[block % 2], (0., .001)[block // 2])
    if len(records) != 125 or len({r["id"] for r in records}) != 125:
        raise ArithmeticError("the balanced 39+86 schedule is incomplete")
    DEST.mkdir(parents=True, exist_ok=True)
    write(DEST/"design.json", dict(records=records))
    write(DEST/"reference_labels.json", {r["id"]:r["bus"] for r in records if r["stage"]=="reference"})
    write(FREEZE, dict(seed=seed, sources=sources(), versions={k:version(k) for k in ("numpy","scipy","andes")},
                       native=simulator.runtime_hashes, case=simulator.case_hash,
                       design_sha=digest(DEST/"design.json"), reference_labels=digest(DEST/"reference_labels.json"),
                       design="One independently seeded isolated labelled reference per site. Four test "
                              "blocks partition 39 sites, each fault repeated with and without earlier BUS8. "
                              "One control per block/context. Same native noise, nuisance, inertia, load "
                              "clock, magnitude and additional noise in matched test records.",
                       algorithm="Threshold and both observed boundary clocks from frozen SwitchLocation. "
                                 "Historical phase_features anchored at observed voltage fall for 39 known "
                                 "reference shunts and each detected test shunt. Average squared error over "
                                 "coordinates within phase; sum active plus early recovery equally. "
                                 "Predicted site is smallest index attaining minimum. Report phase winners "
                                 "and runner-up separation in score units. Never use reference from BUS8.",
                       scope="Blind reader receives only reports and fitted labelled reference signatures, "
                             "without context, candidate shortlist, event class labels or true clock. "
                             "Compare physical SwitchLocation.joint under exactly the same detection. "
                             "This is a single shunt detector and closed 39-site supervised catalogue.",
                       failure="Record generation, detection and feature failures explicitly, denominator "
                               "is every scheduled test. Report false alarms per control separately. "
                               "All 39 reference signatures required before any test plant generation."))


def check_freeze():
    doc = read(FREEZE)
    if doc["sources"] != sources():
        raise RuntimeError("frozen source changed")
    return doc


def design_rows(doc):
    path = DEST/"design.json"
    if digest(path) != doc["design_sha"]:
        raise ValueError("schedule differs from freeze")
    return read(path)["records"]


def simulate(stage, workers):
    from cli import forensic_stress as plant
    from cli.fault_site_trial import generate_one
    doc = check_freeze()
    if stage == "test":
        atlas = read(DEST/"atlas.json")
        if atlas["freeze"] != digest(FREEZE) or atlas["reference"] != digest(DEST/"reference.zip"):
            raise RuntimeError("the reference atlas is not sealed")
    simulator = plant.base.Plant(RUNTIME)
    if simulator.runtime_hashes != doc["native"] or simulator.case_hash != doc["case"]:
        raise RuntimeError("native plant differs from frozen plant")
    if any(version(k) != v for k,v in doc["versions"].items()):
        raise RuntimeError("native or numeric package changed")
    folder = WORK/stage
    folder.mkdir(parents=True, exist_ok=False)
    rows = sorted((r for r in design_rows(doc) if r["stage"] == stage), key=lambda r: r["id"])
    with ProcessPoolExecutor(workers, initializer=plant.init_worker, initargs=(RUNTIME,)) as pool:
        ledger = list(pool.map(generate_one, [(row, folder) for row in rows]))
    with zipfile.ZipFile(DEST/(stage+".zip"), "x") as archive:
        index = []
        for row, rec in zip(rows, ledger, strict=True):
            if rec["id"] != row["id"]:
                raise ValueError("generation mismatch")
            if "failure" in rec:
                index.append(dict(id=rec["id"], failure="generation failed"))
                continue
            name = rec["id"]+".npy"
            path = folder/name
            if digest(path) != rec["sha"]:
                raise ValueError("array integrity error")
            index.append(dict(id=rec["id"], sha=rec["sha"]))
            add_entry(archive,"pmu/"+name,path.read_bytes())
        add_entry(archive,"index.json",json.dumps(index, allow_nan=False).encode())
    audit = DEST/(stage+"_native.json")
    write(audit, dict(records=ledger))
    write(DEST/(stage+"_generation.json"), dict(archive=digest(DEST/(stage+".zip")),
          freeze=digest(FREEZE), atlas=digest(DEST/"atlas.json") if stage=="test" else None,
          native_audit=digest(audit), count=len(ledger)))


def observed(archive):
    for item in json.loads(archive.read("index.json")):
        if "failure" in item:
            yield item["id"], None
        else:
            raw = archive.read("pmu/"+item["id"]+".npy")
            if hashlib.sha256(raw).hexdigest() != item["sha"]:
                raise ValueError("observation differs from receipt")
            yield item["id"], np.load(io.BytesIO(raw),allow_pickle=False)


def blind_switch():
    if NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("plant present at reader initialization")
    sys.meta_path.insert(0,NoPlant())
    return SwitchLocation(Grid(CASE))


def fit():
    doc = check_freeze()
    switch = blind_switch()
    label_file = DEST/"reference_labels.json"
    if digest(label_file)!=doc["reference_labels"]:
        raise RuntimeError("reference labels differ from freeze")
    labels = read(label_file)
    sites = {}
    with zipfile.ZipFile(DEST/"reference.zip") as archive:
        for rid, observation in observed(archive):
            if observation is None:
                raise RuntimeError("missing required labelled reference "+rid)
            boundary = switch.read(observation)
            signature = phase_features(observation, boundary["start"])
            sites[labels[rid]] = dict(id=rid, start=boundary["start"], detected=boundary["detected"],
                                     active=signature[0].tolist(), recovery=signature[1].tolist())
    if sorted(sites) != list(range(1,40)):
        raise ValueError("incomplete reference atlas")
    write(DEST/"atlas.json",dict(freeze=digest(FREEZE), reference=digest(DEST/"reference.zip"), sites=sites))


def predict():
    switch = blind_switch()
    atlas_file = DEST/"atlas.json"
    atlas = read(atlas_file)
    if atlas["freeze"] != digest(FREEZE) or read(FREEZE)["sources"] != sources():
        raise RuntimeError("freeze or atlas mismatch")
    test = DEST/"test.zip"
    receipt = read(DEST/"test_generation.json")
    if receipt["archive"] != digest(test) or receipt["atlas"] != digest(atlas_file):
        raise RuntimeError("test and atlas do not share a seal")
    matrices = [np.array([atlas["sites"][str(b)][phase] for b in range(1,40)])
                for phase in ("active","recovery")]
    decisions = []
    with zipfile.ZipFile(test) as archive:
        for rid, observation in observed(archive):
            row = dict(id=rid)
            decisions.append(row)
            if observation is None:
                row["failure"] = "generation failed"
                continue
            s = switch.read(observation)
            row.update({k:s[k] for k in ("detected","reason","start","end","joint") if k in s})
            if not s["detected"]:
                continue
            try:
                features = phase_features(observation, s["start"])
            except ValueError as exc:
                row["failure"] = str(exc)
                continue
            scores = [np.mean((mat-feat)**2,axis=1) for mat,feat in zip(matrices,features,strict=True)]
            for phase, score in zip(("active","recovery","atlas"), (*scores, scores[0]+scores[1]), strict=True):
                idx = np.argsort(score,kind="stable")
                row[phase] = dict(bus=int(idx[0])+1, runner_up=int(idx[1])+1,
                                  gap=float(score[idx[1]]-score[idx[0]]))
    write(DEST/"predictions.json", dict(freeze=digest(FREEZE), test=digest(test),
          atlas=digest(atlas_file), records=decisions))


def grade():
    doc = check_freeze()
    predictions = read(DEST/"predictions.json")
    if predictions["test"] != digest(DEST/"test.zip") or predictions["atlas"] != digest(DEST/"atlas.json"):
        raise ValueError("prediction seal mismatch")
    truth = {r["id"]:r for r in design_rows(doc) if r["stage"]=="test"}
    if len(predictions["records"])!=len(truth) or {r["id"] for r in predictions["records"]}!=set(truth):
        raise ValueError("duplicate or omitted predictions")
    rows = [dict(pred, **{k:truth[pred["id"]][k] for k in ("block","context","bus","fault_order")})
            for pred in predictions["records"]]
    totals = {}
    for context in ("isolated","bus8"):
        arm = [r for r in rows if r["context"]==context]
        faults = [r for r in arm if r["bus"]]
        totals[context] = dict(events=len(faults),detected=sum(bool(r.get("detected")) for r in faults),
            electrical_exact=sum(r.get("joint")==r["bus"] for r in faults),
            **{p+"_exact":sum(r.get(p,{}).get("bus")==r["bus"] for r in faults)
               for p in ("active","recovery","atlas")},
            controls=len(arm)-len(faults),false_alarms=sum(bool(r.get("detected")) for r in arm if not r["bus"]),
            failures=sum("failure" in r for r in arm))
    write(DEST/"results.json",dict(predictions=digest(DEST/"predictions.json"), totals=totals, records=rows))
    print(json.dumps(totals,indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage",choices=("freeze","reference","fit","test","predict","grade"))
    p.add_argument("--workers",type=int,default=7)
    args=p.parse_args()
    if args.workers<1:
        p.error("--workers must be positive")
    if args.stage in ("test","reference"):
        simulate(args.stage,args.workers)
    else:
        {"freeze":freeze,"fit":fit,"predict":predict,"grade":grade}[args.stage]()
