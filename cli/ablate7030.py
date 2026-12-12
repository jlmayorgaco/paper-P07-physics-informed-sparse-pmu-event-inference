"""Post-hoc decomposition of the PMU39 regression. Never update the registered model."""
from itertools import product
import sys

import numpy as np
from threadpoolctl import threadpool_limits

from cli.trial7030 import check, base, DEST, data, old, locate, locate_supported, load_bank, sw, NoPlant
from cli.score7030 import RESULT, population, summarize


def main():
    check()
    if NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("simulator present")
    sys.meta_path.insert(0,NoPlant())
    oldbank,t = load_bank(old.DEST)
    with np.load(DEST/"p07.npz",allow_pickle=False) as z:
        bank = {k:z[k] for k in z.files}
    configs = list(product(("prior","expanded"),("full","support"),(t,base.read(DEST/"p07.json")["threshold"])))
    protocol = base.read(RESULT)
    meta = population("without39")
    grouped = {c:[] for c in configs}
    for rid,a in data("test"):
        row = meta[rid]
        if row["family"] in ("gap_bias","mixed"):
            continue
        a[:,sw.PMUS.index(39),:] = 0.
        for key in configs:
            name,sign,threshold = key
            reader = locate_supported if sign=="support" else locate
            calls = reader(a,oldbank if name=="prior" else bank,threshold)
            ev,fp = base.score(row["truth"],calls)
            grouped[key].append(dict(events=ev,extra=fp,family=row["family"],failed=False))
    stats = []
    for (name,sign,h),rows in grouped.items():
        r = summarize(rows)
        stats.append(dict(bank=name,posterior=sign,threshold=h,exact=r["exact"],extra=r["extra"],
                          missed=r["missed"],wrong_asset=r["wrong_asset"]))
    for k,name in [(0,"previous"),(-1,"p07")]:
        for field in ("exact","extra","missed","wrong_asset"):
            if stats[k][field]!=protocol["without39"]["metrics"][name][field]:
                raise ValueError("mismatched endpoints")
    path = DEST/"mask39.json"
    if path.exists():
        if base.read(path)!=stats:
            raise ValueError("replay mismatch")
    else:
        base.write(path,stats)
    for row in stats:
        print(*row.values())


if __name__=="__main__":
    with threadpool_limits(limits=1):
        main()
