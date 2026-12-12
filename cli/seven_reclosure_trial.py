"""Freeze, run and grade a prospective full-record test of V2 with conditional localization."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import io
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import seven_successor_trial as seven
from cli import torque_forecast_blend as blend
from models.seven_reclosure import project
import numpy as np
from threadpoolctl import threadpool_limits

base = seven.base
DEST = ROOT / "reproducibility/seven_reclosure_20261211"
SCRATCH = ROOT / "output/seven_reclosure_20261211"
LOCK = DEST / "protocol.json"
INDEX = DEST / "generation.json"
ZIP = DEST / "observations.zip"
PRED = DEST / "predictions.json"
RESULT = DEST / "results.json"
ARMS = ("v2", "references", "forecast_blend")


def assets():
    seven.checked()
    blend.checked()
    files = (seven.DEST/"protocol.json", blend.LOCK, blend.FIT, blend.DEST/"cal_predictions.json")
    return dict(inputs={p.relative_to(ROOT).as_posix(): base.digest(p) for p in files},
                code=blend.spec.plant.code_hash(["cli/seven_reclosure_trial.py", "models/seven_reclosure.py"]))


def freeze():
    from cli import forensic_stress as native
    plant = native.base.Plant(base.RUNTIME)
    seed = 275197831
    rng = np.random.default_rng(seed)
    rows = []
    for block in range(4):
        t = int(rng.integers(325, 385))
        l = t - int(rng.integers(145, 186))
        g = 35 + block % 2
        noise = float(rng.uniform(.0005, .0015))
        inertia = float(rng.uniform(.95, 1.22))
        dose = float(rng.uniform(.075, .125))
        duration = int(rng.choice([24, 30, 36]))
        nuisance = rng.uniform(-.006, .006, 2).tolist()
        sim_seed = int(rng.integers(1, 2**29))
        line = (l, 2, "LINE16-17", 1.)
        pmu = (2, 19, 29, 39)[block]
        scenarios = [
            ("line35", [line, (t, 3, "BUS35", dose)], []),
            ("line36", [line, (t, 3, "BUS36", dose)], []),
            ("line_only", [line], []),
            ("other_line", [(l, 2, "LINE6-7", 1.), (t, 3, f"BUS{g}", dose)], []),
            ("load_shunt", [(l, 4, "BUS8", .10), (t, 1, f"BUS{(20,23,35,12)[block]}", 1.)], []),
            ("gap_bias", [], [(l, 5, pmu, 34, 1.), (t, 7, 5, 36, 1.)]),
            ("mixed", [(t, 3, f"BUS{g}", dose)], [(t+2, 5, pmu, 33, 1.)]),
            ("quiet", [], []),
        ]
        for family, physical, sensors in scenarios:
            rid = rng.bytes(12).hex()
            parent = native.nominal_parent(plant, (rid, nuisance, physical, sensors), sim_seed)
            # Match the duration of the mechanical intervention even for a compound label.
            for e in parent["physical"]:
                if e["code"] == 3:
                    e.update(end=t+duration, duration=duration)
            for e in parent["truth"]:
                if e["code"] == 3:
                    e.update(end=t+duration, duration=duration)
                elif e["code"] == 6:
                    e["end"] = max(t+duration, t+2+33)
            rows.append(dict(id=rid, family=family, block=block, parent=parent,
                             noise_rms=noise, inertia=inertia))
    old = []
    for plan in (seven.DEST/"protocol.json", seven.predecessor.DEST/"protocol.json",
                 blend.LOCK, blend.prior.LOCK, blend.base.design.DESIGN, blend.spec.SPEC,
                 blend.spec.plant.DESIGN, blend.base.design.context.LOCK):
        d = base.read(plan)
        old.extend(d.get("records", d.get("rows", [])))
    seeds = {r["parent"]["native_seed"] for r in rows}
    if (len(seeds) != 4 or seeds & {r["parent"]["native_seed"] for r in old}
            or {r["id"] for r in rows} & {r["id"] for r in old}):
        raise ValueError("seed or identifier reused")
    DEST.mkdir(exist_ok=True)
    base.write(LOCK, dict(seed=seed, runtime=plant.runtime_hashes, case=plant.case_hash,
        versions={k: blend.spec.version(k) for k in ("andes", "numpy", "scipy")}, **assets(), rows=rows,
        method="Full unsegmented V2 for all inputs. Refine each eligible history with complete predicted "
               "LINE16-17 then torque on 35/36 in the original expert clock, and agreement of independently "
               "estimated reclosure within eight reports. Full valid PMUs in forecast window required. "
               "Keep history likelihood and winner; refine source rank, set and membership interval. "
               "Compare the three arms on identical records. No calibration on this cohort.",
        primary="Paired change in correct time (8 frames), class and entire asset of the winning history "
                "versus V2. Top rank is graded even when a set is published. For routed calls also count "
                "correct/wrong singletons, sets covering truth, activation on controls, and coverage of "
                "the 8 intended opportunities including misses. Preserve generation/inference failures.",
        decision="Consider adoption for a larger independent replication only if joint hits strictly increase "
                 "over V2, extras do not increase, no class worsens, and there is at least one correct "
                 "singleton per target bus and zero incorrect singletons. Primary arm forecast_blend. "
                 "References-only arm is a prespecified comparator. Four paired blocks constitute a pilot."))


def check():
    doc = base.read(LOCK)
    if any(doc[k] != v for k, v in assets().items()):
        raise ValueError("source or calibration seal changed")
    return doc


def generate_one(row):
    seven.old.RUN = SCRATCH
    return seven.old.generate_one(row)


def generate(workers):
    from cli import forensic_stress as native
    doc = check()
    plant = native.base.Plant(base.RUNTIME)
    if (doc["case"] != plant.case_hash or doc["runtime"] != plant.runtime_hashes
            or doc["versions"] != {k: blend.spec.version(k) for k in doc["versions"]}):
        raise ValueError("plant configuration changed")
    SCRATCH.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(workers, initializer=native.init_worker, initargs=(base.RUNTIME,)) as pool:
        receipts = list(pool.map(generate_one, sorted(doc["rows"], key=lambda r:r["id"])))
    with zipfile.ZipFile(ZIP, "x") as z:
        for r in receipts:
            if "failure" not in r:
                p = SCRATCH/(r["id"]+".npy")
                if base.digest(p) != r["sha256"]:
                    raise ValueError("changed report")
                seven.add_entry(z, p.name, p.read_bytes())
    base.write(INDEX, dict(protocol=base.digest(LOCK), archive=base.digest(ZIP), records=receipts))


def reports():
    index = base.read(INDEX)
    if index["protocol"] != base.digest(LOCK) or index["archive"] != base.digest(ZIP):
        raise ValueError("changed generation manifest")
    with zipfile.ZipFile(ZIP) as z:
        for row in index["records"]:
            rid = row["id"]
            if "failure" in row:
                yield rid, None
            else:
                raw = z.read(rid+".npy")
                if hashlib.sha256(raw).hexdigest() != row["sha256"]:
                    raise ValueError("report digest mismatch")
                yield rid, np.load(io.BytesIO(raw), allow_pickle=False)


def init_reader():
    seven.init_reader()
    global forecaster, thresholds
    forecaster = blend.Forecaster()
    thresholds = base.read(blend.FIT)["thresholds"]


def predict_one(item):
    rid, report = item
    row = dict(id=rid, arms={})
    if report is None:
        return row | dict(failure="generation")
    try:
        with threadpool_limits(limits=1):
            result = seven.successor.infer(report)
            keys = ("code", "i", "j", "pmu", "onset", "end", "location_set")
            row["arms"]["v2"] = dict(calls=[{k:c[k] for k in keys if k in c} for c in result["calls"]],
                used=False, tensor=result["tensor"], count_probability=result["count_probability"],
                mixed_tensor=result["mixed_tensor"])
            for arm in ARMS[1:]:
                row["arms"][arm] = project(report, result, forecaster, thresholds, arm)
    except (ArithmeticError, ValueError, np.linalg.LinAlgError) as exc:
        row["failure"] = repr(exc)
    return row


def predict(workers):
    check()
    with ProcessPoolExecutor(workers, initializer=init_reader) as pool:
        rows = list(pool.map(predict_one, reports()))
    base.write(PRED, dict(protocol=base.digest(LOCK), generation=base.digest(INDEX), rows=rows))


def grade():
    truth = {r["id"]:r for r in check()["rows"]}
    pred = base.read(PRED)
    if (pred["protocol"] != base.digest(LOCK) or pred["generation"] != base.digest(INDEX)
            or sorted(truth) != sorted(r["id"] for r in pred["rows"])):
        raise ValueError("prediction manifest mismatch")
    scored = []
    for row in pred["rows"]:
        t = truth[row["id"]]
        for arm in ARMS:
            result = row["arms"].get(arm, {})
            calls = result.get("calls", [])
            events, extras = base.score(t["parent"]["truth"], calls)
            scored.append(dict(id=row["id"], block=t["block"], family=t["family"], arm=arm,
                events=events, extras=extras, calls=len(calls), used=result.get("used", False),
                failure=None if arm in row["arms"] else row.get("failure", "missing result")))
    summaries = {}
    for arm in ARMS:
        rows = [r for r in scored if r["arm"] == arm]
        events = [e for r in rows for e in r["events"]]
        specialist = [(r,e) for r in rows for e in r["events"] if "source_set" in e["call"]]
        singles = [(r,e) for r,e in specialist if len(e["call"]["source_set"]) == 1]
        wrong = sum(not e["exact"] for r,e in singles) + sum(
            len(c.get("source_set", [])) == 1 for r in rows for c in r["extras"])
        summaries[arm] = dict(events=len(events), time=sum(bool(e["call"]) for e in events),
            correct_class=sum(e["call"].get("code")==e["code"] for e in events),
            joint=sum(e["exact"] for e in events), extras=sum(len(r["extras"]) for r in rows),
            correct_count=sum(not r["failure"] and r["calls"]==len(r["events"]) for r in rows),
            failures=sum(r["failure"] is not None for r in rows),
            quiet_alarms=sum(bool(r["calls"]) for r in rows if r["family"]=="quiet"),
            by_class={str(c):[sum(e["exact"] for e in events if e["code"]==c),
                              sum(e["code"]==c for e in events)] for c in range(1,8)},
            block_hits=[sum(e["exact"] for r in rows if r["block"]==b for e in r["events"]) for b in range(4)],
            intended_routed=sum(r["used"] and r["family"] in ("line35","line36") for r in rows),
            other_routed=sum(r["used"] and r["family"] not in ("line35","line36") for r in rows),
            singleton_correct_by_bus={str(b):sum(e["exact"] and e["i"]==b for r,e in singles) for b in (35,36)},
            singleton_wrong=wrong,
            intended_set_hits=sum(r["family"] in ("line35","line36") and e["code"]==3
                                  and e["i"] in e["call"]["source_set"] for r,e in specialist))
    ref, candidate = summaries["v2"], summaries["forecast_blend"]
    passed = (candidate["joint"]>ref["joint"] and candidate["extras"]<=ref["extras"]
              and all(candidate["by_class"][c][0]>=v[0] for c,v in ref["by_class"].items())
              and min(candidate["singleton_correct_by_bus"].values())>0 and candidate["singleton_wrong"]==0)
    return dict(predictions=base.digest(PRED), summary=summaries, meets_pilot_rule=passed, records=scored)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("freeze","generate","predict","grade","verify"))
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    if args.stage == "freeze":
        freeze()
    elif args.stage == "generate":
        generate(args.workers)
    elif args.stage == "predict":
        predict(args.workers)
    elif args.stage == "grade":
        base.write(RESULT, grade())
    else:
        assert len(list(reports())) == 32 and grade() == base.read(RESULT)
        print("Verified observation hashes, paired grading and pilot decision.")
