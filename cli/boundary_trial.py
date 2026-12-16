"""Forensic comparison. Train, freeze, draw, predict and grade in distinct calls."""
import os
import sys
from pathlib import Path
import secrets
from importlib.metadata import version

from cli.paired_controls import (WORK, OUT, ROOT, ARCHIVES, ARMS, CLOCK, base,
                                 development, learned, np, threadpool_limits)
from cli.iekf_read import NoPlant
from cli.score7030 import summarize
from models import paired_boundaries as pb
from simulators import blind_panel

METHODS = (*ARMS, "front", "isotropic", "paired")
BLOCKS = 15
LOCK, CALLS, RESULTS = (OUT / name for name in ("protocol.json", "predictions.json", "results.json"))
PANEL = WORK/"blind"
FILES = ["cli/boundary_trial.py", "cli/paired_controls.py", "models/paired_boundaries.py",
         "models/seven_windows.py", "models/seven_neural.py", "models/seven_contrast.py",
         "models/physical_profile.py", "models/iekf_grid.py", "models/iekf_reader.py",
         "cli/seven_compare_ml.py", "cli/iekf_trial.py", "cli/score7030.py", "cli/iekf_read.py",
         "simulators/blind_panel.py", "reproducibility/iekf/grid.json", "reproducibility/bootstrap.py"]
WEIGHTS = ["bank.npz", "trees.joblib", "gnn.npz", "temporal.npz", "multiscale.npz"]


def inputs():
    paths = [ROOT/f for f in FILES]+[p/f for p in ARCHIVES for f in ("pmu.npy","design.json")]
    paths += [base.RUNTIME/f for f in ("src/bayes_v2/plants.py","src/bayes_v3/andes_solver.py",
                                      "runtime_manifest.json")]
    return dict(code_data={p.relative_to(ROOT).as_posix():base.digest(p) for p in paths},
                weights={name:base.digest(WORK/name) for name in WEIGHTS},
                versions={k:version(k) for k in ("andes","numpy","scipy","torch","scikit-learn")})


def check():
    doc = base.read(LOCK)
    if doc["inputs"] != inputs():
        raise ValueError("Code, training sources, weights or software changed")
    return doc


def draw():
    check()
    import andes
    p = OUT/"draw.json"
    if not p.exists():
        base.write(p, dict(lock=base.digest(LOCK), seed=secrets.randbits(32),
                           case=base.digest(Path(andes.get_case("ieee39/ieee39_full.xlsx")))))
    d = base.read(p)
    if d["lock"] != base.digest(LOCK) or d["case"] != base.digest(Path(andes.get_case("ieee39/ieee39_full.xlsx"))):
        raise ValueError("invalid draw")
    os.environ["P07_BLIND_RUNTIME"] = str(base.RUNTIME)
    plants = blind_panel._activate(base.RUNTIME)
    PANEL.mkdir(parents=True, exist_ok=True)
    blind_panel._recover_interrupted_staging(plants, PANEL, d["seed"], d["lock"], blocks=BLOCKS)
    plants._andes_record_task = blind_panel._task_worker
    seal = plants._generate_andes_panel(d["seed"], PANEL, {"closure_sha256":d["lock"]},
                                        workers=8, blocks=BLOCKS)
    path = OUT/"data_seal.json"
    if not path.exists():
        base.write(path, seal)
    if seal != base.read(path):
        raise ValueError("changed panel")


def decode(p):
    from scipy.ndimage import maximum_filter1d
    out = {}
    for c in pb.RANGES:
        score = p[:, c] if c != 3 else p[:, 3]+p[:, 6]
        out[c] = [(int(CLOCK[k]), float(score[k])) for k in
                  np.flatnonzero((score >= maximum_filter1d(score, size=13)) & (score > .003))]
    return out


def prepare(arrays, bank):
    isotropic = dict(bank, cov=np.eye(len(bank["cov"])))
    isotropic["weights"] = np.array([bank["signals"] * np.tile(np.arange(7) != p, len(pb.TAU))
                                     for p in range(8)])
    for a, probs in zip(arrays, learned(arrays), strict=True):
        pack = pb.scores(a, bank)
        unit = pb.scores(a, isotropic)
        raw = {arm:decode(p) for arm,p in probs.items()}
        raw.update(front=pb.propose(pack, False), isotropic=pb.propose(unit), paired=pb.propose(pack))
        yield pack, raw, unit


