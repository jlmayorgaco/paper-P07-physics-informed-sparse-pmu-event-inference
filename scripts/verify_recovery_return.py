"""Independent held-event recount with route, site, and prefix provenance."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli.rival_study import sha, save
from scripts.recount_asset_decisions import recount
from scripts.verify_switch_pair import false_positive_sites


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def route_extras(condition, prediction, record, pmu):
    """Return unmatched alarms by route and causal observation-prefix digest."""
    alarms = prediction.get("alarms", [])
    unused = set(range(len(alarms)))
    for event in sorted(condition.get("truth", []), key=lambda e: (e["onset"], e["code"])):
        onset = int(event["onset"])
        eligible = []
        for j in unused:
            alarm = alarms[j]
            detected, published = alarm.get("detected"), alarm.get("publish_call_end_seconds")
            if detected is None or published is None:
                continue
            detected, published = int(detected), float(published)
            if onset <= detected <= onset+45 and detected/30. <= published <= onset/30.+1.5:
                eligible.append((detected, published, j))
        if eligible:
            unused.remove(min(eligible)[2])
    result = []
    for j in sorted(unused):
        alarm = alarms[j]
        prefix = int(alarm.get("observed_at_prefix", alarm.get("detected", 0)))
        digest = hashlib.sha256(np.asarray(pmu[record, :prefix+1]).tobytes()).hexdigest()
        result.append({"record": record, "alarm_index": j,
            "code": alarm.get("code"), "site": alarm.get("source", alarm.get("site")),
            "pmu": alarm.get("pmu"), "route": alarm.get("route"),
            "detected_report": alarm.get("detected"), "published_report": alarm.get("published"),
            "observed_at_prefix": prefix, "prefix_sha256": digest,
            "quiet_stream": not bool(condition.get("truth", [])), "alarm": alarm})
    return result


def route_differences(prior, candidate):
    """Pair unmatched route alarms as multisets, retaining causal prefix keys."""
    def key(x):
        return (x.get("code"), str(x.get("site")), str(x.get("pmu")),
                x.get("detected_report"), x.get("prefix_sha256"))
    p = Counter(key(x) for x in prior)
    c = Counter(key(x) for x in candidate)
    gains, losses = [], []
    for item, count in (c-p).items():
        gains.extend([item] * count)
    for item, count in (p-c).items():
        losses.extend([item] * count)
    return {"prior_extras": len(prior), "candidate_extras": len(candidate),
        "gained_false_routes": len(gains), "lost_false_routes": len(losses),
        "gain_routes": [{"code": x[0], "site": x[1], "pmu": x[2],
                          "detected_report": x[3], "prefix_sha256": x[4]} for x in gains],
        "loss_routes": [{"code": x[0], "site": x[1], "pmu": x[2],
                          "detected_report": x[3], "prefix_sha256": x[4]} for x in losses]}


def event_summaries(paired):
    def summarize(group):
        result = {"events": len(group), "metrics": {}}
        for metric in ("detected", "family", "exact"):
            before_key, after_key = {"detected": ("prior_detected", "candidate_detected"),
                "family": ("prior_family", "candidate_family"),
                "exact": ("prior_exact", "candidate_exact")}[metric]
            gains = [x for x in group if x[after_key] and not x[before_key]]
            losses = [x for x in group if x[before_key] and not x[after_key]]
            result["metrics"][metric] = {"prior": sum(bool(x[before_key]) for x in group),
                "candidate": sum(bool(x[after_key]) for x in group), "gain_count": len(gains),
                "loss_count": len(losses),
                "gains": [{k: x[k] for k in ("record", "event_index", "class", "site", "onset", "prefix_sha256")}
                          for x in gains],
                "losses": [{k: x[k] for k in ("record", "event_index", "class", "site", "onset", "prefix_sha256")}
                           for x in losses]}
        return result
    by_class, by_site, by_prefix, by_block, by_stratum = defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list)
    for item in paired:
        by_class[str(item["class"])].append(item)
        by_site[str(item["site"])].append(item)
        by_prefix[item["prefix_sha256"]].append(item)
        by_block[str(item["block"])].append(item)
        by_stratum[str(item["stratum"])].append(item)
    return {"all": summarize(paired), "by_class": {k: summarize(v) for k, v in by_class.items()},
        "by_site": {k: summarize(v) for k, v in by_site.items()},
        "by_observation_prefix": {k: summarize(v) for k, v in by_prefix.items()},
        "by_block": {k: summarize(v) for k, v in by_block.items()},
        "by_stratum": {k: summarize(v) for k, v in by_stratum.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    work = ROOT / "output/recovery_return"
    evidence = ROOT / "reproducibility/recovery_return"
    run = work / "replay"
    manifest, label_seal = read(run / "manifest.json"), read(run / "label_seal.json")
    assert label_seal["opened_after_both_prediction_seals"] and not manifest["diagnostic_subset"]
    assert sha(work / "fit/freeze.json") == manifest["freeze_sha256"]
    assert sha(work / "held/design.json") == label_seal["design_sha256"]
    receipt = read(evidence / "panel_receipt.json")
    assert sha(work / "held/pmu.npy") == receipt["pmu_sha256"]
    assert sha(work / "held/design.json") == receipt["design_sha256"]
    for path, digest in read(work / "fit/freeze.json")["files"].items():
        assert sha(ROOT / path) == digest, path
    design = read(work / "held/design.json")
    design = [dict(row, block=int(row.get("global_block_index", row.get("block", -1)))) for row in design]
    pmu = np.load(work / "held/pmu.npy", mmap_mode="r", allow_pickle=False)
    official = read(evidence / "comparison.json")
    summaries, deliveries, all_extras = {}, {}, {}
    for method in ("prior", "candidate"):
        folder = run / "passes" / method
        assert sha(folder / "prediction_seal.json") == label_seal["prediction_seals"][method]
        seal = read(folder / "prediction_seal.json")
        assert len(seal["rows_sha256"]) == len(design)
        rows = []
        for i, condition in enumerate(design):
            path = folder / f"{i:04d}.json"
            assert sha(path) == seal["rows_sha256"][path.name]
            item = read(path)
            assert item["record"] == i and item["method"] == method
            if item["status"] == "complete":
                assert len(item["calls"]) == 720
            for j, call in enumerate(item.get("calls", [])):
                assert call["report_index"] == j and call["prefix_reports"] == j+1
                assert call["call_end_seconds"] >= call["call_start_seconds"] >= j/30.-1e-8
            for alarm in item.get("alarms", []):
                assert alarm["detected"] <= alarm["observed_at_prefix"]
                assert alarm["publish_call_end_seconds"] == item["calls"][alarm["observed_at_prefix"]]["call_end_seconds"]
            rows.append((condition, item))
        counts, _ = recount(rows)
        expected = official["paired_comparison"]["summaries"][method]
        for key, target in (("events", "events"), ("detected", "detected"),
                ("family", "family_correct"), ("joint", "exact_source"),
                ("extras", "extras"), ("quiet_extras", "quiet_extras")):
            assert counts["counts"][key] == expected[target]
        counts["failed_records"] = sum(row["status"] != "complete" for _, row in rows)
        counts["false_positive_sites"] = false_positive_sites(rows)
        summaries[method] = counts
        deliveries[method] = counts["deliveries"]
        all_extras[method] = [route for i, (condition, pred) in enumerate(rows)
                              for route in route_extras(condition, pred, i, pmu)]
    paired_events = []
    positions = Counter()
    for prior, candidate in zip(deliveries["prior"], deliveries["candidate"], strict=True):
        record = prior["record"]
        assert all(prior[k] == candidate[k] for k in ("record", "onset", "code", "source", "pmu"))
        event_index = positions[record]
        positions[record] += 1
        condition = design[record]
        event = sorted(condition["truth"], key=lambda x: (x["onset"], x["code"]))[event_index]
        assert event["onset"] == prior["onset"] and event["code"] == prior["code"]
        prefix_end = min(len(pmu[record]), int(event["onset"]) + 46)
        prefix_digest = hashlib.sha256(pmu[record, :prefix_end].tobytes()).hexdigest()
        p_detected = prior["delivered_code"] is not None
        c_detected = candidate["delivered_code"] is not None
        paired_events.append({"record": record, "event_index": event_index,
            "block": condition["block"], "stratum": condition.get("stratum", condition.get("arm", "unspecified")),
            "class": event["code"], "site": event["source"], "pmu": event.get("pmu"),
            "onset": event["onset"], "prefix_sha256": prefix_digest,
            "prior_detected": p_detected, "candidate_detected": c_detected,
            "prior_family": prior["delivered_code"] == event["code"],
            "candidate_family": candidate["delivered_code"] == event["code"],
            "prior_exact": prior["exact"], "candidate_exact": candidate["exact"],
            "prior_alarm_route": {k: prior.get("delivered_"+k) for k in ("code", "source", "pmu")},
            "candidate_alarm_route": {k: candidate.get("delivered_"+k) for k in ("code", "source", "pmu")}})
    extras = route_differences(all_extras["prior"], all_extras["candidate"])
    result = {"scope": "Held development validation; independently recounted after seals",
        "episode_definitions": {"detected": "assigned alarm in onset..onset+45 and publication <= onset+1.5s, regardless of alarm code",
            "family": "assigned alarm code equals truth code",
            "exact": "correct family and source; class 6 also requires the correct PMU"},
        "methods": summaries, "paired_events": event_summaries(paired_events),
        "paired_event_rows": paired_events, "false_route_differences": extras,
        "freeze_sha256": sha(work / "fit/freeze.json"),
        "label_seal_sha256": sha(run / "label_seal.json"),
        "official_comparison_sha256": sha(evidence / "comparison.json")}
    evidence.mkdir(parents=True, exist_ok=True)
    recount_path = evidence / "independent_recount.json"
    if recount_path.exists():
        if read(recount_path) != result:
            raise RuntimeError("existing independent_recount.json differs from the verified recount")
    else:
        save(recount_path, result)
    print(json.dumps({"event_outcomes": result["paired_events"]["all"],
        "false_routes": {k: extras[k] for k in ("prior_extras", "candidate_extras", "gained_false_routes", "lost_false_routes")},
        "failures": {k: v["failed_records"] for k, v in summaries.items()}}, sort_keys=True))


if __name__ == "__main__":
    main()
