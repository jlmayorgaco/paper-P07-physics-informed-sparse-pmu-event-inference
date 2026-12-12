"""Read the sealed predictions. Use a single assignment and count every scheduled event."""
from cli.seven_compare import ARMS, DEST, OLD, PLAN, LOCK, PRED, base, check
import numpy as np


def metrics(rows):
    events = [e for r in rows for e in r["events"]]
    hit = sum(bool(e["call"]) for e in events)
    cls = sum(e["call"].get("code")==e["code"] for e in events)
    joint = sum(e["exact"] for e in events)
    extras = sum(len(r["extras"]) for r in rows)
    alarms = hit + extras
    control = [r for r in rows if r["family"]=="quiet"]
    line = [r for r in rows if r["family"]=="line_only"]
    torque = [e for e in events if e["code"] in (3,6)]
    singles = [e for e in torque if len(e["call"].get("source_set",[]))==1]
    unpaired = [c for r in rows for c in r["extras"]]
    untrue = [e["call"] for e in events if e["call"] and not e["exact"]]+unpaired
    result = dict(records=len(rows),scheduled=len(events),hit=hit,omitted=len(events)-hit,
        correct_class=cls,wrong_class=hit-cls,exact=joint,wrong_asset=cls-joint,
        extras=extras,alarms=alarms,exact_f1=2*joint/max(1,len(events)+alarms),
        exact_precision=joint/max(1,alarms),exact_recall=joint/len(events),
        full_records=sum(not r["failed"] and not r["extras"] and all(e["exact"] for e in r["events"])
                         for r in rows),
        failed=sum(r["failed"] for r in rows),quiet=len(control),
        quiet_alarms=sum(bool(r["extras"]) for r in control),
        line_controls=len(line),line_extras=sum(len(r["extras"]) for r in line),
        false_load8=sum(c["code"]==4 and c["i"]==8 for c in untrue),
        by_class={str(c):dict(scheduled=len(group),hit=sum(bool(e["call"]) for e in group),
            correct=sum(e["call"].get("code")==c for e in group),
            exact=sum(e["exact"] for e in group),extras=sum(a["code"]==c for a in unpaired))
            for c in range(1,8) if (group:=[e for e in events if e["code"]==c])},
        after_line={f:sum(e["exact"] for r in rows if r["family"]==f
                          for e in r["events"] if e["code"]==3) for f in ("line35","line36")})
    if any("source_set" in e["call"] for e in events):
        result["sets"] = dict(torque=len(torque),single=len(singles),
            correct_single=sum(e["exact"] for e in singles),
            wrong_single=sum(not e["exact"] for e in singles),
            multiple=sum(len(e["call"].get("source_set",[]))>1 for e in torque),
            covered_bus_and_class=sum(e["i"] in e["call"].get("source_set",[]) and
                                      e["call"]["code"]==e["code"] for e in torque),
            extra_single=sum(len(c.get("source_set",[]))==1 for c in unpaired))
    return result


def grade(meta,predictions,arms,drop=False):
    if sorted(meta)!=sorted(predictions):
        raise ValueError("population changed")
    result, block, errors = {}, {}, []
    for arm in arms:
        rows = []
        for rid,r in meta.items():
            if drop and r["family"] in ("mixed","gap_bias"):
                continue
            if predictions[rid] and arm not in predictions[rid]:
                raise ValueError(f"missing {arm} on {rid}")
            events,extras = base.score(r["parent"]["truth"],predictions[rid].get(arm,[]))
            row = dict(id=rid,block=r["block"],family=r["family"],events=events,extras=extras,
                       failed=not predictions[rid])
            rows.append(row)
            if extras or row["failed"] or not all(e["exact"] for e in events):
                errors.append(dict(row,arm=arm))
        result[arm] = metrics(rows)
        block[arm] = [sum(e["exact"] for r in rows if r["block"]==b for e in r["events"])
                      for b in sorted({r["block"] for r in rows})]
    differences = {}
    for arm in arms[1:]:
        d = np.subtract(block["p07"],block[arm])
        sample = np.random.default_rng(19031).choice(d,(10000,len(d)),replace=True).sum(1)
        differences[arm] = dict(exact_gain=int(d.sum()),by_block=d.tolist(),
            interval95=np.percentile(sample,[2.5,97.5]).tolist(),
            improved=bool(d.sum()>0 and result["p07"]["extras"]<=result[arm]["extras"]))
    return dict(metrics=result,blocks=block,paired=differences,errors=errors)


def main():
    check()
    pred = base.read(PRED)
    if pred["freeze"]!=base.digest(LOCK) or pred["generation"]!=base.digest(DEST/"test.json"):
        raise ValueError("broken prediction seal")
    meta = {r["id"]:r for r in base.read(PLAN)["rows"] if r["split"]=="test"}
    old = {r["id"]:r for r in base.read(OLD/"protocol.json")["rows"]}
    previous = base.read(OLD/"predictions.json")
    for r in previous["rows"]:
        pred["historical"][r["id"]].update({a:r["arms"][a]["calls"] for a in ("v2","forecast_blend")})
    summary = dict(predictions=base.digest(PRED),primary=grade(meta,pred["primary"],ARMS),
                   missing=grade(meta,pred["missing"],ARMS,True),
                   historical=grade(old,pred["historical"],("p07","v2","forecast_blend")))
    path = DEST/"results.json"
    if path.exists():
        if base.read(path)!=summary:
            raise ValueError("regrade mismatch")
    else:
        base.write(path,summary)
    for key in ("primary","missing","historical"):
        for a,v in summary[key]["metrics"].items():
            print(key,a,*[v[k] for k in ("scheduled","hit","correct_class","exact","extras","quiet_alarms")])


if __name__=="__main__":
    main()
