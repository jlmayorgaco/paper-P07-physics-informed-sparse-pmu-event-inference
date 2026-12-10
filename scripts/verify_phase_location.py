"""Audit native source calibration, exact amplitude projection and prospective decisions."""
from pathlib import Path
import sys
import zipfile

import numpy as np
from threadpoolctl import threadpool_limits

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cli import research_phase_location as study
from cli import research_site_atlas as atlas
from cli.iekf_trial import digest,read
from models.phase_signature import signature
from models.stochastic_evidence import location_set


def verify():
    doc=study.checked()
    dest=study.DEST
    fit=read(dest/"fit.json")
    assert fit["protocol"]==digest(dest/"protocol.json")
    assert fit["model"]==digest(dest/"models.npz")
    switch=atlas.blind_switch()
    labels=read(atlas.DEST/"reference_labels.json")
    with np.load(dest/"models.npz",allow_pickle=False) as bank:
        with zipfile.ZipFile(atlas.DEST/"reference.zip") as archive:
            count=0
            for rid,report in atlas.observed(archive):
                call=switch.read(report)
                native=signature(report,call["start"],call["end"])
                np.testing.assert_array_equal(native,bank["native"][labels[rid]-1])
                count+=1
            assert count==39 and sorted(labels.values())==list(range(1,40))
        predictions={}
        for stage in ("calibration","test"):
            receipt=read(dest/(stage+"_generation.json"))
            assert receipt["protocol"]==digest(dest/"protocol.json")
            assert receipt["observations"]==digest(dest/(stage+".zip"))
            truth={r["id"]:r for r in doc["rows"] if r["stage"]==stage}
            assert set(truth)=={r["id"] for r in receipt["rows"]}
            for row in receipt["rows"]:
                if "failure" in row:
                    continue
                meta=truth[row["id"]]
                assert len(row["realized"])==int(meta["bus"]>0)
                for event in row["realized"]:
                    np.testing.assert_allclose([event["rf"],event["xf"],event["tc"]-event["tf"],event["bus"]],
                        [.01*meta["rscale"],.1*meta["xscale"],meta["duration"]/30,meta["bus"]],rtol=1e-10)
            pred=read(dest/(stage+"_predictions.json"))
            assert pred["fit"]==digest(dest/"fit.json")
            assert pred["observations"]==receipt["observations"]
            rows={r["id"]:r for r in pred["rows"]}
            assert set(rows)==set(truth) and len(rows)==len(pred["rows"])
            predictions[stage]=rows
            with zipfile.ZipFile(dest/(stage+".zip")) as archive:
                for rid,report in atlas.observed(archive):
                    row=rows[rid]
                    if report is None:
                        assert "failure" in row
                        continue
                    call=switch.read(report)
                    assert call["detected"]==row["detected"]
                    if not call["detected"] or "failure" in row:
                        continue
                    assert (row["start"],row["end"])==(call["start"],call["end"])
                    z=signature(report,call["start"],call["end"])
                    for method,source,mode in (("physics_split","physical","split"),
                            ("native_fixed","native","fixed"),("native_shared","native","shared"),
                            ("native_split","native","split")):
                        scores=[]
                        amps=[]
                        for template in bank[source]:
                            if mode=="fixed":
                                amplitude=[1.]
                                residual=z-template
                            elif mode=="shared":
                                amplitude=[max(0.,template@z/(template@template))]
                                residual=z-amplitude[0]*template
                            else:
                                a=max(0.,template[:96]@z[:96]/(template[:96]@template[:96]))
                                b=max(0.,template[96:]@z[96:]/(template[96:]@template[96:]))
                                amplitude=[a,b]
                                residual=np.r_[z[:96]-a*template[:96],z[96:]-b*template[96:]]
                            scores.append(residual@residual)
                            amps.append(amplitude)
                        np.testing.assert_allclose(scores,row[method],atol=1e-9,rtol=1e-12)
                        np.testing.assert_allclose(amps,row[method+"_amplitudes"],atol=1e-10)
                    np.testing.assert_allclose(sum(row["stochastic"]),1.,atol=1e-10)
    cal=read(dest/"calibration.json")
    assert cal["fit"]==digest(dest/"fit.json")
    assert cal["predictions"]==digest(dest/"calibration_predictions.json")
    for method,threshold in cal["thresholds"].items():
        scores=np.zeros(19)
        for truth in doc["rows"]:
            if truth["stage"]!="calibration" or not truth["bus"]:
                continue
            row=predictions["calibration"][truth["id"]]
            value=np.inf
            if method in row:
                value=(-np.log(max(row[method][truth["bus"]-1],1e-300)) if method=="stochastic"
                    else row[method][truth["bus"]-1]-min(row[method]))
            scores[truth["block"]]=max(scores[truth["block"]],value)
        np.testing.assert_allclose(scores,[np.inf if s is None else s for s in threshold["scores"]])
        assert sorted(scores)[17]==(np.inf if threshold["q"] is None else threshold["q"])
    result=read(dest/"results.json")
    assert result["predictions"]==digest(dest/"test_predictions.json")
    assert result["calibration"]==digest(dest/"calibration.json")
    for saved in result["records"]:
        method="native_split" if saved["method"]=="native_guarded" else saved["method"]
        row=predictions["test"][saved["id"]]
        sites=[]
        if method in row:
            q=cal["thresholds"][method]["q"]
            if method=="stochastic":
                sites=location_set(np.array(row[method]),q)
            else:
                values=np.array(row[method])
                sites=(np.flatnonzero(values-values.min()<=(np.inf if q is None else q))+1).tolist()
                if saved["method"]=="native_guarded" and len(sites)==1:
                    sites=sorted(set(sites)|set(row["phase_winners"]))
        assert sites==saved["sites"]
    print("Verified 39 independent references, native R/X/duration, all amplitudes and scores, calibration thresholds and location sets.")


if __name__=="__main__":
    with threadpool_limits(limits=1):
        verify()
