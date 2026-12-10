"""Prospective two-block transfer check of the co-rotating network across seven classes."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from importlib.metadata import version
import io
import json
import os
from pathlib import Path
import sys
import zipfile

for var in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ[var] = "1"

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from cli import iekf_trial as base

DEST = ROOT / "reproducibility" / "recovery_seven_transfer_20261210"
RUN = ROOT / "output" / "recovery_seven_transfer_20261210"
DESIGN = DEST / "design.json"
INDEX = DEST / "observations.json"
ZIP = DEST / "observations.zip"
SEAL = DEST / "predictions.json"
GRID = ROOT / "reproducibility" / "iekf" / "grid.json"
SOURCES = ("cli/research_seven_transfer.py", "models/research_corotating_grid.py",
           "models/iekf_grid.py", "models/iekf_reader.py", "models/forensic_onset.py",
           "cli/iekf_read.py", "cli/iekf_trial.py", "cli/forensic_stress.py",
           "cli/forensic_topology.py", "cli/forensic_andes.py", "reproducibility/iekf/grid.json")
SEED = 1_365_902_187


def fingerprints():
    return {name: sha256((ROOT / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            for name in SOURCES}


def plan():
    from cli import forensic_stress as native
    plant = native.base.Plant(base.RUNTIME)
    rng = np.random.default_rng(SEED)
    design = []
    for block, bus in enumerate((23, 35)):
        first = int(rng.integers(155, 200))
        second = int(rng.integers(380, 436))
        nuisance = tuple(rng.uniform(-0.005, 0.005, 2))
        schedule = (
            ("load_fault", ((first, 4, "BUS8", .10), (second, 1, f"BUS{bus}", 1.)), ()),
            ("line_torque", ((first, 2, "LINE16-17", 1.), (second, 3, "BUS35", .105)), ()),
            ("gap_bias", (), ((first, 5, 10, 34, 1.), (second, 7, 29, 36, 1.))),
            ("mixed", ((first+42, 3, "BUS38", .11),), ((first+45, 5, 19, 33, 1.),)),
            ("quiet", (), ()),
        )
        native_seed = int(rng.integers(300_000_000, 850_000_000))
        for family, electrical, sensors in schedule:
            opaque = rng.bytes(12).hex()
            parent = native.nominal_parent(plant, (opaque, nuisance, electrical, sensors), native_seed)
            design.append({"id": opaque, "block": block, "family": family, "parent": parent,
                           "inertia": (1., 1.2)[block], "noise_rms": .001})
    return {"rng_seed": SEED, "sources_lf_sha256": fingerprints(), "native_runtime": plant.runtime_hashes,
            "case_sha256": plant.case_hash, "versions": {k: version(k) for k in ("andes", "numpy", "scipy")},
            "purpose": "Secondary transfer check. Ten new 720-report ANDES records, 8 PMUs at 30 Hz. "
                       "Two independent seed blocks; within each block five scenarios share noise, "
                       "nuisance and clocks. Seven registered episode classes and fourteen total events.",
            "readers": "Reader(Grid).infer versus Reader(CorotatingGrid).infer. Same frozen unknown-onset "
                       "screen, full catalogue, IEKF, gap pairing and MAP call. Anonymous PMU only.",
            "grading": "Timestamp-first one-to-one matching, tolerance 8 reports, then class and asset. "
                       "Mixed must match both generator and PMU. Report extras, count equality, errors on "
                       "BUS8, quiet alarms, by-class and per-block counts. Failures retain truth denominators "
                       "and cannot earn correct count. No thresholds or model changes after generation.",
            "cases": design}


def verify():
    design = base.read(DESIGN)
    if fingerprints() != design["sources_lf_sha256"]:
        raise ValueError("source differs from frozen design")
    return design


def generate_one(row):
    from cli import forensic_stress as native
    from cli.forensic_topology import simulator
    try:
        parent = row["parent"]
        raw, audit = native.generate_native(parent, row["inertia"])
        configuration = base.read(simulator.runtime / "data/andes_reference/stochastic_model.json")
        centers = np.asarray(configuration["families"]["current_magnitude"]["normalization_center"])
        noisy, rms = native.add_error(raw, row["noise_rms"], parent["added_noise_seed"], centers)
        reports = native.overlay(noisy, parent["overlays"])
        reports[:native.START] = 0.
        file = RUN / (row["id"] + ".npy")
        np.save(file, reports, allow_pickle=False)
        return {"id": row["id"], "sha256": base.digest(file), "case_sha256": audit["case_sha256"],
                "added_voltage_rms": rms}
    except Exception as error:
        return {"id": row["id"], "failure": repr(error)}


def generate(design, workers):
    from cli import forensic_stress as native
    if design != json.loads(json.dumps(plan())):
        raise ValueError("runtime, generation plan or source differs from freeze")
    RUN.mkdir(parents=True, exist_ok=False)
    with ProcessPoolExecutor(workers, initializer=native.init_worker, initargs=(base.RUNTIME,)) as pool:
        ledger = sorted(pool.map(generate_one, design["cases"]), key=lambda row: row["id"])
    with zipfile.ZipFile(ZIP, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for row in ledger:
            if "failure" not in row:
                name = row["id"] + ".npy"
                archive.write(RUN / name, arcname=name)
    base.write(INDEX, {"design": base.digest(DESIGN), "archive": base.digest(ZIP), "records": ledger})


def init_reader():
    from cli.iekf_read import NoPlant
    if NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("native plant leaked into inference worker")
    sys.meta_path.insert(0, NoPlant())
    from models.iekf_grid import Grid
    from models.iekf_reader import Reader
    from models.research_corotating_grid import CorotatingGrid
    global readers
    readers = {"fixed": Reader(Grid(GRID)), "corotating": Reader(CorotatingGrid(GRID))}


def predict_one(row):
    if "failure" in row:
        return {"id": row["id"], "arms": {key: {"failure": row["failure"]} for key in readers}}
    with zipfile.ZipFile(ZIP) as archive:
        raw = archive.read(row["id"] + ".npy")
    if sha256(raw).hexdigest() != row["sha256"]:
        raise ValueError("anonymous input differs from observation ledger")
    y = np.load(io.BytesIO(raw), allow_pickle=False)
    arms = {}
    for name, reader in readers.items():
        try:
            result, _ = reader.infer(y)
            arms[name] = {"calls": result["calls"]}
        except Exception as error:
            arms[name] = {"failure": repr(error)}
    return {"id": row["id"], "arms": arms}


def predict(workers):
    manifest = base.read(INDEX)
    if manifest["design"] != base.digest(DESIGN) or manifest["archive"] != base.digest(ZIP):
        raise ValueError("observation ledger differs")
    with ProcessPoolExecutor(workers, initializer=init_reader) as pool:
        predictions = list(pool.map(predict_one, manifest["records"]))
    base.write(SEAL, {"design": base.digest(DESIGN), "inputs": base.digest(INDEX),
                      "archive": base.digest(ZIP), "records": predictions})


def grade(design):
    sealed = base.read(SEAL)
    if (sealed["design"], sealed["inputs"], sealed["archive"]) != tuple(map(base.digest, (DESIGN, INDEX, ZIP))):
        raise ValueError("seal no longer matches registered objects")
    expected = {c["id"]: c for c in design["cases"]}
    if sorted(expected) != sorted(r["id"] for r in sealed["records"]):
        raise ValueError("incomplete predictions")
    rows, totals, families = [], {}, {}
    for record in sealed["records"]:
        case = expected[record["id"]]
        for arm, output in record["arms"].items():
            calls = output.get("calls", [])
            events, extra = base.score(case["parent"]["truth"], calls)
            counts = dict(records=1, events=len(events), calls=len(calls), detected=0, correct_class=0,
                          exact=0, extras=len(extra), count_correct=int("failure" not in output and
                                                                        len(calls) == len(events)),
                          quiet_with_alarm=int(not events and bool(calls)),
                          false_bus8=sum(c["code"] == 4 and c["i"] == 8 for c in calls),
                          true_bus8=0, failures=int("failure" in output))
            for event in events:
                hit = bool(event["call"])
                right = event["call"].get("code") == event["code"]
                exact = bool(event["exact"])
                for key, value in (("events", 1), ("detected", hit), ("correct_class", right), ("exact", exact)):
                    fam = families.setdefault(arm, {}).setdefault(event["code"], {})
                    fam[key] = fam.get(key, 0) + int(value)
                    if key != "events":
                        counts[key] += int(value)
                if exact and event["code"] == 4 and event["i"] == 8:
                    counts["true_bus8"] += 1
                    counts["false_bus8"] -= 1
            for group in ("all", f"block_{case['block']}"):
                total = totals.setdefault(arm, {}).setdefault(group, {})
                for key, value in counts.items():
                    total[key] = total.get(key, 0) + value
            rows.append({"record": record["id"], "block": case["block"], "family": case["family"],
                         "reader": arm, "counts": counts, "events": events, "unmatched_calls": extra,
                         "failure": output.get("failure")})
    base.write(DEST / "results.json", {"predictions": base.digest(SEAL), "by_reader": totals,
                                     "by_class": families, "rows": rows})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("freeze", "generate", "predict", "grade"))
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    if args.stage == "freeze":
        DEST.mkdir(parents=True, exist_ok=True)
        base.write(DESIGN, plan())
        return
    design = verify()
    if args.stage == "generate":
        generate(design, args.workers)
    elif args.stage == "predict":
        predict(args.workers)
    else:
        grade(design)


if __name__ == "__main__":
    main()
