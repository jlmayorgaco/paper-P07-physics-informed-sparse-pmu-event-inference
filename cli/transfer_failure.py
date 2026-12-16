"""Post-score attribution only. The oracle has event times and must never enter inference."""
from cli.transfer_masks import data, t, OUT, base, np


def audit():
    labels,x = data()
    cuts = t.cutmap(base.read(t.LOCK))["adapt"]
    old,_,_,eq,obs = t.banks()
    report = dict(cut=cuts[3],passed={},ledger=[])
    for pmu in (22,29,None):
        ledger = []
        for i,r in enumerate(labels):
            if r["family"] not in ("isolated35","isolated36","line35","line36"):
                continue
            e = r["truth"][-1]
            a = x[i].copy()
            if pmu:
                a[:,t.pb.SITES.index(pmu),:] = 0.
            bank = t.model.physical(old,obs,t.model.operating_point(a,eq))
            pack = t.pb.scores(a,bank)
            onset = e["onset"]
            s = pack[2][3][onset-8:onset+9].max(0)
            i0 = int(pack[0][3][s.argmax(),1])
            oracle = dict(code=3,i=i0,j=i0,onset=onset,pmu=0)
            named = t.model.profile(a,bank,pack,[oracle])[0]["i"] if s.max()>0 else 0
            p = t.pb.propose(pack)[3]
            score = max([v for u,v in p if abs(u-onset)<=8]+[0.])
            ledger.append(dict(block=r["block"],family=r["family"],pmu=pmu,correct=e["bus"],
                               named=named,score=float(s.max()),peak=score))
        report["passed"][str(pmu)] = dict(n=len(ledger), oracle=sum(z["named"]==z["correct"] for z in ledger),
            peak=sum(z["peak"]>0 for z in ledger),gate=sum(z["peak"]>=cuts[3] for z in ledger),
            window=sum(z["score"]>=cuts[3] for z in ledger),
            quartiles=np.percentile([z["score"] for z in ledger],[0,25,50,75,100]).tolist())
        report["ledger"].extend(ledger)
    path = OUT/"failure.json"
    if not path.exists():
        base.write(path,report)
    assert base.read(path)==report
    print(report["passed"])


if __name__=="__main__":
    with t.ref.threadpool_limits(limits=1):
        audit()
