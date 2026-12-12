"""Freeze, calibrate and score a PMU-only post-reclosure torque localizer."""
import argparse
from hashlib import sha256
import io
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cli import torque_separation_plant as design
from cli.torque_context_trial import switching_score
from models import reclosure_separation as separation
from models.research_corotating_grid import CorotatingGrid
import numpy as np

spec = design.spec
DEST = design.DEST
MODEL = DEST/"bank.npz"
TRAIN = DEST/"training.json"
FIT = DEST/"fit.json"
GRID = ROOT/"reproducibility/iekf/grid.json"
ARMS = ("raw", *separation.MODES)
PRIMARY = "hybrid"


def observations(split):
    manifest = spec.read(DEST/f"{split}_generation.json")
    archive = DEST/f"{split}.zip"
    expected_lock = {"reference":None, "cal":TRAIN, "test":FIT}[split]
    if (manifest["archive"] != spec.digest(archive) or manifest["design"] != spec.digest(design.DESIGN)
            or manifest["lock"] != (spec.digest(expected_lock) if expected_lock else None)):
        raise ValueError("PMU archive seal mismatch")
    with zipfile.ZipFile(archive) as z:
        for row in manifest["records"]:
            if "failure" in row:
                yield row["id"], None
                continue
            data = z.read(row["id"]+".npy")
            if sha256(data).hexdigest()!=row["sha256"]:
                raise ValueError("anonymous record checksum mismatch")
            yield row["id"], np.load(io.BytesIO(data),allow_pickle=False)


def train():
    design.context.check()
    spec.first.forbid_plant()
    doc = spec.read(design.DESIGN)
    ref = {r["id"]:r for r in doc["rows"] if r["split"]=="reference"}
    references = [(ref[rid]["inertia"],pmu) for rid,pmu in observations("reference") if pmu is not None]
    bank = separation.fit_bank(CorotatingGrid(GRID),design.KNOTS,references)
    if not all(np.isfinite(v).all() for v in bank.values()):
        raise ArithmeticError("nonfinite response bank")
    with MODEL.open("xb") as f:
        np.savez_compressed(f,**bank)
    sources = ("models/reclosure_separation.py","cli/torque_separation_trial.py",*doc["sources"])
    spec.write(TRAIN,dict(design=spec.digest(design.DESIGN),model=spec.digest(MODEL),
                          sources=spec.plant.code_hash(sources), grid=spec.digest(GRID),
                          reference=spec.digest(DEST/"reference_generation.json"),counts=bank["counts"].tolist(),
                          spectral_model=spec.digest(spec.MODEL), spectral_fit=spec.digest(spec.FIT),
                          guard=spec.digest(design.context.LOCK), primary=PRIMARY,
                          contract="Single torque queried in 300..405 after LINE16-17 opens for 24 frames. "
                          "Estimate reclosure from two prefix jumps; fit 55 inertia hypotheses, scale "
                          "and channel offsets on post-reclosure frames strictly before 300. Propagate "
                          "P07 grid after closing; learned discrepancy from 21 independent zero-torque "
                          "references, quarter-reference shrinkage. Keep previous relative_power readout "
                          "fixed for all four arms. Inputs are one anonymous report at a time.",
                          decision="19 independent calibration blocks, worse true-source deficit in "
                          "each pair, order 18 (90% target pair coverage). Expand empty sets to both. "
                          "Raw arm gets identical recalibration; also score original frozen guard. "
                          "Only declare primary improvement if rank and informative correct singles "
                          "improve on same prospective events. Report wrong singles and coverage.",
                          diagnostics="After blind predictions, compare each forecast with the paired "
                          "no-torque trajectory in the centered 192x32 PMU window; measure error relative "
                          "to raw switching background and true incremental torque response. Compare "
                          "physical, reference-only and corrected physics with identical classifier. "
                          "Missing records remain in scheduled source denominator. No fault-detection claim."))


