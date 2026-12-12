"""Grade sealed calls with one-to-one onset matching before looking at class/site."""
import csv
import re

import numpy as np
from scipy.stats import binomtest

from cli.trial7030 import DEST, PANEL, LABELS, FREEZE, PLAN, ARMS, VIEWS, base, check, sw

RESULT = DEST/"results.json"


def raw_labels():
    # The SGSMA reference includes two simultaneous labels (3 and 6).
    with LABELS.open(encoding="utf-8-sig") as f:
        catalog = list(csv.DictReader(f))
    truth = []
    for r in catalog:
        if not r["event_label_code"]:
            continue
        c = int(float(r["event_label_code"]))
        row = dict(code=c,onset=round(30*float(r["label_on_s"])),
                   end=round(30*float(r["label_off_s"]))+1)
        if c in (5,6,7):
            row["pmu"] = "PMU"+str(int(r["affected_pmus"]))
        if c in (1,3,4,6):
            row["bus"] = int(re.findall(r"Bus (\d+)",r["physical_source"])[-1])
        if c==2:
            a,b = sorted(map(int,re.findall(r"BUS\s*(\d+)",r["event_description"],re.I)))
            row.update(a=a,b=b)
        truth.append(row)
    if len(truth)!=12:
        raise ValueError("RAW0001 guide mismatch")
    return sorted(truth,key=lambda z:(z["onset"],z["code"]))


def population(view):
    if view=="raw":
        return {"raw":dict(block=0,family="raw",truth=raw_labels())}
    if view=="andes555":
        # The archived mixed label stores the generator only as "source": "BUSnn".
        def normalize(e):
            if e["code"]==6 and "bus" not in e:
                match = re.fullmatch(r"BUS([0-9]+)",e["source"])
                if match is None:
                    raise ValueError("invalid generator ID")
                return dict(e,bus=int(match[1]))
            return e
        return {str(i):dict(block=r["block"],family=r["arm"],truth=[normalize(e) for e in r["truth"]])
                for i,r in enumerate(base.read(PANEL/"design.json"))}
    return {r["id"]:dict(block=r["block"],family=r["family"],truth=r["parent"]["truth"])
            for r in base.read(PLAN)["rows"] if r["split"]=="test"}


def eligible(e):
    c = e["code"]
    return c in (5,7) or (c,e["i"],e["j"]) in sw.ASSETS


def summarize(rows):
    ev = [e for r in rows for e in r["events"]]
    fp = [c for r in rows for c in r["extra"]]
    n = len(ev)
    hits = [e for e in ev if e["call"]]
    cls = [e for e in hits if e["code"]==e["call"]["code"]]
    exact = sum(e["exact"] for e in cls)
    calls = len(hits)+len(fp)
    quiet = [r for r in rows if not r["events"] and not r["failed"]]
    failed = sum(len(r["events"]) for r in rows if r["failed"])
    errors = [abs(e["onset"]-e["call"]["onset"]) for e in hits]
    cm = np.zeros((8,8),dtype=int)
    for r in rows:
        if not r["failed"]:
            for e in r["events"]:
                cm[e["code"],e["call"].get("code",0)] += 1
    for c in fp:
        cm[0,c["code"]] += 1
    available = [e for r in rows if not r["failed"] for e in r["events"]]
    by_class = {}
    for c in range(1,8):
        group = [e for e in available if e["code"]==c]
        by_class[str(c)] = dict(n=len(group),hit=sum(bool(e["call"]) for e in group),
            correct=sum(e["call"].get("code")==c for e in group),exact=sum(e["exact"] for e in group),
            extra=sum(e["code"]==c for e in fp))
    covered = [e for e in available if eligible(e)]
    sets = [e for e in cls if e["code"] in (3,6) and "source_set" in e["call"]]
    one = [e for e in sets if len(e["call"]["source_set"])==1]
    return dict(scheduled=n,usable=n-failed,failed_events=failed,failed_files=sum(r["failed"] for r in rows),
        records=len(rows),matched=len(hits),missed=n-failed-len(hits),correct_class=len(cls),
        wrong_class=len(hits)-len(cls),wrong_asset=len(cls)-exact,exact=exact,
        extra=len(fp),calls=calls,full_files=sum(not r["failed"] and not r["extra"] and
                    all(e["exact"] for e in r["events"]) for r in rows),
        f1_planned=2*exact/(n+calls),f1_observed=2*exact/(n-failed+calls),
        precision=exact/max(1,calls),recall=exact/(n-failed),
        quiet_files=len(quiet),quiet_with_alarm=sum(bool(r["extra"]) for r in quiet),
        quiet_extra=sum(len(r["extra"]) for r in quiet),
        onset_abs_quantiles=np.percentile(errors,[50,95,100]).tolist() if errors else [],
        covered_assets=len(covered),exact_covered=sum(e["exact"] for e in covered),
        exact_other=exact-sum(e["exact"] for e in covered),
        after_switch={k:[sum(e["exact"] for r in rows if r["family"]==k for e in r["events"] if e["code"]==3),
                        sum(not r["failed"] and r["family"]==k for r in rows)] for k in ("line35","line36")},
        classified_torque_with_set=len(sets),singletons=len(one),wrong_singletons=sum(not e["exact"] for e in one),
        single_extras=sum(len(e.get("source_set",[]))==1 for e in fp),
        by_class=by_class,confusion=cm.tolist())


