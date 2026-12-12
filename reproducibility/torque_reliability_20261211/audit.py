"""Independent cohort, calibration and counterfactual checks for the final reader."""
import io
from pathlib import Path
import sys
import zipfile

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from cli import torque_reliability_trial as trial
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.stats import binomtest


def run():
    spec=trial.spec
    prev=trial.previous
    spec.first.forbid_plant()
    f=trial.checked(); q=spec.read(trial.FIT)["thresholds"]
    result=spec.read(trial.DEST/"results.json")
    assert result["predictions"]==spec.digest(trial.DEST/"test_predictions.json")
    assert spec.read(trial.FIT)["calibration"]==spec.digest(trial.DEST/"cal_predictions.json")
    reader=prev.Reader()
    with np.load(trial.MODEL,allow_pickle=False) as model:
        bank=model["reliable"]; weights=model["weights"]
        assert np.allclose(weights,np.clip(model["cross"]/model["energy"],0,1))
    # Independently reconstruct the shrinkage optimum from the actual PMU controls.
    old_truth={r["id"]:r for r in spec.read(prev.design.DESIGN)["rows"]}
    by_m={}
    for rid,report in prev.observations("reference"):
        by_m.setdefault(old_truth[rid]["inertia"],[]).append(prev.separation.measured_reference(report))
    numerator=np.zeros(32); denominator=np.zeros(32)
    for m,group in by_m.items():
        index=np.abs(prev.separation.INERTIAS-m).argmin()
        for j,held in enumerate(group):
            avg=np.mean([x for k,x in enumerate(group) if k!=j],axis=0)
            u=held-avg; u-=u.mean(axis=0)
            v=reader.bank["physical"][index]-avg; v-=v.mean(axis=0)
            numerator+=np.sum(u*v,axis=0); denominator+=np.sum(v*v,axis=0)
    assert np.allclose(weights,np.clip(numerator/denominator,0,1))
    for split,n,sites in (("cal",19,{35,36}),("test",24,{0,35,36})):
        truth={r["id"]:r for r in f["rows"] if r["split"]==split}
        for block in range(n):
            group=[r for r in truth.values() if r["block"]==block]
            assert {r["bus"] for r in group}==sites
            for key in ("line_clock","torque_clock","duration","dose","inertia","noise_rms"):
                assert len({r[key] for r in group})==1
            assert all(r["parent"]["prehistory"]==group[0]["parent"]["prehistory"] for r in group)
            for key in ("native_seed","added_noise_seed"):
                assert len({r["parent"][key] for r in group})==1
        pred=spec.read(trial.DEST/f"{split}_predictions.json")
        assert pred["generation"]==spec.digest(trial.DEST/f"{split}_generation.json")
        info={r["id"]:r for r in pred["rows"]}
        arrays=dict(trial.reports(split)); assert set(arrays)==set(info)==set(truth)
        losses={}; correct=single=wrong=covered=0
        for rid,report in arrays.items():
            r=info[rid]; t=truth[rid]
            if report is None or "failure" in r:
                raise ValueError("audit requires complete records for its per-record checks")
            # These two functions only see samples 0..299.
            prefix=report[:spec.pair.START]
            release=prev.separation.reclosure_frame(prefix)
            recovery,est=prev.separation.forecast(prefix,bank,release)
            assert r["release"]==release and r["estimates"]["reliable"]==est
            obs=spec.pair.window(report,spec.pair.START)
            odds=reader.score(obs-recovery)
            assert np.isclose(odds,r["scores"]["reliable"])
            if not t["bus"]:
                continue
            losses[t["block"]]=max((-odds if t["bus"]==35 else odds),losses.get(t["block"],-np.inf))
            if split=="test":
                s=spec.first.location_set(odds,q["reliable"])
                assert s==r["sites"]["reliable"]
                correct+=int((odds>=0)==(t["bus"]==35)); single+=int(len(s)==1)
                covered+=int(t["bus"] in s); wrong+=int(len(s)==1 and t["bus"] not in s)
        if split=="cal":
            assert np.isclose(sorted(losses.values())[17],q["reliable"])
        else:
            s=result["summary"]["reliable"]
            assert (correct,single,wrong,covered)==(s["rank_correct"],s["single"],s["wrong_single"],s["covered"])
    block0={r["bus"]:r for r in truth.values() if r["block"]==0}
    record=block0[35]
    report=arrays[record["id"]]
    forecast,_=prev.separation.forecast(report[:300],bank,info[record["id"]]["release"])
    actual=spec.pair.window(arrays[block0[0]["id"]],300)
    observed=spec.pair.window(report,300)
    times=(np.arange(len(actual))+300-record["torque_clock"])/30
    channel=5*4+2
    scale=prev.separation.CHANNEL_SCALE[channel]
    fig,axes=plt.subplots(2,1,figsize=(8,4.6),sharex=True,constrained_layout=True)
    def plot(ax,values,label,color,ls="-"):
        ax.plot(times,scale*values[:,channel],ls,color=color,lw=1.5,label=label)
    plot(axes[0],observed,"Registro con torque","#555555")
    plot(axes[0],actual,"Control ANDES sin torque","#165B73")
    plot(axes[0],forecast,"Pronóstico sin torque","#BD6318","--")
    plot(axes[1],observed-actual,"Incremento medido con el control","#165B73")
    plot(axes[1],observed-forecast,"Residual estimado","#BD6318","--")
    for ax in axes:
        ax.spines[["top","right"]].set_visible(False)
        ax.axvspan(0,record["duration"]/30,color="#b4cb90",alpha=.23)
        ax.set_ylabel("Corriente relativa (A)"); ax.legend(frameon=False,fontsize=8)
    axes[0].set_title("PMU22 · torque en BUS35 tras reconectar LINE16–17")
    axes[1].set_xlabel("Segundos desde el inicio verdadero del torque")
    fig.savefig(trial.DEST/"separacion.png",dpi=170);plt.close(fig)
    context=prev.design.context
    previous_calls=spec.read(context.PRED)
    assert previous_calls["generation"]==spec.digest(context.GEN) and spec.read(context.GEN)["archive"]==spec.digest(context.ARCHIVE)
    old={r["id"]:r for r in spec.read(context.LOCK)["rows"]}
    historical=[]
    with zipfile.ZipFile(context.ARCHIVE) as z:
        for p in previous_calls["rows"]:
            if not old[p["id"]]["prior_line"]:
                continue
            report=np.load(io.BytesIO(z.read(p["id"]+".npy")),allow_pickle=False)
            raw=spec.pair.window(report,300)
            assert np.isclose(reader.score(raw),p["odds"])
            release=prev.separation.reclosure_frame(report[:300])
            fc,_=prev.separation.forecast(report[:300],bank,release)
            score=reader.score(raw-fc)
            historical.append(dict(id=p["id"],bus=old[p["id"]]["bus"],previous=p["rank"],
                                   rank=35 if score>=0 else 36,sites=spec.first.location_set(score,q["reliable"])))
    a=result["summary"]["raw"]["rank_correct_by_block"]
    b=result["summary"]["reliable"]["rank_correct_by_block"]
    wins=sum(b[k]>a[k] for k in a); losses=sum(b[k]<a[k] for k in a)
    p=binomtest(wins,wins+losses,.5).pvalue if wins+losses else 1.
    diag=result["diagnostics"]
    return dict(test_records=len(info),block_wins=wins,block_ties=len(a)-wins-losses,block_losses=losses,
                sign_test_two_sided=p,oracle_correct=sum((r["oracle"]>=0)==(r["bus"]==35) for r in diag),
                weight_median=float(np.median(weights)),weight_range=[float(weights.min()),float(weights.max())],
                medians={arm:{k:float(np.median([r["arms"][arm][k] for r in diag]))
                    for k in ("background_fraction","error_over_torque","retained_torque_gain")} for arm in trial.ARMS},
                historical=historical)


if __name__=="__main__":
    import json
    out=run(); path=trial.DEST/"audit.json"
    if path.exists():
        if trial.spec.read(path)!=out:
            raise ValueError("published audit differs")
    else:
        trial.spec.write(path,out)
    print(json.dumps({k:v for k,v in out.items() if k!="historical"},indent=2))
