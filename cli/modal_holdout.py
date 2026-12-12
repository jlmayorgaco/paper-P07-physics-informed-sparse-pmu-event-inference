"""Pre-specified paired transfer of the two-history torque query to LINE22-23."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import io
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import modal_replay as replay
from cli.continuation_mask_trial import view
import numpy as np
from scipy.stats import binomtest
from threadpoolctl import threadpool_limits

plant, panel, study = replay.plant, replay.panel, replay.study
DEST = ROOT / "reproducibility/modal_holdout_20261212"
WORK = ROOT / "output/modal_holdout_20261212"
LOCK = DEST/"protocol.json"
BANK = DEST/"residuals.npz"
ARC = DEST/"observations.zip"
LEDGER = DEST/"generation.json"
PRED = DEST/"predictions.json"
FIT = replay.DEST/"comparison.json"
TARGET = "LINE22-23"
BLOCKS = 32
ARMS = ("gate","mixture","learned_gate","learned_mixture","mixture_grid","post_data","post_physics")
FILES = [*replay.FILES, "cli/modal_holdout.py","cli/continuation_mask_trial.py",
         "cli/heldout_line_plant.py", *plant.old.generator.SOURCES]


def freeze():
    from cli import forensic_stress as native
    simulator = native.base.Plant(plant.RUNTIME)
    reader, _ = study.check()
    development, _, _ = study.training()
    selected = {line:[r[0] for r in development[line]] for line in plant.TRAIN_LINES}
    assert TARGET not in panel.SOURCE_LINES
    fit = plant.read(FIT)
    assert fit["sources"]==plant.old.code_hash(replay.FILES)
    assert fit["training"]=={k:len(v) for k,v in selected.items()}
    factors = replay.model.residual_factors(selected, reader.model)
    rng = np.random.default_rng(437812091)
    rows = []
    for block in range(BLOCKS):
        onset = int(rng.integers(326,385))
        opening = onset-int(rng.integers(145,186))
        duration = int(rng.choice(study.m.DURATIONS))
        gap = onset+int(rng.integers(-5,6))
        width = int(rng.integers(24,43))
        dose = float(rng.uniform(.075,.125))
        inertia = float(rng.uniform(.95,1.22))
        noise = float(rng.uniform(.0005,.0015))
        prior = rng.uniform(-.006,.006,2).tolist()
        seed = int(rng.integers(1,2**29))
        for bus in (0,35,36):
            rid, masked, absent = [rng.bytes(12).hex() for _ in panel.VIEWS]
            events = [(opening,2,TARGET,1.)]
            if bus:
                events.append((onset,3,f"BUS{bus}",dose))
            parent = native.nominal_parent(simulator,(rid,prior,events,[]),seed)
            for ledger in (parent["physical"],parent["truth"]):
                for event in ledger:
                    if event["code"]==3:
                        event.update(end=onset+duration,duration=duration)
            rows.append(dict(id=rid, masked=masked, absent=absent, block=block, context=TARGET,
                bus=bus, onset=onset, opening=opening, duration=duration, gap=gap, width=width,
                dose=dose, inertia=inertia, noise_rms=noise, parent=parent))
    seeds = {r["parent"]["native_seed"] for r in rows}
    assert len(seeds)==BLOCKS and len({r[k] for r in rows for k in ("id","masked","absent")})==9*BLOCKS
    for source in (plant.PLAN, replay.archive.LOCK, panel.PLAN):
        assert not seeds.intersection(r["parent"]["native_seed"] for r in plant.read(source)["rows"])
    DEST.mkdir(exist_ok=True)
    with BANK.open("xb") as stream:
        np.savez_compressed(stream, residuals=factors)
    plant.write(LOCK, dict(rows=rows,seed=437812091,arms=ARMS,source=plant.old.code_hash(FILES),
        residuals=plant.digest(BANK),replay=plant.digest(FIT),parent=plant.digest(study.METHOD),
        calibration=plant.digest(study.CAL),runtime=simulator.runtime_hashes,case=simulator.case_hash,
        versions={k:plant.version(k) for k in ("andes","numpy","scipy")},
        question="Conditional torque vs no torque in the predeclared interval after a reclosure, "
        "unknown source BUS35 or BUS36. LINE22-23 excluded from this reader's fits and calibration. "
        "32 new blocks with paired pulses and a no-torque control. Previous archived replays are exploratory.",
        primary="Compare learned_mixture against gate in pooled full and absent PMU29 views, with two "
        "torques per view per block. Require positive net gain in detected correct first source within 8 "
        "reports and two-sided block sign p<.05, no more false alarms or wrong singletons. "
        "No selection across arms. 20000 paired block resamples seed 928117. All scheduled cases count.",
        secondary="Temporary loss and individual views, component controls, unconditional rank, source-set "
        "yield and errors. Consensus keeps learned_mixture detection and rank, authorizes a singleton "
        "only when both mixture models detect and return that same singleton. Failed records abstain and "
        "remain in denominators. No deployment claim."))


def check():
    lock = plant.read(LOCK)
    expected = {"residuals":BANK, "replay":FIT, "parent":study.METHOD, "calibration":study.CAL}
    if lock["source"]!=plant.old.code_hash(FILES) or any(lock[k]!=plant.digest(p) for k,p in expected.items()):
        raise ValueError("changed reader or input")
    return study.check()


def generate(workers):
    from cli import forensic_stress as native
    check()
    doc = plant.read(LOCK)
    simulator = native.base.Plant(plant.RUNTIME)
    if (doc["case"]!=simulator.case_hash or doc["runtime"]!=simulator.runtime_hashes or
            doc["versions"]!={k:plant.version(k) for k in doc["versions"]}):
        raise ValueError("plant differs from protocol")
    WORK.mkdir(parents=True,exist_ok=True)
    with ProcessPoolExecutor(workers,initializer=native.init_worker,initargs=(plant.RUNTIME,)) as pool:
        groups = list(pool.map(plant.worker,((WORK,r) for r in doc["rows"])))
    receipts = []
    with zipfile.ZipFile(ARC,"x") as z:
        for row,group in zip(doc["rows"],groups,strict=True):
            for rec in group:
                receipts.append(rec)
                if "failure" not in rec:
                    data = (WORK/(rec["id"]+".npy")).read_bytes()
                    assert hashlib.sha256(data).hexdigest()==rec["sha256"]
                    plant.old.add_entry(z,rec["id"]+".npy",data)
            if "failure" in group[0]:
                receipts.append(dict(id=row["absent"],failure=group[0]["failure"]))
                continue
            buf = io.BytesIO()
            np.save(buf,panel.remove_pmu29(np.load(WORK/(row["id"]+".npy"),allow_pickle=False)),allow_pickle=False)
            data = buf.getvalue()
            receipts.append(dict(id=row["absent"],sha256=hashlib.sha256(data).hexdigest()))
            plant.old.add_entry(z,row["absent"]+".npy",data)
    plant.write(LEDGER,dict(lock=plant.digest(LOCK),archive=plant.digest(ARC),rows=sorted(receipts,key=lambda r:r["id"])))


def decide(r,threshold):
    detected = r["detection"] > threshold["detection"]
    sites = [b for b,s in [(35,-r["score"]),(36,r["score"])] if s<=threshold["source"]]
    return dict(r,detected=detected,sites=(sites or [35,36]) if detected else [])


def predictions():
    replay.archive.base.block_plant()
    reader, bank = check()
    grid = replay.archive.base.CorotatingGrid(replay.archive.base.GRID)
    temporal = {"grid":replay.model.temporal_factors(replay.model.poles(grid)["grid"])}
    with np.load(BANK,allow_pickle=False) as arrays:
        factors = arrays["residuals"]
    thresholds = plant.read(FIT)["thresholds"]
    inherited = study.limits()
    ledger = plant.read(LEDGER)
    assert ledger["lock"]==plant.digest(LOCK) and ledger["archive"]==plant.digest(ARC)
    rows = []
    with zipfile.ZipFile(ARC) as z:
        for rec in ledger["rows"]:
            rid = rec["id"]
            if "failure" in rec:
                rows.append(dict(id=rid,failure="generation"))
                continue
            data = z.read(rid+".npy")
            assert rec["sha256"]==hashlib.sha256(data).hexdigest()
            report = np.load(io.BytesIO(data),allow_pickle=False)
            try:
                v = view(report)
                scores = replay.model.read(report,reader,temporal,factors)
                arms = {k:decide(scores[k],thresholds[v][k]) for k in ARMS if k in scores}
                old = study.method.read_record(report,reader,bank)["arms"]
                for k in ("post_data","post_physics"):
                    arms[k] = replay.archive.base.publish(old[k],inherited[k][v])
                robust = arms["learned_mixture"].copy()
                if robust["detected"] and robust["sites"]!=arms["mixture"]["sites"]:
                    robust["sites"] = [35,36]
                arms["consensus"] = robust
                rows.append(dict(id=rid,view=v,arms=arms))
            except (ValueError,ArithmeticError,np.linalg.LinAlgError) as exc:
                rows.append(dict(id=rid,failure=repr(exc)))
    return dict(ledger=plant.digest(LEDGER),protocol=plant.digest(LOCK),rows=rows)


def grade():
    check()
    pred = plant.read(PRED)
    assert pred["ledger"]==plant.digest(LEDGER) and pred["protocol"]==plant.digest(LOCK)
    truth = {r[k]:dict(r,view=v) for r in plant.read(LOCK)["rows"]
             for k,v in (("id","full"),("absent","absent"),("masked","gap"))}
    assert sorted(truth)==sorted(r["id"] for r in pred["rows"])
    rows = []
    for r in pred["rows"]:
        t = truth[r["id"]]
        assert "failure" in r or t["view"]==r["view"]
        rows.append((t,r))

    def summarize(group,a):
        out = study.counts(group,a)
        out["timed_rank"] = sum(1 for t,r in group if t["bus"] and "failure" not in r
            and r["arms"][a]["detected"] and t["bus"]==r["arms"][a]["bus"]
            and abs(t["onset"]-r["arms"][a]["onset"])<=8)
        return out

    primary_rows = [(t,r) for t,r in rows if t["view"] in ("full","absent")]
    by_view = {}
    for view_name in (*panel.VIEWS,"primary"):
        group = primary_rows if view_name=="primary" else [(t,r) for t,r in rows if t["view"]==view_name]
        by_view[view_name] = {a:summarize(group,a) for a in (*ARMS,"consensus")}
    deltas = []
    for i in range(BLOCKS):
        block = [(t,r) for t,r in primary_rows if t["block"]==i]
        assert len(block)==6
        deltas.append(summarize(block,"learned_mixture")["timed_rank"]-summarize(block,"gate")["timed_rank"])
    d = np.array(deltas)
    wins, losses = int((d>0).sum()), int((d<0).sum())
    p = float(binomtest(wins,wins+losses).pvalue) if wins+losses else 1.
    boots = np.random.default_rng(928117).choice(d,(20000,BLOCKS)).mean(axis=1)*25
    primary = by_view["primary"]
    ok = d.sum()>0 and p<.05 and all(primary["learned_mixture"][k]<=primary["gate"][k]
                                    for k in ("alarm","wrong_singleton"))
    return dict(predictions=plant.digest(PRED),groups=by_view,paired=dict(by_block=deltas,wins=wins,
        losses=losses,p=p,difference_pp=float(d.mean()*25),ci95_pp=np.percentile(boots,[2.5,97.5]).tolist()),
        promoted=bool(ok))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("freeze","generate","predict","grade","verify"))
    parser.add_argument("--workers",type=int,default=8)
    args = parser.parse_args()
    with threadpool_limits(limits=1):
        if args.action=="freeze": freeze()
        elif args.action=="generate": generate(args.workers)
        elif args.action=="predict": plant.write(PRED,predictions())
        elif args.action=="grade": plant.write(DEST/"results.json",grade())
        else:
            assert predictions()==plant.read(PRED)
            assert grade()==plant.read(DEST/"results.json")
            print("Replicated anonymous predictions and scores.")
