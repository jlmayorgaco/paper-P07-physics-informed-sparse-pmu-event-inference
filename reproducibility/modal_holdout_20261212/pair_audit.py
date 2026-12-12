"""Post-hoc decomposition of score offset and ordering. Never used by the reader."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
import numpy as np
from cli import modal_holdout as trial


def audit():
    read = trial.plant.read
    results = read(trial.DEST/"results.json")
    assert results["predictions"]==trial.plant.digest(trial.PRED)
    predictions = {r["id"]:r["arms"] for r in read(trial.PRED)["rows"]}
    design = read(trial.LOCK)["rows"]
    summary = {}
    for view,key in (("full","id"),("absent","absent"),("gap","masked")):
        summary[view] = {}
        for arm in ("gate","mixture","learned_gate","learned_mixture","consensus"):
            p = {(r["block"],r["bus"]):predictions[r[key]][arm] for r in design}
            a,b,c = np.array([[p[i,bus]["score"] for i in range(trial.BLOCKS)] for bus in (35,36,0)])
            center, half = (a+b)/2, (a-b)/2
            scores = np.unique(np.r_[a,b])
            cuts = np.r_[-np.inf,(scores[:-1]+scores[1:])/2,np.inf]
            correct = {str(bus):sum(p[i,bus]["sites"]==[bus] for i in range(trial.BLOCKS)) for bus in (35,36)}
            assert np.array_equal(half>abs(center), (a>0)&(b<0))
            assert np.count_nonzero(a>=0)+np.count_nonzero(b<0)==results["groups"][view][arm]["rank"]
            summary[view][arm] = dict(pairs=len(a),ordered=int((half>0).sum()),
                both_strictly_correct=int((half>abs(center)).sum()),unique_correct=correct,
                min_half=float(half.min()),median_half=float(np.median(half)),
                median_center=float(np.median(center)),min_center=float(center.min()),max_center=float(center.max()),
                using_control_score=int((a>c).sum()+(b<c).sum()),
                oracle_static_cut_correct=int(max((a>s).sum()+(b<s).sum() for s in cuts)))
    return dict(source=results["predictions"],scope="Descriptive paired analysis with labels after scoring. "
                "No member of a triplet is available to interpret another at inference.",groups=summary)


if __name__=="__main__":
    report = audit()
    path = trial.DEST/"pairs.json"
    if path.exists():
        assert trial.plant.read(path)==report
    else:
        trial.plant.write(path,report)
