"""Seal and independently score the P07 two-boundary and recovery comparisons."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import zipfile

for variable in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ[variable] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from cli.iekf_trial import digest, read, write
from cli.iekf_read import NoPlant
from models.iekf_grid import Grid
from models.research_switch_location import SwitchLocation

DEST = ROOT / "reproducibility/recovery_research_20261210"
CASE = ROOT / "reproducibility/iekf/grid.json"
FILES = ("cli/research_recovery_read.py", "cli/research_pair_offset.py",
         "cli/research_recovery_plant.py", "models/research_corotating_grid.py",
         "models/research_switch_location.py", "models/iekf_reader.py",
         "models/iekf_grid.py", "models/forensic_sweep.py", "cli/fault_pair_read.py",
         "models/fault_site_certificate.py", "reproducibility/iekf/grid.json",
         "reproducibility/recovery_research_20261210/protocol.md")


def sources():
    return {name: hashlib.sha256((ROOT / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            for name in FILES}


def freeze():
    design = read(DEST / "design.json")
    pair_ids = sorted(r["id"] for r in design["records"] if r["bus"] in (23, 35))
    if len(pair_ids) != 32 or len(design["records"]) != 112:
        raise ValueError("incomplete design")
    from cli.research_pair_offset import THRESHOLD
    write(DEST / "freeze.json", dict(design_sha256=digest(DEST / "design.json"),
          sources=sources(), pair_ids=pair_ids, pair_threshold=THRESHOLD))


def init_worker():
    global switch, rotated, centroids, archive
    if NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("plant imported before inference")
    sys.meta_path.insert(0, NoPlant())
    from cli import research_pair_offset
    from models.forensic_sweep import FullRecord
    from models.research_corotating_grid import CorotatingGrid
    research_pair_offset.init_reader()
    switch = SwitchLocation(Grid(CASE))
    rotated = FullRecord(CorotatingGrid(CASE))
    centroids = read(research_pair_offset.trial.LOCK)["centroids"]
    archive = zipfile.ZipFile(DEST / "observations.zip")


def predict_one(task):
    row, in_pair = task
    rid = row["id"]
    if "failure" in row:
        return dict(id=rid, failure=row["failure"])
    from cli.fault_pair_read import pair_read
    from cli.research_pair_offset import predict
    raw = archive.read(f"pmu/{rid}.npy")
    if hashlib.sha256(raw).hexdigest() != row["sha"]:
        raise ValueError("archive digest mismatch for " + rid)
    reports = np.load(io.BytesIO(raw), allow_pickle=False)
    out = dict(id=rid, switch=switch.read(reports))
    if in_pair:
        out["legacy"] = predict(reports, row["prior_start"])
        out["rotated"] = pair_read(rotated, reports, centroids, row["prior_start"])
    return out


def predict_all(workers):
    lock = read(DEST / "freeze.json")
    if lock["sources"] != sources():
        raise ValueError("reader or protocol changed after freeze")
    archive_path = DEST / "observations.zip"
    with zipfile.ZipFile(archive_path) as z:
        inputs = json.loads(z.read("reader_inputs.json"))["records"]
    ids = {x["id"] for x in inputs}
    pair_ids = set(lock["pair_ids"])
    if len(inputs) != 112 or len(ids) != 112 or not pair_ids <= ids:
        raise ValueError("anonymous study manifest incomplete")
    jobs = [(r, r["id"] in pair_ids) for r in sorted(inputs, key=lambda x: x["id"])]
    with ProcessPoolExecutor(workers, initializer=init_worker) as pool:
        rows = list(pool.map(predict_one, jobs))
    write(DEST / "predictions.json", dict(freeze=digest(DEST / "freeze.json"),
          observations=digest(archive_path), rows=rows))


def grade():
    lock = read(DEST / "freeze.json")
    pred = read(DEST / "predictions.json")
    if (pred["freeze"] != digest(DEST / "freeze.json") or
        pred["observations"] != digest(DEST / "observations.zip") or
        lock["design_sha256"] != digest(DEST / "design.json")):
        raise ValueError("grading inputs differ from the two seals")
    design = {r["id"]: r for r in read(DEST / "design.json")["records"]}
    if len(pred["rows"]) != len(design) or {p["id"] for p in pred["rows"]} != set(design):
        raise ValueError("missing or duplicate prediction")
    result = []
    for p in pred["rows"]:
        r = design[p["id"]]
        row = {key: r[key] for key in ("id", "block", "context", "bus")}
        if "failure" in p:
            result.append(dict(row, failure=p["failure"]))
            continue
        s, truth = p["switch"], r["bus"]
        row.update(detected=s["detected"], joint=s.get("joint"), on=s.get("on"),
                   off=s.get("off"), sites=s.get("sites", []))
        if truth and s["detected"]:
            row["onset_error"] = s["start"] - r["time"]
            row["clearance_error"] = s["end"] - (r["time"] + 15)
        if "legacy" in p:
            a, b = p["legacy"], p["rotated"]
            row.update(zero=a["winner_zero"], offset=a["winner_offset"],
                       corotating=None if "full" not in b or b["full"] == 0 else (35 if b["full"] > 0 else 23),
                       switch_pair=s.get("pair"), witness=a.get("witness"), agreement=a["sites"],
                       legacy_after=a.get("after"), rotated_after=b.get("after"))
        result.append(row)
    write(DEST / "results.json", dict(predictions=digest(DEST / "predictions.json"), records=result))


if __name__ == "__main__":
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("stage", choices=["freeze", "predict", "grade"])
    arg.add_argument("--workers", type=int, default=6)
    options = arg.parse_args()
    if options.stage == "freeze":
        freeze()
    elif options.stage == "predict":
        predict_all(options.workers)
    else:
        grade()
