"""Create independent development, calibration and paired blind ANDES records."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
from importlib.metadata import version
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import research_seven_transfer as generator
from cli.iekf_trial import RUNTIME, digest, read, write
from cli.research_recovery_plant import add_entry
import numpy as np

DEST = ROOT / "reproducibility/torque_pairs_20261211"
WORK = ROOT / "output/torque_pairs_20261211"
DESIGN = DEST / "design.json"
BUS = (35, 36)
SIZES = {"train": 12, "cal": 19, "test": 16}
SEED = 1185932417


def code_hash(paths):
    return {p: hashlib.sha256((ROOT / p).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            for p in sorted(set(paths))}


def design():
    from cli import forensic_stress as native
    plant = native.base.Plant(RUNTIME)
    rng = np.random.default_rng(SEED)
    rows = []
    for split, count in SIZES.items():
        for block in range(count):
            onset = int(rng.integers(325, 385))
            duration = (24, 30, 36)[block % 3] if split == "train" else int(rng.choice([24, 30, 36]))
            amplitude = float(rng.uniform(.075, .125))
            inertia = float(rng.uniform(.95, 1.22))
            noise = float(rng.uniform(.0005, .0015))
            nuisance = rng.uniform(-.006, .006, 2).tolist()
            parent_seed = int(rng.integers(1, 2**29))
            prior_line = bool(rng.integers(2))
            prior_start = onset - int(rng.integers(145, 186))
            for bus in rng.permutation(BUS).tolist():
                rid = rng.bytes(12).hex()
                events = [(prior_start, 2, "LINE16-17", 1.)] if prior_line else []
                events.append((onset, 3, f"BUS{bus}", amplitude))
                parent = native.nominal_parent(plant, (rid, nuisance, events, []), parent_seed)
                for items in (parent["physical"], parent["truth"]):
                    for event in items:
                        if event["code"] == 3:
                            event.update(duration=duration, end=onset + duration)
                rows.append(dict(id=rid, split=split, block=block, bus=bus, onset=onset,
                                 duration=duration, amplitude=amplitude, prior_line=prior_line,
                                 inertia=inertia, noise_rms=noise, parent=parent))
    files = ("cli/paired_torque_plant.py", "cli/research_recovery_plant.py", *generator.SOURCES)
    DEST.mkdir(parents=True, exist_ok=True)
    write(DESIGN, dict(seed=SEED, sizes=SIZES, pmu=list(native.base.PMUS), case=plant.case_hash,
                       runtime=plant.runtime_hashes, sources=code_hash(files),
                       versions={k: version(k) for k in ("andes", "numpy", "scipy")},
                       design="Independent paired blocks with shared onset, duration, amplitude, inertia, "
                       "prior line, native and added colored phasor noise seeds. Development has balanced "
                       "durations; calibration and test sample identical distributions. Random opaque IDs.",
                       question="Known torque, BUS35 versus BUS36, coarse forensic search 300..405. "
                       "Freeze physical bank, supervised discrepancy, signed Haar details and coarse-only "
                       "control, timing/duration search, block calibration and abstention before test. "
                       "Also evaluate frozen full-catalogue V2 and guarded source replacement. "
                       "Truth-aligned phase separation and confusion are diagnostic outputs only.",
                       records=rows))


def generate_one(item):
    split, row = item
    generator.RUN = WORK / split
    return generator.generate_one(row)


def generate(split, workers):
    from cli import forensic_stress as native
    doc = read(DESIGN)
    plant = native.base.Plant(RUNTIME)
    if (doc["runtime"] != plant.runtime_hashes or doc["case"] != plant.case_hash
            or doc["sources"] != code_hash(doc["sources"])
            or doc["versions"] != {k: version(k) for k in doc["versions"]}):
        raise ValueError("generator or runtime changed after design")
    freeze = None
    if split == "test":
        lock = read(DEST / "fit.json")
        if (lock["model"] != digest(DEST / "model.npz") or lock["design"] != digest(DESIGN)
                or lock["sources"] != code_hash(lock["sources"])):
            raise ValueError("test requires the frozen fitted reader")
        freeze = digest(DEST / "fit.json")
    rows = sorted((r for r in doc["records"] if r["split"] == split), key=lambda r: r["id"])
    manifest = DEST / f"{split}_generation.json"
    archive = DEST / f"{split}.zip"
    if archive.exists() or manifest.exists():
        raise FileExistsError(split)
    folder = WORK / split
    folder.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(workers, initializer=native.init_worker, initargs=(RUNTIME,)) as pool:
        receipts = list(pool.map(generate_one, ((split, r) for r in rows)))
    with zipfile.ZipFile(archive, "x") as out:
        for row in receipts:
            if "failure" in row:
                continue
            path = folder / (row["id"] + ".npy")
            if digest(path) != row["sha256"]:
                raise ValueError("record changed before sealing")
            add_entry(out, path.name, path.read_bytes())
    write(manifest, dict(design=digest(DESIGN), fit=freeze, archive=digest(archive), records=receipts))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["design", *SIZES])
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    if args.stage == "design":
        design()
    else:
        generate(args.stage, args.workers)
