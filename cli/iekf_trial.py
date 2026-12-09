"""Freeze, generate, reconstruct and score the independent P07 IEKF study."""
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

import numpy as np
from scipy.optimize import linear_sum_assignment

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PACKAGE = ROOT / "reproducibility/iekf"
RUNTIME = ROOT / "output/reproducibility/runtime"
OLD = ROOT / "reproducibility/forensic_onset/campaign_20261209/observations.zip"
READER = ("cli/iekf_read.py", "models/iekf_grid.py", "models/iekf_reader.py",
          "models/forensic_onset.py", "models/__init__.py", "reproducibility/iekf/grid.json")
SOURCES = (*READER, "cli/iekf_trial.py", "scripts/export_iekf_case.py", "tests/test_iekf_reader.py",
           "cli/forensic_stress.py", "cli/forensic_andes.py", "cli/forensic_topology.py",
           "models/forensic_dynamic_state.py", "models/forensic_pmu.py")
SCHEDULES = (
    ("p01", (.004, -.005), ((167, 1, "BUS29", 1.), (399, 4, "BUS8", .105)), ()),
    ("p02", (-.003, .004), ((185, 4, "BUS21", .098), (427, 1, "BUS35", 1.)), ()),
    ("p03", (.005, .003), ((258, 1, "BUS14", 1.),), ()),
    ("p04", (-.004, -.003), ((169, 4, "BUS8", .095), (396, 1, "BUS32", 1.)), ()),
    ("p05", (.004, -.002), ((178, 3, "BUS36", .109), (419, 2, "LINE16-17", 1.)), ()),
    ("p06", (-.005, .003), (), ((194, 5, 22, 37, 1.), (416, 7, 6, 36, .97))),
    ("p07", (.004, -.003), ((273, 3, "BUS35", .111),), ((277, 5, 19, 33, 1.),)),
    ("p08", (-.003, -.005), (), ()),
    ("p09", (.005, -.002), (), ()),
    ("p10", (.002, .004), (), ()),
)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, data):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(data, stream, indent=2, allow_nan=False)
        stream.write("\n")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def hashes():
    return {s: hashlib.sha256((ROOT/s).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            for s in SOURCES}


def plant_and_protocol():
    from cli import forensic_stress as native
    plant = native.base.Plant(RUNTIME)
    if read(PACKAGE/"grid.json")["workbook_sha256"] != plant.case_hash:
        raise ValueError("plant and observer must use the same static equipment case")
    protocol = dict(sources_lf_sha256=hashes(), case_sha256=plant.case_hash, native=plant.runtime_hashes,
        versions={k: version(k) for k in ("andes", "numpy", "scipy")},
        parents=[native.nominal_parent(plant, row, 982407+i) for i, row in enumerate(SCHEDULES)],
        arms=native.ARMS, rate_hz=30, report_count=720, common_blackout=45,
        pmus=native.base.PMUS, noise="native phasor noise in every arm; added complex AR(.65) with .001 voltage RMS in noise and joint; current uses half",
        development="archived noise_quiet and five archived nominal event schedules examined; historical replay is development only",
        historical_sha256=hashlib.sha256(zipfile.ZipFile(OLD).read("noise_quiet.npy")).hexdigest(),
        reader="independent AC PF and 40-state IEKF; two non-overlapping full-support time proposals, all finite sites per time, fixed durations and strengths",
        decision="window MAP including null; carried MAP prior for next window; measured gaps merged with torque within 8 reports",
        tensor="conditional approximate marginal over product of window weights; no secondary probability pruning",
        assessment="one-to-one minimum absolute onset distance within 8 reports before class/site grading; mixed requires source and missing PMU; unmatched predictions are extras; failures remain in denominator",
        primary="all four faults per arm exact; zero false BUS8 loads across all records and archived quiet; both positive BUS8 loads exact per arm",
        secondary="all seven classes; quiet records with any alarms; other extras; report fault rank among evaluated sites",
        evidence="anonymous process sees only static grid and one PMU file; seal decisions and tensors before scoring; four paired views per parent; no refit on new observations")
    return native, plant, protocol


def reconstruct_one(item, inputs, results):
    name = item["record"]
    if "failure" in item:
        return dict(record=name, failure=item["failure"])
    try:
        with tempfile.TemporaryDirectory() as tmp:
            sandbox = Path(tmp)
            for path in READER:
                target = sandbox/path
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT/path, target)
            report = sandbox/"input.npy"
            if name == "historical":
                with zipfile.ZipFile(OLD) as archive:
                    report.write_bytes(archive.read("noise_quiet.npy"))
            else:
                shutil.copyfile(inputs/(name+".npy"), report)
            if digest(report) != item["sha256"]:
                raise ValueError("observation digest mismatch")
            proc = subprocess.run([sys.executable, "-E", "cli/iekf_read.py", "reproducibility/iekf/grid.json",
                                   "input.npy", "out"], cwd=sandbox, capture_output=True, text=True)
            if proc.returncode:
                raise RuntimeError(proc.stderr[-1800:])
            shutil.copytree(sandbox/"out", results/name)
        return dict(record=name, decisions=digest(results/name/"decisions.json"),
                    tensor=digest(results/name/"tensor.npz"))
    except (OSError, RuntimeError, ValueError) as exc:
        return dict(record=name, failure=str(exc))


