"""Factor the covariances for pulse admission and subsequent source ranking."""
import numpy as np
from models import prefix_recovery as pre

# A selects the covariance from the actual prefix. F always uses C1.
CELLS = ("AF","AA","FF","FA")


def events(calls):
    """Everything fixed at detection, including the instrument of a mixed event."""
    return [(e["onset"],e["code"],e["pmu"],
             None if e["code"] in (3,6) else (e["i"],e["j"])) for e in calls]


def read(a,engine,all_cells=False):
    """AF is the registered reader. Both changes of the ranker reuse identical calls."""
    if a.shape!=(720,8,5) or not np.isin(a[:,:,4],[0,1]).all():
        raise ValueError("expected 720 reports from eight PMUs and binary flags")
    if not np.isfinite(a[:,:,:4][a[:,:,4]==1]).all() or not (a[:45,:,4]==1).all(0).any():
        raise ValueError("invalid live measurements or absent startup currents")
    old = engine.reader
    point = pre.tr.operating_point(a,old.eq)
    bank = pre.tr.physical(old.old,old.obs,point)
    pack = pre.pb.scores(a,bank)
    cuts = {**old.cuts,3:pre.CUT}
    adaptive = pre.past(a)[2]
    rules = {"A":adaptive,"F":np.ones_like(adaptive)}
    out = {}
    for d in ("AF" if all_cells else "A"):
        raw,mode = engine.proposals(a,pack,pooled=(d=="F"))
        assert np.array_equal(mode,rules[d])
        accepted = pre.pb.output(pack,raw,cuts)
        fixed = events(accepted)
        for loc in ("FA" if all_cells else "F"):
            ranked = engine.locate(a,[dict(c) for c in accepted],rules[loc],bank,pack)
            if events(ranked)!=fixed:
                raise ValueError("ranking changed a declaration")
            out[d+loc] = ranked
    return out if all_cells else out["AF"]
