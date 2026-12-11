"""Freeze and test seven-class whole-record inference on anonymous ANDES reports."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import zipfile

for key in ("OPENBLAS_NUM_THREADS","MKL_NUM_THREADS","OMP_NUM_THREADS"):
    os.environ[key]="1"
import numpy as np
from threadpoolctl import threadpool_limits

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cli import iekf_trial as base
from cli import research_seven_transfer as old
from cli import research_site_atlas as atlas
from cli import research_phase_location as source_reader
from cli.research_recovery_plant import add_entry
from models.iekf_reader import Reader,diff
from models.forensic_sweep import FullRecord,Forcing
from models.research_corotating_grid import CorotatingGrid
from models.seven_integrated import SevenIntegrated,native_groups,event_signature
from models.seven_recovery import RecoveryGrid,RecoveryReader
from models.phase_signature import signature

DEST=ROOT/"reproducibility/seven_unified_20261210"
WORK=ROOT/"output/seven_unified_20261210"
STEP=base.RUNTIME/"src/bayes_v3/native_bank.npz"
TORQUE=base.RUNTIME/"src/bayes_v3/torque_history.npz"
SOURCES=("cli/seven_unified_trial.py","models/seven_integrated.py","models/seven_recovery.py",
    "models/stochastic_evidence.py","models/phase_signature.py",
    "models/forensic_sweep.py",*old.SOURCES)
ASSETS=(STEP,TORQUE,atlas.DEST/"reference.zip",atlas.DEST/"reference_labels.json",
    source_reader.DEST/"models.npz",source_reader.DEST/"calibration.json",
    DEST/"reference_pulses.zip",DEST/"reference_plan.json",DEST/"reference_generation.json")


def hashes():
    return {p:hashlib.sha256((ROOT/p).read_bytes().replace(b"\r\n",b"\n")).hexdigest() for p in SOURCES}


def asset_hashes():
    return {p.relative_to(ROOT).as_posix():base.digest(p) for p in ASSETS}


def reference_plan():
    from cli import forensic_stress as native
    plant=native.base.Plant(base.RUNTIME)
    grid=atlas.Grid(atlas.CASE)
    rng=np.random.default_rng(202612116)
    rows=[]
    for key in grid.catalogue():
        code,i,j=key
        if code not in (2,3,4):
            continue
        site=f"LINE{i}-{j}" if code==2 else f"BUS{i}"
        rid=rng.bytes(12).hex()
        strength=1. if code==2 else .1
        parent=native.nominal_parent(plant,(rid,(0.,0.),((300,code,site,strength),),()),int(rng.integers(1,2**30)))
        rows.append(dict(id=rid,key=list(key),onset=300,parent=parent,inertia=1.,noise_rms=0.))
    DEST.mkdir(parents=True,exist_ok=True)
    base.write(DEST/"reference_plan.json",dict(sources=hashes(),native=plant.runtime_hashes,case=plant.case_hash,
        rows=rows,purpose="Isolated nominal finite-pulse calibration for all line, torque and load keys. "
        "Created before test freeze. Preserve failures and fall back explicitly to prior step/physical bank."))


def reference_one(row):
    old.RUN=WORK/"references"
    return old.generate_one(row)


def reference_generate(workers):
    from cli import forensic_stress as native
    doc=base.read(DEST/"reference_plan.json")
    if doc["sources"]!=hashes():
        raise ValueError("reference generator changed")
    folder=WORK/"references"
    folder.mkdir(parents=True,exist_ok=False)
    with ProcessPoolExecutor(workers,initializer=native.init_worker,initargs=(base.RUNTIME,)) as pool:
        audit=list(pool.map(reference_one,doc["rows"]))
    with zipfile.ZipFile(DEST/"reference_pulses.zip","x") as archive:
        index=[]
        for row in audit:
            if "failure" in row:
                index.append(dict(id=row["id"],failure=row["failure"]))
            else:
                file=folder/(row["id"]+".npy")
                assert base.digest(file)==row["sha256"]
                add_entry(archive,"pmu/"+row["id"]+".npy",file.read_bytes())
                index.append(dict(id=row["id"],sha=row["sha256"]))
        add_entry(archive,"index.json",json.dumps(index).encode())
    base.write(DEST/"reference_generation.json",dict(plan=base.digest(DEST/"reference_plan.json"),
        archive=base.digest(DEST/"reference_pulses.zip"),records=audit))


def fit():
    atlas.blind_switch()
    full=FullRecord(CorotatingGrid(atlas.CASE))
    labels=base.read(atlas.DEST/"reference_labels.json")
    faults={}
    from models.research_switch_location import SwitchLocation
    detector=SwitchLocation(full.reader.grid)
    with zipfile.ZipFile(atlas.DEST/"reference.zip") as archive:
        for rid,report in atlas.observed(archive):
            call=detector.read(report)
            onset=call["start"]-1
            center=report[onset-1,:,:4].reshape(32)
            before=diff(report[onset-12:onset,:,:4].reshape(-1,32),center).mean(axis=0)
            faults[labels[rid]]=diff(report[onset:onset+84,:,:4].reshape(-1,32),center)-before
    pulse_bank={}
    class_keys={code:[] for code in (2,3,4)}
    class_signatures={code:[] for code in (2,3,4)}
    if (DEST/"reference_pulses.zip").exists():
        pulse_labels={r["id"]:r for r in base.read(DEST/"reference_plan.json")["rows"]}
        with zipfile.ZipFile(DEST/"reference_pulses.zip") as archive:
            for rid,report in atlas.observed(archive):
                if report is None:
                    continue
                row=pulse_labels[rid];onset=row["onset"]
                center=report[onset-1,:,:4].reshape(32)
                before=diff(report[onset-12:onset,:,:4].reshape(-1,32),center).mean(axis=0)
                pulse_bank[tuple(row["key"])]=diff(report[onset:onset+84,:,:4].reshape(-1,32),center)-before
                code=row["key"][0]
                class_keys[code].append(row["key"])
                from models.iekf_grid import DURATION
                class_signatures[code].append(event_signature(report,onset+1,onset+1+DURATION[code])[0])
    with np.load(STEP,allow_pickle=False) as step,np.load(TORQUE,allow_pickle=False) as torque:
        groups,audit=native_groups(full,step,torque,faults,pulse_bank)
    DEST.mkdir(parents=True,exist_ok=True)
    arrays={}
    for code in (2,3,4):
        arrays[f"source_keys_{code}"]=np.array(class_keys[code])
        arrays[f"source_signatures_{code}"]=np.array(class_signatures[code])
    for index,group in enumerate(groups):
        arrays[f"keys_{index}"]=np.array(group.keys)
        arrays[f"direct_{index}"]=group.d
        arrays[f"input_{index}"]=group.b
    with (DEST/"forcing_bank.npz").open("xb") as stream:
        np.savez_compressed(stream,**arrays)
    base.write(DEST/"fit.json",dict(sources=hashes(),assets=asset_hashes(),
        coefficients=base.digest(DEST/"forcing_bank.npz"),audit=audit,
        pulse_calibration=base.digest(DEST/"reference_pulses.zip") if pulse_bank else None,
        pulse_plan=base.digest(DEST/"reference_plan.json") if pulse_bank else None,
        pulse_receipt=base.digest(DEST/"reference_generation.json") if pulse_bank else None))


def freeze():
    from cli import forensic_stress as native
    plant=native.base.Plant(base.RUNTIME)
    rng=np.random.default_rng(202612117)
    records=[]
    lines=("LINE16-17","LINE6-7","LINE21-22","LINE28-29")
    for block in range(4):
        first=int(rng.integers(155,201));second=int(rng.integers(380,436))
        nuisance=rng.uniform(-.005,.005,2).tolist()
        native_seed=int(rng.integers(1,2**30))
        fault=int(rng.choice([12,14,20,23,32,35]))
        gen=int(rng.choice([30,32,35,36,38,39]))
        load=int(rng.choice([8,21,27]))
        pmu=int(rng.choice(atlas.Grid(atlas.CASE).pb+1))
        other=int(rng.choice([2,5,6,10,19,22,29,39]))
        torque=float(rng.uniform(.09,.12));demand=float(rng.uniform(.085,.12))
        offset=int(rng.integers(0,5))
        scenarios=(
            ("load_fault",((first,4,f"BUS{load}",demand),(second,1,f"BUS{fault}",1.)),()),
            ("line_torque",((first,2,lines[block],1.),(second,3,f"BUS{gen}",torque)),()),
            ("gap_bias",(),((first,5,pmu,34,1.),(second,7,other,36,float(rng.uniform(.9,1.1))))),
            ("mixed",((first+42,3,f"BUS{gen}",torque),),((first+42+offset,5,pmu,33,1.),)),
            ("fault_line",((first,1,f"BUS{fault}",1.),(second,2,lines[(block+1)%4],1.)),()),
            ("torque_load",((first,3,f"BUS{gen}",torque),(second,4,f"BUS{load}",demand)),()),
            ("quiet",(),()))
        for family,physical,sensors in scenarios:
            rid=rng.bytes(12).hex()
            parent=native.nominal_parent(plant,(rid,nuisance,physical,sensors),native_seed)
            records.append(dict(id=rid,block=block,family=family,parent=parent,
                inertia=(1.,1.2)[block%2],noise_rms=(0.,.001)[block//2]))
    fitdoc=base.read(DEST/"fit.json")
    if fitdoc["sources"]!=hashes() or fitdoc["assets"]!=asset_hashes():
        raise ValueError("fit changed before freeze")
    base.write(DEST/"protocol.json",dict(sources=hashes(),assets=asset_hashes(),
        fit=base.digest(DEST/"fit.json"),native=plant.runtime_hashes,case=plant.case_hash,records=records,
        scope="28 new files in4 independent paired seed blocks,44 episodes across7 registered classes. "
        "Eight existing four-channel phasor streams and availability. Same fixed duration per registered "
        "electrical intervention; amplitudes, clocks, sites, instrument IDs, noise and inertia vary. "
        "All case catalogue assets compete. Four safe scheduled line sources; bank contains broader catalogue.",
        method="Class-aware whole-record affine Gaussian onset scan. Full isolated native pulse references "
        "calibrate finite pulse forcings and continuation state. Full39 archived fault pulses. Positive normal "
        "amplitudes N(1,.5²) integrated in surrogate. Histories have up to2 pulses separated by at least100 "
        "reports, matching original Reader domain; measured gaps may be nearby and form mixed. Time/source prior penalty "
        "n log(T*K). Three leaders per family and full source alternatives at those times; conditional "
        "second-event sweep. Family-diverse retained histories undergo full switching nonlinear IEKF replay. "
        "Forty physical states plus4 graph OU torque states, tau=.6s sigma=.005. Unchanged baseline has40states. "
        "Numerical replay failures are recorded and excluded from conditional normalization. PMU gaps measured "
        "from masks, torque-gap within8 reports becomes mixed; gaps also propose torque candidates at +/-8. "
        "Fault location conditional on class uses frozen native per-phase projection and prior19-block "
        "q=source_reader native_split. No multiplication of that score into history evidence. "
        "Other physical classes use native pulse source signatures,48-report common angular-frequency "
        "continuation removal and +/-4 registration, retaining only PMUs fully observed in that source window. "
        "At least3 PMUs required; ranked assets for these classes are not coverage-calibrated. "
        "Tensor is pushforward of retained-history weights under this conditional location rule; its "
        "probabilities remain conditional to screening and are not calibrated plant probabilities. "
        "Baseline is unchanged Reader(CorotatingGrid).infer. Both blind to labels, class, count, sites and clocks. "
        "No ANDES import during inference; reference archives are fixed inputs.",
        optimality="Amplitude marginalization is analytic for a fixed Gaussian surrogate history, with "
        "numerical bivariate Gaussian integration. Full nonlinear optimum is not claimed: empirical noise "
        "and priors, onset/history screening, IEKF linearization, finite catalogue, at most2 separated pulses "
        "and conditional source projection limit the estimator. Actual end-to-end evidence comes from this test.",
        grading="Timestamp-first one-to-one match within8 reports, then class and full asset; mixed "
        "requires generator and PMU. Failed records remain in denominators. Report per-class detection, "
        "classification, exact joint result, extras, quiet alarms, count equality and BUS8 false loads. "
        "No threshold changes after generating the new test."))


def checked():
    doc=base.read(DEST/"protocol.json")
    if doc["sources"]!=hashes() or doc["assets"]!=asset_hashes():
        raise ValueError("frozen sources or assets changed")
    if doc["fit"]!=base.digest(DEST/"fit.json") or base.read(DEST/"fit.json")["coefficients"]!=base.digest(DEST/"forcing_bank.npz"):
        raise ValueError("frozen forcing bank changed")
    return doc


def generate_one(row):
    old.RUN=WORK
    return old.generate_one(row)


def generate(workers):
    from cli import forensic_stress as native
    doc=checked()
    plant=native.base.Plant(base.RUNTIME)
    if plant.runtime_hashes!=doc["native"] or plant.case_hash!=doc["case"]:
        raise ValueError("native plant changed")
    WORK.mkdir(parents=True,exist_ok=True)
    with ProcessPoolExecutor(workers,initializer=native.init_worker,initargs=(base.RUNTIME,)) as pool:
        audit=list(pool.map(generate_one,doc["records"]))
    with zipfile.ZipFile(DEST/"observations.zip","x") as archive:
        index=[]
        for row in audit:
            if "failure" in row:
                index.append(dict(id=row["id"],failure=row["failure"]))
            else:
                file=WORK/(row["id"]+".npy")
                if base.digest(file)!=row["sha256"]:
                    raise ValueError("observation differs from native receipt")
                add_entry(archive,"pmu/"+row["id"]+".npy",file.read_bytes())
                index.append(dict(id=row["id"],sha=row["sha256"]))
        add_entry(archive,"index.json",json.dumps(index).encode())
    base.write(DEST/"generation.json",dict(protocol=base.digest(DEST/"protocol.json"),
        observations=base.digest(DEST/"observations.zip"),records=audit))


def init_reader():
    from cli.iekf_read import NoPlant
    if NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("simulator imported in inference worker")
    sys.meta_path.insert(0,NoPlant())
    global integrated,baseline
    full=FullRecord(CorotatingGrid(atlas.CASE))
    baseline=full.reader
    augmented=RecoveryGrid(full.reader.grid)
    full.reader=RecoveryReader(augmented)
    full.A=augmented.step(augmented.x0,full.reader.normal)[1]
    full.C=augmented.measure(augmented.x0,full.reader.normal)[1]
    full.clearance={key:np.pad(value,((0,4),(0,0))) for key,value in full.clearance.items()}
    groups=[]
    class_sources={}
    with np.load(DEST/"forcing_bank.npz",allow_pickle=False) as bank:
        for index in range(5):
            keys=[tuple(map(int,k)) for k in bank[f"keys_{index}"]]
            direct=bank[f"direct_{index}"]
            groups.append(Forcing(keys,np.pad(bank[f"input_{index}"],((0,0),(0,4),(0,0))),direct))
        for code in (2,3,4):
            class_sources[code]=([tuple(map(int,k)) for k in bank[f"source_keys_{code}"]],
                bank[f"source_signatures_{code}"].copy())
    with np.load(source_reader.DEST/"models.npz",allow_pickle=False) as bank:
        faults=bank["native"].copy()
    q=base.read(source_reader.DEST/"calibration.json")["thresholds"]["native_split"]["q"]
    integrated=SevenIntegrated(full,groups,faults,np.inf if q is None else q,class_sources)


def predict_one(item):
    rid,report=item
    row=dict(id=rid,arms={})
    if report is None:
        return row|dict(arms={arm:dict(failure="generation") for arm in ("baseline","integrated")})
    for arm,reader in (("baseline",baseline),("integrated",integrated)):
        try:
            if arm=="baseline":
                result,_=reader.infer(report)
                row["arms"][arm]=dict(calls=result["calls"])
            else:
                row["arms"][arm]=reader.infer(report)
        except Exception as exc:
            row["arms"][arm]=dict(failure=repr(exc))
    return row


def predict(workers):
    checked()
    with zipfile.ZipFile(DEST/"observations.zip") as archive:
        records=list(atlas.observed(archive))
    with ProcessPoolExecutor(workers,initializer=init_reader) as pool:
        output=list(pool.map(predict_one,records))
    base.write(DEST/"predictions.json",dict(protocol=base.digest(DEST/"protocol.json"),
        observations=base.digest(DEST/"observations.zip"),records=output))


def grade():
    doc=checked()
    pred=base.read(DEST/"predictions.json")
    assert pred["protocol"]==base.digest(DEST/"protocol.json") and pred["observations"]==base.digest(DEST/"observations.zip")
    truth={r["id"]:r for r in doc["records"]}
    assert set(truth)=={r["id"] for r in pred["records"]} and len(truth)==len(pred["records"])
    summary,classes,details={},{},[]
    for row in pred["records"]:
        meta=truth[row["id"]]
        for arm,result in row["arms"].items():
            calls=result.get("calls",[])
            events,extras=base.score(meta["parent"]["truth"],calls)
            totals=summary.setdefault(arm,dict(records=0,events=0,detected=0,correct_class=0,
                exact=0,extras=0,count_correct=0,quiet=0,quiet_alarms=0,failures=0,false_bus8=0))
            totals["records"]+=1;totals["events"]+=len(events)
            totals["extras"]+=len(extras);totals["failures"]+=int("failure" in result)
            totals["count_correct"]+=int("failure" not in result and len(calls)==len(events))
            totals["quiet"]+=int(not events);totals["quiet_alarms"]+=int(not events and bool(calls))
            false_bus8=sum(c["code"]==4 and c["i"]==8 for c in calls)
            for event in events:
                hit=bool(event["call"]);right=hit and event["call"]["code"]==event["code"]
                exact=bool(event["exact"])
                bucket=classes.setdefault(arm,{}).setdefault(str(event["code"]),dict(events=0,detected=0,correct_class=0,exact=0))
                bucket["events"]+=1
                for key,value in (("detected",hit),("correct_class",right),("exact",exact)):
                    totals[key]+=int(value);bucket[key]+=int(value)
                false_bus8-=int(exact and event["code"]==4 and event["i"]==8)
            totals["false_bus8"]+=false_bus8
            details.append(dict(id=row["id"],block=meta["block"],family=meta["family"],arm=arm,
                events=events,extras=extras,failure=result.get("failure")))
    base.write(DEST/"results.json",dict(predictions=base.digest(DEST/"predictions.json"),
        summary=summary,by_class=classes,records=details))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("reference-plan","reference-generate","fit","freeze","generate","predict","grade"))
    parser.add_argument("--workers",type=int,default=4)
    args=parser.parse_args()
    with threadpool_limits(limits=1):
        if args.action in ("generate","predict","reference-generate"):
            {"generate":generate,"predict":predict,"reference-generate":reference_generate}[args.action](args.workers)
        else:
            {"reference-plan":reference_plan,"fit":fit,"freeze":freeze,"grade":grade}[args.action]()
