"""Check paired forecasts independently, plot a fixed example and revisit the historical 14/24."""
import io
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from cli import torque_separation_trial as trial
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.stats import binomtest


def previous_panel(reader, thresholds):
    context = trial.design.context
    old = trial.spec.read(context.PRED)
    receipt = trial.spec.read(context.GEN)
    if (old["generation"]!=trial.spec.digest(context.GEN) or receipt["archive"]!=trial.spec.digest(context.ARCHIVE)
            or old["freeze"]!=trial.spec.digest(context.LOCK)):
        raise ValueError("historical input seal mismatch")
    truth = {r["id"]:r for r in trial.spec.read(context.LOCK)["rows"]}
    historical=[]
    with zipfile.ZipFile(context.ARCHIVE) as z:
        for p in old["rows"]:
            meta=truth[p["id"]]
            if not meta["prior_line"]:
                continue
            report=np.load(io.BytesIO(z.read(p["id"]+".npy")),allow_pickle=False)
            out=reader.predict(report,thresholds)
            assert abs(out["scores"]["raw"]-p["odds"])<1e-8
            historical.append(dict(id=p["id"],bus=meta["bus"],previous=p["rank"],
                                   rank=35 if out["scores"]["hybrid"]>=0 else 36,sites=out["sites"]["hybrid"]))
    return historical


def run():
    _,truth,rows=trial.grading_data("test")
    historical_model=trial.spec.read(trial.FIT)
    q=historical_model["thresholds"]
    result=trial.spec.read(trial.DEST/"results.json")
    assert result["predictions"]==trial.spec.digest(trial.DEST/"test_predictions.json")
    trial.spec.first.forbid_plant()
    reader=trial.Reader()
    observed=dict(trial.observations("test"))
    d={r["id"]:r for r in result["diagnostics"]}
    assert len(set(truth))==72 and len(d)==48
    y={rid:trial.spec.pair.window(o,trial.spec.pair.START) for rid,o in observed.items()}
    paired_null={r["block"]:y[rid] for rid,r in truth.items() if r["bus"]==0}
    byid={r["id"]:r for r in rows}
    for arm in trial.ARMS:
        _,calmeta,cal=trial.grading_data("cal")
        losses={}
        for r in cal:
            t=calmeta[r["id"]]
            v=(-1 if t["bus"]==35 else 1)*r["scores"][arm]
            losses[t["block"]]=max(v,losses.get(t["block"],-np.inf))
        assert np.isclose(q[arm],sorted(losses.values())[17])
    correct=0
    for rid,entry in d.items():
        pred=byid[rid]
        release=pred["release"]
        # Removing every report from frame 300 onwards cannot change the estimated
        # switch, effective inertia, fitted amplitude or no-torque forecast.
        prefix=observed[rid][:trial.spec.pair.START]
        assert trial.separation.reclosure_frame(prefix)==release
        actual=paired_null[entry["block"]]
        incremental=y[rid]-actual
        for arm in trial.separation.MODES:
            cf,est=trial.separation.forecast(prefix,reader.bank[arm],release)
            assert est==pred["estimates"][arm]
            odds=reader.score(y[rid]-cf)
            assert np.isclose(odds,pred["scores"][arm])
            sites=trial.spec.first.location_set(odds,q[arm])
            assert sites==pred["sites"][arm]
            assert np.isclose(np.linalg.norm(cf-actual)/np.linalg.norm(actual),
                              entry["arms"][arm]["background_fraction"])
        correct+=int((reader.score(incremental)>=0)==(entry["bus"]==35))
    s=result["summary"]
    a=s["raw"]["rank_correct_by_block"]; b=s["hybrid"]["rank_correct_by_block"]
    wins=sum(b[k]>a[k] for k in a); losses=sum(b[k]<a[k] for k in a)
    pvalue=binomtest(wins,wins+losses,.5).pvalue if wins+losses else 1.
    out=dict(checked_prefixes=len(d),oracle_correct=correct,block_wins=wins,
             block_ties=len(a)-wins-losses,block_losses=losses,sign_test_two_sided=pvalue,
             medians={arm:{k:float(np.median([r["arms"][arm][k] for r in d.values()]))
                            for k in ("background_fraction","error_over_torque","retained_torque_gain")}
                      for arm in trial.ARMS},
             historical=previous_panel(reader,q))
    rid=next(i for i,t in truth.items() if t["block"]==0 and t["bus"]==35)
    meta=truth[rid]; pred=byid[rid]; actual=paired_null[meta["block"]]
    hybrid,_=trial.separation.forecast(observed[rid][:300],reader.bank["hybrid"],pred["release"])
    # Fixed before inspection: PMU22 current magnitude in the first BUS35 triplet.
    channel=5*4+2
    scale=trial.separation.CHANNEL_SCALE[channel]
    time=(np.arange(len(hybrid))+trial.spec.pair.START-meta["torque_clock"])/30
    fig,ax=plt.subplots(2,1,sharex=True,figsize=(8,4.5),constrained_layout=True)
    def line(axis,values,label,color,ls="-"):
        axis.plot(time,scale*values[:,channel],ls,color=color,label=label,lw=1.45)
    line(ax[0],y[rid],"Registro con torque","#444444")
    line(ax[0],actual,"Control ANDES sin torque","#116876")
    line(ax[0],hybrid,"Pronóstico híbrido sin torque","#BF6F1D","--")
    line(ax[1],y[rid]-actual,"Incremento medido con el control","#116876")
    line(ax[1],y[rid]-hybrid,"Residual estimado","#BF6F1D","--")
    for a in ax:
        a.axvspan(0,meta["duration"]/30,color="#bacd86",alpha=.23)
        a.set_ylabel("Corriente relativa (A)")
        a.spines[["right","top"]].set_visible(False)
        a.legend(loc="best",frameon=False,fontsize=8)
    ax[0].set_title("PMU22 · torque en BUS35 tras reconectar LINE16–17")
    ax[1].set_xlabel("Segundos desde el inicio verdadero del torque")
    fig.savefig(trial.DEST/"separacion.png",dpi=160)
    plt.close(fig)
    return out


if __name__=="__main__":
    import json
    audit=run()
    path=trial.DEST/"audit.json"
    if path.exists():
        if trial.spec.read(path)!=audit:
            raise ValueError("audit disagrees with published result")
    else:
        trial.spec.write(path,audit)
    print(json.dumps({k:v for k,v in audit.items() if k!="historical"},indent=2))
