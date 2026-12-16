"""Exploratory deletion diagnostic. No new data, no changes to main predictions."""
import sys
import zipfile
import io
import json
import hashlib
from cli import transfer_trial as t
from cli.transfer_geometry import geometry

np,base,OUT = t.np,t.base,t.OUT
ARCHIVE = OUT/"test.zip"


def pack():
    if ARCHIVE.exists():
        raise FileExistsError(ARCHIVE)
    with zipfile.ZipFile(ARCHIVE,"x",compression=zipfile.ZIP_DEFLATED) as z:
        for name in ("pmu.npy","labels.json"):
            z.write(t.WORK/name,name)


def data():
    seal = base.read(t.SEAL)
    assert seal["lock"]==base.digest(t.LOCK) and seal["draw"]==base.digest(t.DRAW)
    with zipfile.ZipFile(ARCHIVE) as z:
        y,x = z.read("labels.json"),z.read("pmu.npy")
        assert hashlib.sha256(y).hexdigest()==seal["labels"]
        assert hashlib.sha256(x).hexdigest()==seal["data"]
    return json.loads(y),np.load(io.BytesIO(x),allow_pickle=False)


def subsets():
    """Press the same availability switch for every report of each target record."""
    labels,x = data()
    predictions = base.read(t.PRED)
    cuts = t.cutmap(base.read(t.LOCK))["adapt"]
    old,_,_,eq,obs = t.banks()
    results = {}
    for p in [None,*t.pb.SITES]:
        roll = []
        for i,r in enumerate(labels):
            if r["family"] not in ("isolated35","isolated36","line35","line36"):
                continue
            a = x[i].copy()
            if p:
                a[:,t.pb.SITES.index(p),:] = 0.
            bank = t.model.physical(old,obs,t.model.operating_point(a,eq))
            scores = t.pb.scores(a,bank)
            proposals = t.pb.output(scores,t.pb.propose(scores),cuts)
            calls = t.model.profile(a,bank,scores,proposals)
            if p in (None,29):
                view = "full" if p is None else "without29"
                assert predictions[view][i]["calls"]["profile"]==calls
            e = t.ref.score_one(r["truth"],calls,r["block"])["events"][-1]
            assert e["code"]==3
            roll.append([r["block"],e["i"],int(bool(e["call"])),int(e["call"].get("code")==3),int(e["exact"])])
        assert len(roll)==4*t.BLOCKS
        results[str(p or "all")] = dict(totals=np.sum(np.array(roll)[:,2:],axis=0).tolist(),rows=roll)
    return results


if __name__=="__main__":
    if sys.argv[1]=="pack":
        pack()
    elif sys.argv[1]=="check":
        if t.ref.NoPlant.forbidden.intersection(sys.modules):
            raise RuntimeError("plant imported")
        sys.meta_path.insert(0,t.ref.NoPlant())
        with t.ref.threadpool_limits(limits=1):
            result = dict(predictions=base.digest(t.PRED),geometry=geometry(),deletions=subsets())
        path = OUT/"diagnostics.json"
        if not path.exists():
            base.write(path,result)
        assert base.read(path)==result
        for k,v in result["deletions"].items():
            print(k,v["totals"])
