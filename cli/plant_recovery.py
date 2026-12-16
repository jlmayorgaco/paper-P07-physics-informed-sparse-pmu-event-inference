"""Post-grade decomposition of observed plant change around prescribed torque edges."""
from cli import plant_audit as audit
from scipy.linalg import cholesky,solve_triangular

np,t,exp,base = audit.np,audit.t,audit.study,audit.base
OUT = exp.OUT
PATH = OUT/"recovery.json"


def separate(event0,event1,line0,line1,isolated0,isolated1,quiet0,quiet1):
    """All quantities are pairs of whitened increments at the same two reporting times."""
    a = line1-line0
    ref = event0-line0
    b = (event1-line1)-ref
    full = event1-event0
    np.testing.assert_allclose(a+b,full,atol=1.e-9,rtol=1.e-10)
    alone = (isolated1-quiet1)-(isolated0-quiet0)
    effect = b-alone
    mag = float(np.linalg.norm(ref))
    if mag<=1.e-9:
        raise ValueError("no measurable nominal intervention")
    def rel(v):
        return float(np.linalg.norm(v)/mag)
    dot = float(2*np.sum(a*b)/mag**2)
    assert abs(rel(full)**2-rel(a)**2-rel(b)**2-dot)<1.e-7
    return dict(recovery=rel(a),pulse=rel(b),isolated=rel(alone),interaction=rel(effect),
                total=rel(full),cross_term=dot,nominal_norm=mag)


def extract(x,labels,b,j,L):
    key = "line"+str(j)
    event = labels[b,key][1]["truth"][-1]
    assert event==labels[b,"isolated"+str(j)][1]["truth"][0]
    assert labels[b,key][1]["truth"][0]==labels[b,"switch"][1]["truth"][0]
    result = {}
    for tag,f in (("event",key),("switch","switch"),("isolated","isolated"+str(j)),("quiet","quiet")):
        index = labels[b,f][0]
        _,live,_,inc = t.pb.observations(x[index])
        assert live.all()
        result[tag] = solve_triangular(L,inc[[event["onset"],event["end"]]].T,lower=True)
    return result


def summary(pairs):
    d = {k:np.percentile([p[k] for p in pairs],[25,50,75]).tolist()
         for k in ("recovery","pulse","isolated","interaction","total","cross_term")}
    return dict(n=len(pairs),percentiles=d,larger_recovery=sum(p["recovery"]>p["pulse"] for p in pairs))


def run():
    exp.check()
    assert base.read(exp.RESULT)["prediction_hash"]==base.digest(exp.PRED)
    assert base.read(audit.AUDIT)["results"]==base.digest(exp.RESULT)
    original = audit.frame("nominal")
    reference,_ = audit.labeled("nominal")
    L = cholesky(t.banks()[0]["cov"],lower=True)
    doc = {}
    for arm in ("inertia","control","load","joint"):
        x = audit.frame(arm)
        labels,_ = audit.labeled(arm)
        rows = []
        for b in range(exp.SIZES[arm]):
            line = reference[b,"switch"][1]["truth"][0]["source"]
            for j in (35,36):
                old,new = [extract(arr,r,b,j,L) for arr,r in ((original,reference),(x,labels))]
                v = separate(old["event"],new["event"],old["switch"],new["switch"],
                             old["isolated"],new["isolated"],old["quiet"],new["quiet"])
                rows.append(dict(bus=j,line=line,block=b,**v))
        groups = {f:summary([p for p in rows if p["line"]==f]) for f in ("LINE7-8","LINE21-22")}
        doc[arm] = dict(by_line=groups,all=summary(rows),rows=rows)
        print(arm,doc[arm]["all"]["larger_recovery"],
              {k:round(v[1],4) for k,v in doc[arm]["all"]["percentiles"].items()})
    audit.stamped(PATH,dict(predictions=base.digest(exp.PRED),conditions=doc))


if __name__=="__main__":
    with exp.ref.threadpool_limits(limits=1):
        run()
