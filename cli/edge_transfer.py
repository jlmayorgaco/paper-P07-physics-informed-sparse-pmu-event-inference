"""One follow-up with a new untrained line. Reuse the frozen scoring and matching code."""
from contextlib import ExitStack,contextmanager
from unittest.mock import patch
import sys
import json
from cli.iekf_read import NoPlant

if __name__=="__main__":
    if NoPlant.forbidden.intersection(sys.modules):
        raise RuntimeError("simulator loaded")
    sys.meta_path.insert(0,NoPlant())

from cli import edge_shift as study
from cli import edge_controls as controls
from cli import edge_read as standalone
from models import conditioned_endpoints as new
from simulators.edge_transfer import OUT,WORK,HELD,LOCK,DRAW,SEAL
base,ROOT,np = study.base,study.ROOT,study.np
PRED,RESULT = OUT/"calls.json",OUT/"results.json"
SECOND,COMPARATORS = OUT/"secondary.json",OUT/"secondary_calls.json"
INITIAL = study.OUT
dependencies = study.source
archive_list = study.exclusion


def source():
    files = [ROOT/name for name in ("cli/edge_transfer.py","simulators/edge_transfer.py",
        "models/conditioned_endpoints.py","cli/edge_controls.py","cli/edge_audit.py")]
    files += [INITIAL/name for name in ("protocol.json","draw.json","results.json",
                "calls.json","audit.json","attribution.csv","joint.zip","challenge.zip")]
    return {**dependencies(),**{p.relative_to(ROOT).as_posix():base.digest(p) for p in files}}


def prior_lines():
    import zipfile
    for panel in ("joint","challenge"):
        with zipfile.ZipFile(INITIAL/(panel+".zip")) as z:
            rows = json.loads(z.read("labels.json"))["rows"]
        keys = {e["source"] for row in rows for e in row["truth"] if e["code"]==2}
        assert keys=={"LINE8-9"} and HELD not in keys


def model():
    sources = base.read(LOCK)["source"]
    for name in ("models/conditioned_endpoints.py","cli/edge_transfer.py",
                 "models/torque_endpoints.py","models/iekf_grid.py","reproducibility/iekf/grid.json"):
        if base.digest(ROOT/name)!=sources[name]:
            raise ValueError("input changed: "+name)
    return new.Reader(study.motion_read.model(),ROOT/"reproducibility/iekf/grid.json")


@contextmanager
def scope():
    # Use the earlier experiment's scorer in a bounded context, leaving its files untouched.
    with ExitStack() as stack:
        stack.enter_context(patch.multiple(study,OUT=OUT,WORK=WORK,LOCK=LOCK,DRAW=DRAW,SEAL=SEAL,
                            PRED=PRED,RESULT=RESULT,HELD=HELD,source=source))
        stack.enter_context(patch.multiple(controls,OUT=OUT,LOCK=SECOND,PRED=COMPARATORS))
        stack.enter_context(patch.multiple(standalone,OUT=OUT,model=model))
        yield


def freeze():
    if OUT.exists() or WORK.exists():
        raise ValueError("must be undrawn")
    prior_lines()
    original = base.read(INITIAL/"protocol.json")
    spec = dict(original,source=source(),exclusion=archive_list(),
        design=original["design"].replace("LINE8-9","LINE1-2"),
        parent="7641451",development="LINE8-9 failed the registered criterion. Its released results "
        "and post-score diagnostics informed this one follow-up. It is retained separately. "
        "LINE1-2 is the other corridor connecting toward generator 39. No other follow-up draws.",
        changes="Same paired design and criterion. For all registered methods derive the 38 missing "
        "AC opening signatures at five demand equilibria .94, .97, 1, 1.03, 1.06 and interpolate "
        "by initial PMU currents. The endpoint method retains an earlier torque site, permits "
        "up to 4 reports onset refinement for an existing call and requires .05 raw site-time mass "
        "to supply an end. Otherwise retain the previous call with no end credit. To admit a new "
        "pulse require agreement of the two individual optima on machine and within 8 reports "
        "on both times, original amplitude bounds, positive peaks, nominal peak >=10.5, nominal "
        ">=14 or alternate >=20, and timing support >=.55. Empirical cutoffs from earlier studies. "
        "Controls retain their historical decisions after the common line dictionary change. "
        "Also replay the original fixed AC endpoint reader on these same records.")
    spec["method"] = "Parent reference only. Apply the changes above to the following rule. "+original["method"]
    OUT.mkdir()
    base.write(LOCK,spec)
    controls.freeze()
    print(base.digest(LOCK))


def fixed():
    # The unmodified endpoint reader is a paired comparison on this draw.
    study.guard()
    from models.torque_endpoints import Reader
    old = Reader(study.motion_read.model(),ROOT/"reproducibility/iekf/grid.json")
    doc = dict(lock=base.digest(LOCK),seal=base.digest(SEAL),
               calls={p:[old.read(a) for a in study.data(p)] for p in study.PANELS})
    target = OUT/"fixed_calls.json"
    if target.exists():
        assert base.read(target)==doc
    else:
        base.write(target,doc)


def predict():
    assert base.read(DRAW)["seed"]!=base.read(INITIAL/"draw.json")["seed"]
    study.predict(PRED.exists())
    controls.predict()
    fixed()


def audit():
    from cli import edge_audit
    with patch.multiple(edge_audit,OUT=OUT,TRACE=OUT/"events.csv",AUDIT=OUT/"audit.json"):
        edge_audit.check()


def replay():
    standalone.replay(model())


if __name__=="__main__":
    with study.motion_read.parent.threadpool_limits(1),scope():
        {"freeze":freeze,"predict":predict,"replay":replay,"grade":study.grade,
         "audit":audit}[sys.argv[1]]()
