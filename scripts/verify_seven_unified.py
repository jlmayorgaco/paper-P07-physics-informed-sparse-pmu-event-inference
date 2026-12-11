"""Audit seven-class provenance, calibrated pulses, tensors and joint grading."""
from pathlib import Path
import sys
import zipfile

import numpy as np
from scipy.special import logsumexp
from threadpoolctl import threadpool_limits

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cli import seven_unified_trial as trial
from cli import research_site_atlas as atlas
from cli import iekf_trial as base
from models.iekf_reader import diff


def verify():
    doc=trial.checked()
    dest=trial.DEST
    fit=base.read(dest/"fit.json")
    assert fit["sources"]==trial.hashes() and fit["assets"]==trial.asset_hashes()
    assert fit["pulse_calibration"]==base.digest(dest/"reference_pulses.zip")
    assert fit["pulse_plan"]==base.digest(dest/"reference_plan.json")
    assert fit["pulse_receipt"]==base.digest(dest/"reference_generation.json")
    ref_receipt=base.read(dest/"reference_generation.json")
    assert ref_receipt["plan"]==base.digest(dest/"reference_plan.json")
    assert ref_receipt["archive"]==base.digest(dest/"reference_pulses.zip")
    labels={r["id"]:r for r in base.read(dest/"reference_plan.json")["rows"]}
    with np.load(dest/"forcing_bank.npz",allow_pickle=False) as bank:
        coordinates={}
        for index in range(5):
            keys=[tuple(map(int,k)) for k in bank[f"keys_{index}"]]
            direct=bank[f"direct_{index}"]
            forcing=bank[f"input_{index}"]
            assert np.isfinite(direct).all() and np.isfinite(forcing).all()
            np.testing.assert_allclose(forcing[:-1],0.)
            for column,key in enumerate(keys):
                coordinates[key]=direct[:,:,column]
        with zipfile.ZipFile(dest/"reference_pulses.zip") as archive:
            references=list(atlas.observed(archive))
            assert {rid for rid,_ in references}==set(labels)
            for rid,report in references:
                if report is None:
                    continue
                row=labels[rid];onset=row["onset"]
                center=report[onset-1,:,:4].reshape(32)
                baseline=diff(report[onset-12:onset,:,:4].reshape(-1,32),center).mean(axis=0)
                observed=diff(report[onset:onset+54,:,:4].reshape(-1,32),center)-baseline
                np.testing.assert_array_equal(observed,coordinates[tuple(row["key"])])
    receipt=base.read(dest/"generation.json")
    assert receipt["protocol"]==base.digest(dest/"protocol.json")
    assert receipt["observations"]==base.digest(dest/"observations.zip")
    expected={r["id"]:r for r in doc["records"]}
    assert set(expected)=={r["id"] for r in receipt["records"]}
    with zipfile.ZipFile(dest/"observations.zip") as archive:
        observations=dict(atlas.observed(archive))
        assert set(observations)==set(expected)
    pred=base.read(dest/"predictions.json")
    assert pred["protocol"]==base.digest(dest/"protocol.json")
    assert pred["observations"]==receipt["observations"]
    assert set(expected)=={r["id"] for r in pred["records"]} and len(expected)==len(pred["records"])
    for row in pred["records"]:
        if observations[row["id"]] is None:
            assert all("failure" in arm for arm in row["arms"].values())
        result=row["arms"]["integrated"]
        if "failure" in result:
            continue
        histories=result["histories"]
        weights=np.array([h["log_weight"] for h in histories])
        probability=np.exp(weights-logsumexp(weights))
        np.testing.assert_allclose(np.exp([h["conditional_log_probability"] for h in histories]),probability)
        assert result["winner"]==int(weights.argmax())
        assert result["calls"]==histories[result["winner"]]["calls"]
        tensors={};mixed={};count=np.zeros(len(result["count_probability"]))
        for h,p in zip(histories,probability,strict=True):
            assert len(h["history"])<=2
            if len(h["history"])==2:
                assert abs(h["history"][0]["onset"]-h["history"][1]["onset"])>=100
            count[len(h["calls"])]+=p
            for i,j,c in {(c["i"],c["j"],c["code"]) for c in h["calls"]}:
                assert 1<=c<=7 and 1<=i<=39 and 1<=j<=39
                key=f"{i},{j},{c}"
                tensors[key]=tensors.get(key,0.)+float(p)
            for gen,pmu in {(c["i"],c["pmu"]) for c in h["calls"] if c["code"]==6}:
                assert pmu in (2,5,6,10,19,22,29,39)
                key=f"{gen},{pmu}"
                mixed[key]=mixed.get(key,0.)+float(p)
        assert tensors.keys()==result["tensor"].keys() and mixed.keys()==result["mixed_tensor"].keys()
        for key,value in tensors.items():
            np.testing.assert_allclose(value,result["tensor"][key],atol=1e-12)
        for key,value in mixed.items():
            np.testing.assert_allclose(value,result["mixed_tensor"][key],atol=1e-12)
        np.testing.assert_allclose(count,result["count_probability"],atol=1e-12)
        np.testing.assert_allclose(count.sum(),1.,atol=1e-12)
    results=base.read(dest/"results.json")
    assert results["predictions"]==base.digest(dest/"predictions.json")
    saved={(r["id"],r["arm"]):r for r in results["records"]}
    for row in pred["records"]:
        for arm,result in row["arms"].items():
            events,extras=base.score(expected[row["id"]]["parent"]["truth"],result.get("calls",[]))
            assert events==saved[row["id"],arm]["events"]
            assert extras==saved[row["id"],arm]["extras"]
    # Independently replay one selected switching history, including its OU state.
    trial.init_reader()
    chosen=next(r for r in pred["records"] if "failure" not in r["arms"]["integrated"]
                and r["arms"]["integrated"]["calls"])
    from models.forensic_sweep import inputs
    data=inputs(trial.integrated.full.reader,observations[chosen["id"]])
    first,y,mask,sd,scale,_=data
    reader=trial.integrated.full.reader
    state=(reader.grid.x0.copy(),reader.p0.copy());null=0.;prefix=[(*state,null)]
    for k in range(len(y)):
        state,increment=reader.advance(state,y[k],mask[k],sd,reader.normal,scale[k])
        null+=increment;prefix.append((*state,null))
    selected=chosen["arms"]["integrated"]["histories"][chosen["arms"]["integrated"]["winner"]]
    history=tuple((c["onset"]-first,tuple(c["key"])) for c in selected["history"])
    value=trial.integrated.full.replay(history,True,data,prefix)-null-len(history)*np.log(len(y)*len(reader.templates))
    np.testing.assert_allclose(value,selected["log_weight"],atol=1e-6,rtol=1e-9)
    print("Verified pulse calibration, all input hashes, retained-history tensors/counts, mixed assets, joint grading and a switching OU replay.")


if __name__=="__main__":
    with threadpool_limits(limits=1):
        verify()
