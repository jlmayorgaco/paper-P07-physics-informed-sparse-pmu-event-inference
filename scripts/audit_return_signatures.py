"""Explain the three historical switch-pair replay extras from sealed prefixes.

Only the already-opened ``output/switch_pair/held`` panel and its sealed
``output/switch_pair/replay`` ledgers are read. This script is a retrospective
diagnostic; it does not modify, retrain, or validate a reader.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import sys

import joblib
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from models.rival_evidence import CHANNEL_SCALE, FEATURES, PMUS
from models.rival_reader import FIRST, CADENCE

REPLAY = ROOT / "output/switch_pair/replay"
PANEL = ROOT / "output/switch_pair/held"
OUTPUT = ROOT / "reproducibility/recovery_return/historical_edges.json"
TARGETS = {
    "2:LINE7-8:": dict(record=14, route="load_return"),
    "7:PMU39:PMU39": dict(record=30, route="fault_clearance"),
    "2:LINE26-28:": dict(record=41, route="sensor_bias_return"),
}
ANGLE_PERIODS = {1: 2*np.pi, 3: 360.}
EDGE_SCALE = np.array([.001, .001, 4., 5.])


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024*1024), b""):
            h.update(block)
    return h.hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def jsonable(value):
    if isinstance(value, dict):
        return {str(k): jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(v) for v in value]
    if isinstance(value, np.ndarray):
        return jsonable(value.tolist())
    if isinstance(value, np.generic):
        return jsonable(value.item())
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def wrapped_difference(a, b):
    d = np.asarray(a, dtype=float) - np.asarray(b, dtype=float)
    for col, period in ANGLE_PERIODS.items():
        d[..., col] = (d[..., col] + period/2) % period - period/2
    return d


def edge_jump(raw, report):
    """Three-report post-minus-pre jump centered on `report` from its prefix."""
    report = int(report)
    if report < 3 or report + 3 > len(raw):
        return None
    before = np.asarray(raw[report-3:report, :, :4], dtype=float).mean(axis=0)
    after = np.asarray(raw[report:report+3, :, :4], dtype=float).mean(axis=0)
    return wrapped_difference(after, before)


def edge_summary(raw, report):
    jump = edge_jump(raw, report)
    if jump is None:
        return None
    z = jump / EDGE_SCALE[None, :]
    norms = np.linalg.norm(z, axis=1)
    order = np.argsort(-norms)
    return dict(report=int(report), top_terminals=[dict(pmu=f"PMU{int(PMUS[i])}",
        standardized_norm=float(norms[i]),
        jump_physical=[float(v) for v in jump[i]],
        channels=["log_voltage_magnitude", "voltage_angle_rad", "current_magnitude_A", "current_angle_deg"])
        for i in order[:4]],
        largest_absolute_channel_by_terminal=[dict(pmu=f"PMU{int(PMUS[i])}",
            channel=int(np.argmax(np.abs(z[i]))),
            standardized_value=float(z[i,np.argmax(np.abs(z[i]))])) for i in order[:4]])


def alarm_key(alarm):
    return f"{int(alarm.get('code',-1))}:{alarm.get('source','')}:{alarm.get('pmu','')}"


def verify_seals():
    comparison = read_json(REPLAY / "comparison.json")
    manifest = read_json(REPLAY / "manifest.json")
    freeze_path = ROOT / manifest["freeze_path"]
    freeze = read_json(freeze_path)
    label_seal = read_json(REPLAY / "label_seal.json")
    panel_receipt_path = ROOT / "reproducibility/switch_pair/panel_receipt.json"
    panel_receipt = read_json(panel_receipt_path)
    if not comparison.get("all_predictions_sealed_before_truth"):
        raise ValueError("Replay did not seal both predictions before labels")
    if sha(freeze_path) != manifest["freeze_sha256"]:
        raise ValueError("The replay's frozen-source manifest changed")
    if sha(panel_receipt_path) != manifest["panel_receipt"]["sha256"]:
        raise ValueError("Panel receipt no longer matches the replay manifest")
    if sha(PANEL/"pmu.npy") != manifest["panel_receipt"]["pmu_sha256"]:
        raise ValueError("Historical PMU panel differs from the replay input seal")
    if sha(PANEL/"design.json") != manifest["panel_receipt"]["design_sha256"]:
        raise ValueError("Historical design differs from the replay input seal")
    model_path = ROOT / "output/rival_study/weights/rival/rival.joblib"
    if freeze["files"].get("output/rival_study/weights/rival/rival.joblib") != sha(model_path):
        raise ValueError("Prior fitted reader differs from the historical replay freeze")
    if not label_seal.get("opened_after_both_prediction_seals"):
        raise ValueError("Truth was not recorded as opening after both prediction seals")
    row_sets = {}
    for method in ("prior", "candidate"):
        folder = REPLAY / "passes" / method
        seal_path = folder / "prediction_seal.json"
        seal = read_json(seal_path)
        if sha(seal_path) != label_seal["prediction_seals"][method]:
            raise ValueError(f"Prediction seal changed: {method}")
        if seal["pmu_sha256"] != manifest["panel_receipt"]["pmu_sha256"]:
            raise ValueError(f"Replay rows used a different PMU input: {method}")
        rows = {}
        for name, digest in seal["rows_sha256"].items():
            path = folder/name
            if sha(path) != digest:
                raise ValueError(f"Sealed replay row changed: {method}/{name}")
            rows[name] = read_json(path)
        row_sets[method] = rows
    if row_sets["prior"].keys() != row_sets["candidate"].keys():
        raise ValueError("Prior and candidate replay rows are incomplete or mismatched")
    return dict(panel_receipt_sha256=sha(panel_receipt_path),
        pmu_sha256=manifest["panel_receipt"]["pmu_sha256"],
        design_sha256=manifest["panel_receipt"]["design_sha256"],
        prior_prediction_seal_sha256=label_seal["prediction_seals"]["prior"],
        candidate_prediction_seal_sha256=label_seal["prediction_seals"]["candidate"],
        verified_rows=len(row_sets["prior"]),
        replay_freeze_sha256=sha(freeze_path), prior_model_sha256=sha(model_path)), row_sets


def score_history(reader, raw, alarm_report, labels):
    pubs = np.arange(FIRST, alarm_report+1, CADENCE, dtype=int)
    pubs, logits = reader.tuning_scores(raw[:alarm_report+1], mode="hybrid")
    wanted = [alarm_report-12, alarm_report-9, alarm_report-6, alarm_report-3, alarm_report]
    rows = []
    for report in wanted:
        if report not in pubs:
            continue
        j = int(np.searchsorted(pubs, report))
        f, sites, onsets = reader.evidence.evaluate(raw[:report+1], np.asarray([report]))
        rows.append(dict(report=report,
            hybrid_class_scores={str(c):float(logits[j,c]) for c in range(1,8)},
            profile_features={str(c):dict(zip(FEATURES, map(float, f[0,c]), strict=True)) for c in (1,2,4,7)},
            profile_sites={str(c):str(sites[0,c]) for c in (1,2,4,7)},
            profile_onsets={str(c):int(onsets[0,c]) for c in (1,2,4,7)}))
    return rows


def main():
    seals, row_sets = verify_seals()
    records = np.load(PANEL/"pmu.npy", mmap_mode="r", allow_pickle=False)
    design = read_json(PANEL/"design.json")
    reader = joblib.load(ROOT/"output/rival_study/weights/rival/rival.joblib")
    report = read_json(REPLAY/"comparison.json")
    routes = report["paired_comparison"]["false_alarm_routes"]
    if routes["prior"] != routes["candidate"]:
        raise ValueError("This audit expects the same three false-alarm routes in both stored passes")
    for key in TARGETS:
        if routes["prior"].get(key) != 1:
            raise ValueError(f"Expected exactly one historical extra on route {key}")

    diagnostics = []
    for key, spec in TARGETS.items():
        idx = spec["record"]
        raw = np.asarray(records[idx])
        labels = design[idx]["truth"]
        matched_events = [e for e in labels if int(e["code"]) in (1,2,4,7)]
        prior = row_sets["prior"][f"{idx:04d}.json"]
        candidate = row_sets["candidate"][f"{idx:04d}.json"]
        alarms = [a for a in prior["alarms"] if alarm_key(a) == key]
        if len(alarms) != 1:
            raise ValueError(f"Expected one prior extra in held row {idx}; found {len(alarms)}")
        alarm = alarms[0]
        candidate_alarm = next((a for a in candidate["alarms"] if alarm_key(a) == key), None)
        pub, onset = int(alarm["published"]), int(alarm["onset_est"])
        if pub != int(alarm["detected"]):
            raise ValueError("Unexpected startup/publication timing convention")
        relevant = sorted(matched_events, key=lambda e: (abs(int(e["end"])-onset), int(e["onset"])))
        closest = relevant[0] if relevant else None
        event_edges = []
        for event in matched_events:
            if int(event["onset"]) <= pub:
                event_edges.extend([dict(kind="event_onset", report=int(event["onset"]), event=event),
                                    dict(kind="event_return", report=int(event["end"]), event=event)])
        edge_reports = {onset, pub}
        for edge in event_edges:
            if int(edge["report"]) <= pub:
                edge_reports.add(int(edge["report"]))
        physical_edges = [edge_summary(raw[:pub+1], t) for t in sorted(edge_reports)]
        causal = score_history(reader, raw, pub, labels)
        active_state_at_pub = [dict(code=int(e["code"]), source=e.get("source"),
            pmu=e.get("pmu"), onset=int(e["onset"]), end=int(e["end"]),
            active_at_publication=bool(int(e["onset"]) <= pub < int(e["end"])),
            reports_since_return=pub-int(e["end"])) for e in labels]
        diagnostics.append(dict(route=spec["route"], record=idx,
            arm=design[idx].get("arm"), block=design[idx].get("global_block_index", design[idx].get("block")),
            truth_event_context=labels,
            prior_alarm=alarm, candidate_alarm=candidate_alarm,
            previous_event_closest_to_false_onset=closest,
            causal_fact_at_publication="All raw features and scores below use only reports <= the stored publication.",
            event_states_at_publication=active_state_at_pub,
            causal_scores=causal, physical_edge_summaries=physical_edges,
            inferred_relation=dict(
                closest_event_return_delta_reports=(None if closest is None else onset-int(closest["end"])),
                last_related_return_delta_reports=(None if closest is None else pub-int(closest["end"])),
                note="Truth is used only here for retrospective relation annotation, not for the edge vectors or family scores.")))

    out = dict(scope="Historical audit of the three sealed extras in the already-opened switch_pair panel; no new held data or reader changes.",
        sealed_inputs=seals,
        replay_false_alarm_routes=routes,
        diagnostics=diagnostics,
        prior_score_source=dict(path="output/rival_study/weights/rival/rival.joblib",
            sha256=seals["prior_model_sha256"],
            method="frozen prior fit evaluated at causal historical prefixes; no refitting"),
        synthesis=[
            "The LINE7-8 extra is temporally tied to the end of the BUS7 load increment; its false onset estimate is at the load return edge, while publication follows later during settling.",
            "The PMU39 extra begins one report after the BUS39 fault clears, consistent with a local clearance transient being interpreted as an integrity change.",
            "The LINE26-28 extra begins one report after the PMU29 integrity overlay ends; PMU29 is the directly affected terminal for that line, so its restored measurements can resemble a branch-current transition."],
        limitations=["This is a retrospective cause diagnosis from one historical panel, not a calibrated return rule.",
            "Physical edge summaries include only voltage log magnitude, voltage angle, and current magnitude for the existing switch template axis; the diagnostic also reports current angle in degrees.",
            "The family scores are the prior reader's stored fitted model evaluated on causal prefixes, not new fits or predictions from a modified model."])
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(jsonable(out), indent=2, allow_nan=False)+"\n", encoding="utf-8")
    print(json.dumps(dict(sealed_rows=seals["verified_rows"], extras=len(diagnostics),
        relations=[dict(route=d["route"], record=d["record"],
                        closest_return_delta=d["inferred_relation"]["closest_event_return_delta_reports"],
                        detected=d["prior_alarm"]["published"],
                        source=d["prior_alarm"]["source"])
                   for d in diagnostics], output=str(OUTPUT.relative_to(ROOT)),
        false_routes=routes), indent=2))


if __name__ == "__main__":
    main()
