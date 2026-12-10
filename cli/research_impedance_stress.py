"""Frozen fault-impedance challenge of two existing 39-site P07 signature libraries."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch
import zipfile

for key in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ[key] = "1"
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import iekf_trial as base
from cli import research_site_atlas as atlas
from cli.research_atlas_transfer import COEFFICIENTS
from cli.research_recovery_plant import add_entry
from models.fault_site_certificate import phase_features

DEST = ROOT / "reproducibility/recovery_impedance_20261210"
WORK = ROOT / "output/recovery_impedance_20261210"
SOURCES = ("cli/research_impedance_stress.py", "cli/research_site_atlas.py", "cli/research_atlas_transfer.py",
           "cli/research_recovery_plant.py", "cli/forensic_stress.py", "cli/forensic_andes.py",
           "cli/forensic_topology.py", "cli/iekf_trial.py", "cli/iekf_read.py",
           "models/research_switch_location.py", "models/fault_site_certificate.py", "models/iekf_grid.py")
BANKS = (atlas.DEST / "atlas.json", COEFFICIENTS, atlas.DEST / "transfer_fit.json", atlas.CASE)


def sources():
    return {p: sha256((ROOT/p).read_bytes().replace(b"\r\n", b"\n")).hexdigest() for p in SOURCES}


def bank_hashes():
    return {p.name: base.digest(p) for p in BANKS}


def plan():
    from cli import forensic_stress as native
    plant = native.base.Plant(base.RUNTIME)
    seed = 893261075
    rng = np.random.default_rng(seed)
    records = []
    for block, context in enumerate(("isolated", "bus8")):
        clock = int(rng.integers(345, 416))
        dose = float(rng.uniform(.08, .12))
        nuisance = rng.uniform(-.006, .006, 2).tolist()
        noise_seed = int(rng.integers(400_000_000, 820_000_000))
        for bus in (12, 14, 30, 36):
            for scale in (.65, 1.5):
                rid = rng.bytes(12).hex()
                events = [] if block == 0 else [(clock-150, 4, "BUS8", dose)]
                events.append((clock, 1, f"BUS{bus}", 1.))
                parent = native.nominal_parent(plant, (rid, nuisance, events, ()), noise_seed)
                records.append(dict(id=rid, block=block, bus=bus, scale=scale, context=context,
                                    inertia=1.0, rho=.001, parent=parent))
    return dict(seed=seed, records=records, banks=bank_hashes(), sources=sources(),
                case_sha256=plant.case_hash, native_sha256=plant.runtime_hashes,
                versions={k:version(k) for k in ("numpy","scipy","andes")},
                primary="Sixteen files from two independent blocks. In each block, four even buses "
                        "and two fault impedance multiples share noise, inertia, dose, nuisance and clock. "
                        "The trained full atlas and odd-bus-trained graph-and-physics bank score all "
                        "39 sites unchanged. Same threshold detector and scores as original readers. "
                        "Report detection plus top-1 and top-2 recall separately for both methods. "
                        "Every failure counts against the scheduled denominator. No no-fault controls.",
                native_intervention="Replace only the one scheduled Fault device rf=.01,xf=.10 by "
                                    "scale times each; check realized parameters from ANDES Fault after TDS.")


def checked():
    doc = base.read(DEST/"design.json")
    if doc["sources"] != sources() or doc["banks"] != bank_hashes():
        raise ValueError("unbound source or reference library")
    return doc


def simulate_one(row):
    from andes.system import System
    from cli import forensic_stress as native
    from cli.forensic_topology import simulator
    captured = []
    original_add = System.add
    def patched(system, name, param_dict=None, **parameters):
        if name == "Fault" and str(parameters.get("idx", "")).startswith("V2F"):
            if parameters["rf"] != .01 or parameters["xf"] != .10 or parameters["bus"] != row["bus"]:
                raise ValueError("unexpected native fault parameters")
            parameters["rf"] *= row["scale"]
            parameters["xf"] *= row["scale"]
            captured.append((system, parameters["idx"]))
        return original_add(system, name, param_dict, **parameters)
    try:
        with patch.object(System, "add", patched):
            raw, native_audit = native.generate_native(row["parent"], row["inertia"])
        if len(captured) != 1:
            raise ValueError("expected one patched fault")
        system, idx = captured[0]
        realized = {field: float(system.Fault.get(src=field, idx=idx)) for field in ("rf", "xf", "bus")}
        if not np.allclose([realized["rf"], realized["xf"], realized["bus"]],
                           [.01 * row["scale"], .1 * row["scale"], row["bus"]], rtol=1e-12, atol=0.):
            raise ValueError(f"incorrect ANDES fault after TDS: {realized}")
        configuration = base.read(simulator.runtime/"data/andes_reference/stochastic_model.json")
        center = np.asarray(configuration["families"]["current_magnitude"]["normalization_center"])
        y, rms = native.add_error(raw, row["rho"], row["parent"]["added_noise_seed"], center)
        y[:native.START] = 0
        file = WORK/(row["id"]+".npy")
        np.save(file, y, allow_pickle=False)
        return dict(id=row["id"], sha=base.digest(file), altered_faults=len(captured),
                    realized=realized, case_sha256=native_audit["case_sha256"], voltage_noise_rms=rms)
    except Exception as error:
        return dict(id=row["id"], failure=repr(error))


def generate(design, workers):
    from cli import forensic_stress as native
    if json.loads(json.dumps(plan())) != design:
        raise ValueError("plant, scenario or environment changed")
    WORK.mkdir(parents=True, exist_ok=False)
    cases = sorted(design["records"], key=lambda c: c["id"])
    with ProcessPoolExecutor(workers, initializer=native.init_worker, initargs=(base.RUNTIME,)) as pool:
        audit = list(pool.map(simulate_one, cases))
    with zipfile.ZipFile(DEST/"observations.zip", "x") as archive:
        index = []
        for row in audit:
            rid = row["id"]
            if "failure" in row:
                index.append(dict(id=rid, failure="generation failure"))
            else:
                data = (WORK/(rid+".npy")).read_bytes()
                if sha256(data).hexdigest() != row["sha"]:
                    raise ValueError("changed native observation")
                index.append(dict(id=rid, sha=row["sha"]))
                add_entry(archive, "pmu/"+rid+".npy", data)
        add_entry(archive, "index.json", json.dumps(index).encode())
    base.write(DEST/"generation.json", dict(design=base.digest(DEST/"design.json"),
               observations=base.digest(DEST/"observations.zip"), records=audit))


def predict():
    switch = atlas.blind_switch()
    ref = base.read(atlas.DEST/"atlas.json")["sites"]
    full = np.stack([np.r_[ref[str(b)]["active"], ref[str(b)]["recovery"]] for b in range(1,40)])
    with np.load(COEFFICIENTS, allow_pickle=False) as bank:
        hybrid = bank["graph_and_physics"]
    results = []
    with zipfile.ZipFile(DEST/"observations.zip") as archive:
        for rid, report in atlas.observed(archive):
            row = dict(id=rid)
            results.append(row)
            if report is None:
                row["failure"] = "generation failure"
                continue
            try:
                probe = switch.read(report)
                row["detected"] = probe["detected"]
                if not probe["detected"]:
                    continue
                active, recovery = phase_features(report, probe["start"])
                for key, bank in (("atlas39", full), ("hybrid20", hybrid)):
                    left, right = np.split(bank, [len(active)], axis=1)
                    loss = np.mean((active-left)**2,axis=1) + np.mean((recovery-right)**2,axis=1)
                    row[key] = (np.argsort(loss, kind="stable")+1).tolist()
            except (ArithmeticError, ValueError) as error:
                row["failure"] = str(error)
    base.write(DEST/"predictions.json", dict(banks=bank_hashes(), observations=base.digest(DEST/"observations.zip"),
               design=base.digest(DEST/"design.json"), records=results))


def grade(design):
    pred = base.read(DEST/"predictions.json")
    index = {c["id"]: c for c in design["records"]}
    if (pred["banks"] != bank_hashes() or pred["observations"] != base.digest(DEST/"observations.zip")
        or pred["design"] != base.digest(DEST/"design.json") or sorted(index) != sorted(r["id"] for r in pred["records"])):
        raise ValueError("prediction seal mismatch")
    counts, rows = {}, []
    for p in pred["records"]:
        row = index[p["id"]]
        rank = {key: p[key].index(row["bus"])+1 if key in p else None for key in ("atlas39", "hybrid20")}
        rows.append({k:row[k] for k in ("id","bus","context","scale","block")} | {"rank":rank})
        for g in ("all", f"scale_{row['scale']}", f"{row['context']}_{row['scale']}", f"site_{row['bus']}"):
            ct = counts.setdefault(g, dict(records=0, detected=0, failures=0))
            ct["records"] += 1
            ct["detected"] += int(p.get("detected", False))
            ct["failures"] += int("failure" in p)
            for key, r in rank.items():
                for limit in (1,2):
                    field = f"{key}_top{limit}"
                    ct[field] = ct.get(field, 0) + int(r is not None and r <= limit)
    base.write(DEST/"results.json", dict(predictions=base.digest(DEST/"predictions.json"), counts=counts, records=rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("freeze","generate","predict","grade"))
    parser.add_argument("--workers",type=int,default=4)
    args = parser.parse_args()
    if args.stage == "freeze":
        DEST.mkdir(parents=True,exist_ok=True)
        base.write(DEST/"design.json", plan())
    elif args.stage == "generate":
        generate(checked(), args.workers)
    elif args.stage == "predict":
        checked()
        predict()
    else:
        grade(checked())
