"""Generate source pairs and independent no-torque replay controls for LINE16-17."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import torque_context_trial as context
from cli import spectral_torque_trial as spec
import numpy as np

DEST = ROOT / "reproducibility/torque_separation_20261211"
WORK = ROOT / "output/torque_separation_20261211"
DESIGN = DEST / "design.json"
SEED = 190347621
KNOTS = np.linspace(.95, 1.22, 7)


def design():
    from cli import forensic_stress as native
    context.check()
    plant = native.base.Plant(spec.RUNTIME)
    rng = np.random.default_rng(SEED)
    rows = []
    for split, count in (("reference", 21), ("cal", 19), ("test", 24)):
        for block in range(count):
            torque_clock = int(rng.integers(325, 385))
            line_clock = torque_clock - int(rng.integers(145, 186))
            inertia = float(KNOTS[block % 7] if split == "reference" else rng.uniform(.95, 1.22))
            duration = int(rng.choice(spec.pair.DURATIONS))
            dose = float(rng.uniform(.075, .125))
            noise = float(rng.uniform(.0005, .0015))
            nuisance = rng.uniform(-.006, .006, 2).tolist()
            seed = int(rng.integers(1, 2**29))
            sites = [0] if split == "reference" else ([35, 36, 0] if split == "test" else [35, 36])
            for bus in rng.permutation(sites).tolist():
                rid = rng.bytes(12).hex()
                events = [(line_clock, 2, "LINE16-17", 1.)]
                if bus:
                    events.append((torque_clock, 3, f"BUS{bus}", dose))
                parent = native.nominal_parent(plant, (rid, nuisance, events, []), seed)
                for event_list in (parent["truth"], parent["physical"]):
                    for event in event_list:
                        if event["code"] == 3:
                            event.update(duration=duration, end=torque_clock+duration)
                rows.append(dict(id=rid, split=split, block=block, bus=bus, inertia=inertia,
                                 noise_rms=noise, line_clock=line_clock, torque_clock=torque_clock,
                                 duration=duration, dose=dose, parent=parent))
    previous = [spec.read(spec.plant.DESIGN)["records"], spec.read(spec.SPEC)["rows"],
                spec.read(context.LOCK)["rows"]]
    old_seeds = {r["parent"]["native_seed"] for group in previous for r in group}
    seeds = {r["parent"]["native_seed"] for r in rows}
    if len(seeds) != 64 or seeds & old_seeds or len({r["id"] for r in rows}) != len(rows):
        raise ValueError("design includes reused seeds or identifiers")
    files = ("cli/torque_separation_plant.py", *spec.read(context.LOCK)["sources"])
    DEST.mkdir(parents=True, exist_ok=True)
    spec.write(DESIGN, dict(seed=SEED, pmus=list(native.base.PMUS), native=plant.runtime_hashes,
                            case=plant.case_hash, sources=spec.plant.code_hash(files),
                            versions={k:spec.version(k) for k in ("numpy","scipy","andes")},
                            rows=rows, design="LINE16-17 opens for 24 frames and recloses. "
                            "21 independent switch-only reference records; 19 new torque pairs for "
                            "publication calibration; 24 new test triplets: BUS35, BUS36, switch only. "
                            "A triplet shares noise seeds, inertia, prior nuisance and switching history. "
                            "Anonymous individual inputs. The third member is a counterfactual for "
                            "scoring only, never a source of information for either torque decision."))


def worker(item):
    split, row = item
    spec.plant.generator.RUN = WORK / split
    return spec.plant.generator.generate_one(row)


def generate(split, workers):
    from cli import forensic_stress as native
    doc = spec.read(DESIGN)
    plant = native.base.Plant(spec.RUNTIME)
    if (doc["sources"] != spec.plant.code_hash(doc["sources"]) or doc["case"] != plant.case_hash
            or doc["native"] != plant.runtime_hashes
            or doc["versions"] != {k:spec.version(k) for k in doc["versions"]}):
        raise ValueError("generation inputs changed")
    lock_hash = None
    if split != "reference":
        path = DEST / ("fit.json" if split == "test" else "training.json")
        lock = spec.read(path)
        if (lock["design"] != spec.digest(DESIGN) or lock["model"] != spec.digest(DEST/"bank.npz")
                or lock["sources"] != spec.plant.code_hash(lock["sources"])):
            raise ValueError("changed training or calibration")
        lock_hash = spec.digest(path)
    folder = WORK / split
    folder.mkdir(parents=True, exist_ok=True)
    archive = DEST / f"{split}.zip"
    if archive.exists():
        raise FileExistsError(archive)
    selected = sorted((r for r in doc["rows"] if r["split"] == split), key=lambda r:r["id"])
    with ProcessPoolExecutor(workers, initializer=native.init_worker, initargs=(spec.RUNTIME,)) as pool:
        receipts = list(pool.map(worker, ((split,r) for r in selected)))
    with zipfile.ZipFile(archive, "x") as out:
        for rec in receipts:
            if "failure" not in rec:
                file = folder / (rec["id"]+".npy")
                if spec.digest(file) != rec["sha256"]:
                    raise ValueError("simulator receipt mismatch")
                spec.add_entry(out, file.name, file.read_bytes())
    spec.write(DEST/f"{split}_generation.json", dict(design=spec.digest(DESIGN), lock=lock_hash,
               archive=spec.digest(archive), records=receipts))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["design","reference","cal","test"])
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    if args.stage == "design":
        design()
    else:
        generate(args.stage, args.workers)
