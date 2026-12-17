"""Independent recomputation of the replication denominator and success criterion."""
import csv
import json
from hashlib import sha256
from pathlib import Path
from collections import Counter
from zipfile import ZipFile

OUT = Path(__file__).resolve().parents[1]/"reproducibility/edge_transfer"


def get(file):
    return json.loads((OUT/file).read_text(encoding="utf8"))


def digest(name):
    return sha256((OUT/name).read_bytes()).hexdigest()


def test_seal_and_assignment():
    p = get("protocol.json")
    d = get("draw.json")
    s = get("seal.json")
    a = get("audit.json")
    assert d["seed"]!=get("../edge_shift/draw.json")["seed"]
    assert p["criterion"]==get("../edge_shift/protocol.json")["criterion"]
    assert p["exclusion"]["held"]=="LINE1-2"
    assert s["lock"]==d["lock"]==digest("protocol.json")
    assert s["draw"]==digest("draw.json")
    assert a["trace"]==digest("events.csv")
    assert a["predictions"]==digest("calls.json")==get("results.json")["predictions"]
    assert a["secondary"]==digest("secondary_calls.json")
    assert get("paired.json")["fixed"]==digest("fixed_calls.json")
    assert get("paired.json")["ledger"]==digest("fixed_comparison.csv")
    assert len(a["overlap"])==36 and sum(v["tds"] for v in s["arms"].values())==360
    for panel,n in (("joint",108),("challenge",72)):
        assert digest(panel+".zip")==s["arms"][panel]["archive"]
        with ZipFile(OUT/(panel+".zip")) as z:
            rows = json.loads(z.read("labels.json"))["rows"]
        sites = [e["source"] for r in rows for e in r["truth"] if e["code"]==2]
        assert sites==["LINE1-2"]*n


def test_fixed_and_conditioned():
    r = get("results.json")
    p = get("paired.json")["panels"]
    with (OUT/"fixed_comparison.csv").open(encoding="utf8",newline="") as fp:
        records = list(csv.DictReader(fp))
    assert len(records)==2*(504+108)
    for panel in p:
        for rule,a in p[panel].items():
            rows = [v for v in records if v["panel"]==panel and v["rule"]==rule]
            assert a["n"]==len(rows)
            assert a["exact"]==sum(v["status"]=="exact" for v in rows)
            assert a["line_exact"]==sum(v["status"]=="exact" and v["code"]=="2" for v in rows)
            post = [v for v in rows if v["post"]=="1"]
            assert len(post)==(72 if panel=="joint" else 36)
            assert a["both"]==sum(v["status"]=="exact" and v["de"]!="" and
                    abs(int(v["dt"]))<=8 and abs(int(v["de"]))<=8 for v in post)
            assert a["f1"]==2*a["exact"]/(a["n"]+a["matched"]+a["extra"])
    m,c = r["metrics"],r["challenge"]
    assert r["passed"]==(m["endpoints"]["extra"]==c["endpoints"]["extra"]==0
                 and p["challenge"]["conditioned"]["both"]>=30
                 and m["endpoints"]["exact"]>=m["path"]["exact"])


def test_fallback_and_existing_sites():
    calls = get("calls.json")["calls"]
    for rows in calls.values():
        for row in rows:
            for q in row["endpoints"]:
                if q in row["path"]:
                    continue
                assert q["code"]==3 and 25<=q["end"]-q["onset"]<=68
                existing = [p for p in row["path"] if p["code"]==3 and abs(p["onset"]-q["onset"])<=8]
                if existing:
                    assert q["i"]==existing[0]["i"] and abs(q["onset"]-existing[0]["onset"])<=4
                else:
                    gate, = [t for t in row["trace"] if t.get("start")==q["onset"]]
                    assert gate["reason"]=="accepted" and gate["support"]>=.55
                    assert gate["peak"]>=10.5 and (gate["peak"]>=14 or gate["alternate"]>=20)
