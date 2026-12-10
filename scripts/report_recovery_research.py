"""Verify primary research seals, reconstruct counts and optionally plot the two-site comparison."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import zipfile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli.research_recovery_read import CASE, DEST, sources
from models.iekf_grid import Grid
from models.research_switch_location import SwitchLocation


def load(name):
    return json.loads((DEST / name).read_text(encoding="utf-8"))


def digest(name):
    return hashlib.sha256((DEST / name).read_bytes()).hexdigest()


def verify():
    lock, ledger, decisions, results = [load(name + ".json") for name in
                                        ("freeze", "generation", "predictions", "results")]
    assert lock["design_sha256"] == ledger["design_sha256"] == digest("design.json")
    assert lock["sources"] == sources()
    assert decisions["freeze"] == ledger["freeze_sha256"] == digest("freeze.json")
    assert decisions["observations"] == ledger["observations_sha256"] == digest("observations.zip")
    assert results["predictions"] == digest("predictions.json")
    assert ledger["reader_inputs_sha256"] == digest("reader_inputs.json")
    with zipfile.ZipFile(DEST / "observations.zip") as archive:
        manifest = archive.read("reader_inputs.json")
        assert hashlib.sha256(manifest).hexdigest() == digest("reader_inputs.json")
        for row in json.loads(manifest)["records"]:
            if "failure" not in row:
                raw = archive.read(f"pmu/{row['id']}.npy")
                assert hashlib.sha256(raw).hexdigest() == row["sha"]
    rows = results["records"]
    scores = {s["id"]: s for s in decisions["rows"]}
    assert len(rows) == len(scores) == len({r["id"] for r in rows}) == 112
    model = SwitchLocation(Grid(CASE))
    projectors = np.stack([q @ q.T for q in model.bases])
    for row in rows:
        s = scores[row["id"]]
        if "failure" in row:
            assert s.get("failure") == row["failure"]
            continue
        if row.get("joint") is not None:
            v = s["switch"]
            joint = np.asarray(v["on_residual"]) + v["off_residual"]
            assert row["joint"] == 1 + np.argmin(joint)
            group = np.linalg.norm(projectors - projectors[row["joint"]-1], ord=2, axis=(1, 2)) < 1.e-10
            row["group"] = (np.flatnonzero(group) + 1).tolist()
        if row["id"] in lock["pair_ids"] and "full" in s["legacy"]:
            for key, threshold in (("zero", 0.), ("offset", lock["pair_threshold"])):
                value = s["legacy"]["full"]
                assert row[key] == (None if value == threshold else 35 if value > threshold else 23)
            for method in ("legacy", "rotated"):
                fit = s[method]
                assert abs(fit["full"] - (fit["active"] + fit["after"])) < 1.e-9
    return rows, scores


def count(rows):
    result = {}
    for context in ("isolated", "bus8"):
        rr = [r for r in rows if r["context"] == context]
        faults = [r for r in rr if r["bus"]]
        controls = [r for r in rr if not r["bus"]]
        pair = [r for r in faults if r["bus"] in (23, 35)]
        result[context] = dict(
            faults=len(faults), controls=len(controls), pair=len(pair),
            failures=sum("failure" in r for r in rr),
            detected=sum(r.get("detected", False) for r in faults),
            control_false=sum(r.get("detected", False) for r in controls),
            exact={k: sum(r.get(k) == r["bus"] for r in faults) for k in ("on", "off", "joint")},
            group_contains_truth=sum(r["bus"] in r.get("group", []) for r in faults),
            pair_correct={k: sum(r.get(k) == r["bus"] for r in pair)
                          for k in ("zero", "offset", "corotating", "switch_pair")},
            pair_correct_by_true_site={
                str(b): {k: sum(r.get(k) == b for r in pair if r["bus"] == b)
                         for k in ("zero", "offset", "corotating", "switch_pair")}
                for b in (23, 35)},
            witness_both=sum(r.get("witness") == [r["bus"], r["bus"]] for r in pair),
            agreement_correct_singles=sum(r.get("agreement") == [r["bus"]] for r in pair),
            agreement_sets=sum(len(r.get("agreement", [])) > 1 for r in pair),
            accuracy_gain_offset_by_block=[
                sum(int(r.get("offset") == r["bus"]) - int(r.get("zero") == r["bus"])
                    for r in pair if r["block"] == b) for b in range(8)],
            median_recovery_oriented_to_truth={str(b): {
                k: float(np.median([r[k] * (1 if b == 35 else -1) for r in pair
                                    if r["bus"] == b and r.get(k) is not None]))
                for k in ("legacy_after", "rotated_after")} for b in (23, 35)},
            by_bus={str(b): {
                "exact": sum(r.get("joint") == b for r in faults if r["bus"] == b),
                "in_group": sum(b in r.get("group", []) for r in faults if r["bus"] == b)}
                    for b in sorted({r["bus"] for r in faults})})
    return result


def plot(rows, scores, path):
    import matplotlib.pyplot as plt
    fig, panels = plt.subplots(1, 2, figsize=(8.5, 3.8), layout="constrained")
    for ax, site in zip(panels, (23, 35), strict=True):
        for block in range(8):
            row = next(r for r in rows if r["block"] == block and r["context"] == "bus8" and r["bus"] == site)
            record = scores[row["id"]]
            values = [record[m]["after"] for m in ("legacy", "rotated")]
            ax.plot([0, 1], values, color="#657786", alpha=.7, linewidth=1)
            ax.scatter([0, 1], values, color=["#986027", "#00685e"], s=24, zorder=3)
        ax.axhline(0, color="#273540", linewidth=.9, linestyle="--")
        ax.set_xticks([0, 1], ["Tangente fija", "Marco giratorio"])
        ax.set_xlim(-.3, 1.3)
        ax.set_title(f"Falla real en BUS{site}", loc="left", fontweight="bold", fontsize=11)
        ax.grid(axis="y", alpha=.18)
        ax.spines[["right", "top"]].set_visible(False)
    panels[0].set_ylabel("Log-verosimilitud BUS35 menos BUS23")
    fig.suptitle("Aporte de la recuperación tras una carga en BUS8", fontsize=13, fontweight="bold")
    fig.savefig(path, dpi=170, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--figure", type=Path)
    args = parser.parse_args()
    rows, scores = verify()
    print(json.dumps(count(rows), indent=2, allow_nan=False))
    if args.figure:
        plot(rows, scores, args.figure)
