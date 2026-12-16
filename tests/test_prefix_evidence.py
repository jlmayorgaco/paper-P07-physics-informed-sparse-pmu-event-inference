"""Cross-check the sealed estimates, paired comparisons and published evidence."""
import csv
import math
import re

from cli.prefix_report import OUT,TABLE,load,read,digest,pct


def test_paired_criteria():
    r,a,s = load()
    assert digest("joint.zip")==read("seal.json")["arms"]["joint"]["archive"]
    assert digest("draw.json")==read("seal.json")["draw"]
    assert read("draw.json")["lock"]==digest("protocol.json")
    assert digest("trees_plus.joblib")==s["training"]["forest"]
    assert digest("recovery.npz")==s["training"]["cov"]
    calls = read("calls.json")["calls"]
    assert len(calls)==13*s["blocks"]==312
    m = r["metrics"]
    primary = m["prefix"]
    passed = []
    for k,v in m.items():
        assert sum(len(row[k]) for row in calls)==v["calls"]==v["matched"]+v["extra"]
        assert v["exact"]+v["wrong_class"]+v["wrong_asset"]+v["missed"]==v["scheduled"]
        moves = a["changes"][k]
        assert moves["retained"]+moves["lost"]==v["exact"]
        assert moves["retained"]+moves["gained"]==primary["exact"]
        if k in s["primary"]:
            c = r["contrasts"][k]
            assert math.isclose(c["delta"],primary["f1_observed"]-v["f1_observed"])
            assert c["win"]==(c["lo"]>0 and primary["extra"]<=v["extra"])
            passed.append(c["win"])
    assert len(passed)==5 and r["passed"]==all(passed)
    assert r["zero_extras"]==(primary["extra"]==0)


def test_table_and_class_counts():
    r,a,s = load()
    macros = dict(re.findall(r"\\newcommand\{\\Pre(\w+)\}\{([^}]+)\}",
                             (TABLE/"prefix_values.tex").read_text()))
    with (OUT/"classes.csv").open(newline="",encoding="utf8") as file:
        rows = list(csv.DictReader(file))
    assert len(rows)==len(s["arms"])*7
    for k,v in r["metrics"].items():
        subset = [row for row in rows if row["reader"]==k]
        for tag,key in [("time_match","matched"),("class_match","correct_class"),
                        ("exact","exact"),("unmatched","extra"),("scheduled","scheduled")]:
            assert sum(int(row[tag]) for row in subset)==v[key]
    for key,tag in (("prefix","Main"),("scaled","Old"),("trees_plus","Plus"),("pooled","Pool")):
        v = r["metrics"][key]
        assert macros[tag]==pct(2*v["exact"]/(v["scheduled"]+v["calls"]))
    assert len({row["block"] for row in a["forecasts"]})==s["blocks"]
    for row in a["forecasts"]:
        expected = row["pooled"] if row["regime"] else row["nominal"]
        assert math.isclose(expected,row["prefix"],abs_tol=1.e-9)
