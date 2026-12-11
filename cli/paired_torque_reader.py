"""Freeze, fit, predict and grade the prospective BUS35/BUS36 experiment."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import io
import math
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import seven_successor_trial as v2
from cli.iekf_read import NoPlant
from cli.iekf_trial import digest, read, write
from cli.paired_torque_plant import DESIGN, DEST, code_hash
from models import paired_torque as pair
from models.torque_source_mixture import source_mixture
import numpy as np

SPEC, FIT, MODEL = (DEST / name for name in ("protocol.json", "fit.json", "model.npz"))
PRED = DEST / "predictions.json"
SOURCES = ("models/paired_torque.py", "cli/paired_torque_reader.py", "cli/paired_torque_plant.py",
           "models/torque_source_mixture.py", "models/physical_profile.py", *v2.SOURCES)


def freeze():
    v2.checked()
    if (DEST / "test.zip").exists():
        raise ValueError("test records already exist")
    write(SPEC, dict(design=digest(DESIGN), sources=code_hash(SOURCES),
                     v2_protocol=digest(v2.DEST/"protocol.json"), alpha=.10,
                     decision="For each complete calibration pair take the worse of rival log evidence "
                     "minus true-source log evidence. Use rank ceil((n+1)*.90), with an infinite "
                     "score for an incomplete pair. Invert test for both locations and expand empty "
                     "sets to both. Frozen separately per arm; hybrid is primary.",
                     method="PMU only in a fixed 192-frame window starting at 300 plus 18 preframes. "
                     "Marginalize 36 onset candidates, three registered durations and three doses. "
                     "Haar transform of four successive six-frame means per independent working "
                     "Gaussian packet. Covariance by band, fitted on train. Shrunk per-site, duration- "
                     "and dose-aware trajectory discrepancy. Single coarse coefficient control.",
                     baseline="Unchanged V2 full record and ten-generator three-dose mixture at the "
                     "winning V2 chronology. Guarded integration replaces only torque calls V2 already "
                     "assigned to this pair in the interval [300,405]. Keep class and V2 time. "
                     "Primary conditional pair localizer assumes one torque in this interval.",
                     grading="Rank, coverage, wrong and correct singleton, calibration unit = paired "
                     "block, all failures counted. Full V2 mechanical diagnosis requires timing within "
                     "8 reports, class and asset. Diagnostics use true boundaries only after sealing. "
                     "Phase projection uses two unrestricted per-site amplitude and two duration "
                     "directions, plus two shared development arrival modes; also report bounded gap. "
                     "Same whitening across arms, paired empirical contrast, sign and direction alignment."))


def check():
    doc = read(SPEC)
    if (doc["design"] != digest(DESIGN) or doc["sources"] != code_hash(SOURCES)
            or doc["v2_protocol"] != digest(v2.DEST/"protocol.json")):
        raise ValueError("reader differs from registered protocol")
    v2.checked()
    return doc


def forbid_plant():
    if NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("simulator in reader process")
    sys.meta_path.insert(0, NoPlant())


def records(split):
    manifest = read(DEST / f"{split}_generation.json")
    arc = DEST / f"{split}.zip"
    if manifest["archive"] != digest(arc) or manifest["design"] != digest(DESIGN):
        raise ValueError("generation receipt mismatch")
    if split == "test" and manifest["fit"] != digest(FIT):
        raise ValueError("test generation not linked to fit")
    with zipfile.ZipFile(arc) as z:
        for row in manifest["records"]:
            if "failure" in row:
                yield row["id"], None
                continue
            raw = z.read(row["id"] + ".npy")
            if sha256(raw).hexdigest() != row["sha256"]:
                raise ValueError("observation differs from receipt")
            yield row["id"], np.load(io.BytesIO(raw), allow_pickle=False)


def location_set(odds, threshold):
    if threshold is None:
        return list(pair.BUSES)
    accepted = [bus for bus, deficit in zip(pair.BUSES, (-odds, odds)) if deficit <= threshold]
    return accepted or list(pair.BUSES)


def fit():
    doc = check()
    forbid_plant()
    labels = {r["id"]: r for r in read(DESIGN)["records"] if r["split"] in ("train", "cal")}
    training = [(labels[rid], x) for rid, x in records("train") if x is not None]
    model = pair.fit(v2.CorotatingGrid(v2.atlas.CASE), training)
    reader = pair.PairReader(model)
    deficits = {arm: {} for arm in pair.ARMS}
    calibration = []
    for rid, report in records("cal"):
        row = labels[rid]
        result = reader.predict(report) if report is not None else {}
        entry = {}
        for arm in pair.ARMS:
            odds = result[arm]["log_odds_35"][-1] if result else None
            score = np.inf if odds is None else odds * (-1 if row["bus"] == 35 else 1)
            deficit = deficits[arm]
            deficit[row["block"]] = max(score, deficit.get(row["block"], -np.inf))
            entry[arm] = odds
        calibration.append(dict(id=rid, block=row["block"], bus=row["bus"], log_odds=entry))
    thresholds = {}
    for arm, values in deficits.items():
        rank = math.ceil((len(values)+1) * (1-doc["alpha"]))
        q = sorted([*values.values(), np.inf])[rank-1]
        thresholds[arm] = float(q) if np.isfinite(q) else None
    with MODEL.open("xb") as f:
        np.savez_compressed(f, **model)
    write(FIT, dict(design=digest(DESIGN), protocol=digest(SPEC), sources=doc["sources"],
                    model=digest(MODEL), train=digest(DEST/"train_generation.json"),
                    cal=digest(DEST/"cal_generation.json"), counts=model["counts"].tolist(),
                    thresholds=thresholds, rank=rank, calibration=calibration))


def check_fit():
    check()
    lock = read(FIT)
    if (lock["protocol"] != digest(SPEC) or lock["model"] != digest(MODEL)
            or lock["train"] != digest(DEST/"train_generation.json")
            or lock["cal"] != digest(DEST/"cal_generation.json")):
        raise ValueError("fit or development data changed")
    return lock


def init_test():
    v2.init_reader()
    global reader, thresholds
    with np.load(MODEL, allow_pickle=False) as archive:
        reader = pair.PairReader(dict(archive))
    thresholds = read(FIT)["thresholds"]


def predict_one(item):
    rid, report = item
    if report is None:
        return dict(id=rid, failure="generation")
    output = dict(id=rid)
    try:
        output["pair"] = reader.predict(report)
        for arm, result in output["pair"].items():
            result["sites"] = location_set(result["log_odds_35"][-1], thresholds[arm])
    except (ArithmeticError, ValueError, np.linalg.LinAlgError) as error:
        output["pair_failure"] = repr(error)
    try:
        result = v2.successor.infer(report)
        output["v2"] = result["calls"]
        hybrid = output.get("pair", {}).get("hybrid")
        guarded = []
        for call in result["calls"]:
            replace_source = (hybrid and call["code"] == 3 and call["i"] in pair.BUSES
                              and 300 <= call["onset"] <= 405)
            guarded.append(dict(code=call["code"], onset=call["onset"],
                                bus=hybrid["bus"] if replace_source else call["i"],
                                sites=hybrid["sites"] if replace_source else [call["i"]]))
        output["guarded"] = guarded
        winner = result["histories"][result["winner"]]["history"]
        if sum(e["key"][0] == 3 for e in winner) == 1:
            mixture = source_mixture(v2.successor.full, report, winner)
            output["mixture"] = {k: val for k, val in mixture.items() if k != "scores"}
    except (ArithmeticError, ValueError, np.linalg.LinAlgError) as error:
        output["baseline_failure"] = repr(error)
    return output


def predict(workers):
    check_fit()
    with ProcessPoolExecutor(workers, initializer=init_test) as pool:
        rows = list(pool.map(predict_one, records("test")))
    write(PRED, dict(fit=digest(FIT), test=digest(DEST/"test_generation.json"), records=rows))


def summary_arm(predictions, truth, arm):
    stats = dict(n=len(truth), correct=0, single=0, wrong_single=0, covered=0, unavailable=0,
                 correct_by_bus={"35": 0, "36": 0})
    pair_covered = {}
    for row in predictions:
        r = truth[row["id"]]
        ans = row.get("pair", {}).get(arm)
        good = ans is not None and ans["bus"] == r["bus"]
        covered = ans is not None and r["bus"] in ans["sites"]
        single = ans is not None and len(ans["sites"]) == 1
        stats["correct"] += int(good)
        stats["correct_by_bus"][str(r["bus"])] += int(good)
        stats["single"] += int(single)
        stats["wrong_single"] += int(single and not covered)
        stats["covered"] += int(covered)
        stats["unavailable"] += int(ans is None)
        pair_covered[r["block"]] = pair_covered.get(r["block"], True) and covered
    stats["both_covered_blocks"] = sum(pair_covered.values())
    return stats


def grade():
    check_fit()
    sealed = read(PRED)
    if sealed["fit"] != digest(FIT) or sealed["test"] != digest(DEST/"test_generation.json"):
        raise ValueError("predictions differ from frozen inputs")
    truth = {r["id"]: r for r in read(DESIGN)["records"] if r["split"] == "test"}
    preds = sealed["records"]
    if sorted(truth) != sorted(r["id"] for r in preds):
        raise ValueError("incomplete prediction ledger")
    scores = {arm: summary_arm(preds, truth, arm) for arm in pair.ARMS}
    baseline = dict(v2=0, mixture=0, guarded_top1=0, guarded_correct_single=0, guarded_single=0,
                    guarded_covered=0, v2_torque_matched=0)
    details = []
    for row in preds:
        r = truth[row["id"]]
        match = sorted((i for i,c in enumerate(row.get("v2", []))
                        if c["code"] == 3 and abs(c["onset"]-r["onset"]) <= 8),
                       key=lambda i: abs(row["v2"][i]["onset"]-r["onset"]))
        item = dict(id=r["id"], block=r["block"], bus=r["bus"], v2=None, mixture=None,
                    guarded=None, guarded_sites=[])
        if match:
            original = row["v2"][match[0]]["i"]
            guarded = row["guarded"][match[0]]
            adjusted, sites = guarded["bus"], guarded["sites"]
            mixture = row.get("mixture", {}).get("marginal_bus")
            item.update(v2=original, mixture=mixture, guarded=adjusted, guarded_sites=sites)
            baseline["v2_torque_matched"] += 1
            for key, bus in (("v2", original), ("mixture", mixture), ("guarded_top1", adjusted)):
                baseline[key] += int(bus == r["bus"])
            baseline["guarded_single"] += int(len(sites) == 1)
            baseline["guarded_correct_single"] += int(len(sites) == 1 and r["bus"] in sites)
            baseline["guarded_covered"] += int(r["bus"] in sites)
        details.append(item)
    report_by_id = dict(records("test"))
    phases = []
    with np.load(MODEL, allow_pickle=False) as archive:
        model = dict(archive)
    for block in sorted({r["block"] for r in truth.values()}):
        rows = sorted((r for r in truth.values() if r["block"] == block), key=lambda r: r["bus"])
        if any(report_by_id[r["id"]] is None for r in rows):
            phases.append(dict(block=block, failure="incomplete pair"))
            continue
        observed = [pair.window(report_by_id[r["id"]], r["onset"]) for r in rows]
        diagnostics = {arm: pair.phase_comparison(model, arm, rows[0]["duration"], observed)
                       for arm in ("physics","hybrid","empirical")}
        phases.append(dict(block=block, duration=rows[0]["duration"], prior_line=rows[0]["prior_line"],
                           diagnostics=diagnostics))
    write(DEST/"results.json", dict(predictions=digest(PRED), scheduled=len(truth),
                                   pair=scores, mechanical=baseline, details=details, phases=phases))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["freeze","fit","predict","grade"])
    parser.add_argument("--workers", default=6, type=int)
    args = parser.parse_args()
    if args.stage == "predict":
        predict(args.workers)
    else:
        {"freeze": freeze, "fit": fit, "grade": grade}[args.stage]()
