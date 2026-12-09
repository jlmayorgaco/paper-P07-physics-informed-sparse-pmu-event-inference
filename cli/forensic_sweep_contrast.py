"""Compare two sealed histories before, during and after a selected physical episode."""

import argparse
import csv
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def contrast(grid_path, record_path, decision_path, method, row_a, row_b, episode):
    from cli.iekf_read import NoPlant

    if NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("plant module in reader process")
    sys.meta_path.insert(0, NoPlant())
    import numpy as np
    from models.forensic_sweep import FullRecord, inputs
    from models.iekf_grid import Grid, DURATION

    decoder = FullRecord(Grid(grid_path))
    report = np.load(record_path, allow_pickle=False)
    data = inputs(decoder.reader, report)
    ledger = json.loads(Path(decision_path).read_text())["methods"][method]["histories"]
    if min(row_a, row_b, episode) < 0:
        raise ValueError("use zero-based nonnegative ledger and episode indices")
    first = data[0]
    paired = [ledger[row_a], ledger[row_b]]
    focal = paired[0]["history"][episode]
    onset = focal["onset"]
    end = onset + DURATION[focal["key"][0]]
    prefix = [(decoder.reader.grid.x0, decoder.reader.p0, 0.0)]
    update = decoder.reader.update

    def replay(row):
        seq = [(e["onset"] - first, tuple(e["key"])) for e in row["history"]]
        increments = []

        def record_update(*args):
            result = update(*args)
            increments.append(result[2])
            return result

        with patch.object(decoder.reader, "update", record_update):
            decoder.replay(seq, method.endswith("_uncertain"), data, prefix, smooth=True)
        return np.asarray(increments)

    a, b = map(replay, paired)
    t = first + np.arange(len(a))
    d = a - b
    phase = np.where(t < onset, "before", np.where(t < end, "active", "after"))
    prior = -(len(paired[0]["history"]) - len(paired[1]["history"])) * np.log(
        len(t) * len(decoder.reader.templates)
    )
    expected = paired[0]["log_weight"] - paired[1]["log_weight"]
    if not np.isclose(prior + d.sum(), expected, atol=1.0e-6, rtol=1.0e-8):
        raise ValueError("replayed decomposition disagrees with the sealed history weights")
    summary = dict(
        method=method,
        row_a=row_a,
        row_b=row_b,
        episode=focal,
        history_a=paired[0]["history"],
        history_b=paired[1]["history"],
        first=first,
        stop=len(report),
        onset=onset,
        clearance=end,
        phases={
            s: dict(reports=int((phase == s).sum()), log_likelihood_ratio=float(d[phase == s].sum()))
            for s in ("before", "active", "after")
        },
        prior_log_odds=float(prior),
        total_log_odds=float(expected),
    )
    return summary, zip(t, phase, a, b, d, prior + d.cumsum(), strict=True)


if __name__ == "__main__":
    for var in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"):
        os.environ[var] = "1"
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("grid", "record", "decisions", "output"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--method", default="full_uncertain")
    for field in ("row-a", "row-b", "episode"):
        parser.add_argument("--" + field, type=int, required=True)
    args = parser.parse_args()
    summary, rows = contrast(
        args.grid, args.record, args.decisions, args.method, args.row_a, args.row_b, args.episode
    )
    args.output.mkdir(parents=True, exist_ok=False)
    with (args.output / "reports.csv").open("x", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            ["report", "phase", "log_like_a", "log_like_b", "difference", "cumulative_log_odds"]
        )
        writer.writerows(rows)
    (args.output / "phases.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
