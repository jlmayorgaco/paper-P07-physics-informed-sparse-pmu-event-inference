"""Independent case blocks for the forensic comparison. Only this stage runs ANDES."""
from concurrent.futures import ProcessPoolExecutor
from importlib.metadata import version
import hashlib
import io
from pathlib import Path
import sys
import zipfile

import numpy as np

from cli import seven_successor_trial as seven
from cli.paired_torque_plant import code_hash

base = seven.base
ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "reproducibility/seven_compare_20261212"
TEMP = ROOT / "output/seven_compare_20261212"
PLAN = DEST / "design.json"
SIZES = {"train": 20, "cal": 6, "test": 12}
PMUS = (2, 5, 6, 10, 19, 22, 29, 39)


def config(plant):
    return dict(case=plant.case_hash, runtime=plant.runtime_hashes,
                software={k: version(k) for k in ("andes", "numpy", "scipy")},
                code=code_hash(["cli/seven_compare_data.py", "cli/paired_torque_plant.py",
                                "cli/research_recovery_plant.py", *seven.old.SOURCES]))


def design():
    from cli import forensic_stress as native
    plant = native.base.Plant(base.RUNTIME)
    seed = 892970615
    rng = np.random.default_rng(seed)
    rows = []
    for split, n in SIZES.items():
        for block in range(n):
            sim_seed = int(rng.integers(1, 2**30))
            nuisance = rng.uniform(-.006, .006, 2).tolist()
            mass = float(rng.uniform(.95, 1.22))
            noise = float(rng.uniform(.0005, .0015))
            first = int(rng.integers(125, 265))
            second = first + int(rng.integers(147, 230))
            single = int(rng.integers(132, 505))
            line = ("LINE16-17", "LINE6-7", "LINE21-22", "LINE28-29")[block % 4]
            fault = (12, 20, 23, 35)[(block + block // 4) % 4]
            load = (8, 21, 27)[block % 3]
            gap = PMUS[block % 8]
            bias = PMUS[(block * 3 + 1) % 8]
            duration = int(rng.choice([24, 30, 36]))
            dose = float(rng.uniform(.075, .125))
            demand = float(rng.uniform(.085, .12))
            switch = (first, 2, line, 1.)
            g = 35 + (block // 2 + block) % 2
            offset = int(rng.integers(0, 5))
            cases = [
                ("line35", [switch, (second, 3, "BUS35", dose)], []),
                ("line36", [switch, (second, 3, "BUS36", dose)], []),
                ("line_only", [switch], []),
                ("load_fault", [(first, 4, f"BUS{load}", demand), (second, 1, f"BUS{fault}", 1.)], []),
                ("isolated_fault", [(single, 1, f"BUS{(12,20,23,35)[(block+1)%4]}", 1.)], []),
                ("mechanical_load", [(first, 3, f"BUS{36-(block%2)}", dose),
                                     (second, 4, f"BUS{(8,21,27)[(block+1)%3]}", demand)], []),
                ("gap_bias", [], [(first, 5, gap, 34, 1.),
                                  (second, 7, bias, 36, float(rng.uniform(.9, 1.1)))]),
                ("mixed", [(single, 3, f"BUS{g}", dose)], [(single+offset, 5, gap, 33, 1.)]),
                ("quiet", [], [])]
            for family, physical, overlays in cases:
                rid = rng.bytes(12).hex()
                parent = native.nominal_parent(plant, (rid, nuisance, physical, overlays), sim_seed)
                for event in parent["physical"] + parent["truth"]:
                    if event["code"] in (3, 6):
                        event["duration"] = duration
                        event["end"] = event["onset"] + duration
                        if event["code"] == 6:
                            event["end"] = max(event["end"], single+offset+33)
                rows.append(dict(id=rid, split=split, block=block, family=family, parent=parent,
                                 noise_rms=noise, inertia=mass))
    seeds = {r["parent"]["native_seed"] for r in rows}
    if len(seeds) != sum(SIZES.values()) or len({r["id"] for r in rows}) != len(rows):
        raise ValueError("duplicate seed or id")
    DEST.mkdir(exist_ok=True)
    base.write(PLAN, dict(seed=seed, sizes=SIZES, pmus=PMUS, rows=rows, **config(plant)))


def generate_one(row):
    seven.old.RUN = TEMP
    return seven.old.generate_one(row)


def generate(split, workers):
    from cli import forensic_stress as native
    doc = base.read(PLAN)
    if any(doc[k] != v for k, v in config(native.base.Plant(base.RUNTIME)).items()):
        raise ValueError("plant or generator changed")
    if split == "test" and not (DEST / "freeze.json").is_file():
        raise ValueError("freeze before generating the test cohort")
    TEMP.mkdir(parents=True, exist_ok=True)
    rows = sorted((r for r in doc["rows"] if r["split"] == split), key=lambda r: r["id"])
    with ProcessPoolExecutor(workers, initializer=native.init_worker, initargs=(base.RUNTIME,)) as pool:
        receipts = list(pool.map(generate_one, rows))
    archive = DEST / f"{split}.zip"
    with zipfile.ZipFile(archive, "x") as z:
        for row in receipts:
            if "failure" not in row:
                p = TEMP / (row["id"]+".npy")
                if base.digest(p) != row["sha256"]:
                    raise ValueError("bad report")
                seven.add_entry(z, p.name, p.read_bytes())
    base.write(DEST/f"{split}.json", dict(design=base.digest(PLAN), archive=base.digest(archive),
                                         records=receipts))
    print(split, len(rows), "failed", sum("failure" in r for r in receipts), flush=True)


def reports(split):
    index = base.read(DEST/f"{split}.json")
    archive = DEST/f"{split}.zip"
    if index["design"] != base.digest(PLAN) or index["archive"] != base.digest(archive):
        raise ValueError("bad archive or design")
    with zipfile.ZipFile(archive) as z:
        for row in index["records"]:
            rid = row["id"]
            if "failure" in row:
                yield rid, None
            else:
                raw = z.read(rid + ".npy")
                if hashlib.sha256(raw).hexdigest() != row["sha256"]:
                    raise ValueError("report mismatch")
                yield rid, np.load(io.BytesIO(raw), allow_pickle=False)


if __name__ == "__main__":
    for task in sys.argv[1:]:
        if task == "design":
            design()
        elif task in SIZES:
            generate(task, 8)
        else:
            raise ValueError(task)
