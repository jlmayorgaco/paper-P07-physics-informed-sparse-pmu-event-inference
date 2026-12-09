"""Prospective paired study. Separate freeze, plant generation, blind reading and grading."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import iekf_trial as prior

DEST = ROOT / "reproducibility/forensic_sweep"
FROZEN = DEST / "freeze.json"
READ_FILES = (*prior.READER, "models/forensic_sweep.py", "cli/forensic_sweep_read.py")
SOURCES = tuple(
    dict.fromkeys(
        (*prior.SOURCES, *READ_FILES, "cli/forensic_sweep_trial.py", "tests/test_forensic_sweep.py")
    )
)
METHODS = ("legacy", "anchors_fixed", "anchors_uncertain", "full_fixed", "full_uncertain")
MATCHED = (0.0035, -0.004)
SCHEDULES = (
    ("f01", (0.003, -0.004), ((182, 4, "BUS8", 0.097), (407, 1, "BUS35", 1.0)), ()),
    ("f02", (-0.004, 0.003), ((209, 3, "BUS36", 0.106), (464, 2, "LINE16-17", 1.0)), ()),
    ("f03", (0.002, 0.004), ((196, 1, "BUS14", 1.0), (432, 4, "BUS21", 0.102)), ()),
    ("f04", MATCHED, ((287, 3, "BUS35", 0.11),), ()),
    ("f05", MATCHED, ((287, 3, "BUS35", 0.11),), ((291, 5, 19, 34, 1.0),)),
    ("f06", MATCHED, ((287, 3, "BUS36", 0.11),), ()),
    ("f07", MATCHED, ((287, 3, "BUS36", 0.11),), ((291, 5, 19, 34, 1.0),)),
    ("f08", (0.005, -0.003), (), ()),
    ("f09", (-0.0035, 0.005), (), ((184, 5, 29, 31, 1.0), (383, 7, 5, 36, 1.0))),
    ("f10", (-0.004, -0.003), ((173, 1, "BUS32", 1.0), (351, 4, "BUS8", 0.104)), ()),
)


def file_hashes():
    return {n: hashlib.sha256((ROOT / n).read_bytes().replace(b"\r\n", b"\n")).hexdigest() for n in SOURCES}


def protocol():
    from cli import forensic_stress as plant

    p = plant.base.Plant(prior.RUNTIME)
    parents = [
        plant.nominal_parent(p, row, 1123600 + (3 if 3 <= i <= 6 else i)) for i, row in enumerate(SCHEDULES)
    ]
    doc = dict(
        sha256_lf=file_hashes(),
        parents=parents,
        arms=plant.ARMS,
        native=p.runtime_hashes,
        case_sha256=p.case_hash,
        versions={n: version(n) for n in ("numpy", "scipy", "andes")},
        methods=METHODS,
        independent_unit="schedule; f04-f07 share nuisance, onset, noise seed and dose",
        time="all available 30 Hz sample indices from first reporting PMU through last report, inclusive",
        search="full affine single scan; full conditional second sweeps from two leaders per family; at most two nonoverlapping modeled pulses, plus observed PMU gaps; restricted nonlinear ledger",
        recovery="half-scale common swing displacement and ten independent machine flux uncertainties at the modeled clearance; parameters fixed using earlier development only",
        comparison="same full-record nonlinear evidence for 2x2 screen (all times or +/-5 at legacy anchors) x recovery covariance; fifth comparator is unmodified archived IEKF",
        assessment="all scheduled cases including failures; onset tolerance 8, one-to-one time match before class and asset; mixed requires both assets",
        primary="improve exact diagnoses over legacy at no higher unmatched count; retain BUS8 positives and zero false BUS8; give counts separately by class, arm and method",
        development="archived nominal p01/p02/p05/p07/p08 and p09 diagnostics, never pooled into prospective scores",
    )
    if prior.read(ROOT / "reproducibility/iekf/grid.json")["workbook_sha256"] != p.case_hash:
        raise ValueError("case hash differs")
    return plant, p, doc


def one(row, obs, pred):
    name = row["record"]
    entry = dict(record=name)
    if "failure" in row:
        return dict(entry, plant_failure=row["failure"])
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for filename in READ_FILES:
            target = folder / filename
            target.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(ROOT / filename, target)
        report = folder / "input.npy"
        shutil.copyfile(obs / (name + ".npy"), report)
        if prior.digest(report) != row["sha256"]:
            raise ValueError("modified input")
        for label, cli, flags in [
            ("sweep", "forensic_sweep_read", ["--compare"]),
            ("legacy", "iekf_read", []),
        ]:
            proc = subprocess.run(
                [
                    sys.executable,
                    "-E",
                    "cli/" + cli + ".py",
                    "reproducibility/iekf/grid.json",
                    "input.npy",
                    label,
                    *flags,
                ],
                cwd=folder,
                capture_output=True,
                text=True,
            )
            if proc.returncode:
                entry[label] = dict(failure=proc.stderr[-1600:])
            else:
                target = pred / name / label
                shutil.copytree(folder / label, target)
                entry[label] = {path.name: prior.digest(path) for path in sorted(target.iterdir())}
    return entry


def grade(doc, seal, pred):
    parents = {p["name"]: p["truth"] for p in doc["parents"]}
    out = []
    for row in seal["records"]:
        name = row["record"]
        arm, parent = name.split("_")
        actual = {}
        for reader in ("legacy", "sweep"):
            files = row.get(reader, {})
            if not files or "failure" in files:
                continue
            folder = pred / name / reader
            if any(prior.digest(folder / n) != sha for n, sha in files.items()):
                raise ValueError("sealed output differs")
            result = prior.read(folder / "decisions.json")
            if reader == "legacy":
                actual["legacy"] = result["calls"]
            else:
                actual.update({m: r["calls"] for m, r in result["methods"].items()})
        for method in METHODS:
            calls = actual.get(method, [])
            events, extra = prior.score(parents[parent], calls)
            exact8 = sum(e["exact"] and (e["code"], e["i"]) == (4, 8) for e in events)
            false8 = sum((c["code"], c["i"]) == (4, 8) for c in calls) - exact8
            out.append(
                dict(
                    record=name,
                    arm=arm,
                    method=method,
                    failure=method not in actual,
                    events=events,
                    extras=extra,
                    exact_bus8=exact8,
                    false_bus8=false8,
                )
            )
    return out


def archive(target, root, files):
    with zipfile.ZipFile(target, "x", compression=zipfile.ZIP_DEFLATED) as z:
        for f in sorted(files):
            info = zipfile.ZipInfo(f.relative_to(root).as_posix(), (2026, 12, 9, 0, 0, 0))
            z.writestr(info, f.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("stage", choices=("freeze", "generate", "read", "score", "archive"))
    ap.add_argument("--run", type=Path, default=ROOT / "output/forensic_sweep_trial")
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()
    obs, pred = args.run / "observations", args.run / "predictions"
    if args.stage in ("freeze", "generate"):
        plant, p, doc = protocol()
        if args.stage == "freeze":
            DEST.mkdir(exist_ok=True, parents=True)
            prior.write(FROZEN, doc)
        else:
            if prior.read(FROZEN) != json.loads(json.dumps(doc)):
                raise ValueError("generator or protocol changed since freeze")
            plant.generate(p, doc, FROZEN, obs, args.workers)
        return
    doc = prior.read(FROZEN)
    if doc["sha256_lf"] != file_hashes() or any(
        doc["versions"][k] != version(k) for k in ("numpy", "scipy")
    ):
        raise ValueError("reader or dependencies differ from freeze")
    manifest = prior.read(obs / "inputs.json")
    rows = manifest["records"]
    names = {a + "_" + p["name"] for a in doc["arms"] for p in doc["parents"]}
    if (
        {r["record"] for r in rows} != names
        or len(rows) != len(names)
        or manifest["freeze_sha256"] != prior.digest(FROZEN)
    ):
        raise ValueError("incomplete or unbound plant inputs")
    if args.stage == "read":
        pred.mkdir(parents=True, exist_ok=False)
        with ThreadPoolExecutor(args.workers) as pool:
            sealed = list(pool.map(lambda r: one(r, obs, pred), rows))
        prior.write(
            pred / "seal.json",
            dict(records=sealed, freeze=prior.digest(FROZEN), manifest=prior.digest(obs / "inputs.json")),
        )
        return
    seal = prior.read(pred / "seal.json")
    if (
        seal["freeze"] != prior.digest(FROZEN)
        or seal["manifest"] != prior.digest(obs / "inputs.json")
        or [r["record"] for r in seal["records"]] != [r["record"] for r in rows]
    ):
        raise ValueError("seal does not match study")
    scores = grade(doc, seal, pred)
    if args.stage == "score":
        prior.write(pred / "scores.json", scores)
        return
    if prior.read(pred / "scores.json") != scores:
        raise ValueError("grading differs")
    archive(DEST / "observations.zip", obs, obs.iterdir())
    for arm in doc["arms"]:
        paths = [f for folder in pred.glob(arm + "_*") for f in folder.rglob("*") if f.is_file()]
        archive(DEST / (arm + ".zip"), pred, paths)
    for file in ("seal.json", "scores.json"):
        shutil.copyfile(pred / file, DEST / file)
    prior.write(
        DEST / "receipt.json",
        {f.name: prior.digest(f) for f in sorted(DEST.iterdir()) if f.suffix in (".zip", ".json")},
    )


if __name__ == "__main__":
    main()
