"""Fit once, seal pretest geometries, seal anonymous readings, then grade and audit."""
import argparse
from collections import Counter
import json
from pathlib import Path
import os
import sys

for key in ("OMP_NUM_THREADS","OPENBLAS_NUM_THREADS","MKL_NUM_THREADS"):
    os.environ[key] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cli import minimax_plant as study
from cli import iekf_trial as base
from cli.iekf_read import NoPlant
from cli.minimax_read import blind
from models import minimax_sites as mm
from models.iekf_grid import Grid
import numpy as np

FILES = ["cli/minimax_read.py","cli/minimax_study.py","models/minimax_sites.py","tests/test_minimax_sites.py"]
METHOD = study.DEST/"method.json"
SCORES = study.DEST/"predictions.json"


def manifest(doc,stage):
    m = base.read(study.RUN/stage/"manifest.json")
    expected = {r["id"] for r in doc["rows"] if (r["split"]=="test")== (stage=="test")}
    rows = {r["id"]:r for r in m["records"]}
    if (m["design"]!=base.digest(study.DESIGN) or set(rows)!=expected or len(rows)!=len(m["records"]) or
        stage=="test" and m["lock"]!=base.digest(study.LOCK)):
        raise ValueError("unbound or incomplete observations")
    return rows


def load(stage, record, kind):
    path = study.RUN/stage/kind/(record["id"]+".npy")
    if base.digest(path)!=record["hashes"][kind]:
        raise ValueError("modified "+kind+" data for "+record["id"])
    return np.load(path,allow_pickle=False)


def fit(doc):
    method = base.read(METHOD)
    if method!=dict(design=base.digest(study.DESIGN),sources=study.sources(FILES)):
        raise ValueError("minimax implementation changed after preregistration")
    from importlib.metadata import version
    if any(version(k)!=doc["versions"][k] for k in ("scipy","numpy","cvxpy","clarabel")):
        raise ValueError("numerical stack differs from protocol")
    records = manifest(doc,"development")
    grid = Grid(study.previous.GRID)
    nominal = {(c,b):mm.trajectory(grid,b,c) for c in study.CONTEXTS for b in study.BUSES}
    project = mm.projection([s for s,_ in nominal.values()])
    examples = {cell:[] for cell in nominal}
    noise = []
    for row in doc["rows"]:
        if row["split"]=="test":
            continue
        record = records[row["id"]]
        if "failure" in record:
            raise RuntimeError(f"missing calibration record {row['id']}: {record['failure']}")
        clean = load("development",record,"clean")
        if row["split"]=="noise":
            noisy = load("development",record,"pmu")
            for t in range(85,660,80):
                noise.append(mm.observed(noisy,t)[1]-mm.observed(clean,t)[1])
        else:
            examples[row["context"],row["bus"]].append(mm.observed(clean,row["time"]+1)[1])
    transform = mm.whiten(project,noise)
    contexts = {}
    for c in study.CONTEXTS:
        sites = {}
        for b in study.BUSES:
            s,B = nominal[c,b]
            sites[str(b)] = mm.ellipsoid(transform@s,transform@B,np.asarray(examples[c,b])@transform.T)
        pairs = {}
        for i,j in doc["pairs"]:
            pair = mm.separator(mm.Body.from_record(sites[str(i)]),mm.Body.from_record(sites[str(j)]))
            pairs[f"{i}-{j}"] = pair
        contexts[c] = dict(sites=sites,pairs=pairs)
    files = {name:base.digest(study.DEST/name) for name in ("method.json","development_clean.zip","development_pmu.zip")}
    lock = dict(design=base.digest(study.DESIGN),sources={**doc["sources"],**method["sources"]},files=files,
                transform=transform.tolist(),contexts=contexts,threshold=mm.TARGET_DISTANCE,
                quiet_windows=len(noise),nominal_radius_coverage=.95,conditional_risk_limit=.05)
    base.write(study.LOCK,lock)


def predict(doc,lock):
    records = manifest(doc,"test")
    meta = {r["id"]:r["context"] for r in doc["rows"] if r["split"]=="test"}
    scores = {}
    for i in sorted(records):
        if "failure" in records[i]:
            scores[i] = dict(failure=records[i]["failure"])
        else:
            scores[i] = blind(lock,load("test",records[i],"pmu"),meta[i],doc["pairs"])
    base.write(SCORES,dict(lock=base.digest(study.LOCK),observations=base.digest(study.DEST/"test_pmu.zip"),records=scores))


def grade_call(call,b):
    sites = call["sites"]
    return dict(covered=int(b in sites),single_correct=int(sites==[b]),
                single_wrong=int(len(sites)==1 and sites!=[b]),multiple=int(len(sites)>1),
                forced_correct=int(call.get("forced")==b),
                nominal_correct=int(call.get("baseline",{}).get("center")==b),
                centroid_correct=int(call.get("baseline",{}).get("centroid")==b))


def grade(doc,lock):
    scores = base.read(SCORES)
    if scores["lock"]!=base.digest(study.LOCK) or scores["observations"]!=base.digest(study.DEST/"test_pmu.zip"):
        raise ValueError("unbound predictions")
    records = manifest(doc,"test")
    if set(scores["records"])!=set(records):
        raise ValueError("missing predictions")
    stats,details,physical = {},[],[]
    for r in doc["rows"]:
        if r["split"]!="test":
            continue
        i,b,c = r["id"],r["bus"],r["context"]
        s = scores["records"][i]
        if "failure" not in s:
            _,clean = mm.observed(load("test",records[i],"clean"),r["time"]+1)
            site = lock["contexts"][c]["sites"][str(b)]
            z = np.array(lock["transform"])@clean-site["center"]
            gauge = float(np.linalg.norm(np.linalg.solve(site["axes"],z)))
            physical.append(dict(id=i,bus=b,context=c,block=r["block"],radius_score=gauge,radius=site["radius"],
                                 inside=bool(gauge<=site["radius"]),onset_error=None if s["onset"] is None else s["onset"]-r["time"]))
        calls = {tuple(x["pair"]):x for x in s.get("calls",[])}
        for pair in doc["pairs"]:
            if b not in pair:
                continue
            key = "-".join(map(str,pair))
            group = stats.setdefault((c,key),Counter())
            group["n"]+=1
            counts = grade_call(calls[tuple(pair)],b) if tuple(pair) in calls else dict(failure=1)
            group.update(counts)
            details.append(dict(id=i,bus=b,context=c,block=r["block"],pair=key,**counts))
    summary = [dict(context=c,pair=p,forecast=lock["contexts"][c]["pairs"][p]["action"],**v)
               for (c,p),v in sorted(stats.items())]
    base.write(study.DEST/"results.json",dict(design=base.digest(study.DESIGN),lock=base.digest(study.LOCK),
               predictions=base.digest(SCORES),audit_archive=base.digest(study.DEST/"test_clean.zip"),
               records=physical,contrasts=details,summary=summary))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage",choices=["freeze-method","fit","predict","grade"])
    args = p.parse_args()
    doc = base.read(study.DESIGN)
    if study.sources(doc["sources"])!=doc["sources"]:
        raise ValueError("source differs from study design")
    if NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("plant module in inference process")
    sys.meta_path.insert(0,NoPlant())
    if args.stage=="freeze-method":
        base.write(METHOD,dict(design=base.digest(study.DESIGN),sources=study.sources(FILES)))
    elif args.stage=="fit":
        fit(doc)
    else:
        lock=study.verify_lock()
        if args.stage=="predict":
            predict(doc,lock)
        else:
            grade(doc,lock)


if __name__=="__main__":
    main()
