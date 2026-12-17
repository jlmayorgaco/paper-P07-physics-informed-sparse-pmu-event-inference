"""Secondary blind checks. Do not feed these outputs to the registered reader."""
import sys
from cli.iekf_read import NoPlant

if __name__=="__main__":
    if NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("simulation module loaded")
    sys.meta_path.insert(0,NoPlant())

from cli import edge_shift as s
from models import joint_motion as jm

base,np,OUT = s.base,s.np,s.OUT
LOCK,PRED = OUT/"secondary.json",OUT/"secondary_calls.json"


def inputs():
    return dict(protocol=base.digest(s.LOCK),code=base.digest(s.ROOT/"cli/edge_controls.py"))


def freeze():
    assert not s.PRED.exists() and not s.SEAL.exists()
    base.write(LOCK,dict(inputs=inputs(),
        scope="Additional descriptive controls specified during generation, before any predictions "
              "or grading. They cannot change the primary rule, the criterion or the seed.",
        original="Unexpanded joint reader with its eight empirical switch locations. No knowledge "
                 "of the held-out switch. Count its seven-class diagnoses as a catalogue control.",
        completion="For each torque reported following exactly one detected line by joint or average, "
                 "keep the site and reported start. Profile the original score over 25..68 durations "
                 "at that fixed site and start. No completion outside the original grid. This supplies "
                 "a separate comparison of endpoint accuracy, including failures, on the same rows."))


def complete(reader,a,calls):
    both = {k:[dict(c) for c in calls[k]] for k in ("joint","average")}
    lines = [c for c in calls["path"] if c["code"]==2]
    if len(lines)!=1:
        return both
    interval = jm.interval(a,lines[0])
    if interval is None:
        return both
    origin,mask,y = interval
    point = jm.path.pr.tr.operating_point(a,reader.previous.engine.reader.eq)
    scores,_ = reader.bank(mask,True).profile(y,point)
    for seq in both.values():
        for c in seq:
            rel = c["onset"]-origin
            if c["code"]==3 and rel in jm.START:
                d = scores[rel-jm.START[0],:,c["i"]-30].argmax()
                c["end"] = int(c["onset"]+jm.path.pr.tr.D[d])
    return both


def predict():
    s.guard()
    assert base.read(LOCK)["inputs"]==inputs()
    first = base.read(s.PRED)
    assert first["seal"]==base.digest(s.SEAL)
    original = s.motion_read.model()
    controls = {}
    for panel in s.PANELS:
        rows = controls[panel] = []
        for a,p in zip(s.data(panel),first["calls"][panel],strict=True):
            rows.append(dict(original=original.read(a),**complete(original,a,p)))
        print("secondary",panel,len(rows),flush=True)
    document = dict(secondary=base.digest(LOCK),registered=base.digest(s.PRED),calls=controls)
    if not PRED.exists():
        base.write(PRED,document)
    assert base.read(PRED)==document


if __name__=="__main__":
    with s.motion_read.parent.threadpool_limits(1):
        {"freeze":freeze,"predict":predict}[sys.argv[1]]()
