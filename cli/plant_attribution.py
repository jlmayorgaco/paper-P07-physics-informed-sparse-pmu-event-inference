"""Exploratory, post-score line-only substitutions. These are not prospective forecasts."""
from collections import Counter
from cli import plant_recovery as rec

audit,base,study,np = rec.audit,rec.base,rec.exp,rec.np
PATH = study.OUT/"attribution.json"


def diagnose(x0, x1, r0, r1, bank, cut, b, bus):
    # Use the true times only for this controlled decomposition of the gate.
    name = "line"+str(bus)
    event = r1[b,name][1]["truth"][-1]
    assert event["bus"] == bus
    def pair(a, rows, label):
        return audit.window_pair(a[rows[b,label][0]], event, bank, cut)[0]
    y0,y1 = pair(x0,r0,name),pair(x1,r1,name)
    a = pair(x1,r1,"switch")-pair(x0,r0,"switch")
    d = y1-y0-a
    l = rec.cholesky(bank["cov"],lower=True)
    w = rec.solve_triangular(l,bank["signals"][bus-30],lower=True)
    signed = w[:,None]/np.linalg.norm(w)*np.array([1.,-1.])
    def passes(y):
        return bool((audit.gate(y,signed,cut)[0]>cut).all())
    return dict(block=b, bus=bus, line=r1[b,"switch"][1]["truth"][0]["source"],
                nominal=passes(y0), changed=passes(y1), recovery_only=passes(y0+a),
                pulse_only=passes(y0+d))


def run():
    study.check()
    saved = base.read(study.PRED)
    original = base.read(study.RESULT)
    assert original["prediction_hash"]==base.digest(study.PRED)
    assert base.read(audit.AUDIT)["results"]==base.digest(study.RESULT)
    paired = base.read(rec.PATH)
    assert paired["predictions"]==base.digest(study.PRED)
    cut = base.read(audit.s.LOCK)["cuts"]["3"]
    bank = rec.t.banks()[2]
    x0 = audit.frame("nominal")
    r0,_ = audit.labeled("nominal")
    out = {}
    for arm,n in study.SIZES.items():
        x1 = audit.frame(arm)
        r1,_ = audit.labeled(arm)
        rows = [diagnose(x0,x1,r0,r1,bank,cut,b,bus)
                for b in range(n) for bus in (35,36)]
        lines = {}
        for identifier in sorted(set(r["line"] for r in rows)):
            selected = [r for r in rows if r["line"]==identifier]
            lines[identifier] = dict(n=len(selected),**{tag:sum(r[tag] for r in selected)
                                   for tag in ("nominal","changed","recovery_only","pulse_only")})
        extras, wrong, missed = Counter(),Counter(),Counter()
        for (b,family),(i,r) in r1.items():
            summary = study.ref.score_one(r["truth"],saved["calls"][arm][i]["scaled"],b)
            group = r["truth"][0]["source"] if family in ("switch","line35","line36") else family
            for p in summary["extra"]:
                extras[f'{group} C{p["code"]}'] += 1
            for e in summary["events"]:
                if not e["call"]:
                    missed[f'{group} C{e["code"]} {e["i"]}'] += 1
                elif e["code"]==e["call"]["code"] and not e["exact"]:
                    wrong[f'C{e["code"]} {e["i"]} to {e["call"]["i"]}'] += 1
        m = original["metrics"][arm]["scaled"]
        assert [sum(c.values()) for c in (extras,wrong,missed)]==[m["extra"],m["wrong_asset"],m["missed"]]
        out[arm] = dict(lines=lines,extras=dict(extras),wrong=dict(wrong),missed=dict(missed),rows=rows)
        print(arm,lines,dict(extras))
    audit.stamped(PATH,dict(predictions=base.digest(study.PRED),conditions=out))


if __name__=="__main__":
    with study.ref.threadpool_limits(limits=1):
        run()
