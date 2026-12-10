"""Verify preregistered geometry, raw data integrity, independent radii, calls and cohort counts."""
import hashlib
import io
import json
from pathlib import Path
import sys
import zipfile
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cli import minimax_plant as study
from cli.iekf_trial import digest, read
from models.minimax_sites import observed


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def verify():
    dest=study.DEST
    lock=study.verify_lock()
    doc=read(study.DESIGN)
    rows={r["id"]:r for r in doc["rows"]}
    check(len(rows)==len(doc["rows"])==336,"record coverage")
    transform=np.asarray(lock["transform"])
    predictions=read(dest/"predictions.json")
    results=read(dest/"results.json")
    check(predictions["lock"]==results["lock"]==digest(study.LOCK),"estimator seal")
    check(results["predictions"]==digest(dest/"predictions.json"),"prediction seal")
    check(results["audit_archive"]==digest(dest/"test_clean.zip") and
          predictions["observations"]==digest(dest/"test_pmu.zip"),"raw archive seal")
    for stage in ("development","test"):
        ids={i for i,r in rows.items() if (r["split"]=="test")== (stage=="test")}
        for kind in ("pmu","clean"):
            with zipfile.ZipFile(dest/(stage+"_"+kind+".zip")) as archive:
                manifest=json.loads(archive.read("manifest.json"))
                check(manifest["design"]==digest(study.DESIGN) and
                      manifest["lock"]==(predictions["lock"] if stage=="test" else None),"plant receipt")
                check(ids=={r["id"] for r in manifest["records"]} and len(ids)==len(manifest["records"]),"missing plant parent")
                for rec in manifest["records"]:
                    i=rec["id"]; row=rows[i]
                    if "failure" in rec:
                        check(stage=="test" and "failure" in predictions["records"][i],"unreported generation failure")
                        continue
                    payload=archive.read(f"{kind}/{i}.npy")
                    check(hashlib.sha256(payload).hexdigest()==rec["hashes"][kind],"observation digest")
                    if row["split"]=="noise":
                        continue
                    c,b=row["context"],row["bus"]
                    site=lock["contexts"][c]["sites"][str(b)]
                    if kind=="clean":
                        _,raw=observed(np.load(io.BytesIO(payload)),row["time"]+1)
                        q=np.linalg.norm(np.linalg.lstsq(site["tangent"],transform@raw-site["center"],rcond=None)[0])
                        expected=(site["calibration_scores"][row["block"]] if stage=="development" else
                                  next(r["radius_score"] for r in results["records"] if r["id"]==i))
                        check(np.isclose(q,expected,rtol=1.e-7,atol=1.e-8),"independent radius score")
                    elif stage=="test":
                        onset,raw=observed(np.load(io.BytesIO(payload)))
                        feature=transform@raw
                        score=predictions["records"][i]
                        check(onset==score["onset"] and len(score["calls"])==15,"blind clock or candidate count")
                        for call in score["calls"]:
                            a,b=call["pair"]
                            p=lock["contexts"][c]["pairs"][f"{a}-{b}"]
                            margin=np.dot(p["normal"],feature)-p["threshold"]
                            chosen=a if margin<=0 else b
                            check(np.isclose(margin,call["margin"]) and call["sites"]==
                                  ([chosen] if p["lower"]>=lock["threshold"] else [a,b]),"decision mismatch")
    for model in lock["contexts"].values():
        for site in model["sites"].values():
            check(site["radius"]==max(site["calibration_scores"]) and len(site["calibration_scores"])==19,"radius order statistic")
        for name,p in model["pairs"].items():
            left,right=(model["sites"][b] for b in name.split("-"))
            delta=np.subtract(right["center"],left["center"])
            L,R=(v["radius"]*np.array(v["axes"]) for v in (left,right))
            a,b,n=map(np.asarray,(p["left_witness"],p["right_witness"],p["normal"]))
            check(max(np.linalg.norm(a),np.linalg.norm(b),np.linalg.norm(n))<=1.+1.e-10,"infeasible distance witness")
            hi=np.linalg.norm(delta+R@b-L@a)
            lo=max(0.,n@delta-np.linalg.norm(L.T@n)-np.linalg.norm(R.T@n))
            check(p["lower"]<=lo+1.e-9 and hi<=p["upper"]+1.e-9 and p["lower"]<=p["upper"],"invalid distance bounds")
    check(len(results["contrasts"])==480 and len(results["summary"])==30,"incomplete grading")
    for row in results["contrasts"]:
        meta=rows[row["id"]]
        check(meta["bus"]==row["bus"] and meta["context"]==row["context"],"label mismatch")
        if "failure" in row:
            continue
        pair=list(map(int,row["pair"].split("-")))
        call=next(x for x in predictions["records"][row["id"]]["calls"] if x["pair"]==pair)
        check(meta["bus"] in pair and bool(row["covered"])==(meta["bus"] in call["sites"])
              and bool(row["single_correct"])==(call["sites"]==[meta["bus"]]),"incorrect recount")
    print("Verified 30 prespecified forecasts, 228 independent-by-block calibration scores, 96 test records and 480 paired readings.")


if __name__=="__main__":
    verify()
