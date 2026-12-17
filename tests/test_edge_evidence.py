"""The immutable test archives, event ledger, exclusions and registered decision."""
import csv
import json
from hashlib import sha256
from pathlib import Path
import zipfile
from collections import Counter

OUT = Path(__file__).resolve().parents[1]/"reproducibility/edge_shift"


def read(name):
    return json.loads((OUT/name).read_text(encoding="utf8"))


def digest(name):
    return sha256((OUT/name).read_bytes()).hexdigest()


def test_seals_and_unseen_line():
    protocol = read("protocol.json")
    seed,seal,calls = [read(f+".json") for f in ("draw","seal","calls")]
    assert seed["lock"]==seal["lock"]==calls["lock"]==digest("protocol.json")
    assert seal["draw"]==digest("draw.json") and calls["seal"]==digest("seal.json")
    assert read("secondary_calls.json")["registered"]==digest("calls.json")
    assert read("audit.json")["secondary"]==digest("secondary_calls.json")
    assert read("results.json")["predictions"]==digest("calls.json")
    assert read("audit.json")["results"]==digest("results.json")
    assert read("audit.json")["trace"]==digest("events.csv")
    assert protocol["exclusion"]["held"]=="LINE8-9"
    assert sum(arm["tds"] for arm in seal["arms"].values())==360
    for panel,n in (("joint",468),("challenge",72)):
        arm = seal["arms"][panel]
        assert n==arm["rows"]==len(calls["calls"][panel])
        assert digest(panel+".zip")==arm["archive"]
        with zipfile.ZipFile(OUT/(panel+".zip")) as z:
            labels = json.loads(z.read("labels.json"))["rows"]
            keys = Counter(e["source"] for row in labels for e in row["truth"] if e["code"]==2)
            assert keys=={"LINE8-9":108 if panel=="joint" else 72}
    overlap = read("audit.json")["overlap"]
    assert len({i for i,_ in overlap})==len({j for _,j in overlap})==len(overlap)==36
    for i,j in overlap:
        assert calls["calls"]["joint"][i]==calls["calls"]["challenge"][j]


def test_endpoint_counts_and_declarations():
    predictions = read("calls.json")["calls"]
    outcome = read("results.json")
    with (OUT/"events.csv").open(encoding="utf8",newline="") as fp:
        rows = [v for v in csv.DictReader(fp) if v["method"]=="endpoints"]
    errors = read("audit.json")["extras"]
    for panel,n in (("joint",504),("challenge",108)):
        subset = [v for v in rows if v["panel"]==panel]
        assert len(subset)==n
        post = [v for v in subset if v["post"]=="1"]
        assert len(post)==(72 if panel=="joint" else 36)
        for row in post:
            both = (row["status"]=="exact" and row["removal"]!="" and
                    abs(int(row["removal"])-int(row["end"]))<=8 and
                    abs(int(row["report"])-int(row["onset"]))<=8)
            assert bool(int(row["both"]))==both
        assert outcome["edges"][panel]==dict(n=len(post),exact=sum(v["status"]=="exact" for v in post),
                                               both=sum(int(v["both"]) for v in post))
        matched = sum(v["status"]!="miss" for v in subset)
        extras = sum(x["method"]=="endpoints" and x["panel"]==panel for x in errors)
        assert sum(len(v["endpoints"]) for v in predictions[panel])==matched+extras
        if panel=="joint":
            metrics = outcome["metrics"]["endpoints"]
            assert {int(v["event"]) for v in subset}==set(range(1,8))
            assert metrics["matched"]==matched
            assert metrics["exact"]==sum(v["status"]=="exact" for v in subset)
        else:
            metrics = outcome["challenge"]["endpoints"]
        assert metrics["extra"]==extras


def test_registered_decision():
    results = read("results.json")
    a,b = results["metrics"],results["challenge"]
    assert results["passed"]==(
        a["endpoints"]["extra"]==b["endpoints"]["extra"]==0 and
        results["edges"]["challenge"]["both"]>=30 and a["endpoints"]["exact"]>=a["path"]["exact"])
