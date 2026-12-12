"""Verify the sealed final scores and replay the historical 14/24 panel."""
import io
from pathlib import Path
import sys
import zipfile

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from cli import torque_forecast_blend as trial
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.stats import binomtest


def run():
    spec=trial.spec; base=trial.base
    f=trial.checked(); spec.first.forbid_plant()
    frozen=spec.read(trial.FIT)
    assert frozen["calibration"]==spec.digest(trial.DEST/"cal_predictions.json")
    result=spec.read(trial.DEST/"results.json")
    assert result["predictions"]==spec.digest(trial.DEST/"test_predictions.json")
    forecaster=trial.Forecaster()
    with np.load(trial.prior.MODEL,allow_pickle=False) as z:
        w=z["weights"]
    P=forecaster.banks["physical"]
    D=forecaster.banks["references"]
    # In the two limiting cases the construction must recover the whole
    # measured or the whole physical response, including between inertia knots.
    assert np.allclose(D+w*(P-D),forecaster.banks["forecast_blend"])
    oracle_hits=0
    for split,n in (("cal",19),("test",24)):
        q=frozen["thresholds"]
        truth={r["id"]:r for r in f["rows"] if r["split"]==split}
        data=dict(trial.reports(split))
        predictions=spec.read(trial.DEST/f"{split}_predictions.json")
        assert predictions["generation"]==spec.digest(trial.DEST/f"{split}_generation.json")
        rows={r["id"]:r for r in predictions["rows"]}
        assert set(data)==set(truth)==set(rows)
        deficits={}; rank=single=wrong=covered=0
        for b in range(n):
            block=[r for r in truth.values() if r["block"]==b]
            assert {r["bus"] for r in block}==({0,35,36} if split=="test" else {35,36})
            assert all(r["parent"]["native_seed"]==block[0]["parent"]["native_seed"] for r in block)
            assert all(r["parent"]["prehistory"]==block[0]["parent"]["prehistory"] for r in block)
            for key in ("line_clock","torque_clock","dose","duration","inertia","noise_rms"):
                assert all(r[key]==block[0][key] for r in block)
            if split=="test":
                null=next(r["id"] for r in block if not r["bus"])
                counterfactual=spec.pair.window(data[null],300)
            for r in block:
                rid=r["id"]; report=data[rid]; pred=rows[rid]
                release=base.separation.reclosure_frame(report[:300])
                assert release==pred["release"]
                recovery,est=base.separation.forecast(report[:300],forecaster.banks["forecast_blend"],release)
                assert est==pred["estimates"]["forecast_blend"]
                measured=spec.pair.window(report,300)
                odds=forecaster.reader.score(measured-recovery)
                assert np.isclose(odds,pred["scores"]["forecast_blend"])
                if not r["bus"]:
                    continue
                deficits[b]=max((-odds if r["bus"]==35 else odds),deficits.get(b,-np.inf))
                if split=="test":
                    s=spec.first.location_set(odds,q["forecast_blend"])
                    assert s==pred["sites"]["forecast_blend"]
                    rank+=int((odds>=0)==(r["bus"]==35)); single+=int(len(s)==1)
                    wrong+=int(len(s)==1 and r["bus"] not in s); covered+=int(r["bus"] in s)
                    oracle_hits+=int((forecaster.reader.score(measured-counterfactual)>=0)==(r["bus"]==35))
        if split=="cal":
            assert np.isclose(sorted(deficits.values())[17],q["forecast_blend"])
        else:
            s=result["summary"]["forecast_blend"]
            assert (rank,single,wrong,covered)==(s["rank_correct"],s["single"],s["wrong_single"],s["covered"])
    context=base.design.context
    old={r["id"]:r for r in spec.read(context.LOCK)["rows"]}
    pred=spec.read(context.PRED)
    assert pred["generation"]==spec.digest(context.GEN) and spec.read(context.GEN)["archive"]==spec.digest(context.ARCHIVE)
    history=[]
    with zipfile.ZipFile(context.ARCHIVE) as z:
        for r in pred["rows"]:
            rid=r["id"]
            if not old[rid]["prior_line"]:
                continue
            record=np.load(io.BytesIO(z.read(rid+".npy")),allow_pickle=False)
            out=forecaster.read(record,q)
            assert np.isclose(r["odds"],out["scores"]["raw"])
            history.append(dict(id=rid,bus=old[rid]["bus"],previous=r["rank"],
                                rank=35 if out["scores"]["forecast_blend"]>=0 else 36,
                                sites=out["sites"]["forecast_blend"]))
    first={r["bus"]:r for r in truth.values() if r["block"]==0}
    event=first[35]; rid=event["id"]; origin=event["torque_clock"]
    observed=spec.pair.window(data[rid],300); control=spec.pair.window(data[first[0]["id"]],300)
    cf,_=base.separation.forecast(data[rid][:300],forecaster.banks["forecast_blend"],rows[rid]["release"])
    fig,axes=plt.subplots(2,1,figsize=(8,4.6),sharex=True,constrained_layout=True)
    chan=5*4+2; factor=base.separation.CHANNEL_SCALE[chan]
    t=(300+np.arange(len(cf))-origin)/30
    for ax,series in zip(axes,[
            [(observed,"Registro con torque","#545454","-"),(control,"Control sin torque","#146575","-"),
             (cf,"Pronóstico sin torque","#BC6819","--")],
            [(observed-control,"Incremento medido con el control","#146575","-"),
             (observed-cf,"Residual estimado","#BC6819","--")]],strict=True):
        ax.axvspan(0,event["duration"]/30,color="#b9cf90",alpha=.23)
        for v,label,color,style in series:
            ax.plot(t,factor*v[:,chan],style,color=color,lw=1.6,label=label)
        ax.spines[["right","top"]].set_visible(False); ax.legend(frameon=False,fontsize=8)
        ax.set_ylabel("Corriente relativa (A)")
    axes[0].set_title("PMU22 · torque en BUS35 tras reconectar LINE16–17")
    axes[1].set_xlabel("Segundos desde el inicio verdadero del torque")
    fig.savefig(trial.DEST/"separacion.png",dpi=170); plt.close(fig)
    summary=result["summary"]
    a=summary["raw"]["rank_correct_by_block"]; b=summary["forecast_blend"]["rank_correct_by_block"]
    wins=sum(b[i]>a[i] for i in a); losses=sum(b[i]<a[i] for i in a)
    pval=binomtest(wins,wins+losses,.5).pvalue if wins+losses else 1.
    return dict(checked_test_records=len(data),oracle_correct=oracle_hits,paired_wins=wins,
                paired_ties=len(a)-wins-losses,paired_losses=losses,sign_test_two_sided=pval,
                medians={arm:{k:float(np.median([e["arms"][arm][k] for e in result["diagnostics"]]))
                              for k in ("background_fraction","error_over_torque","retained_torque_gain")}
                         for arm in trial.ARMS},historical=history)


if __name__=="__main__":
    import json
    out=run(); target=trial.DEST/"audit.json"
    if target.exists():
        if trial.spec.read(target)!=out:
            raise ValueError("published audit differs")
    else:
        trial.spec.write(target,out)
    print(json.dumps({k:v for k,v in out.items() if k!="historical"},indent=2))