def check():
    lock = spec.read(TRAIN)
    if (lock["sources"]!=spec.plant.code_hash(lock["sources"]) or lock["model"]!=spec.digest(MODEL)
            or lock["design"]!=spec.digest(design.DESIGN) or lock["grid"]!=spec.digest(GRID)
            or lock["spectral_model"]!=spec.digest(spec.MODEL) or lock["spectral_fit"]!=spec.digest(spec.FIT)
            or lock["guard"]!=spec.digest(design.context.LOCK)
            or lock["reference"]!=spec.digest(DEST/"reference_generation.json")):
        raise ValueError("frozen model, source code or references changed")
    return lock


class Reader:
    def __init__(self):
        with np.load(MODEL,allow_pickle=False) as z:
            self.bank = {k:z[k] for k in separation.MODES}
        self.name = spec.read(spec.FIT)["primary"]
        with np.load(spec.MODEL,allow_pickle=False) as z:
            self.w = z[self.name]
            self.bias = float(z[self.name+"_offset"])
        self.guard = spec.read(design.context.LOCK)["threshold"]
        self.old_q = spec.read(spec.FIT)["thresholds"][self.name]

    def score(self,curve):
        features = spec.spectral.representations(curve)[self.name]
        return float(features@self.w+self.bias)

    def predict(self,pmu,thresholds=None):
        release = separation.reclosure_frame(pmu)
        observed = spec.pair.window(pmu,spec.pair.START)
        scores = {"raw":self.score(observed)}
        estimates = {}
        for arm in separation.MODES:
            recovery,estimates[arm] = separation.forecast(pmu,self.bank[arm],release)
            scores[arm] = self.score(observed-recovery)
        flag = switching_score(pmu)
        previous = spec.first.location_set(scores["raw"],self.old_q)
        out = dict(release=release,estimates=estimates,scores=scores,
                   original_sites=list(spec.pair.BUSES) if flag is None or flag>=self.guard else previous)
        if thresholds is not None:
            out["sites"]={arm:spec.first.location_set(scores[arm],thresholds[arm]) for arm in ARMS}
        return out


def predict(split):
    check()
    spec.first.forbid_plant()
    thresholds = None
    if split=="test":
        fit=spec.read(FIT)
        if fit["training"]!=spec.digest(TRAIN) or fit["calibration"]!=spec.digest(DEST/"cal_predictions.json"):
            raise ValueError("threshold seal mismatch")
        thresholds=fit["thresholds"]
    reader=Reader()
    rows=[]
    for rid,pmu in observations(split):
        row=dict(id=rid)
        if pmu is None:
            row["failure"]="generation"
        else:
            try:
                row.update(reader.predict(pmu,thresholds))
            except (ValueError,ArithmeticError,np.linalg.LinAlgError) as exc:
                row["failure"]=str(exc)
        rows.append(row)
    spec.write(DEST/f"{split}_predictions.json",dict(training=spec.digest(TRAIN),
               generation=spec.digest(DEST/f"{split}_generation.json"),
               fit=spec.digest(FIT) if split=="test" else None,rows=rows))


def grading_data(split):
    lock=check()
    pred=spec.read(DEST/f"{split}_predictions.json")
    truth={r["id"]:r for r in spec.read(design.DESIGN)["rows"] if r["split"]==split}
    if (pred["training"]!=spec.digest(TRAIN) or pred["generation"]!=spec.digest(DEST/f"{split}_generation.json")
            or pred["fit"]!=(spec.digest(FIT) if split=="test" else None)
            or sorted(truth)!=sorted(r["id"] for r in pred["rows"])):
        raise ValueError("prediction seal or cohort mismatch")
    return lock,truth,pred["rows"]


