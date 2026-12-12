"""Prospective recovery transfer, calibration, blind reading and paired grading."""
import argparse
from collections import Counter
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import continuation_panel as panel
from models import continuation_torque as method
import numpy as np
from scipy.stats import binomtest
from threadpoolctl import threadpool_limits

plant, previous, m = panel.plant, panel.previous, method.m
DEST, PLAN, METHOD, CAL = panel.DEST, panel.PLAN, panel.METHOD, panel.CAL
BANK = DEST/"bank.npz"
FILES = ("cli/continuation_trial.py", "cli/continuation_panel.py", "models/continuation_torque.py")


def training():
    groups = {line: [] for line in panel.SOURCE_LINES}
    archives = {}
    seeds = {r["parent"]["native_seed"] for r in plant.read(PLAN)["rows"]}
    n_scheduled = 0
    for provider, source, splits in [(plant, plant.PLAN, ("train", "cal", "test")),
                                      (previous, previous.LOCK, ("cal", "test"))]:
        rows = plant.read(source)["rows"]
        for split in splits:
            chosen = [r for r in rows if r["split"]==split and r["context"]!="quiet" and r["bus"]==0]
            needed = {r[k] for r in chosen for k in ("id", "masked")}
            observed = {i: obs for i, obs in provider.reports(split) if i in needed}
            assert set(observed)==needed
            index = provider.DEST/(split+"_generation.json")
            archives[index.relative_to(ROOT).as_posix()] = plant.digest(index)
            for r in chosen:
                seed = r["parent"]["native_seed"]
                assert r["context"] in groups and seed not in seeds
                seeds.add(seed)
                n_scheduled += 1
                full, gap = observed[r["id"]], observed[r["masked"]]
                if full is not None and gap is not None:
                    groups[r["context"]].append((full, panel.remove_pmu29(full), gap))
    return groups, archives, n_scheduled


def fit():
    previous.base.block_plant()
    reader = previous.check()
    model = reader.model
    groups, archives, scheduled = training()
    physics = method.physical_basis(previous.base.CorotatingGrid(previous.base.GRID), model)
    grams = {}
    for line, held in groups.items():
        space, time = method.empirical_basis(case[0] for other, cases in groups.items() if other!=line for case in cases)
        blocks = []
        for case in held:
            for observation in case:
                y, mask = m.coordinates(observation)
                paths, _ = method.forecasts(y[:m.START], mask[:m.START], model, space, time, physics)
                obs, valid = method.innovations(y, mask)
                errors = obs-(paths[1:,1:]-m.AR*paths[1:,:-1])
                G = method.gram(errors, valid, model["cov"])
                blocks.append(G/max(G[0,0], 1e-9))
        grams[line] = np.mean(blocks, axis=0)
    G = np.mean(list(grams.values()), axis=0)
    dw, pw = method.learn_weights(G, 2), method.learn_weights(G, 4)
    space, time = method.empirical_basis(case[0] for cases in groups.values() for case in cases)
    with BANK.open("xb") as stream:
        np.savez_compressed(stream, space=space, time=time, data_w=dw, phys_w=pw, **physics)
    plant.write(METHOD, dict(plan=plant.digest(PLAN), bank=plant.digest(BANK), parent=plant.digest(previous.LOCK),
        source=plant.old.code_hash(FILES), development_archives=archives, scheduled_controls=scheduled,
        usable={k:len(v) for k,v in groups.items()}, candidates=method.NAMES, data_weights=dw.tolist(),
        physics_weights=pw.tolist(), grams={k:v.tolist() for k,v in grams.items()},
        fit="Cross-fit the spatial and temporal empirical continuation bases leaving each of four lines out. "
            "Minimize post-prefix masked common-angle-projected AR innovation energy on no-torque controls, "
            "normalized by the spatial-data energy per view, averaged equally across lines. Simplex ridge .005 "
            "toward spatial data. Static network model for all five switch candidates, no target observations. "
            "The three arms share the frozen empirical torque source likelihood and actual reporting masks.",
        calibration="Per arm and observed mask use rank 36/39 of block worst true-source deficit and of "
                    "no-torque detection score. Failed cases count as infinity. An empty source acceptance "
                    "set defers to both sources. No-torque controls excluded from singleton numerator.",
        primary="Primary comparison post_physics vs post_data, pooled full+absent within each of 48 blocks. "
                "Require positive gain on both correct forced ranks and correct detected singletons, "
                "two-sided exact block sign p<.05 for each, no increase in wrong singleton or control alarms. "
                "Also report original references, each mask and temporary gap. Paired 95% percentile intervals "
                "by 20000 block resamples with seed 281903. Diagnostic: matched no-torque residual energy." ))


