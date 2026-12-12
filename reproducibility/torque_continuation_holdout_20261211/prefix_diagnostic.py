"""Post-test intervention on the binary prefix switch gate, with all fitted banks fixed."""
from collections import Counter
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from cli import continuation_trial as trial
import numpy as np
from threadpoolctl import threadpool_limits


def diagnose():
    reader,bank=trial.check()
    m=trial.m
    score_gate=float(reader.model["switch_threshold"])
    # The gate is forced open for this diagnostic. Line and switching time are still inferred.
    always=type(reader)(dict(reader.model,switch_threshold=-np.inf))
    data=dict(trial.panel.reports("test"))
    joined=list(trial.joined("test"))
    summary={}
    for v in trial.panel.VIEWS:
        group=[(t,r) for t,r in joined if t["view"]==v and "failure" not in r]
        observed=[]
        opened=[]
        sites=Counter()
        same=0
        for t,r in group:
            y,mask=m.coordinates(data[r["id"]])
            opening,score=m.switch(y[:m.START],mask[:m.START])
            same+=r["arms"]["post_data"]["score"]==r["arms"]["post_physics"]["score"]
            forced=trial.method.read_record(data[r["id"]],always,bank)
            if t["bus"]:
                sites[str(t["bus"])]+=int(forced["arms"]["post_physics"]["bus"]==t["bus"])
            else:
                observed.append(score)
                opened.append((r["inferred_line"] is not None,forced["inferred_line"]==[26,29],opening==t["opening"]))
        a=np.array(opened)
        summary[v]=dict(n_controls=len(a),gate_open=int(a[:,0].sum()),forced_line_correct=int(a[:,1].sum()),
            exact_opening=int(a[:,2].sum()),strength_min_med_max=np.percentile(observed,[0,50,100]).tolist(),
            same_data_physics_scores=same,n_records=len(group),forced_physics_rank=dict(sites))
    return dict(sealed_results=trial.plant.digest(trial.DEST/"results.json"),gate=score_gate,by_view=summary,
                interpretation="Post-test gate ablation. No search for thresholds, no recalibration or new usable singleton rule.")


if __name__=="__main__":
    with threadpool_limits(limits=1):
        doc=diagnose()
        path=trial.DEST/"prefix_diagnostic.json"
        if path.exists():
            assert doc==trial.plant.read(path)
        else:
            trial.plant.write(path,doc)
