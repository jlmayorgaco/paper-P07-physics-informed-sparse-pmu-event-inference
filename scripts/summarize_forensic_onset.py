"""Audit sealed paired reconstructions; generate the P07 report-resolution table."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import forensic_stress as stress


def summarize(freeze, inputs, results):
    document = stress.json_read(freeze)
    truth_by_parent = {p["name"]: p["truth"] for p in document["parents"]}
    manifest = stress.json_read(inputs / "inputs.json")
    seal = stress.json_read(results / "seal.json")
    scores = stress.json_read(results / "scores.json")
    digest = stress.base.sha
    if (digest(freeze) != seal["freeze_sha256"] or digest(freeze) != manifest["freeze_sha256"]
            or digest(inputs / "inputs.json") != seal["inputs_sha256"]
            or digest(results / "native_audit.json") != seal["native_audit_sha256"]):
        raise ValueError("campaign digest mismatch")
    expected = {arm+"_"+parent for arm in document["arms"] for parent in truth_by_parent}
    for rows in (manifest["records"], seal["predictions"], scores["records"]):
        if len(rows) != len(expected) or {r["record"] for r in rows} != expected:
            raise ValueError("missing or duplicate records")
    for r in manifest["records"]:
        if "failure" not in r and digest(inputs / (r["record"]+".npy")) != r["sha256"]:
            raise ValueError("observation digest mismatch")
    records = {r["record"]: r for r in scores["records"]}
    cases, bounds = [], []
    totals, by_class = {}, {}
    for arm in document["arms"]:
        totals[arm] = {method: Counter() for method in stress.METHODS}
        by_class[arm] = {method: {str(c): Counter() for c in range(1, 8)} for method in stress.METHODS}
    failed = []
    target_classes = (1, 4)
    for s in seal["predictions"]:
        name, arm, parent = s["record"], s["arm"], s["parent"]
        if name != arm+"_"+parent:
            raise ValueError("record identity mismatch")
        file = results / (name+".json")
        if digest(file) != s["sha256"]:
            raise ValueError("prediction digest mismatch")
        prediction, rec = stress.json_read(file), records[name]
        truth = truth_by_parent[parent]
        if (truth != rec["truth"] or rec["parent"] != parent or rec["arm"] != arm
                or rec.get("failure") != prediction.get("failure")):
            raise ValueError("scores use a different record or failure state")
        if "failure" in prediction:
            failed.append(name)
        else:
            bounds.append(prediction["pruning"]["bound"])
            if not prediction["pruning"]["exhaustive_map_agrees"]:
                raise ValueError("catalogue MAP mismatch")
        for m in stress.METHODS:
            calls = prediction[m]
            score = stress.score_events(calls, truth)
            if score != rec[m]:
                raise ValueError("stored score differs from sealed predictions")
            totals[arm][m].update({k: score[k] for k in stress.TOTAL_FIELDS})
            totals[arm][m]["quiet_extras"] += score["extras"] if not truth else 0
            for event in truth:
                c = event["code"]
                match = next((x for x in score["matches"] if x["truth"] == event), None)
                tally = by_class[arm][m][str(c)]
                tally["events"] += 1
                tally["detected"] += int(bool(match))
                tally["class"] += int(bool(match and match["correct_class"]))
                tally["exact"] += int(bool(match and match["exact"]))
                if c not in target_classes:
                    continue
                candidates = {e["onset"] for h in prediction.get("histories", []) for e in h["events"]
                              if e["code"] == c and event["source"] == e["source"]
                              and abs(e["onset"] - event["onset"]) <= 8}
                cases.append(dict(record=name, arm=arm, method=m, code=c, source=event["source"],
                                  truth_onset=event["onset"], eligible_candidate_onsets=sorted(candidates),
                                  prediction=match["prediction"] if match else None,
                                  onset_error=match["onset_error"] if match else None,
                                  exact=bool(match and match["exact"])))
    for arm, methods in totals.items():
        for m, tally in methods.items():
            if any(scores["totals"][arm][m][k] != tally[k] for k in stress.TOTAL_FIELDS):
                raise ValueError("arm totals differ")
            class_counts = {c: row["events"] for c, row in by_class[arm][m].items()}
            if class_counts != {"1": 2, "2": 1, "3": 1, "4": 2, "5": 1, "6": 1, "7": 1}:
                raise ValueError("scored records do not span the prescribed event set")
    return dict(freeze_sha256=digest(freeze), scores_sha256=digest(results / "scores.json"),
                parents=len(truth_by_parent), records=len(expected), failed=failed, totals=totals,
                by_class=by_class, target_events=cases,
                primary_met=all(c["exact"] for c in cases),
                largest_pruning_bound=max(bounds, default=None), audited_records=len(bounds),
                native_schedules=seal["native_schedules"], wall_seconds=seal["wall_seconds"])


def latex(summary):
    labels = dict(nominal="Nominal", noise="Noise", inertia="Inertia", joint="Both")
    lines = [r"\begin{tabular}{lrrrrr}\toprule",
             r"Arm & Fault & Load & Det. & Exact & Extra\\\midrule"]
    for arm, methods in summary["totals"].items():
        def pair(data):
            return "/".join(str(data(m)) for m in stress.METHODS)

        sites = [pair(lambda m: summary["by_class"][arm][m][c]["exact"]) for c in ("1", "4")]
        overall = [pair(lambda m: methods[m][k]) for k in ("detected", "exact", "extras")]
        lines.append(" & ".join([labels[arm], *sites, *overall])+r"\\")
    return "\n".join([*lines, r"\bottomrule\end{tabular}", ""])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("freeze", "inputs", "results", "summary", "table"):
        parser.add_argument("--"+name, type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    summary = summarize(args.freeze, args.inputs, args.results)
    for path, contents in ((args.summary, json.dumps(summary, indent=2, allow_nan=False)+"\n"),
                           (args.table, latex(summary))):
        if args.check:
            if path.read_text(encoding="utf-8") != contents:
                raise ValueError(f"{path} differs from sealed campaign")
        else:
            with path.open("x", encoding="utf-8", newline="\n") as handle:
                handle.write(contents)


if __name__ == "__main__":
    main()
