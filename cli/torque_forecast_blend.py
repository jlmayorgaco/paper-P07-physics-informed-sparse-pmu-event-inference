"""Confirm reliability weighting applied to the complete physical and reference forecasts."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import io
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cli import torque_reliability_trial as prior
import numpy as np

base = prior.previous
spec = prior.spec
DEST = ROOT/"reproducibility/torque_forecast_blend_20261211"
LOCK = DEST/"freeze.json"
FIT = DEST/"fit.json"
ARMS = ("raw","physical","references","residual_blend","forecast_blend")


class Forecaster:
    def __init__(self):
        self.reader = base.Reader()
        self.banks = {a:self.reader.bank[a] for a in ("physical","references")}
        with np.load(prior.MODEL,allow_pickle=False) as f:
            weight = f["weights"]
            self.banks["residual_blend"] = f["reliable"]
        self.banks["forecast_blend"] = weight*self.banks["physical"] + (1-weight)*self.banks["references"]

    def read(self,report,thresholds):
        prefix = report[:spec.pair.START]
        release = base.separation.reclosure_frame(prefix)
        curve = spec.pair.window(report,spec.pair.START)
        scores = {"raw":self.reader.score(curve)}
        state = {}
        for arm,bank in self.banks.items():
            forecast,state[arm] = base.separation.forecast(prefix,bank,release)
            scores[arm] = self.reader.score(curve-forecast)
        flag = base.switching_score(report)
        original = spec.first.location_set(scores["raw"],self.reader.old_q)
        result = dict(release=release, scores=scores, estimates=state,
                      original_sites=[35,36] if flag is None or flag>=self.reader.guard else original)
        if thresholds is not None:
            result["sites"]={a:spec.first.location_set(scores[a],thresholds[a]) for a in ARMS}
        return result


def freeze():
    from cli import forensic_stress as native
    prev_lock = prior.checked()
    plant = native.base.Plant(spec.RUNTIME)
    seed = 136024118
    rng = np.random.default_rng(seed)
    rows = []
    for split,n,sites in (("cal",19,[35,36]),("test",24,[0,35,36])):
        for block in range(n):
            tick = int(rng.integers(325,385))
            line = tick-int(rng.integers(145,186))
            mass = float(rng.uniform(.95,1.22))
            duration = int(rng.choice(spec.pair.DURATIONS))
            dose = float(rng.uniform(.075,.125))
            noise = float(rng.uniform(.0005,.0015))
            nuisance = rng.uniform(-.006,.006,2).tolist()
            native_seed = int(rng.integers(1,2**29))
            for bus in rng.permutation(sites).tolist():
                rid = rng.bytes(12).hex()
                events = [(line,2,"LINE16-17",1.)]
                if bus:
                    events.append((tick,3,f"BUS{bus}",dose))
                parent = native.nominal_parent(plant,(rid,nuisance,events,[]),native_seed)
                for event_list in (parent["truth"],parent["physical"]):
                    for e in event_list:
                        if e["code"]==3:
                            e.update(end=tick+duration,duration=duration)
                rows.append(dict(id=rid,split=split,block=block,bus=bus,line_clock=line,torque_clock=tick,
                                 duration=duration,dose=dose,inertia=mass,noise_rms=noise,parent=parent))
    earlier = [prev_lock["rows"],spec.read(base.design.DESIGN)["rows"],spec.read(base.design.context.LOCK)["rows"],
               spec.read(spec.SPEC)["rows"],spec.read(spec.plant.DESIGN)["records"]]
    seeds = {r["parent"]["native_seed"] for r in rows}
    if len(seeds)!=43 or seeds & {r["parent"]["native_seed"] for g in earlier for r in g}:
        raise ValueError("native seeds must be independent of earlier panels")
    DEST.mkdir(parents=True,exist_ok=True)
    spec.write(LOCK,dict(rows=rows,seed=seed,sources=spec.plant.code_hash(("cli/torque_forecast_blend.py",*prev_lock["sources"])),
        runtime=plant.runtime_hashes,case=plant.case_hash,versions=prev_lock["versions"],
        previous=spec.digest(prior.LOCK),weights=spec.digest(prior.MODEL),primary="forecast_blend",
        method="Weight the full physical trajectory P(m) and interpolated no-torque references D(m) "
        "per channel: w P(m)+(1-w) D(m), then estimate index and scalar gain using only pre-300 "
        "reports. This removes (1-w)*(P(m)-interpolate(P_knots)) left by residual interpolation. "
        "Unchanged weights from the 21 no-torque references, classifier, onset detection, prior and "
        "all inputs. Trigger for this revision: prior calibration 28/38 to 35/38 when reordered. "
        "Independent 19 calibration pairs, maximum truth deficit per pair, rank 18, empty set to both. "
        "24 independent test triplets including counterfactual control held out from inference. "
        "Same-record controls old guard, recalibrated raw, physics only, references only and residual blend."))


def checked():
    f=spec.read(LOCK)
    prior.checked()
    if (f["sources"]!=spec.plant.code_hash(f["sources"]) or f["previous"]!=spec.digest(prior.LOCK)
            or f["weights"]!=spec.digest(prior.MODEL)):
        raise ValueError("model differs from freeze")
    return f


def generate(split,workers):
    from cli import forensic_stress as native
    f=checked(); plant=native.base.Plant(spec.RUNTIME)
    if (f["runtime"]!=plant.runtime_hashes or f["case"]!=plant.case_hash or
            f["versions"]!={k:spec.version(k) for k in f["versions"]}):
        raise ValueError("simulator configuration changed")
    threshold_seal=None
    if split=="test":
        if spec.read(FIT)["freeze"]!=spec.digest(LOCK):
            raise ValueError("thresholds changed")
        threshold_seal=spec.digest(FIT)
    scratch="blend_"+split
    folder=base.design.WORK/scratch
    folder.mkdir(parents=True,exist_ok=True)
    archive=DEST/f"{split}.zip"
    if archive.exists():
        raise FileExistsError(archive)
    rows=sorted((r for r in f["rows"] if r["split"]==split),key=lambda r:r["id"])
    with ProcessPoolExecutor(workers,initializer=native.init_worker,initargs=(spec.RUNTIME,)) as pool:
        receipts=list(pool.map(base.design.worker,((scratch,r) for r in rows)))
    with zipfile.ZipFile(archive,"x") as z:
        for r in receipts:
            if "failure" not in r:
                path=folder/(r["id"]+".npy")
                if spec.digest(path)!=r["sha256"]:
                    raise ValueError("changed ANDES output")
                spec.add_entry(z,path.name,path.read_bytes())
    spec.write(DEST/f"{split}_generation.json",dict(freeze=spec.digest(LOCK),fit=threshold_seal,
               archive=spec.digest(archive),records=receipts))


def reports(split):
    manifest=spec.read(DEST/f"{split}_generation.json")
    path=DEST/f"{split}.zip"
    if (manifest["archive"]!=spec.digest(path) or manifest["freeze"]!=spec.digest(LOCK)
            or manifest["fit"]!=(spec.digest(FIT) if split=="test" else None)):
        raise ValueError("archive seal mismatch")
    with zipfile.ZipFile(path) as z:
        for r in manifest["records"]:
            if "failure" in r:
                yield r["id"],None
                continue
            data=z.read(r["id"]+".npy")
            if sha256(data).hexdigest()!=r["sha256"]:
                raise ValueError("PMU record receipt mismatch")
            yield r["id"],np.load(io.BytesIO(data),allow_pickle=False)


def predict(split):
    checked()
    spec.first.forbid_plant()
    forecaster=Forecaster(); q=spec.read(FIT)["thresholds"] if split=="test" else None
    rows=[]
    for rid,report in reports(split):
        row=dict(id=rid);rows.append(row)
        if report is None:
            row["failure"]="generation"
        else:
            try:
                row.update(forecaster.read(report,q))
            except (ValueError,ArithmeticError,np.linalg.LinAlgError) as e:
                row["failure"]=str(e)
    spec.write(DEST/f"{split}_predictions.json",dict(freeze=spec.digest(LOCK),rows=rows,
               generation=spec.digest(DEST/f"{split}_generation.json"),
               fit=spec.digest(FIT) if split=="test" else None))


def score(split):
    truth={r["id"]:r for r in checked()["rows"] if r["split"]==split}
    path=DEST/f"{split}_predictions.json"
    pred=spec.read(path);rows=pred["rows"]
    if (pred["freeze"]!=spec.digest(LOCK) or pred["generation"]!=spec.digest(DEST/f"{split}_generation.json")
            or pred["fit"]!=(spec.digest(FIT) if split=="test" else None)
            or sorted(truth)!=sorted(r["id"] for r in rows)):
        raise ValueError("blind prediction seal or cohort mismatch")
    if split=="cal":
        thresholds={}
        for arm in ARMS:
            blocks={}
            for r in rows:
                t=truth[r["id"]]
                loss=np.inf if "failure" in r else r["scores"][arm]*(-1 if t["bus"]==35 else 1)
                blocks[t["block"]]=max(loss,blocks.get(t["block"],-np.inf))
            if len(blocks)!=19:
                raise ValueError("incomplete calibration")
            q=sorted(blocks.values())[17]
            thresholds[arm]=float(q) if np.isfinite(q) else None
        spec.write(FIT,dict(freeze=spec.digest(LOCK),calibration=spec.digest(path),thresholds=thresholds))
        return
    arrays=dict(reports(split))
    observed={k:spec.pair.window(v,300) for k,v in arrays.items() if v is not None}
    controls={t["block"]:observed[k] for k,t in truth.items() if t["bus"]==0 and k in observed}
    forecaster=Forecaster(); diag=[]
    for r in rows:
        rid=r["id"]; t=truth[rid]
        if not t["bus"] or "failure" in r or t["block"] not in controls:
            continue
        actual=controls[t["block"]]; torque=observed[rid]-actual
        entry=dict(id=rid,bus=t["bus"],oracle=forecaster.reader.score(torque),arms={})
        for arm in ARMS:
            fc=np.zeros_like(actual)
            if arm in forecaster.banks:
                fc,est=base.separation.forecast(arrays[rid][:300],forecaster.banks[arm],r["release"])
                if est!=r["estimates"][arm]:
                    raise ValueError("prefix-only forecast not reproducible")
            error=actual-fc
            entry["arms"][arm]=dict(background_fraction=float(np.linalg.norm(error)/np.linalg.norm(actual)),
                error_over_torque=float(np.linalg.norm(error)/np.linalg.norm(torque)),
                retained_torque_gain=float(np.vdot(observed[rid]-fc,torque)/np.vdot(torque,torque)))
        diag.append(entry)
    spec.write(DEST/"results.json",dict(primary="forecast_blend",predictions=spec.digest(path),
               summary={a:base.summarize(truth,rows,a) for a in ("old_guard",*ARMS)},diagnostics=diag))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage",choices=["freeze","generate","predict","score"])
    parser.add_argument("--split",choices=["cal","test"],default="cal")
    parser.add_argument("--workers",type=int,default=6)
    args=parser.parse_args()
    if args.stage=="freeze":
        freeze()
    elif args.stage=="generate":
        generate(args.split,args.workers)
    else:
        {"predict":predict,"score":score}[args.stage](args.split)