def cutoffs(records, arm):
    # Tune each family separately before cross-family arbitration.
    cuts = {}
    for c in pb.RANGES:
        candidates = []
        for (pack, raw, unit), truth in records:
            events = [e for e in truth if e["code"] == c or (c == 3 and e["code"] == 6)]
            times = set()
            for t,v in sorted(raw[arm][c], key=lambda item:-item[1]):
                if any(abs(t-t0) <= 36 for t0 in times):
                    continue
                times.add(t)
                match = next((e for e in events if abs(e["onset"]-t) <= 8), None)
                candidates.append((v, 1 if match else -4))
        scores = np.array(sorted(candidates, reverse=True))
        if len(scores) == 0:
            cuts[c] = 1e6
            continue
        ends = np.flatnonzero(np.r_[np.diff(scores[:, 0]) != 0, True])
        utility = scores[:, 1].cumsum()[ends]
        idx = int(utility.argmax())
        edge = ends[idx]
        last_in = scores[edge, 0]
        first_out = scores[edge+1, 0] if edge+1 < len(scores) else last_in
        cuts[c] = float((last_in+first_out)/2) if utility[idx] > 0 else 1e6
    return cuts


def decisions(record, cuts):
    pack, raw, unit = record
    return {arm:pb.output(unit if arm=="isotropic" else pack, raw[arm],
                          {int(k):v for k,v in cuts[arm].items()}, arm!="front")
            for arm in METHODS}


def score_one(truth, calls, block):
    truth = [dict(e, bus=int(e["source"][3:])) if e["code"] == 6 else e for e in truth]
    ev, extra = base.score(truth, calls)
    return dict(events=ev, extra=extra, failed=False, family="", block=block)


def freeze():
    if PANEL.exists() or (OUT/"draw.json").exists():
        raise ValueError("freeze must precede the new draw")
    OUT.mkdir(parents=True, exist_ok=True)
    np.savez(WORK/"bank.npz", **pb.train(development(False)))
    arrays, labels = zip(*development(True))
    study = list(zip(prepare(arrays, dict(np.load(WORK/"bank.npz"))), labels, strict=True))
    cuts = {arm:cutoffs(study, arm) for arm in METHODS}
    calibration = {arm:[] for arm in METHODS}
    for record, truth in study:
        for arm, calls in decisions(record, cuts).items():
            calibration[arm].append(score_one(truth, calls, 0))
    sums = {k:summarize(rows) for k,rows in calibration.items()}
    for k,s in sums.items():
        print(k,s["exact"],s["extra"],s["f1_observed"], cuts[k], flush=True)
    base.write(LOCK, dict(inputs=inputs(), cuts=cuts, calibration=sums, blocks=BLOCKS,
        development="All 30 andes7_comparison and first 15 torque_recovery blocks for fitting. "
                    "Remaining 15 torque_recovery blocks for calibration. Both archives previously examined.",
        design="Fresh reserved-pool ANDES draws. Same sites, new operating points and noise. "
               "No redraw. Abort incomplete campaign. Sealed predictions before opening labels. "
               "All controls learn the family. Common paired localization, observed gaps and suppression. "
               "Front ablation removes reversal at proposal and ranking. Pulse time is unknown.",
        metric="Forensic one-to-one +/-8 reports, class and all assets. Primary paired joint F1 "
               "vs each retrained control. Win only with higher F1 and no more extras than each. "
               "Report all 7 classes, quiet, physical-only with and without lines, onset ablation. "
               "Paired block bootstrap 12000 draws, pointwise percentile 95% intervals. "
               "Ablate reversal and separately replace torque covariance by identity. "
               "Secondary paired view removes PMU29 throughout, score physical and quiet records only. "
               "No independent-site, field, online or publication-superiority claim."))