def check():
    doc = plant.read(METHOD)
    if (doc["plan"]!=plant.digest(PLAN) or doc["bank"]!=plant.digest(BANK) or
            doc["source"]!=plant.old.code_hash(FILES) or doc["parent"]!=plant.digest(previous.LOCK)):
        raise ValueError("method changed")
    with np.load(BANK, allow_pickle=False) as archive:
        bank = dict(archive)
    return previous.check(), bank


def limits():
    doc = plant.read(CAL)
    if doc["method"]!=plant.digest(METHOD) or doc["predictions"]!=plant.digest(DEST/"cal_predictions.json"):
        raise ValueError("calibration changed")
    return doc["thresholds"]


def predict(split):
    previous.base.block_plant()
    reader, bank = check()
    thresholds = limits() if split=="test" else None
    results = []
    for rid, report in panel.reports(split):
        row = dict(id=rid)
        if report is None:
            row["failure"] = "ANDES generation"
        else:
            try:
                row.update(method.read_record(report, reader, bank))
                if thresholds:
                    row["arms"] = {a:previous.base.publish(r, thresholds[a][row["view"]])
                                   for a,r in row["arms"].items()}
            except (ArithmeticError, ValueError, np.linalg.LinAlgError) as exc:
                row["failure"] = repr(exc)
        results.append(row)
    plant.write(DEST/(split+"_predictions.json"), dict(method=plant.digest(METHOD),
        calibration=plant.digest(CAL) if thresholds else None, generation=plant.digest(DEST/(split+"_generation.json")),
        rows=results))


def joined(split):
    pred = plant.read(DEST/(split+"_predictions.json"))
    truth = panel.metadata(split)
    assert (pred["method"]==plant.digest(METHOD) and pred["generation"]==plant.digest(DEST/(split+"_generation.json"))
            and pred["calibration"]==(plant.digest(CAL) if split=="test" else None)
            and sorted(truth)==sorted(r["id"] for r in pred["rows"]))
    for r in pred["rows"]:
        t = truth[r["id"]]
        assert (t["context"] in panel.SOURCE_LINES if split=="cal" else t["context"]==panel.TARGET)
        assert "failure" in r or t["view"]==r["view"]
        yield t,r


def calibrate():
    rows = list(joined("cal"))
    thresholds = {}
    for a in method.ARMS:
        thresholds[a] = {}
        for v in panel.VIEWS:
            by_block = [[] for _ in range(panel.SIZES["cal"])]
            for t,r in rows:
                if t["view"]==v:
                    by_block[t["block"]].append((t["bus"], r.get("arms", {}).get(a)))
            scores, controls = [], []
            for block in by_block:
                assert sorted(b for b,_ in block)==[0,35,36]
                scores.append(max(np.inf if r is None else r["score"]*(-1 if b==35 else 1) for b,r in block if b))
                controls.append(next(np.inf if r is None else r["detection"] for b,r in block if not b))
            def threshold(x):
                q = sorted(x)[35]
                return q if np.isfinite(q) else None
            thresholds[a][v] = dict(source=threshold(scores), detect=threshold(controls))
    plant.write(CAL, dict(method=plant.digest(METHOD), predictions=plant.digest(DEST/"cal_predictions.json"),
                          rank=[36,39], thresholds=thresholds))


