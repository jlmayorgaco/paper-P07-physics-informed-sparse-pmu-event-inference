"""Post-seal checks of the independent 39 study. No target metric is hard-coded."""
from collections import Counter
import csv
import json
import math
from pathlib import Path
import re
from hashlib import sha256
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/"reproducibility/trajectory_shift"


def read(file):
    return json.loads((OUT/file).read_text())


def digest(file):
    return sha256((OUT/file).read_bytes()).hexdigest()


def test_protocol_and_seals():
    protocol,seal = read("protocol.json"),read("seal.json")
    for k,v in protocol["source"].items():
        if k.startswith("output/"):
            continue
        assert sha256((ROOT/k).read_bytes()).hexdigest()==v
    assert seal["lock"]==read("draw.json")["lock"]==read("calls.json")["lock"]==digest("protocol.json")
    assert digest("draw.json")==seal["draw"]
    assert digest("seal.json")==read("calls.json")["seal"]
    assert digest("calls.json")==read("results.json")["predictions"]==read("audit.json")["predictions"]
    assert digest("results.json")==read("audit.json")["results"]
    assert digest("events.csv")==read("audit.json")["trace"]
    assert sum(v["tds"] for v in seal["arms"].values())==390
    for k,n in protocol["panels"].items():
        assert seal["arms"][k]["rows"]==len(read("calls.json")["calls"][k])==n
        assert digest(k+".zip")==seal["arms"][k]["archive"]


def test_matched_counts_and_distinct_denominators():
    r = read("results.json")
    a = read("audit.json")
    assert len(set(map(tuple,a["overlap"])))==6
    with (OUT/"events.csv").open(encoding="utf8",newline="") as fp:
        ledger = list(csv.DictReader(fp))
    extra = Counter((e["panel"],e["method"]) for e in a["extras"])
    for k,m in r["metrics"].items():
        main = [e for e in ledger if e["method"]==k and e["panel"]=="joint"]
        focus = [e for e in ledger if e["method"]==k and e["panel"]=="challenge"]
        assert len(main)==504 and len(focus)==144
        assert len({(e["row"],e["onset"]) for e in main})==504
        assert m["extra"]==extra["joint",k]
        assert extra["challenge",k]==sum(v["extra"] for v in r["challenge"][k].values())
        for code in range(1,8):
            sub = [e for e in main if e["event"]==str(code)]
            c = m["by_class"][str(code)]
            assert len(sub)==c["n"]
            assert sum(e["status"]=="exact" for e in sub)==c["exact"]
        for family,v in r["challenge"][k].items():
            sub = [e for e in focus if e["family"]==family and e["event"]!="2"]
            assert len(sub)==len({e["block"] for e in sub})==36
            assert all(e["truth"]=="BUS39" for e in sub)
            assert sum(e["status"]=="exact" for e in sub)==v["exact"]
        assert math.isclose(m["f1_observed"],2*m["exact"]/(504+m["calls"]))
    assert r["zero_extras"]==(extra["joint","path"]+extra["challenge","path"]==0)


def test_decision_and_macros():
    r = read("results.json")
    m,t = r["metrics"],r["challenge"]
    ix = np.random.default_rng(161239).integers(36,size=(50000,36))
    def f1(k):
        a = np.array(m[k]["blocks"])[ix].sum(1)
        return 2*a[:,0]/(a[:,1]+a[:,2])
    delta = f1("path")-f1("AF")
    lo,hi = np.percentile(delta,[2.5,97.5])
    assert np.allclose([lo,hi],[r["contrast"]["lo"],r["contrast"]["hi"]])
    improved = t["path"]["alone"]["exact"]>t["AF"]["alone"]["exact"]
    assert r["passed"]==bool(improved and lo>0 and r["zero_extras"])
    macros = dict(re.findall(r"\\newcommand\{\\Traj(\w+)\}\{([^}]+)\}",
                  (ROOT/"tables/generated/trajectory_values.tex").read_text()))
    assert int(macros["Alone"])==t["path"]["alone"]["exact"]
    assert int(macros["Exact"])==m["path"]["exact"]
    assert macros["Score"]==f'{100*m["path"]["f1_observed"]:.2f}'


def test_historical_diagnosis_is_separate():
    with (OUT/"historical39.csv").open(encoding="utf8",newline="") as fp:
        rows = list(csv.DictReader(fp))
    assert len(rows)==6
    for v in rows:
        assert float(v["pre_diff"])==0 and int(v["regime"])==0
        assert float(v["peak_pair"])<5.5
        assert float(v["negative_onset"])<float(v["finite_end"])<5.5
        assert int(v["best_site"])==int(v["seven_site"])==39
        assert abs(int(v["timing_error"]))<=8
