"""Check published forensic evidence directly, without the simulator or learned readers."""
from pathlib import Path
import csv
from hashlib import sha256
import json
import math
import re

ROOT = Path(__file__).resolve().parents[1]
P = ROOT/"reproducibility/plant_shift"


def get(name):
    return json.loads((P/name).read_text(encoding="utf8"))


def test_frozen_decisions_and_three_way_rule():
    lock,seal,forecast,scores = map(get,("protocol.json","seal.json","calls.json","results.json"))
    def digest(name):
        return sha256((P/name).read_bytes()).hexdigest()
    assert digest("protocol.json")==seal["lock"]==forecast["lock"]==get("draw.json")["lock"]
    assert digest("draw.json")==seal["draw"] and digest("seal.json")==forecast["seal"]
    assert digest("calls.json")==scores["prediction_hash"]
    assert sum(arm["tds"] for arm in seal["arms"].values())==648
    assert sum(map(len,forecast["calls"].values()))==936
    for arm,n in lock["sizes"].items():
        assert digest(arm+".zip")==seal["arms"][arm]["archive"]
        assert len(forecast["calls"][arm])==13*n
        for reader in lock["arms"]:
            metric = scores["metrics"][arm][reader]
            assert metric["scheduled"]==14*n
            assert sum(len(r[reader]) for r in forecast["calls"][arm])==metric["calls"]
            assert metric["calls"]==metric["matched"]+metric["extra"]
            assert metric["exact"]+metric["wrong_asset"]+metric["wrong_class"]==metric["matched"]
    joint = scores["metrics"]["joint"]
    decisions = []
    for k in lock["primary"]:
        result = scores["contrasts"]["joint"][k]
        assert math.isclose(result["delta"],joint["scaled"]["f1_observed"]-joint[k]["f1_observed"])
        passed = result["lo"]>0 and joint["scaled"]["extra"]<=joint[k]["extra"]
        assert passed==result["win"]
        decisions.append(passed)
    assert scores["passed"]==all(decisions)
    assert not scores["passed"] and sum(decisions)==2


def test_reports_trace_back_to_one_prediction_set():
    raw = get("results.json")
    for name in ("audit","gate","recovery","attribution"):
        assert get(name+".json")["predictions"]==raw["prediction_hash"]
    macros = dict(re.findall(r"\\newcommand\{\\Shift(\w+)\}\{([^}]+)\}",
                             (ROOT/"tables/generated/plant_values.tex").read_text()))
    with (P/"by_class.csv").open(encoding="utf8",newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows)==5*7*7
    for arm,models in raw["metrics"].items():
        for key,m in models.items():
            sub = [r for r in rows if r["condition"]==arm and r["model"]==key]
            for field,metric in [("exact","exact"),("n","scheduled"),("extra","extra"),
                                 ("time","matched"),("family","correct_class")]:
                assert sum(int(r[field]) for r in sub)==m[metric]
    for method,tag in (("scaled","Full"),("trees","Trees"),("gnn","Gnn"),("multiscale","Multi")):
        m = raw["metrics"]["joint"][method]
        assert macros[tag]==f'{200*m["exact"]/(m["scheduled"]+m["calls"]):.2f}'
    oracle = get("attribution.json")["conditions"]["joint"]
    gate = get("gate.json")["diagnostics"]["joint"]["pairs"]
    matches = {(p["block"],p["context"]):p for p in gate}
    assert len(oracle["rows"])==48
    for r in oracle["rows"]:
        p = matches[r["block"],"line"+str(r["bus"])]
        assert r["nominal"]==p["initial"] and r["changed"]==p["final"]
    assert all(not p["covered"] or p["initial"] and p["final"] for p in gate)
