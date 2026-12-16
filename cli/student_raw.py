"""Run the frozen residual-scaled rule on the same historical RAW0001 conversion."""
from cli import student_trial as s
from cli.trial7030 import transfer, RAW, FREEZE, LABELS
from cli.score7030 import population


def replay():
    s.check()
    expected = s.base.read(FREEZE)["raw"]
    for path in [LABELS,*(RAW/f"Bus{b}_Competition_Data_nanmask.csv" for b in s.t.pb.SITES)]:
        if s.base.digest(path)!=expected[path.name]:
            raise ValueError("RAW0001 changed")
    _,x,_ = transfer.read_competition(RAW)
    readers = s.t.banks()
    cuts = {int(k):v for k,v in s.base.read(s.LOCK)["cuts"].items()}
    rows = {i:s.scaled(a,readers,cuts) for i,a in transfer.chunks(x)}
    calls = transfer.stitch(rows,len(x))
    ev,extra = s.base.score(population("raw")["raw"]["truth"],calls)
    ledger = dict(events=ev,extra=extra,failed=False,block=0,family="raw")
    stats = s.ref.summarize([ledger])
    report = dict(lock=s.base.digest(s.LOCK),source=expected,ledger=ledger,
                  **{k:stats[k] for k in ("scheduled","matched","correct_class","exact","extra","by_class")})
    path = s.OUT/"raw.json"
    if not path.exists():
        s.base.write(path,report)
    assert s.base.read(path)==report
    print({k:report[k] for k in ("scheduled","matched","correct_class","exact","extra","by_class")})


if __name__=="__main__":
    import sys
    if s.ref.NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("plant imported")
    sys.meta_path.insert(0,s.ref.NoPlant())
    with s.ref.threadpool_limits(limits=1):
        replay()
