"""Complete the exploratory pilot unchanged on the other six paired blocks.

Specification fixed before running this extension on blocks 2 through 7. The
original cohort and screened outcomes had already been inspected. Five workers
score all fourteen records in each of these six blocks. The archived pilot
ledger for blocks 0 and 1 is reused without rerunning any of its 28 records.
The physical model, detector, replay, priors and decision rules are inherited
from the pilot. Outcomes are summarized by block, site, noise and context.
"""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import research_unpruned_ablation as pilot
from cli.iekf_trial import digest, read, write


PILOT_SOURCE = "fa867c033eaced2d262e08dabb3d988f2fb86b1feb8c5189c8e02c0458baf5aa"
PILOT_RESULTS = "09563d7acf1d23a13ad6ae6689c01bb9b70bc6963a52df681cc11d4354d7cecf"


def rates(rows):
    counts = pilot.outcomes(rows)
    scored = [r for r in rows if "true_rank" in r]
    counts["true_rank_histogram"] = dict(sorted(Counter(r["true_rank"] for r in scored).items()))
    counts["forced_site_histogram"] = dict(sorted(Counter(r["map"] for r in scored).items()))
    if scored:
        odds = [r["log_odds_true_vs_all"] for r in scored]
        counts["log_odds_true_vs_all_range"] = [min(odds), max(odds)]
    return counts


def main():
    start = time.perf_counter()
    refined = pilot.refined
    package = refined.PACKAGE
    target = package/"unpruned_complete.json"
    if target.exists():
        raise FileExistsError("The exploratory extension has already been archived.")
    refined.verify()
    pilot_path = package/"unpruned_ablation.json"
    if digest(pilot_path) != PILOT_RESULTS or digest(Path(pilot.__file__)) != PILOT_SOURCE:
        raise ValueError("The archived pilot ledger or code differs from the fixed extension.")
    receipt = read(package/"refinement_receipt.json")
    for key, name in (("predictions","refinement_predictions.json"), ("observations","observations.zip"),
                      ("public_manifest","reader_inputs.json")):
        if receipt[key] != digest(package/name):
            raise ValueError(f"Archive differs from the prior refinement seal: {name}")
    screened = read(package/"refinement_predictions.json")
    manifest = {r["id"]: r.get("sha") for r in read(package/"reader_inputs.json")["records"]}
    cohort = read(package/"design.json")["records"]
    previous = read(pilot_path)["ledger"]
    extension = [r for r in cohort if r["block"] in range(2,8)]
    if len(extension) != 84 or len(previous) != 28 or len(cohort) != 112:
        raise ValueError("Expected an extension of 84 records and an unchanged 28-record pilot.")
    tasks = [(r["id"], manifest[r["id"]]) for r in extension]
    predictions = {}
    with ProcessPoolExecutor(5, initializer=pilot.initialize) as pool:
        futures = [pool.submit(refined.score_record, task) for task in tasks]
        for future in as_completed(futures):
            record_id, value = future.result()
            predictions[record_id] = value
            if len(predictions) % 7 == 0:
                print(f"Completed {len(predictions)}/84 in {time.perf_counter()-start:.0f} s", flush=True)
    extension_rows = [pilot.audit(r, predictions[r["id"]], screened[r["id"]]) for r in extension]
    rows = previous + extension_rows
    if {r["id"] for r in cohort} != {r["id"] for r in rows}:
        raise ArithmeticError("Cohort and combined ledger memberships differ.")
    lookup = {r["id"]: r for r in cohort}
    faults = [r for r in rows if r["bus"]]
    controls = [r for r in rows if not r["bus"]]
    def grouped(field):
        levels = sorted({lookup[r["id"]][field] for r in faults})
        return {k: rates([r for r in faults if lookup[r["id"]][field]==k]) for k in levels}
    summary = dict(status="Exploratory extension after cohort inspection; unchanged pilot algorithm.",
                   workers=5, new_blocks=list(range(2,8)), inherited_blocks=[0,1],
                   source_sha256=digest(Path(__file__)), pilot_source_sha256=PILOT_SOURCE,
                   pilot_results_sha256=PILOT_RESULTS, refinement_receipt=digest(package/"refinement_receipt.json"),
                   faults=rates(faults), controls=rates(controls),
                   new_faults=rates([r for r in extension_rows if r["bus"]]),
                   by_bus=grouped("bus"), by_block=grouped("block"), by_added_rho=grouped("rho"),
                   by_context=grouped("context"), by_inertia=grouped("inertia"), extension_ledger=extension_rows)
    write(target, summary)
    print(json.dumps({"faults":summary["faults"],"controls":summary["controls"]}), flush=True)


if __name__ == "__main__":
    main()
