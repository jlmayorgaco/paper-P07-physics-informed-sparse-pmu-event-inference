"""Verify seals and cumulative odds; summarize phase diagnostics and plot the first complete pair."""
import json
from pathlib import Path
import sys

DEST = Path(__file__).resolve().parent
ROOT = DEST.parents[1]
sys.path.insert(0, str(ROOT))
from cli import paired_torque_reader as trial
from models import paired_torque as pair
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.special import logsumexp


def main():
    lock = trial.check_fit()
    trial.forbid_plant()
    doc = trial.read(DEST/"results.json")
    assert doc["predictions"] == trial.digest(trial.PRED)
    sealed = trial.read(trial.PRED)
    assert sealed["fit"] == trial.digest(trial.FIT)
    assert sealed["test"] == trial.digest(DEST/"test_generation.json")
    preds = {r["id"]: r for r in sealed["records"]}
    truth = {r["id"]: r for r in trial.read(trial.DESIGN)["records"] if r["split"] == "test"}
    assert len(preds) == len(sealed["records"]) and set(preds) == set(truth)
    assert max(abs(pair.HAAR @ pair.HAAR.T - np.eye(4)).flat) < 1e-14
    for arm in pair.ARMS:
        deficits = {}
        for entry in lock["calibration"]:
            odds = entry["log_odds"][arm]
            bad = np.inf if odds is None else (-odds if entry["bus"] == 35 else odds)
            deficits[entry["block"]] = max(deficits.get(entry["block"], -np.inf), bad)
        ordered = sorted([*deficits.values(), np.inf])
        q = ordered[lock["rank"]-1]
        assert q == (np.inf if lock["thresholds"][arm] is None else lock["thresholds"][arm])
        calls = [(truth[rid]["bus"], r["pair"][arm]) for rid,r in preds.items() if "pair" in r]
        summary = doc["pair"][arm]
        assert sum(b == c["bus"] for b,c in calls) == summary["correct"]
        assert sum(b in c["sites"] for b,c in calls) == summary["covered"]
        assert sum(b not in c["sites"] and len(c["sites"]) == 1 for b,c in calls) == summary["wrong_single"]
    reports = dict(trial.records("test"))
    phases = [r for r in doc["phases"] if "diagnostics" in r]
    chosen = min(r["block"] for r in phases)
    example = sorted((r for r in truth.values() if r["block"] == chosen), key=lambda r:r["bus"])
    # Batch evaluation over all nuisance components, independent of the incremental summation.
    with np.load(trial.MODEL, allow_pickle=False) as f:
        reader = pair.PairReader(dict(f))
    for r in example:
        obs = pair.whiten_packets(pair.packets(pair.window(reports[r["id"]],pair.START)),reader.model["factors"])
        for arm in pair.ARMS:
            coarse = arm == "hybrid_coarse"
            bank = reader.means["hybrid" if coarse else arm]
            bands = slice(1) if coarse else slice(None)
            for step, recorded in enumerate(preds[r["id"]]["pair"][arm]["log_odds_35"], 1):
                delta = obs[:step,bands,:] - bank[..., :step,bands,:]
                joint = -.5*np.sum(delta**2,axis=(-3,-2,-1))+pair.LOG_PRIOR[None,None,:,None]
                direct = logsumexp(joint[0])-logsumexp(joint[1])
                assert np.isclose(recorded,direct,atol=1e-8,rtol=1e-10)
    phase_summary = {}
    for arm in ("physics","empirical","hybrid"):
        phase_summary[arm] = []
        for p in range(2):
            rows = [r["diagnostics"][arm][p] for r in phases]
            odds = np.array([r["log_odds_35"] for r in rows])
            assert all(r["delta_perp"] <= r["delta_bounded"]+1e-6 for r in rows)
            phase_summary[arm].append(dict(
                **{k:float(np.median([r[k] for r in rows])) for k in ("delta_perp","delta_bounded","measured_perp")},
                site35_correct=int((odds[:,0]>=0).sum()), site36_correct=int((odds[:,1]<0).sum())))
    print(json.dumps(phase_summary,indent=2))
    fig, axes = plt.subplots(1, 2, sharex=True, figsize=(9.3,3.5), constrained_layout=True)
    times = (pair.START+24*np.arange(1,9)-example[0]["onset"])/30.
    for ax,r in zip(axes, example):
        ax.axvspan(0,r["duration"]/30.,alpha=.16,color="#82954b",label="Torque aplicado")
        ax.axhline(0,color="#808080",lw=.8)
        for arm, label, color, style in (("physics","Física","#737373","--"),("hybrid","Híbrido","#136577","-")):
            trace=preds[r["id"]]["pair"][arm]["log_odds_35"]
            ax.plot(times,trace,style,color=color,lw=2,marker="o",ms=3,label=label)
        ax.set(title=f"Fuente verdadera BUS{r['bus']}",xlabel="Segundos desde la orden de torque")
        ax.spines[["top","right"]].set_visible(False)
    axes[0].set_ylabel("Log-razón BUS35 / BUS36")
    axes[0].legend(frameon=False,fontsize=8)
    fig.savefig(DEST/"historia_par.png",dpi=180)
    plt.close(fig)


if __name__ == "__main__":
    main()
