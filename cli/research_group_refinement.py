"""Offline shunt localization using a voltage-jump group and a within-group physical replay."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import zipfile

for name in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ[name] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.special import logsumexp

from cli.iekf_read import NoPlant
from cli.iekf_trial import digest, read, write
from models.forensic_sweep import FullRecord, inputs
from models.iekf_grid import DURATION, Grid
from models.research_corotating_grid import CorotatingGrid
from models.research_switch_location import SwitchLocation


PACKAGE = ROOT / "reproducibility/recovery_research_20261210"
RUN = ROOT / "output/recovery_research_20261210/refinement"
LOCK = PACKAGE / "refinement_lock.json"
GRID = ROOT / "reproducibility/iekf/grid.json"
SOURCES = ("cli/research_group_refinement.py", "models/research_switch_location.py",
           "models/research_corotating_grid.py", "models/forensic_sweep.py",
           "models/iekf_grid.py", "models/iekf_reader.py", "models/forensic_onset.py",
           "cli/iekf_read.py", "cli/iekf_trial.py")
_switch = _model = _archive = None
_groups = {}


def lock_contents():
    return dict(source_sha256_lf={name: hashlib.sha256(
                    (ROOT/name).read_bytes().replace(b"\r\n", b"\n")).hexdigest() for name in SOURCES},
                model_case=digest(GRID), cohort_design=digest(PACKAGE/"design.json"),
                primary_freeze=digest(PACKAGE/"freeze.json"),
                secondary_protocol_sha256_lf=hashlib.sha256(
                    (PACKAGE/"refinement_protocol.md").read_bytes().replace(b"\r\n", b"\n")).hexdigest())


def verify():
    if read(LOCK) != lock_contents():
        raise ValueError("The refinement cohort, methods, case or protocol changed.")


def initialize(archive_path):
    global _switch, _model, _archive, _groups
    if NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("Unexpected plant module inside the refinement reader.")
    sys.meta_path.insert(0, NoPlant())
    _switch = SwitchLocation(Grid(GRID))
    _model = FullRecord(CorotatingGrid(GRID))
    _archive = zipfile.ZipFile(archive_path)
    projectors = [q @ q.T for q in _switch.bases]
    _groups = {i+1: [j+1 for j, pj in enumerate(projectors)
                      if np.linalg.norm(pi-pj, ord=2) <= 1.e-10]
               for i, pi in enumerate(projectors)}
    if any(_groups[i] != _groups[j] for i in _groups for j in _groups[i]):
        raise ArithmeticError("Numerical projector groups are not equivalence classes.")


def refine(reports):
    static = _switch.read(reports)
    result = {k: static[k] for k in ("detected", "reason", "start", "end", "joint") if k in static}
    if not static["detected"]:
        return dict(result, group=[], map_site=None, region90=[])
    group = _groups[static["joint"]]
    if len(group) == 1:
        return dict(result, group=group, map_site=group[0], region90=group, probabilities=[1.])
    reader = _model.reader
    first, y, mask, sd, scale, _ = inputs(reader, reports)
    start = static["start"] - first
    end = start + DURATION[1]
    if start < 0 or end >= len(y):
        return dict(result, group=group, failure="incomplete model recovery window",
                    map_site=None, region90=[])
    prior = reader.grid.x0, reader.p0
    for k in range(start):
        prior, _ = reader.advance(prior, y[k], mask[k], sd, reader.normal, scale[k])
    likelihoods = []
    for b in group:
        key = (1, b, b)
        active = reader.grid.mode(key)
        state, score = prior, 0.
        for k in range(start, len(y)):
            if k == end:
                x, p = state
                b_clear = _model.clearance[key]
                state = x, p + b_clear @ b_clear.T
            state, inc = reader.advance(state, y[k], mask[k], sd,
                                        active if k < end else reader.normal, scale[k])
            score += inc
        likelihoods.append(score)
    if not np.isfinite(likelihoods).all():
        raise ArithmeticError("Nonfinite predictive log likelihood.")
    logp = np.asarray(likelihoods) - logsumexp(likelihoods)
    probabilities = np.exp(logp)
    order = sorted(range(len(group)), key=lambda i: (-logp[i], group[i]))
    region = []
    mass = 0.
    for i in order:
        region.append(group[i])
        mass += probabilities[i]
        if mass >= .90:
            break
    return dict(result, group=group, map_site=group[order[0]], region90=sorted(region),
                probabilities=probabilities.tolist(), log_likelihood=likelihoods)


def score_record(task):
    record_id, expected = task
    if expected is None:
        return record_id, dict(failure="generation failed", group=[], map_site=None, region90=[])
    raw = _archive.read("pmu/"+record_id+".npy")
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("Anonymous PMU digest mismatch.")
    try:
        result = refine(np.load(io.BytesIO(raw), allow_pickle=False))
    except (ArithmeticError, np.linalg.LinAlgError, ValueError) as exc:
        result = dict(failure=str(exc), group=[], map_site=None, region90=[])
    return record_id, result


def predict():
    verify()
    archive = PACKAGE / "observations.zip"
    receipt = PACKAGE / "reader_inputs.json"
    with zipfile.ZipFile(archive) as z:
        if z.read("reader_inputs.json") != receipt.read_bytes():
            raise ValueError("External and internal anonymous archive manifests differ.")
    # Only the opaque record id and its digest are passed to the workers.
    tasks = sorted((row["id"], row.get("sha")) for row in read(receipt)["records"])
    if len(tasks) != 112 or len({r for r, _ in tasks}) != len(tasks):
        raise ValueError("Expected exactly 112 different planned records.")
    RUN.mkdir(parents=True, exist_ok=True)
    ledger = RUN / "refinement_predictions.json"
    seal = RUN / "refinement_receipt.json"
    if ledger.exists() or seal.exists():
        raise FileExistsError("Refinement predictions have already been written.")
    with ProcessPoolExecutor(4, initializer=initialize, initargs=(archive,)) as pool:
        rows = dict(pool.map(score_record, tasks))
    write(ledger, rows)
    write(seal, dict(protocol_lock=digest(LOCK), observations=digest(archive),
                     public_manifest=digest(receipt), predictions=digest(ledger), records=len(rows)))


def summarize():
    verify()
    ledger = RUN / "refinement_predictions.json"
    seal = read(RUN/"refinement_receipt.json")
    if (seal["predictions"] != digest(ledger) or seal["protocol_lock"] != digest(LOCK)
            or seal["observations"] != digest(PACKAGE/"observations.zip")
            or seal["public_manifest"] != digest(PACKAGE/"reader_inputs.json")):
        raise ValueError("Refinement seal mismatch before outcome assessment.")
    predictions = read(ledger)
    rows = read(PACKAGE/"design.json")["records"]
    if set(predictions) != {r["id"] for r in rows}:
        raise ValueError("Design and sealed predictions differ.")
    def metrics(records):
        score = {s: 0 for s in ("n", "detected", "failed", "empty", "in_group", "group_multiple",
                                "covered_multiple_group", "map_correct_within_multiple",
                                "map_correct", "region_covers", "singletons", "wrong_singletons",
                                "ambiguous_regions")}
        for r in records:
            s = predictions[r["id"]]
            bus = r["bus"]
            group, region = s["group"], s["region90"]
            score["n"] += 1
            score["detected"] += bool(s.get("detected"))
            score["failed"] += "failure" in s
            score["empty"] += len(region) == 0
            score["in_group"] += bus in group
            score["group_multiple"] += len(group) > 1
            score["covered_multiple_group"] += len(group) > 1 and bus in group
            score["map_correct_within_multiple"] += len(group) > 1 and s["map_site"] == bus
            score["map_correct"] += s["map_site"] == bus
            score["region_covers"] += bus in region
            score["singletons"] += len(region) == 1
            score["wrong_singletons"] += len(region) == 1 and bus not in region
            score["ambiguous_regions"] += len(region) > 1
        return score
    result = dict(faults=metrics([r for r in rows if r["bus"]]), controls=metrics([r for r in rows if not r["bus"]]),
                  by_site={b: metrics([r for r in rows if r["bus"] == b]) for b in sorted({r["bus"] for r in rows})},
                  by_context={c: metrics([r for r in rows if r["bus"] and r["context"] == c])
                              for c in sorted({r["context"] for r in rows})},
                  receipt=digest(RUN/"refinement_receipt.json"))
    write(RUN/"refinement_results.json", result)
    print(json.dumps(result))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("freeze", "predict", "summarize"))
    stage = parser.parse_args().stage
    if stage == "freeze":
        write(LOCK, lock_contents())
    elif stage == "predict":
        predict()
    else:
        summarize()


if __name__ == "__main__":
    main()