def calibrate():
    lock,truth,rows=grading_data("cal")
    thresholds={}
    for arm in ARMS:
        deficits={}
        for r in rows:
            t=truth[r["id"]]
            value=np.inf if "failure" in r else r["scores"][arm]*(-1 if t["bus"]==35 else 1)
            deficits[t["block"]]=max(deficits.get(t["block"],-np.inf),value)
        if len(deficits)!=19:
            raise ValueError("expected nineteen calibration pairs")
        q=sorted(deficits.values())[17]
        thresholds[arm]=float(q) if np.isfinite(q) else None
    spec.write(FIT,dict(training=spec.digest(TRAIN),model=lock["model"],sources=lock["sources"],
                        design=lock["design"],calibration=spec.digest(DEST/"cal_predictions.json"),
                        thresholds=thresholds,primary=PRIMARY))


def summarize(truth,rows,arm):
    counts=dict(scheduled=0,rank_correct=0,single=0,wrong_single=0,covered=0,missing=0,
                by_source={"35":0,"36":0})
    blocks={}
    for r in rows:
        t=truth[r["id"]]
        if t["bus"]==0:
            continue
        counts["scheduled"]+=1
        rank_ok=covered=False
        if "failure" in r:
            counts["missing"]+=1
        else:
            key="raw" if arm=="old_guard" else arm
            sites=r["original_sites"] if arm=="old_guard" else r["sites"][key]
            rank_ok=(35 if r["scores"][key]>=0 else 36)==t["bus"]
            covered=t["bus"] in sites
            counts["single"]+=int(len(sites)==1)
            counts["wrong_single"]+=int(len(sites)==1 and not covered)
            counts["covered"]+=int(covered)
        counts["rank_correct"]+=int(rank_ok)
        counts["by_source"][str(t["bus"])]+=int(rank_ok)
        block=blocks.setdefault(t["block"],[0,0])
        block[0]+=int(rank_ok)
        block[1]+=int(covered)
    return dict(**counts,pairs_covered=sum(c==2 for _,c in blocks.values()),
                rank_correct_by_block={k:n for k,(n,_) in blocks.items()})


def grade():
    _,truth,rows=grading_data("test")
    summary={a:summarize(truth,rows,a) for a in ("old_guard",*ARMS)}
    reports=dict(observations("test"))
    null={r["block"]:reports[r["id"]] for r in truth.values() if r["bus"]==0}
    reader=Reader()
    diagnostic=[]
    for r in rows:
        t=truth[r["id"]]
        if not t["bus"] or "failure" in r or null[t["block"]] is None:
            continue
        observed=spec.pair.window(reports[r["id"]],spec.pair.START)
        actual=spec.pair.window(null[t["block"]],spec.pair.START)
        increment=observed-actual
        oracle_score=reader.score(increment)
        rel=spec.pair.START-r["release"]
        out=dict(id=r["id"],block=t["block"],bus=t["bus"],oracle_score=oracle_score,
                 edge_delay=r["release"]-(t["line_clock"]+separation.OPEN_FRAMES),arms={})
        for arm in ARMS:
            forecast=np.zeros_like(actual)
            if arm in separation.MODES:
                est=r["estimates"][arm]
                i=np.abs(separation.INERTIAS-est["inertia"]).argmin()
                curve=reader.bank[arm][i]
                forecast=est["scale"]*(curve[rel:rel+len(actual)]-curve[rel-18:rel].mean(axis=0))
            err=actual-forecast
            out["arms"][arm]=dict(background_fraction=float(np.linalg.norm(err)/np.linalg.norm(actual)),
                error_over_torque=float(np.linalg.norm(err)/np.linalg.norm(increment)),
                retained_torque_gain=float(np.vdot(observed-forecast,increment)/np.vdot(increment,increment)))
        diagnostic.append(out)
    spec.write(DEST/"results.json",dict(predictions=spec.digest(DEST/"test_predictions.json"),
               primary=PRIMARY,summary=summary,diagnostics=diagnostic))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage",choices=["train","predict","calibrate","grade"])
    parser.add_argument("--split",choices=["cal","test"],default="cal")
    args=parser.parse_args()
    if args.stage=="predict":
        predict(args.split)
    else:
        {"train":train,"calibrate":calibrate,"grade":grade}[args.stage]()