def compare(blocks):
    out = {}
    for arm in ("previous","tnn","gnn","trees"):
        d = np.subtract(blocks["p07"],blocks[arm])
        gain = np.random.default_rng(269035).choice(d,size=(10000,len(d))).sum(1)
        won,lost = int((d>0).sum()),int((d<0).sum())
        test = binomtest(won,won+lost,.5).pvalue if won+lost else 1.
        out[arm] = dict(gain=int(d.sum()),interval=np.percentile(gain,[2.5,97.5]).tolist(),
                        wins=won,losses=lost,ties=len(d)-won-lost,sign_p=test)
    adj = 0.
    for rank,item in enumerate(sorted(out.values(),key=lambda r:r["sign_p"])):
        adj = max(adj,min(1.,item["sign_p"]*(len(out)-rank)))
        item["holm_p"] = float(adj)
    return out


def grade(view):
    path = DEST/f"calls_{view}.json"
    pred = base.read(path)
    meta = population(view)
    if set(pred["rows"])!=set(meta) or pred["freeze"]!=base.digest(FREEZE):
        raise ValueError("predictions differ from design")
    if view in ("test","without29","without39"):
        if pred["generation"]!=base.digest(DEST/"test.json"):
            raise ValueError("generation seal mismatch")
        failures = {r["id"] for r in base.read(DEST/"test.json")["records"] if "failure" in r}
    else:
        failures = set()
    blocks,stats,details = {},{},{}
    for arm in (*ARMS,"abc") if view=="raw" else ARMS:
        scored = []
        for rid,r in meta.items():
            if view.startswith("without") and r["family"] in ("gap_bias","mixed"):
                continue
            failed = rid in failures
            calls = [] if failed else pred["rows"][rid][arm]
            ev,fp = base.score(r["truth"],calls)
            for e,label in zip(ev,r["truth"],strict=True):
                if e["code"]==6:
                    e["pmu"] = label["pmu"]
            scored.append(dict(id=rid,block=r["block"],family=r["family"],failed=failed,events=ev,extra=fp))
        stats[arm] = summarize(scored)
        blocks[arm] = [sum(e["exact"] for r in scored if r["block"]==b for e in r["events"])
                       for b in sorted({r["block"] for r in scored})]
        if view=="raw":
            stats[arm]["extra_per_min"] = stats[arm]["extra"]/(161379/1800)
            details[arm] = scored[0]["events"]
    output = dict(seal=base.digest(path),metrics=stats,blocks=blocks)
    if view=="test":
        output["paired"] = compare(blocks)
    if details:
        output["events"] = details
    return output


def main():
    check()
    doc = {view:grade(view) for view in VIEWS}
    if RESULT.exists():
        if base.read(RESULT)!=doc:
            raise ValueError("grade changed")
    else:
        base.write(RESULT,doc)
    for view,table in doc.items():
        for arm,r in table["metrics"].items():
            print(view,arm,*[r[k] for k in ("scheduled","usable","matched","correct_class","exact","extra")])


if __name__=="__main__":
    main()
