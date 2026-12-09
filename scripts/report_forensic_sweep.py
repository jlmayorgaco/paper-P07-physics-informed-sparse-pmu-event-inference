"""Summarize the sealed event matches and coverage of the nonlinear candidate ledger."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "reproducibility/forensic_sweep"


def metrics(rows):
    events = [e for r in rows for e in r["events"]]
    return dict(
        records=len(rows),
        failures=sum(r["failure"] for r in rows),
        events=len(events),
        detected=sum(bool(e["call"]) for e in events),
        classified=sum(e["code"] == e["call"].get("code") for e in events),
        exact=sum(e["exact"] for e in events),
        extras=sum(len(r["extras"]) for r in rows),
        bus8_exact=sum(r["exact_bus8"] for r in rows),
        bus8_false=sum(r["false_bus8"] for r in rows),
    )


def summarize():
    receipt = json.loads((PACKAGE / "receipt.json").read_text())
    for name, sha in receipt.items():
        if hashlib.sha256((PACKAGE / name).read_bytes()).hexdigest() != sha:
            raise ValueError("archive digest differs: " + name)
    scores = json.loads((PACKAGE / "scores.json").read_text())
    doc = json.loads((PACKAGE / "freeze.json").read_text())
    if len(scores) != len(doc["parents"]) * len(doc["arms"]) * len(doc["methods"]):
        raise ValueError("incomplete score table")
    totals = {m: metrics([r for r in scores if r["method"] == m]) for m in doc["methods"]}
    per_arm = {
        a: {m: metrics([r for r in scores if r["method"] == m and r["arm"] == a]) for m in doc["methods"]}
        for a in doc["arms"]
    }
    matrix = {}
    coverage = {m: Counter() for m in doc["methods"] if m != "legacy"}
    for arm in doc["arms"]:
        with zipfile.ZipFile(PACKAGE / (arm + ".zip")) as archive:
            for row in scores:
                method = row["method"]
                if row["arm"] != arm or method == "legacy":
                    continue
                result = (
                    {}
                    if row["failure"]
                    else json.loads(archive.read(row["record"] + "/sweep/decisions.json"))
                )
                ledger = result.get("methods", {}).get(method, {}).get("histories", [])
                events = [r for hist in ledger for r in hist["history"]]
                for e in row["events"]:
                    if e["code"] == 5:
                        continue
                    code = 3 if e["code"] == 6 else e["code"]
                    close = [r for r in events if abs(e["onset"] - r["onset"]) <= 8]
                    counts = coverage[method]
                    counts["target"] += 1
                    counts["onset"] += int(bool(close))
                    counts["class_time"] += int(any(r["key"][0] == code for r in close))
                    counts["class_site_time"] += int(any(r["key"] == [code, e["i"], e["j"]] for r in close))
    for p in doc["parents"]:
        subset = [
            r for r in scores if r["method"] == "full_uncertain" and r["record"].endswith("_" + p["name"])
        ]
        matrix[p["name"]] = metrics(subset)
    return dict(
        totals=totals, per_arm=per_arm, nonlinear_candidate_coverage=coverage, full_by_parent=matrix
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    data = summarize()
    print(json.dumps(data["totals"], indent=2))
    if args.output:
        with args.output.open("x", encoding="utf8", newline="\n") as f:
            f.write(json.dumps(data, indent=2) + "\n")
