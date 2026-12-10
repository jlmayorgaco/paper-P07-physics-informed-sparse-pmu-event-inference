"""Design and generate the paired December 10 ANDES recovery records."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import sys
import zipfile

for name in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ[name] = "1"

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import iekf_trial as base
from cli.fault_site_trial import generate_one

DEST = ROOT / "reproducibility/recovery_research_20261210"
RUN = ROOT / "output/recovery_research_20261210"
BUSES = (0, 12, 14, 16, 23, 33, 35)
SEED = 202612104


def protocol():
    from cli import forensic_stress as plant

    native = plant.base.Plant(base.RUNTIME)
    rng = np.random.default_rng(SEED)
    rows = []
    for block in range(8):
        clock = int(rng.integers(340, 421))
        prior_order = clock - 150
        dose = float(rng.uniform(.08, .12))
        nuisance = rng.uniform(-.006, .006, 2).tolist()
        native_seed = int(rng.integers(1_300_000, 90_000_000))
        for context in ("isolated", "bus8"):
            for bus in BUSES:
                record_id = rng.bytes(12).hex()
                events = []
                if context == "bus8":
                    events.append((prior_order, 4, "BUS8", dose))
                if bus:
                    events.append((clock, 1, f"BUS{bus}", 1.0))
                parent = plant.nominal_parent(native, (record_id, nuisance, events, ()), native_seed)
                rows.append(dict(id=record_id, block=block, bus=bus, context=context,
                                 time=clock if bus else None, reference_time=clock,
                                 prior_order=prior_order if context == "bus8" else None,
                                 prior_start=prior_order+1 if context == "bus8" else None,
                                 inertia=(1.0, 1.2)[block % 2], rho=(0.0, .001)[(block // 2) % 2],
                                 parent=parent))
    sources = ("cli/research_recovery_plant.py", "cli/fault_site_trial.py", "cli/iekf_trial.py",
               "cli/forensic_andes.py", "cli/forensic_topology.py", "cli/forensic_stress.py")
    return dict(seed=SEED, pmus=list(plant.base.PMUS), rate_hz=30, report_count=plant.base.REPORTS,
                case_sha256=native.case_hash, native=native.runtime_hashes, records=rows,
                versions={k: version(k) for k in ("numpy", "scipy", "andes")},
                source_sha256_lf={s: hashlib.sha256((ROOT/s).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
                                  for s in sources},
                replication="Eight independent blocks. Within each, six shunt faults and a no-fault "
                            "control, each isolated and following a BUS8 load pulse. Shared nuisance, "
                            "seed, clock and electrical parameters across fourteen records.",
                clocks="Zero-based absolute report index; time is the ANDES fault command, null "
                       "for controls. reference_time is the paired nominal command. prior_order is "
                       "the BUS8 command, and prior_start is its first affected PMU report (command+1). "
                       "The fixed lag makes the BUS8 comparison conditional on timing information.")


def add_entry(archive, name, data):
    info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
    info.create_system = 3
    info.external_attr = 0o100644 << 16
    archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=4)


def generate(workers):
    from cli import forensic_stress as plant

    design = DEST / "design.json"
    freeze = DEST / "freeze.json"
    lock = base.read(freeze)
    if lock["design_sha256"] != base.digest(design):
        raise ValueError("design digest differs from the reader freeze")
    doc = base.read(design)
    if doc != json.loads(json.dumps(protocol())):
        raise ValueError("plant code, dependencies, or design changed after freeze")
    target = DEST / "observations.zip"
    manifest = DEST / "reader_inputs.json"
    ledger = DEST / "generation.json"
    if any(p.exists() for p in (target, manifest, ledger)):
        raise FileExistsError("this generation already has published artifacts")
    folder = RUN / "pmu"
    folder.mkdir(parents=True, exist_ok=False)
    scheduled = sorted(doc["records"], key=lambda item: item["id"])
    if len({s["id"] for s in scheduled}) != len(scheduled):
        raise ValueError("duplicate record identifier")
    with ProcessPoolExecutor(workers, initializer=plant.init_worker, initargs=(base.RUNTIME,)) as pool:
        generated = list(pool.map(generate_one, [(row, folder) for row in scheduled]))
    public = []
    for row, result in zip(scheduled, generated, strict=True):
        if row["id"] != result["id"]:
            raise RuntimeError("worker returned an unexpected identifier")
        entry = dict(id=row["id"], prior_start=row["prior_start"])
        if "failure" in result:
            entry["failure"] = "generation_failed"
        else:
            file = folder / (row["id"] + ".npy")
            if base.digest(file) != result["sha"]:
                raise RuntimeError("PMU digest changed before sealing")
            entry["sha"] = result["sha"]
        public.append(entry)
    index = dict(records=public)
    base.write(manifest, index)
    with zipfile.ZipFile(target, mode="x") as archive:
        add_entry(archive, "reader_inputs.json", manifest.read_bytes())
        for row in public:
            if "sha" in row:
                name = row["id"] + ".npy"
                add_entry(archive, "pmu/" + name, (folder / name).read_bytes())
    base.write(ledger, dict(design_sha256=base.digest(design), freeze_sha256=base.digest(freeze),
                            observations_sha256=base.digest(target), reader_inputs_sha256=base.digest(manifest),
                            records=generated))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("design", "generate"))
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be positive")
    if args.stage == "design":
        DEST.mkdir(parents=True, exist_ok=True)
        base.write(DEST / "design.json", protocol())
    else:
        generate(args.workers)


if __name__ == "__main__":
    main()
