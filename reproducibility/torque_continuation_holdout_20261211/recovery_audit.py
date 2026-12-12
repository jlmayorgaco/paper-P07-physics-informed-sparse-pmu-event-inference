"""Matched-control diagnostic only, run after the blind test predictions are sealed."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from cli import continuation_trial as trial
import numpy as np
from threadpoolctl import threadpool_limits


def audit():
    panel, plant, method = trial.panel, trial.plant, trial.method
    pred = trial.DEST/"test_predictions.json"
    results = plant.read(trial.DEST/"results.json")
    assert results["test_predictions"]==plant.digest(pred)
    reader, _ = trial.check()
    data = dict(panel.reports("test"))
    joined = list(trial.joined("test"))
    ids = {(t["block"], t["bus"], t["view"]):r["id"] for t,r in joined}
    out = {}
    for view in panel.VIEWS:
        case_rows = []
        for t,r in joined:
            if t["view"]!=view or not t["bus"] or "failure" in r:
                continue
            twin = data[ids[t["block"],0,view]]
            if twin is None:
                continue
            y, mask = method.m.coordinates(data[r["id"]])
            c, cmask = method.m.coordinates(twin)
            np.testing.assert_array_equal(mask,cmask)
            torque, valid = method.innovations(y-c, mask)
            oracle = reader.scores(torque, valid, 0)
            case_rows.append(dict(bus=t["bus"], oracle=oracle["bus"], model=r["arms"]["post_physics"]["bus"],
                                  calibrated=r["arms"]["post_data"]["bus"], reference=r["arms"]["references"]["bus"]))
        out[view] = {}
        for bus in method.m.BUSES:
            rows = [r for r in case_rows if r["bus"]==bus]
            out[view][str(bus)] = dict(n=len(rows), **{a:sum(r[a]==bus for r in rows)
                for a in ("oracle","model","calibrated","reference")},
                model_error_fixed_by_twin=sum(r["oracle"]==bus and r["model"]!=bus for r in rows),
                model_hit_lost_with_twin=sum(r["oracle"]!=bus and r["model"]==bus for r in rows))
    return dict(predictions=plant.digest(pred),results=plant.digest(trial.DEST/"results.json"),by_view=out)


if __name__=="__main__":
    with threadpool_limits(limits=1):
        out = audit()
        path = trial.DEST/"recovery_audit.json"
        if path.exists():
            assert out==trial.plant.read(path)
        else:
            trial.plant.write(path, out)
