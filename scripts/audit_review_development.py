"""Audit revision development evidence without refitting or drawing test data.

Recount old sealed CAL predictions against the corrected successor labels.
This is retrospective development evidence, never an independent test.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def audit(old, successor):
    from reproducibility.bootstrap import activate
    activate()
    from bayes_v3.release import _score_reader
    from cli.calibrate_policy import _score_threshold
    folds = {}
    parents = {}
    for split in ("train", "cal"):
        folder = successor / "development_balanced" / split
        rows = load(folder / "design.json")
        parents[split] = {str(row["parent"]) for row in rows}
        folds[split] = {"views": len(rows), "parents": len(parents[split]),
                       "events": sum(len(row["truth"]) for row in rows),
                       "class_counts": dict(Counter(str(e["code"]) for row in rows for e in row["truth"])),
                       "sha256": {name: sha(folder / name) for name in ("pmu.npy", "design.json", "manifest.json")}}
    if parents["train"] & parents["cal"]:
        raise ValueError("TRAIN and CAL parents overlap")
    selection = load(old / "weights/joint_selection.json")
    base = old / "policy_calibration" / selection["calibration_fingerprint"]
    corrected = load(successor / "development_balanced/cal/design.json")
    if sha(old / "development_balanced/cal/pmu.npy") != folds["cal"]["sha256"]["pmu.npy"]:
        raise ValueError("recount requires byte-identical input signals")
    frontier = []
    for c, seal_hash in selection["ledger_seals"].items():
        stage = base / f"C{c}"
        if sha(stage / "seal.json") != seal_hash:
            raise ValueError("old prediction seal changed")
        seal = load(stage / "seal.json")
        if any(sha(stage / "records" / name) != digest for name, digest in seal["files"].items()):
            raise ValueError("sealed calibration prediction changed")
        rows = [load(stage / "records" / name) for name in sorted(seal["files"])]
        if len(rows) != len(corrected):
            raise ValueError("prediction and corrected design sizes disagree")
        records = [{"record": i, "replay": {"alarms": row["alarms"]}} for i, row in enumerate(rows)]
        frontier.append(_score_threshold(corrected, records, int(c),
                        float(rows[0]["threshold"]), _score_reader))
    prior = load(old / "amplitude_prior_diagnostic.json")
    controls_path = successor / "weights/control_fitting.json"
    controls = load(controls_path)
    result = {"scope": "retrospective development and fitting audit; not blind and not elapsed-time performance",
              "folds": folds, "train_cal_parent_overlap": 0,
              "correction": load(successor / "development_balanced/correction_receipt.json"),
              "old_policy_corrected_label_frontier": frontier,
              "supplied_onset_and_family_source_diagnostic": prior["summary"],
              "diagnostic_limit": "40 views include shared-parent integrity overlays; onset and family supplied; no detection, alarm or independent-sample claim",
              "controls": {"receipt_sha256": sha(controls_path),
                           "cnn_train_class_counts": controls["adapted_cnn"]["eventwise_calibration"]["cnnf"]["train_class_counts"],
                           "cnn_calibration_class_counts": controls["adapted_cnn"]["eventwise_calibration"]["cnnf"]["calibration_class_counts"],
                           "tree_selection": controls["controls"]["readers"]["trees"]["calibration"]["selected"],
                           "cnn_trigger_selection": controls["adapted_cnn"]["eventwise_calibration"]["trees"]["selected"]},
              "blind_draw_issued": (successor / "draw.json").exists()}
    new_selection = successor / "weights/joint_selection.json"
    if new_selection.exists():
        current = load(new_selection)
        result["common_window_calibration"] = {"selection_sha256": sha(new_selection), "C": current["C"],
                                               "frontier": current["frontier"]}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--old", type=Path, default=ROOT / "output/review_campaign_20261203")
    parser.add_argument("--successor", type=Path, default=ROOT / "output/review_campaign_20261203_changepoint")
    parser.add_argument("--output", type=Path, default=ROOT / "reproducibility/review_development/audit.json")
    args = parser.parse_args()
    result = audit(args.old, args.successor)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True, allow_nan=False)+"\n", encoding="utf-8")
    print(json.dumps({"folds": {s: {k: v for k, v in d.items() if k != "sha256"} for s, d in result["folds"].items()},
                      "old_corrected_frontier": [{"C": row["C"], **row["counts"]} for row in result["old_policy_corrected_label_frontier"]],
                      "blind_draw_issued": result["blind_draw_issued"]}, indent=2))


if __name__ == "__main__":
    main()
