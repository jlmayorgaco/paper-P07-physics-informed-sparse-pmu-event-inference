"""Check published crossed decisions, attribution, intervals and reported values."""
import csv
import math
import re
from cli.split_report import load,read,OUT,TABLE,digest,pct,CELLS,swaps


def test_frozen_split_study():
    r,a,s = load()
    seal = read("seal.json")
    assert seal["arms"]["joint"]["archive"]==digest("joint.zip")
    assert digest("draw.json")==seal["draw"] and read("draw.json")["lock"]==digest("protocol.json")
    n = s["blocks"]
    assert sum(a["rates"].values())==9*n
    preds = read("calls.json")["calls"]
    assert len(preds)==13*n
    metrics = r["metrics"]
    for k,m in metrics.items():
        assert m["scheduled"]==14*n and len(m["blocks"])==n
        assert sum(len(p[k]) for p in preds)==m["calls"]==m["matched"]+m["extra"]
        assert m["extra"]==sum(v["method"]==k for v in a["extras"])
        assert m["missed"]+m["wrong_class"]+m["wrong_asset"]+m["exact"]==14*n
        assert math.isclose(m["f1_observed"],2*m["exact"]/(14*n+m["calls"]))
    assert r["zero_extras"]==(metrics["AF"]["extra"]==0)
    passed = []
    for k in s["primary"]:
        v = r["contrasts"][k]
        assert math.isclose(metrics["AF"]["f1_observed"]-metrics[k]["f1_observed"],v["delta"])
        assert v["win"]==(r["zero_extras"] and v["lo"]>0)
        passed.append(v["win"])
    assert r["passed"]==all(passed) and len(passed)==2


def test_no_call_changes_and_event_level_attribution():
    r,a,s = load()
    with (OUT/"events.csv").open(encoding="utf8",newline="") as fp:
        events = list(csv.DictReader(fp))
    tallies = {k:{(row["row"],row["onset"]):row for row in events if row["method"]==k} for k in CELLS}
    m = r["metrics"]
    for k,y in tallies.items():
        assert len(y)==m[k]["scheduled"]
        assert sum(v["status"]=="exact" for v in y.values())==m[k]["exact"]
        assert sum(v["status"]=="asset" and (v["truth"],v["i"]) in
                   {("BUS35","36"),("BUS36","35")} for v in y.values())==swaps(a,k)
    for d in "AF":
        before,after = d+"A",d+"F"
        old,new = tallies[before],tallies[after]
        gained,lost = 0,0
        for key,v in old.items():
            z = new[key]
            for attr in ("event","predicted","report","pmu","truth","truth_pmu"):
                assert v[attr]==z[attr]
            gained += int(v["status"]!="exact" and z["status"]=="exact")
            lost += int(v["status"]=="exact" and z["status"]!="exact")
        if d=="A":
            assert gained==a["movement"]["AA"]["gained"] and lost==a["movement"]["AA"]["lost"]
        delta = m[after]["f1_observed"]-m[before]["f1_observed"]
        assert math.isclose(delta,2*(gained-lost)/(m[before]["scheduled"]+m[before]["calls"]),abs_tol=1.e-13)
    macros = dict(re.findall(r"\\newcommand\{\\Split(\w+)\}\{([^}]+)\}",
                             (TABLE/"split_values.tex").read_text()))
    for k in CELLS:
        assert macros[k]==pct(m[k]["f1_observed"])
        assert int(macros[k+"Swaps"])==swaps(a,k)
    with (OUT/"classes.csv").open(encoding="utf8",newline="") as fp:
        rows = list(csv.DictReader(fp))
    for k,v in m.items():
        part = [row for row in rows if row["reader"]==k]
        assert len(part)==7
        assert sum(int(row["exact"]) for row in part)==v["exact"]
        assert sum(int(row["extra"]) for row in part)==v["extra"]
