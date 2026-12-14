"""Post-hoc portability checks. Leave the archived pilot and reader code untouched."""
import sys

from cli.shared_fusion import (OUT, trial, check, library, shared, base, threadpool_limits,
                               SYSTEMS, LOCK, code_hash)
from cli.score7030 import RESULT, population, summarize

OUTPUT = OUT / "stress.json"
ARMS = (*SYSTEMS, *(a+"_shared" for a in SYSTEMS), "line_swap", "fusion")


def short(view, bank):
    path = trial.DEST / f"calls_{view}.json"
    if base.digest(path) != base.read(RESULT)[view]["seal"]:
        raise ValueError("unsealed historical predictions")
    old = base.read(path)["rows"]
    rows = {}
    for rid, a in trial.data("test"):
        if view != "test":
            a[:, trial.sw.PMUS.index(int(view[-2:])), :] = 0.
        rows[rid] = shared(old[rid], a, bank)
    return rows


def long_record(bank):
    # Apply the same positive-sequence conversion, stitching and simultaneous-event
    # convention to every reader. Rerank in the original windows, before stitching.
    readers = trial.Readers(trial.check())
    _, x, _ = trial.transfer.read_competition(trial.RAW)
    old = readers.run(trial.transfer.chunks(x))
    chunks = {k: shared(old[k], a, bank) for k, a in trial.transfer.chunks(x)}
    stitched = {arm: trial.transfer.stitch({k: row[arm] for k, row in chunks.items()}, len(x))
                for arm in ARMS}
    return {"raw": {a: trial.simultaneous(calls, x) for a, calls in stitched.items()}}


def score(view, predictions):
    meta = population(view)
    if set(meta) != set(predictions):
        raise ValueError("incomplete view")
    previous = base.read(RESULT)[view]["metrics"]
    metrics = {}
    for arm in ARMS:
        scored = []
        for rid, r in meta.items():
            if view.startswith("without") and r["family"] in ("gap_bias", "mixed"):
                continue  # Same physical-only subset as score7030.
            events, extra = base.score(r["truth"], predictions[rid][arm])
            scored.append(dict(events=events, extra=extra, failed=False, family=r["family"]))
        m = summarize(scored)
        fields = ("scheduled", "records", "matched", "correct_class", "exact", "extra",
                  "quiet_with_alarm", "f1_observed", "by_class")
        metrics[arm] = {k: m[k] for k in fields}
        if arm in SYSTEMS and any(metrics[arm][k] != previous[arm][k] for k in fields):
            raise ValueError(f"{view} {arm} no longer reproduces previous result")
        print(view, arm, m["scheduled"], m["matched"], m["exact"], m["extra"], flush=True)
    return metrics


def run():
    if trial.NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("plant in prediction process")
    sys.meta_path.insert(0, trial.NoPlant())
    check()
    bank = library(trial.ATLAS)
    results = dict(protocol=base.digest(LOCK), code=code_hash(["cli/shared_stress.py"]),
                   parent=base.digest(RESULT), status="Post-hoc transport checks on known views")
    for view in ("test", "without29", "without39", "raw"):
        predictions = long_record(bank) if view == "raw" else short(view, bank)
        results[view] = score(view, predictions)
    if OUTPUT.exists():
        if base.read(OUTPUT) != results:
            raise ValueError("inconsistent replay")
    else:
        base.write(OUTPUT, results)


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        run()
