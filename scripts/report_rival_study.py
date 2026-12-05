"""Recount the sealed seven-class comparisons and trace the learned reader's losses."""
from __future__ import annotations

import os
for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[key] = "1"

import argparse
import json
from pathlib import Path
import sys
import zipfile

import joblib
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli.rival_study import WORK, sha, save, inputs
from scripts.summarize_review_validation import audit
from reproducibility import bootstrap

METHODS = ("bank-cached", "trees", "rival-physical", "rival-hybrid")
PRINT_NAMES = ("Response bank", "Refitted ExtraTrees", "Physical profiles", "Calibrated profiles")


def render_tables(summary, target):
    methods = summary["methods"]
    totals = {m["counts"]["events"] for m in methods.values()}
    if len(totals) != 1:
        raise ValueError("The four readers must have a shared event denominator")
    lines = [r"\begin{tabular}{@{}lrrrrr@{}}\toprule",
             r"Reader & Det. & Family & Exact & Macro-F1 & Extra\\\midrule"]
    for name, label in zip(METHODS, PRINT_NAMES, strict=True):
        counts = methods[name]["counts"]
        f1 = methods[name]["point_metrics"]["macro_f1"]
        lines.append(f"{label} & {counts['detected']} & {counts['family']} & {counts['joint']} & {f1:.3f} & {counts['extras']}"+r"\\")
    lines.append(r"\bottomrule\end{tabular}")
    (target/"rival_elapsed.tex").write_text("\n".join(lines)+"\n",encoding="utf-8")
    (target/"rival_metrics.tex").write_text(
        f"\\newcommand{{\\RivalEventCount}}{{{totals.pop()}}}\n"
        f"\\newcommand{{\\RivalRecordCount}}{{{summary['records']}}}\n",encoding="utf-8")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def trace(model, raw, design, ledgers):
    from bayes_v3.release import _event_match, _source_exact
    from models.rival_reader import FIRST, CADENCE, _extract
    groups = {}
    for i, (record, row, ledger) in enumerate(zip(raw, design, ledgers, strict=True)):
        pubs = np.arange(FIRST, len(record), CADENCE)
        feat, sites, _ = _extract(model.evidence, record, pubs, model.channels)
        scores = model._score_features(feat, "hybrid")
        scores[sites == ""] = -np.inf
        winners = 1 + scores[:,1:].argmax(axis=1)
        matches, _ = _event_match(row["truth"], ledger["alarms"], 30., 1.5)
        for event, alarm in matches:
            code = int(event["code"])
            eligible = (pubs >= event["onset"]) & (pubs <= event["onset"]+45)
            correct_site = sites[:,code] == event["source"]
            if code == 6:
                correct_site &= sites[:,5] == event["pmu"]
            hit = alarm is not None and alarm["code"] == code and _source_exact(event,alarm)
            groups.setdefault(str(code), []).append(dict(record=i, onset=event["onset"], source=event["source"],
                any_correct_site_given_family=bool(np.any(eligible & correct_site)),
                any_correct_winner_and_sites=bool(np.any(eligible & correct_site & (winners==code))),
                any_correct_winner_sites_above_cut=bool(np.any(eligible & correct_site & (winners==code)
                                                               & (scores[:,code] >= model.thresholds["hybrid"]))),
                delivered_exact=bool(hit)))
    stages = ("any_correct_site_given_family","any_correct_winner_and_sites","any_correct_winner_sites_above_cut","delivered_exact")
    return dict(scope="Post-hoc availability of an exact candidate at ANY eligible observation time; true onset selects diagnostic window only. Delivery uses the original sealed elapsed-time match.",
                by_class={c:dict(events=len(rows), **{s:sum(int(r[s]) for r in rows) for s in stages}) for c,rows in groups.items()},
                events=groups)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", type=Path, default=WORK)
    p.add_argument("--output", type=Path, default=ROOT/"reproducibility/rival_study/observer")
    p.add_argument("--tables", type=Path, default=ROOT/"tables/generated")
    args = p.parse_args()
    work, target = args.work, args.output
    freeze = read(work/"fit_freeze.json")
    if any(sha(ROOT/k)!=v for k,v in freeze["sources"].items()) or any(sha(work/k)!=v for k,v in freeze["weights"].items()):
        raise ValueError("Frozen algorithm or fit changed")
    if inputs(work/"seven/cal") != freeze["held_development_inputs"]:
        raise ValueError("Held development measurements or truth changed")
    bootstrap.activate()
    design = read(work/"seven/cal/design.json")
    target.mkdir(parents=True, exist_ok=False)
    args.tables.mkdir(parents=True, exist_ok=True)
    summaries = {}
    for method in METHODS:
        folder = work/"elapsed"/method
        checked = audit(folder)
        if checked["clock"]!="elapsed" or checked["delivery"]!="fifo" or len(checked["inputs"]["rows"])!=len(design):
            raise ValueError("Comparison requires a complete elapsed FIFO replay")
        if (checked["cpu_lanes"] != freeze["hardware_lanes"] or
                checked["inputs"]["pmu"] != freeze["held_development_inputs"]["pmu.npy"] or
                checked["inputs"]["design"] != freeze["held_development_inputs"]["design.json"] or
                checked["inputs"]["rows"] != list(range(len(design)))):
            raise ValueError("Different hardware lanes or input data")
        score = read(folder/"scores.json")
        subset = {k:score[k] for k in ("point_metrics","counts","by_class","extras_by_code","extras_by_recovery","block_counts","confusion","failures")}
        subset.update(max_backlog=checked["backlog_reports"], record_compute_seconds=checked["aggregate_compute_seconds"],
                      call_seconds=checked["call_seconds"], constructor_seconds=checked["constructor_seconds"],
                      source_snapshot_sha=checked["source_snapshot_zip_sha256"], prediction_seal_sha=sha(folder/"prediction_seal.json"))
        summaries[method] = subset
        with zipfile.ZipFile(target/(method+"-alarms.zip"), "x", compression=zipfile.ZIP_DEFLATED) as z:
            for i in range(len(design)):
                row = read(folder/f"{i:04d}.json")
                z.writestr(f"{i:04d}.json",json.dumps({k:row.get(k) for k in ("record","method","status","alarms","cpu","compute_seconds","failure")},allow_nan=False))
    score = summaries["rival-hybrid"]
    achieved = (score["failures"]==0 and score["counts"]["extras"]<=7 and
                all(score["point_metrics"][key]>=.96 for key in ("detection","family","joint","macro_f1")))
    comparison = dict(scope="Matched development, two operating blocks; known asset catalogue; no blind draw.",
        promoted=False, meets_development_gate=achieved, independent_test_run=False, records=len(design),
        operating_blocks=len(set(r["block"] for r in design)), methods=summaries)
    save(target/"comparison.json", comparison)
    render_tables(comparison, args.tables)
    model = joblib.load(work/"weights/rival/rival.joblib")
    ledgers = [read(work/"elapsed/rival-hybrid"/f"{i:04d}.json") for i in range(len(design))]
    save(target/"delivery_trace.json", trace(model,np.load(work/"seven/cal/pmu.npy",mmap_mode="r"),design,ledgers))
    for name, digest in freeze["weights"].items():
        if name.endswith("fit.json"):
            (target/(Path(name).parent.name+"-fit.json")).write_bytes((work/name).read_bytes())
    for path in (work/"fit_freeze.json",work/"seven/receipt.json",work/"estimation/split.json"):
        (target/path.name).write_bytes(path.read_bytes())
    save(target/"labels.json", [{k:r[k] for k in ("block","parent","arm","truth")} for r in design])
    print(json.dumps({m:r["point_metrics"] for m,r in summaries.items()},indent=2))


if __name__ == "__main__":
    main()