def predict():
    check()
    seal = base.read(OUT/"data_seal.json")
    if seal["closure_sha256"] != base.digest(LOCK) or seal["sha256"]["pmu.npy"] != base.digest(PANEL/"pmu.npy"):
        raise ValueError("invalid panel seal")
    arrays = np.load(PANEL/"pmu.npy", allow_pickle=False, mmap_mode="r")
    cuts = base.read(LOCK)["cuts"]
    bank = dict(np.load(WORK/"bank.npz"))
    rows = [decisions(record, cuts) for record in prepare(arrays, bank)]
    masked = arrays.copy()
    masked[:, :, pb.SITES.index(29), :] = 0.
    without29 = [decisions(record, cuts) for record in prepare(masked, bank)]
    base.write(CALLS, dict(lock=base.digest(LOCK), panel=base.digest(OUT/"data_seal.json"),
                          rows=rows, without29=without29))


def grade():
    doc, seal = base.read(CALLS), base.read(OUT/"data_seal.json")
    if (doc["lock"] != base.digest(LOCK) or doc["panel"] != base.digest(OUT/"data_seal.json")
        or seal["sha256"]["design.json"] != base.digest(PANEL/"design.json")):
        raise ValueError("seal mismatch")
    if len(doc["rows"]) != seal["records"] or seal["blocks"] != BLOCKS:
        raise ValueError("coverage")
    planned = base.read(PANEL/"design.json")
    summary, blocks, outage = {}, {}, {}
    for arm in METHODS:
        rows = [score_one(r["truth"], pred[arm], r["block"])
                for r,pred in zip(planned, doc["rows"], strict=True)]
        m = summary[arm] = summarize(rows)
        outage[arm] = summarize([score_one(r["truth"], pred[arm], r["block"])
            for r,pred in zip(planned, doc["without29"], strict=True)
            if all(e["code"] <= 4 for e in r["truth"])])
        if m["scheduled"] != seal["event_slots"] or m["records"] != seal["records"]:
            raise ValueError("incomplete")
        blocks[arm] = []
        for k in range(BLOCKS):
            subset = [r for r in rows if r["block"] == k]
            events = [e for r in subset for e in r["events"]]
            extras = sum(len(r["extra"]) for r in subset)
            hits = sum(e["exact"] for e in events)
            nonline = sum(e["exact"] for e in events if e["code"] in (1,3,4))
            physical = sum(e["exact"] for e in events if e["code"] <= 4)
            calls = sum(bool(e["call"]) for e in events)+extras
            blocks[arm].append([len(events), calls, hits, extras, physical, nonline])
        print(arm, m["matched"], m["correct_class"], m["exact"], m["extra"], round(m["f1_observed"], 4))
    idx = np.random.default_rng(161226).integers(BLOCKS, size=(12000, BLOCKS))
    def boot(arm):
        n, calls, exact, *_ = np.array(blocks[arm])[idx].sum(1).T
        return 2*exact/(n+calls)
    contrasts = {}
    p = summary["paired"]
    for arm in METHODS[:-1]:
        u = summary[arm]
        gain = p["f1_observed"] - u["f1_observed"]
        contrasts[arm] = dict(gain=gain, extra_difference=p["extra"]-u["extra"],
            interval=np.percentile(boot("paired")-boot(arm), [2.5,97.5]).tolist(),
            passed=gain > 0 and p["extra"] <= u["extra"])
    result = dict(prediction_hash=base.digest(CALLS), metrics=summary, blocks=blocks, without29=outage,
                  columns=["events","calls","exact","extra","physical_exact","non_line_physical_exact"],
                  contrasts=contrasts, passed=all(contrasts[a]["passed"] for a in ARMS))
    if not RESULTS.exists():
        base.write(RESULTS, result)
    if base.read(RESULTS) != result:
        raise ValueError("regrade mismatch")


if __name__ == "__main__":
    task = sys.argv[1]
    if task != "draw":
        if NoPlant.forbidden.intersection(sys.modules):
            raise RuntimeError("simulator imported")
        sys.meta_path.insert(0, NoPlant())
    with threadpool_limits(limits=1, user_api="blas"):
        {"draw":draw, "freeze":freeze, "predict":predict, "grade":grade}[task]()