def counts(rows, arm):
    out = Counter(dict(torques=0, controls=0, failures=0, rank=0, singleton=0, wrong_singleton=0,
                       both=0, detected=0, alarm=0, bus35_rank=0, bus36_rank=0))
    for t, r in rows:
        b = t["bus"]
        out["torques" if b else "controls"] += 1
        if "failure" in r:
            out["failures"] += 1
            continue
        p = r["arms"][arm]
        if b:
            out["detected"] += p["detected"]
            out["rank"] += p["bus"]==b
            out[f"bus{b}_rank"] += p["bus"]==b
            out["singleton"] += p["sites"]==[b]
            out["wrong_singleton"] += len(p["sites"])==1 and p["sites"]!=[b]
            out["both"] += len(p["sites"])==2
        else:
            out["alarm"] += p["detected"]
    return dict(out)


def grade():
    check()
    limits()
    rows = list(joined("test"))
    summary = {}
    for v in panel.VIEWS:
        subset = [(t,r) for t,r in rows if t["view"]==v]
        controls = [r for t,r in subset if not t["bus"] and "failure" not in r]
        summary[v] = dict(arms={a:counts(subset,a) for a in method.ARMS}, available_controls=len(controls),
                          recognized=sum(r["inferred_line"]==[26,29] for r in controls),
                          median_energy={a:float(np.median([r["energy"][a] for r in controls])) for a in method.ARMS},
                          median_paired_ratio={a:float(np.median([r["energy"][a]/max(r["energy"]["post_data"],1e-9)
                                              for r in controls])) for a in method.ARMS})
    n = panel.SIZES["test"]
    samples = np.random.default_rng(281903).integers(0,n,(20000,n))
    paired = {}
    for comparison in ("post_data","references"):
        stats = {}
        for key in ("rank","singleton","alarm","wrong_singleton"):
            delta = []
            for i in range(n):
                block = [(t,r) for t,r in rows if t["block"]==i and t["view"] in ("full","absent")]
                assert len(block)==6
                delta.append(counts(block,"post_physics")[key]-counts(block,comparison)[key])
            d = np.array(delta)
            wins, losses = int((d>0).sum()), int((d<0).sum())
            denom = 2 if key=="alarm" else 4
            stats[key] = dict(net=int(d.sum()), wins=wins, losses=losses, ties=n-wins-losses,
                              p=float(binomtest(wins,wins+losses).pvalue) if wins+losses else 1.,
                              difference_pp=float(d.mean()*100/denom),
                              ci95_pp=np.percentile(d[samples].mean(axis=1)*100/denom,[2.5,97.5]).tolist())
        paired[comparison] = stats
    s = paired["post_data"]
    success = all(s[k]["net"]>0 and s[k]["p"]<.05 for k in ("rank","singleton")) and all(
        s[k]["net"]<=0 for k in ("alarm","wrong_singleton"))
    return dict(test_predictions=plant.digest(DEST/"test_predictions.json"), by_view=summary, paired=paired,
                superiority=success)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("design","fit","cal-generate","cal-predict","calibrate","test-generate",
                                           "test-predict","grade","verify"))
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    with threadpool_limits(limits=1):
        if args.action=="design": panel.design()
        elif args.action=="fit": fit()
        elif args.action.endswith("-generate"): panel.generate(args.action.split("-")[0], args.workers)
        elif args.action.endswith("-predict"): predict(args.action.split("-")[0])
        elif args.action=="calibrate": calibrate()
        elif args.action=="grade": plant.write(DEST/"results.json", grade())
        else:
            assert grade()==plant.read(DEST/"results.json")
            print("Verified frozen comparison and paired results.")
