"""Prospective replication with a residual scale per pulse window. BUS36 still excluded."""
import sys
import importlib.util
import zipfile
import io
import json
import hashlib
from cli import transfer_trial as t
from models.student_transfer import student

base,np,ref = t.base,t.np,t.ref
OUT = base.ROOT/"reproducibility/transfer_scale"
WORK = base.ROOT/"output/transfer_scale"
LOCK,DRAW,SEAL,PRED,RESULT = (OUT/k for k in ("protocol.json","draw.json","seal.json","calls.json","results.json"))
METHODS = ("harmonic","fixed","profile","scaled","trees","gnn","multiscale","temporal","joint","direct")
VIEWS = {"full":None,"without22":22,"without29":29}


def files():
    return {str(p.relative_to(base.ROOT).as_posix()):base.digest(p) for p in [
        base.ROOT/"cli/student_trial.py",base.ROOT/"models/student_transfer.py",t.LOCK,t.RESULT,
        t.OUT/"failure.json",t.OUT/"diagnostics.json"]}


def freeze():
    if LOCK.exists() or WORK.exists() or DRAW.exists():
        raise ValueError("must freeze before drawing")
    t.check()
    OUT.mkdir(parents=True,exist_ok=True)
    fixed = t.banks()[2]
    records = []
    for a,y in ref.development(True):
        raw = t.pb.propose(student(a,fixed,t.pb.scores(a,fixed)))
        records.append(((None,{"scaled":raw},None),y))
    cuts = ref.cutoffs(records,"scaled")
    print(cuts)
    base.write(LOCK,dict(files=files(),cuts=cuts,blocks=t.BLOCKS,methods=METHODS,views=VIEWS,
        design="Second independent draw of exactly the preceding 24-block design, including all 10 "
        "generator candidates. Protocol developed after the first trial and PMU22 failure analysis. "
        "No labels from the second draw for tuning. No fit or calibration events at BUS36. "
        "Use nominal direction, residual-scaled score and one CAL threshold across all masks. "
        "For all learned proposals except direct and for the new detector, use the same "
        "conditioned common-amplitude location profile. Retain the fixed and original profile controls.",
        decision="Primary joint F1 on 336 events relative to harmonic, fixed, profile, ExtraTrees, GNN, multiscale, "
        "temporal, joint/shared and direct. Require lower bound above zero versus every comparator and "
        "no more extra calls than any for overall superiority. Paired percentile intervals, 12000 "
        "whole-block resamples, pointwise 95%, fixed training. Always report BUS36, BUS35, other six, "
        "seven classes, extras, quiet. Secondary delete 22 or 29 for the nine original records per "
        "block, report especially 96 scheduled BUS35/36 pulses per view. No replacement or tuning."))


def check():
    t.check()
    if base.read(LOCK)["files"]!=files():
        raise ValueError("changed files")


def draw():
    check()
    spec = importlib.util.spec_from_file_location("_repeat_panel",base.ROOT/"cli/transfer_panel.py")
    panel = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(panel)
    panel.WORK,panel.OUT,panel.LOCK,panel.SEAL,panel.DRAW = WORK,OUT,LOCK,SEAL,DRAW
    if not (OUT/"export.json").exists():
        base.write(OUT/"export.json",base.read(t.OUT/"export.json"))
    if base.read(OUT/"export.json")!=base.read(t.OUT/"export.json"):
        raise ValueError("case")
    panel.draw()
    with zipfile.ZipFile(OUT/"test.zip","x",compression=zipfile.ZIP_DEFLATED) as z:
        for name in ("pmu.npy","labels.json"):
            z.write(WORK/name,name)


def scaled(a,readers,cuts):
    old,_,fixed,eq,obs = readers
    pack = student(a,fixed,t.pb.scores(a,fixed))
    bank = t.model.physical(old,obs,t.model.operating_point(a,eq))
    shared = t.pb.scores(a,bank)
    calls = t.pb.output(shared,t.pb.propose(pack),cuts)
    return t.model.profile(a,bank,shared,calls)


def member(name,key):
    s = base.read(SEAL)
    assert s["lock"]==base.digest(LOCK) and s["draw"]==base.digest(DRAW)
    with zipfile.ZipFile(OUT/"test.zip") as z:
        b = z.read(name)
    if hashlib.sha256(b).hexdigest()!=s[key]:
        raise ValueError("data mismatch")
    return b


def array():
    return np.load(io.BytesIO(member("pmu.npy","data")),allow_pickle=False)


def infer():
    cuts = t.cutmap(base.read(t.LOCK))
    new = {int(k):v for k,v in base.read(LOCK)["cuts"].items()}
    readers,net = t.banks(),t.graph.network()
    doc = dict(lock=base.digest(LOCK),seal=base.digest(SEAL))
    for view,p in VIEWS.items():
        x = array()
        if p:
            x[:,:,t.pb.SITES.index(p),:] = 0.
        rows = []
        for a,prob in zip(x,ref.learned(x),strict=True):
            y,level = t.decide(a,readers,cuts,net,prob)
            y["scaled"] = scaled(a,readers,new)
            rows.append(dict(calls={k:y[k] for k in METHODS},level=level))
        doc[view] = rows
        print(view,len(rows),flush=True)
    return doc


def predict():
    check()
    base.write(PRED,infer())


def evaluate():
    doc = base.read(PRED)
    assert doc["lock"]==base.digest(LOCK) and doc["seal"]==base.digest(SEAL)
    labels = json.loads(member("labels.json","labels"))
    # Reuse the original one-to-one ledger and paired bootstrap. Internally the
    # first study's name 'profile' is reserved for the contrast numerator.
    remap = {k:("profile" if k=="scaled" else "unscaled" if k=="profile" else k) for k in METHODS}
    oldmethods = t.METHODS
    results = {}
    try:
        t.METHODS = tuple(remap.values())
        def mapped(view):
            return [dict(level=row["level"],calls={remap[k]:row["calls"][k] for k in METHODS})
                    for row in doc[view]]
        for view in ("without22","without29"):
            metrics = t.evaluate(labels,dict(full=mapped("full"),without29=mapped(view)))
            for source,target in (("full","full"),("without29",view)):
                v = metrics[source]
                for group in ("summary","contrasts","blocks"):
                    v[group] = {k:v[group][remap[k]] for k in METHODS}
                v["passed"] = all(v["contrasts"][k]["lo"][1]>0 and v["contrasts"][k]["delta"][2]<=0
                                  for k in METHODS if k!="scaled")
                results[target] = v
    finally:
        t.METHODS = oldmethods
    return results


def grade():
    check()
    result = evaluate()
    if not RESULT.exists():
        base.write(RESULT,result)
    assert base.read(RESULT)==result
    for view,m in result.items():
        print(view,m["passed"])
        for k,v in m["summary"].items():
            print(k,v["sites"]["35"][3],v["sites"]["36"][3],v["pulses"]["other"][3],
                  v["matched"],v["correct_class"],v["exact"],v["extra"],round(v["f1_observed"],4))


if __name__=="__main__":
    task = sys.argv[1]
    if task!="draw":
        if ref.NoPlant.forbidden.intersection(sys.modules):
            raise RuntimeError("plant imported")
        sys.meta_path.insert(0,ref.NoPlant())
    t.torch.set_num_threads(4)
    with ref.threadpool_limits(limits=1,user_api="blas"):
        {"freeze":freeze,"draw":draw,"predict":predict,"grade":grade}[task]()
