"""Historical replay on the previously inspected competition file. No fitting."""
import sys
from cli.transfer_trial import OUT, ref, base, pb, banks, decide, check, cutmap, LOCK
from cli.trial7030 import transfer, RAW, FREEZE, LABELS
from cli.score7030 import population


def replay():
    expected = base.read(FREEZE)["raw"]
    for path in [LABELS,*(RAW/f"Bus{b}_Competition_Data_nanmask.csv" for b in pb.SITES)]:
        if base.digest(path)!=expected[path.name]:
            raise ValueError("RAW0001 changed")
    cuts = cutmap(check())
    _,x,_ = transfer.read_competition(RAW)
    readers = banks()
    pred = {i:decide(a,readers,cuts)[0] for i,a in transfer.chunks(x)}
    out = dict(lock=base.digest(LOCK),source=expected,methods={})
    truth = population("raw")["raw"]["truth"]
    for k in ("old","harmonic","fixed","adapt","profile"):
        calls = transfer.stitch({i:p[k] for i,p in pred.items()},len(x))
        ev,extra = base.score(truth,calls)
        rows = [dict(events=ev,extra=extra,failed=False,block=0,family="raw")]
        m = ref.summarize(rows)
        print(k,[m[t] for t in ("matched","correct_class","exact","extra")])
        out["methods"][k] = dict(ledger=rows,**{t:m[t] for t in (
            "scheduled","matched","correct_class","exact","extra","by_class")})
    path = OUT/"raw.json"
    if not path.exists():
        base.write(path,out)
    assert base.read(path)==out


if __name__=="__main__":
    if ref.NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("plant imported")
    sys.meta_path.insert(0,ref.NoPlant())
    with ref.threadpool_limits(limits=1,user_api="blas"):
        replay()
