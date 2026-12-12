"""Exploratory replay of already opened P07 records. No prospective claim."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import continuation_trial as study
from models import modal_torque as model
import numpy as np
from threadpoolctl import threadpool_limits

panel = study.panel
plant = study.plant
archive = study.previous
DEST = ROOT/"reproducibility/modal_replay"
FILES = ["models/modal_torque.py", "cli/modal_replay.py"]


def campaigns():
    for split in ("cal", "test"):
        yield split, panel.metadata(split), panel.reports(split)
    rows = [r for r in plant.read(archive.LOCK)["rows"] if r["split"]=="test"]
    for context in (plant.TARGET, "quiet"):
        selected = [r for r in rows if r["context"]==context]
        subset = {r[k]:dict(r, view=v) for r in selected for k,v in (("id","full"), ("masked","gap"))}
        yield context, subset, ((i,x) for i,x in archive.reports("test") if i in subset)


def read_archive(reader, functions, residuals):
    output = {}
    for name, labels, reports in campaigns():
        predictions = {}
        for rid, report in reports:
            predictions[rid] = model.read(report, reader, functions, residuals) if report is not None else None
        if sorted(labels)!=sorted(predictions):
            raise ValueError("archive mismatch")
        output[name] = [(labels[i], predictions[i]) for i in sorted(predictions)]
    return output


def calibrate(rows, variant):
    by_block = {}
    for t,p in rows:
        scores = by_block.setdefault(t["block"], {})
        bus = t["bus"]
        r = p[variant] if p else None
        scores[bus] = np.inf if r is None else (r["detection"] if not bus else r["score"]*(-1 if bus==35 else 1))
    if len(by_block)!=39 or any(set(s)!={0,35,36} for s in by_block.values()):
        raise ValueError("expected 39 complete design blocks for calibration")
    detection = sorted(s[0] for s in by_block.values())[35]
    source = sorted(max(s[35], s[36]) for s in by_block.values())[35]
    return dict(detection=detection, source=source)


def evaluate(rows, variant, thresholds):
    out = dict(torques=0, controls=0, failed=0, detected=0, rank=0, bus35=0, bus36=0,
               timed_rank=0, singleton=0, wrong_singleton=0, both=0, alarms=0)
    for t,p in rows:
        b = t["bus"]
        out["torques" if b else "controls"] += 1
        if p is None:
            out["failed"] += 1
            continue
        r = p[variant]
        detected = r["detection"]>thresholds["detection"]
        if not b:
            out["alarms"] += int(detected)
            continue
        correct = int(r["bus"]==b)
        out["rank"] += correct
        out[f"bus{b}"] += correct
        out["timed_rank"] += int(detected and correct and abs(r["onset"]-t["onset"])<=8)
        if detected:
            out["detected"] += 1
            accepted = [k for k,s in [(35,-r["score"]), (36,r["score"])] if s<=thresholds["source"]]
            if len(accepted)==1:
                out["singleton" if accepted==[b] else "wrong_singleton"] += 1
            else:
                out["both"] += 1
    return out


def run():
    archive.base.block_plant()
    reader, _ = study.check()
    grid = archive.base.CorotatingGrid(archive.base.GRID)
    modes = model.poles(grid)
    stats = {name:dict(hz=(z.imag/(2*np.pi)).tolist(), growth_per_s=z.real.tolist(),
                       growing=int((z.real>0).sum())) for name,z in modes.items()}
    controls, _, _ = study.training()
    training = {line:[case[0] for case in controls[line]] for line in plant.TRAIN_LINES}
    residuals = model.residual_factors(training,reader.model)
    data = read_archive(reader, {k:model.temporal_factors(v) for k,v in modes.items()},residuals)
    thresholds = {}
    summary = {}
    for view in panel.VIEWS:
        cal = [(t,p) for t,p in data["cal"] if t["view"]==view]
        thresholds[view] = {v:calibrate(cal,v) for v in model.VARIANTS}
        for name, rows in data.items():
            selected = [(t,p) for t,p in rows if t["view"]==view]
            if name=="cal" or not selected:
                continue
            tag = panel.TARGET if name=="test" else name
            summary[tag+"_"+view] = {v:evaluate(selected,v,thresholds[view][v]) for v in model.VARIANTS}
    return dict(scope="Exploratory archival replay of a conditional torque query after seeing prior results.",
                sources=plant.old.code_hash(FILES), previous=plant.digest(archive.LOCK),
                continuation=plant.digest(study.METHOD), calibration=plant.digest(study.CAL),
                archives={str(p.relative_to(ROOT).as_posix()):plant.digest(p) for p in
                          (study.DEST/"cal.zip", study.DEST/"test.zip", archive.DEST/"test.zip")},
                training={k:len(v) for k,v in training.items()}, modes=stats, thresholds=thresholds, results=summary)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write",action="store_true")
    args=parser.parse_args()
    with threadpool_limits(limits=1):
        result=run()
    path=DEST/"comparison.json"
    if args.write:
        DEST.mkdir(exist_ok=True)
        plant.write(path,result)
    else:
        expected=plant.read(path)
        assert expected["sources"]==result["sources"] and expected["archives"]==result["archives"]
        assert expected["results"]==result["results"]
    for group,arms in result["results"].items():
        print(group, "rank, timed rank, unique correct, unique wrong, false alarms, failed")
        for name,row in arms.items():
            print(name, *(row[k] for k in ("rank","timed_rank","singleton","wrong_singleton","alarms","failed")))
