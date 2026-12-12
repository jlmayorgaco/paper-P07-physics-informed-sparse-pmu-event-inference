"""Check invariants on sealed predictions and show every targeted source decision."""
from collections import Counter
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from cli import seven_reclosure_trial as trial
import numpy as np


def audit():
    doc = trial.check()
    meta = {r["id"]:r for r in doc["rows"]}
    assert len(meta) == 32 and len({r["parent"]["native_seed"] for r in meta.values()}) == 4
    assert Counter(r["family"] for r in meta.values()) == dict.fromkeys(
        ("line35","line36","line_only","other_line","load_shunt","gap_bias","mixed","quiet"),4)
    data = dict(trial.reports())
    results = trial.base.read(trial.RESULT)
    assert set(data) == set(meta) and trial.grade() == results
    predictions = trial.base.read(trial.PRED)["rows"]
    paired = []
    target_hits = Counter()
    for row in predictions:
        rid = row["id"]
        if data[rid] is None:
            assert row["failure"] == "generation"
            continue
        if "v2" not in row["arms"]:
            assert row.get("failure")
            continue
        v2 = row["arms"]["v2"]
        for arm in trial.ARMS[1:]:
            if arm not in row["arms"]:
                assert row.get("failure")
                continue
            r = row["arms"][arm]
            assert v2["count_probability"] == r["count_probability"] and v2["mixed_tensor"] == r["mixed_tensor"]
            assert np.isclose(sum(r["count_probability"]), 1.) and len(v2["calls"]) == len(r["calls"])
            for c,d in zip(v2["calls"],r["calls"],strict=True):
                assert all(c.get(k)==d.get(k) for k in ("code","onset","end","pmu","location_set"))
                if "source_set" in d:
                    assert r["used"] and d["code"] == 3 and d["i"] in d["source_set"]
                    assert d["i"] == d["j"] and set(d["source_set"]) <= {35,36}
                else:
                    assert c == d
            assert set(r["lower"]) <= set(r["upper"])
            for key, value in r["upper"].items():
                assert -1e-12 <= r["lower"].get(key,0.) <= value+1e-12 <= 1.+1e-9
                if key not in ("35,35,3","36,36,3"):
                    np.testing.assert_allclose(v2["tensor"].get(key,0.),value,atol=1e-10)
            if r["eligible_weight"] == 0:
                for key in set(v2["tensor"]) | set(r["upper"]):
                    np.testing.assert_allclose(r["upper"].get(key,0.),v2["tensor"].get(key,0.),atol=1e-10)
        t = meta[rid]
        if t["family"] not in ("line35","line36"):
            continue
        bus = int(t["family"][-2:])
        torque = next(e for e in t["parent"]["truth"] if e["code"] == 3)
        entry = dict(block=t["block"], bus=bus, id=rid)
        for arm in trial.ARMS:
            source = next((c for c in row["arms"].get(arm,{}).get("calls",[])
                           if c["code"]==3 and abs(c["onset"]-torque["onset"])<=8), {})
            target_hits[arm] += source.get("i") == bus
            entry[arm] = dict(first=source.get("i"), published=source.get("source_set"))
        paired.append(entry)
    print("Correct first locations on 8 targeted torques", dict(target_hits))
    for p in sorted(paired, key=lambda r:(r["block"],r["bus"])):
        print(p)


if __name__ == "__main__":
    audit()
