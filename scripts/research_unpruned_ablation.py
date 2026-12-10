"""Exploratory post-result ablation on complete blocks 0 and 1 of the December 10 cohort."""
import json
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import research_group_refinement as refined
from cli.iekf_trial import digest, read, write
import numpy as np
from scipy.special import logsumexp


def initialize():
    refined.initialize(refined.PACKAGE / "observations.zip")
    # The sole ablation: admit all sites after the same switch detector accepts.
    refined._groups = {bus: list(range(1, 40)) for bus in range(1, 40)}


def outcomes(rows):
    return dict(n=len(rows), detected=sum(r["detected"] for r in rows),
                failures=sum(r.get("failure") is not None for r in rows),
                screened_correct=sum(r["screened_map"] == r["bus"] for r in rows),
                exhaustive_correct=sum(r["map"] == r["bus"] for r in rows),
                rescued=sum(r["map"] == r["bus"] and r["screened_map"] != r["bus"] for r in rows),
                lost=sum(r["map"] != r["bus"] and r["screened_map"] == r["bus"] for r in rows),
                exhaustive_map_excluded=sum(r["detected"] and r["map"] not in r["screened_group"] for r in rows),
                true_site_excluded=sum(r["detected"] and r["bus"] not in r["screened_group"] for r in rows),
                regions_cover=sum(r["bus"] in r["region90"] for r in rows),
                singletons=sum(len(r["region90"]) == 1 for r in rows),
                wrong_singletons=sum(len(r["region90"]) == 1 and r["bus"] not in r["region90"] for r in rows))


def audit(row, pred, screened):
    bus, record_id = row["bus"], row["id"]
    if (pred.get("detected"), pred.get("start"), pred.get("end")) != (
            screened.get("detected"), screened.get("start"), screened.get("end")):
        raise ArithmeticError("The identical detector did not reproduce the original clock.")
    group = screened["group"]
    out = dict(id=record_id, block=row["block"], context=row["context"], bus=bus,
               detected=bool(pred.get("detected")), failure=pred.get("failure"), onset=pred.get("start"),
               screened_group=group, screened_map=screened["map_site"], map=pred["map_site"],
               region90=pred["region90"])
    if not pred.get("detected") or pred.get("failure"):
        return out
    if pred["group"] != list(range(1, 40)):
        raise ArithmeticError("Incomplete candidate enumeration.")
    scores = np.asarray(pred["log_likelihood"])
    ranking = sorted(range(1, 40), key=lambda b: (-scores[b-1], b))
    if "log_likelihood" in screened:
        if not np.allclose(scores[np.subtract(group, 1)], screened["log_likelihood"], rtol=0, atol=1.e-6):
            raise ArithmeticError("A shared candidate differs from its sealed screened replay.")
    total = logsumexp(scores)
    out.update(runner_up=ranking[1], map_probability=float(np.exp(scores[ranking[0]-1]-total)),
               log_odds_map_runner=float(scores[ranking[0]-1]-scores[ranking[1]-1]),
               log_mass_screened_group=float(logsumexp(scores[np.subtract(group, 1)])-total))
    if bus:
        rivals = np.delete(scores, bus-1)
        out.update(true_rank=ranking.index(bus)+1,
                   true_probability=float(np.exp(scores[bus-1]-total)),
                   log_true_probability=float(scores[bus-1]-total),
                   log_odds_true_vs_all=float(scores[bus-1]-logsumexp(rivals)))
    return out


def main():
    begun = time.perf_counter()
    package = refined.PACKAGE
    target = package/"unpruned_ablation.json"
    if target.exists():
        raise FileExistsError("The exploratory ablation has already been archived.")
    refined.verify()
    receipt = read(package/"refinement_receipt.json")
    if receipt["predictions"] != digest(package/"refinement_predictions.json"):
        raise ValueError("Archived screened predictions do not match their prior seal.")
    if receipt["observations"] != digest(package/"observations.zip"):
        raise ValueError("Archive differs from the screened cohort.")
    screened = read(package/"refinement_predictions.json")
    manifest = {r["id"]: r.get("sha") for r in read(package/"reader_inputs.json")["records"]}
    design = [r for r in read(package/"design.json")["records"] if r["block"] in (0, 1)]
    if len(design) != 28:
        raise ValueError("Expected fourteen records in each of blocks 0 and 1.")
    tasks = [(r["id"], manifest[r["id"]]) for r in design]
    pred = {}
    with ProcessPoolExecutor(5, initializer=initialize) as pool:
        futures = [pool.submit(refined.score_record, task) for task in tasks]
        for future in as_completed(futures):
            record_id, value = future.result()
            pred[record_id] = value
            print(f"Completed {len(pred)}/{len(design)} in {time.perf_counter()-begun:.0f} seconds", flush=True)
    rows = [audit(r, pred[r["id"]], screened[r["id"]]) for r in design]
    faults = [r for r in rows if r["bus"]]
    controls = [r for r in rows if not r["bus"]]
    result = dict(status="Exploratory after the original full-cohort results; no retuning.",
                  workers=5, blocks=[0, 1], source_sha256=digest(Path(__file__)),
                  screened_receipt_sha256=digest(package/"refinement_receipt.json"),
                  faults=outcomes(faults), controls=outcomes(controls),
                  by_site={b:outcomes([r for r in faults if r["bus"]==b]) for b in sorted({r["bus"] for r in faults})},
                  by_block={b:outcomes([r for r in faults if r["block"]==b]) for b in (0,1)},
                  ledger=rows)
    write(target, result)
    print(json.dumps(dict(faults=result["faults"], controls=result["controls"])), flush=True)


if __name__ == "__main__":
    main()
