"""Time uncertainty, protocol and event accounting for the one timing follow-up."""
import csv
from collections import Counter
import numpy as np
from models.duration_average import timing
from cli import timing_read as r


def test_site_conditional_time():
    z = np.zeros((74,44,10))
    call = dict(code=3,onset=150,i=39,j=39,pmu=0)
    # Stronger distractor at another generator. Two durations favor the second onset.
    z[6,:,3] = 30
    z[24,1,9] = z[30,1:3,9] = 12
    assert timing(z,call,100)==call
    z[30,1:3,9] = 0
    assert timing(z,call,100)==dict(call,onset=146)
    assert timing(z,dict(call,onset=155),100) is None
    assert timing(z,dict(call,onset=154),100)==dict(call,onset=146)


def test_dispersed_modes_are_suppressed():
    z = np.zeros((74,44,10))
    z[4,0,0] = z[52,1,0] = 18
    assert timing(z,dict(i=30,onset=150),100) is None


def test_gate_and_timing_diagnostics():
    with (r.OUT/"diagnostics.csv").open(encoding="utf8",newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows)==len({x["block"] for x in rows})==36
    assert all(abs(int(x["anchor_error"]))<=1 and x["grid"]=="True" for x in rows)
    assert all(float(x["control_score"])<10.5 and x["candidate_site"]=="39" for x in rows)
    assert sum(x["control_site"]=="39" for x in rows)==4
    assert {int(x["block"]) for x in rows if x["average_gate"]=="support"}=={1,6,26,29}
    scores = r.doc("results.json")["challenge"]
    for name,gate,field in [("joint","gate","dt"),("average","average_gate","average_dt")]:
        dt = [abs(int(x[field])) for x in rows if x[gate]=="accepted"]
        assert sum(t<=8 for t in dt)==scores[name]["exact"]
        assert sum(t>8 for t in dt)==scores[name]["extra"]


def test_event_accounting():
    results = r.doc("results.json")
    audit = r.doc("audit.json")
    assert audit["predictions"]==results["predictions"]==r.parent.digest(r.OUT/"calls.json")
    assert audit["trace"]==r.parent.digest(r.OUT/"events.csv")
    assert len(audit["overlap"])==12
    with (r.OUT/"events.csv").open(encoding="utf8",newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows)==(168+108)*3
    for k,v in results["metrics"].items():
        main = [x for x in rows if x["panel"]=="joint" and x["method"]==k]
        assert len(main)==168 and {int(x["event"]) for x in main}==set(range(1,8))
        counts = Counter(x["status"] for x in main)
        assert counts["exact"]==v["exact"] and 168-counts["miss"]==v["matched"]
        post = [x for x in rows if x["panel"]=="challenge" and x["method"]==k and x["event"]=="3"]
        assert len(post)==36 and all(x["truth"]=="BUS39" for x in post)
        c = results["challenge"][k]
        assert sum(x["status"]=="exact" for x in post)==c["exact"]
        for panel,metrics in (("joint",v),("challenge",c)):
            assert sum(x["panel"]==panel and x["method"]==k for x in audit["extras"])==metrics["extra"]
    c,m = results["challenge"],results["metrics"]
    assert results["passed"]==(c["average"]["extra"]==m["average"]["extra"]==0 and
        c["average"]["exact"]>=30 and c["average"]["exact"]>c["path"]["exact"] and
        m["average"]["exact"]>=m["path"]["exact"])