def score(expected, calls):
    delta = np.abs(np.subtract.outer([c["onset"] for c in expected], [c["onset"] for c in calls]))
    a, b = linear_sum_assignment(np.where(delta <= 8, delta, 100000))
    pairs = {u: v for u, v in zip(a, b) if delta[u, v] <= 8}
    events = []
    for idx, e in enumerate(expected):
        code = e["code"]
        c = calls[pairs[idx]] if idx in pairs else {}
        if code == 2:
            i, j = sorted((e["a"], e["b"]))
        elif code in (5, 7):
            i = j = int(e["pmu"][3:])
        else:
            i = j = e["bus"]
        exact = (c.get("code"), c.get("i"), c.get("j")) == (code, i, j)
        if code == 6:
            exact = exact and c.get("pmu") == int(e["pmu"][3:])
        events.append(dict(code=code, i=i, j=j, onset=e["onset"], call=c, exact=exact))
    return events, [c for k, c in enumerate(calls) if k not in pairs.values()]


def assess(doc, frozen, results, manifest):
    seal = read(results/"seal.json")
    if seal["freeze"] != digest(frozen) or seal["manifest"] != digest(manifest):
        raise ValueError("prediction seal does not belong to this experiment")
    parents = {p["name"]: p["truth"] for p in doc["parents"]}
    scored = []
    for entry in seal["records"]:
        name = entry["record"]
        arm, p = ("development", None) if name == "historical" else name.split("_")
        expected = parents[p] if p else []
        calls, bus8, ranks = [], None, []
        if "failure" not in entry:
            folder = results/name
            for key, file in [("decisions", "decisions.json"), ("tensor", "tensor.npz")]:
                if digest(folder/file) != entry[key]:
                    raise ValueError("modified sealed prediction")
            d = read(folder/"decisions.json")
            calls = d["calls"]
            with np.load(folder/"tensor.npz", allow_pickle=False) as tensor:
                lp = tensor["log_probability"][7, 7, 4]
                bus8 = float(lp) if np.isfinite(lp) else None
            for e in expected:
                if e["code"] == 1:
                    w = min(d["windows"], key=lambda w: abs(w["anchor"]-e["onset"]))
                    rows = sorted((r for r in w["candidates"] if r["key"][0] == 1),
                                  key=lambda r: -r["log_weight"])
                    rank = next((k+1 for k, r in enumerate(rows) if r["key"][1] == e["bus"]
                                 and abs(r["onset"]-e["onset"]) <= 8), None)
                    ranks.append(dict(bus=e["bus"], rank=rank, sites=len(rows)))
        events, extras = score(expected, calls)
        exact8 = sum(e["exact"] and e["code"] == 4 and e["i"] == 8 for e in events)
        false8 = sum(c["code"] == 4 and c["i"] == 8 for c in calls) - exact8
        scored.append(dict(record=name, arm=arm, events=events, extras=extras, calls=calls,
                           fault_ranks=ranks, false_bus8=false8, bus8_load_log_probability=bus8,
                           failure=entry.get("failure")))
    write(results/"scores.json", scored)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("freeze", "generate", "read", "score"))
    parser.add_argument("--run", type=Path, default=ROOT/"output/iekf_trial_20261209")
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    frozen = PACKAGE/"freeze.json"
    inputs, results = args.run/"observations", args.run/"predictions"
    if args.stage in ("freeze", "generate"):
        native, plant, protocol = plant_and_protocol()
        if args.stage == "freeze":
            write(frozen, protocol)
        else:
            if read(frozen) != json.loads(json.dumps(protocol)):
                raise ValueError("protocol differs from freeze")
            native.generate(plant, protocol, frozen, inputs, args.workers)
        return
    doc = read(frozen)
    if doc["sources_lf_sha256"] != hashes() or any(doc["versions"][k] != version(k) for k in ("numpy", "scipy")):
        raise ValueError("source or numerical runtime differs from freeze")
    manifest = inputs/"inputs.json"
    native_manifest = read(manifest)
    records = native_manifest["records"]
    names = {a+"_"+p["name"] for a in doc["arms"] for p in doc["parents"]}
    if (len(records) != len(names) or {r["record"] for r in records} != names
            or native_manifest["freeze_sha256"] != digest(frozen)):
        raise ValueError("incomplete or mismatched ANDES inputs")
    if args.stage == "read":
        results.mkdir(parents=True, exist_ok=False)
        tasks = records + [dict(record="historical", sha256=doc["historical_sha256"])]
        with ThreadPoolExecutor(args.workers) as pool:
            sealed = list(pool.map(lambda r: reconstruct_one(r, inputs, results), tasks))
        write(results/"seal.json", dict(freeze=digest(frozen), manifest=digest(manifest), records=sealed))
    else:
        assess(doc, frozen, results, manifest)


if __name__ == "__main__":
    main()
