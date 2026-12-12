"""Exploratory decomposition by label support, pulse length and timing tolerance."""
from collections import Counter

import numpy as np
from scipy.optimize import linear_sum_assignment
from cli.score7030 import base, DEST, RESULT, eligible, population
from cli.trial7030 import check


def audit(view):
    meta = population(view)
    pred = base.read(DEST/f"calls_{view}.json")["rows"]
    nominal = {1:[15],2:[24],3:[24,30,36],4:[30]}
    result = {}
    for arm in next(iter(pred.values())):
        strata = {c:Counter() for c in ("inside","outside","duration_shift","duration_standard")}
        extras = Counter()
        window = {str(t):[0,0,0] for t in (1,3,8,15,30,90)}
        for rid,r in meta.items():
            expected = r["truth"]
            calls = pred[rid][arm]
            events,fp = base.score(expected,calls)
            extras.update(str(c["code"]) for c in fp)
            for e,y in zip(events,expected,strict=True):
                groups = ["inside" if eligible(e) else "outside"]
                if e["code"] in nominal:
                    d = y["end"]-y["onset"]
                    groups.append("duration_standard" if d in nominal[e["code"]] else "duration_shift")
                for g in groups:
                    strata[g].update(n=1,hit=int(bool(e["call"])),exact=int(e["exact"]))
            diff = np.abs(np.subtract.outer([e["onset"] for e in expected],[c["onset"] for c in calls]))
            for key,count in window.items():
                t = int(key)
                a,b = linear_sum_assignment(np.where(diff<=t,diff,100000))
                for j,k in zip(a,b,strict=True):
                    if diff[j,k]<=t:
                        e,c = expected[j],calls[k]
                        item = dict(c,onset=e["onset"])
                        count[0] += 1
                        count[1] += int(c["code"]==e["code"])
                        count[2] += int(base.score([e],[item])[0][0]["exact"])
        result[arm] = dict(strata=strata,extra_by_predicted_code=extras,window=window)
    return result


def main():
    check()
    d = {k:audit(k) for k in ("test","raw","andes555")}
    primary = base.read(RESULT)
    for section,output in d.items():
        for name,v in output.items():
            m = primary[section]["metrics"][name]
            if v["window"]["8"]!=[m["matched"],m["correct_class"],m["exact"]]:
                raise ValueError("timing replay disagrees")
    out = DEST/"diagnosis.json"
    if out.exists():
        if d!=base.read(out):
            raise ValueError("diagnostic replay disagrees")
    else:
        base.write(out,d)


if __name__=="__main__":
    main()
