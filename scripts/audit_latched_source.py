"""Retrospective, conditional audit of mixed-alarm source latching.

This diagnostic reuses the previous sealed alarms and the existing 86-event
panel. It changes only the asset field of already-published mixed alarms; it
does not alter the family, publication time, onset estimate, or PMU identity.
Labels are used only after source candidates have been produced, for scoring.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys

import joblib
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cli.asset_fit import WORK
from models.asset_evidence import AssetEvidence
from models.rival_evidence import PMUS
from reproducibility import bootstrap


PANEL = WORK / "combined/seven/cal"
PRIOR = WORK / "replay/passes/prior"
OUTPUT = ROOT / "reproducibility/asset_decision/latched_source_audit.json"


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def latest_falling_edge(raw: np.ndarray, pub: int, pmu: str | None = None):
    """Return the latest observed 1->0 availability edge in a 45-report prefix."""
    first = max(1, int(pub) - 44)
    last = min(int(pub), len(raw) - 1)
    if last < first:
        return None
    if pmu is None:
        indices = np.arange(len(PMUS), dtype=int)
    else:
        try:
            indices = np.asarray([list(PMUS).index(int(str(pmu).removeprefix("PMU")))])
        except ValueError:
            return None
    # The raw tensor is terminal-axis ordered by PMUS; values in PMUS are bus
    # numbers, not positions on that axis.
    available = np.asarray(raw[:last+1, :, 4] > .5)
    edges = available[first-1:last, :] & ~available[first:last+1, :]
    local_rows, local_cols = np.nonzero(edges[:, indices])
    if not len(local_rows):
        return None
    latest_t = first + int(local_rows.max())
    col = int(indices[local_cols[np.flatnonzero(local_rows == local_rows.max())[0]]])
    return dict(report=latest_t, pmu=f"PMU{int(PMUS[col])}")


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def jsonable(x):
    if isinstance(x, dict):
        return {str(k): jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [jsonable(v) for v in x]
    if isinstance(x, np.ndarray):
        return jsonable(x.tolist())
    if isinstance(x, np.generic):
        return x.item()
    return x


def exact(event, alarm):
    if alarm is None:
        return False
    return (int(alarm.get("code", -1)) == 6
            and str(alarm.get("source", "")) == str(event.get("source", ""))
            and str(alarm.get("pmu", "")) == str(event.get("pmu", "")))


def main():
    bootstrap.activate()
    from bayes_v3.release import _event_match

    records = np.load(PANEL / "pmu.npy", mmap_mode="r", allow_pickle=False)
    design_path = PANEL / "design.json"
    design = read_json(design_path)
    if records.ndim != 4 or records.shape[1:] != (720, 8, 5) or len(records) != len(design):
        raise ValueError("Unexpected held panel dimensions")
    # Validate that this diagnostic consumes exactly the prior sealed predictions.
    report = read_json(WORK / "replay/report.json")
    manifest = read_json(WORK / "replay/manifest.json")
    label_seal = read_json(WORK / "replay/label_seal.json")
    seal_path = PRIOR / "prediction_seal.json"
    seal = read_json(seal_path)
    if not report.get("all_prediction_seals_validated_before_truth"):
        raise ValueError("Prior prediction seals were not confirmed before labels")
    if sha(seal_path) != label_seal["prediction_seals"]["prior"]:
        raise ValueError("Prior prediction seal differs from the label seal")
    if sha(design_path) != label_seal["design_sha256"]:
        raise ValueError("Diagnostic panel design differs from the sealed design")
    if sha(PANEL / "pmu.npy") != manifest["pmu_sha256"]:
        raise ValueError("Diagnostic panel measurements differ from the replay manifest")
    if sha(model_path := WORK / "fit/rival.joblib") != manifest["assets_sha256"]["weights_sha256"]["proposed_rival"]["output/asset_decision/fit/rival.joblib"]:
        raise ValueError("Diagnostic source model differs from the replay manifest")
    prior_rows = []
    for i in range(len(design)):
        name = f"{i:04d}.json"
        path = PRIOR / name
        if seal["rows_sha256"].get(name) != sha(path):
            raise ValueError(f"Prior sealed prediction changed: {name}")
        row = read_json(path)
        if row.get("status") != "complete" or int(row.get("record", -1)) != i:
            raise ValueError(f"Incomplete or mismatched prior row: {name}")
        prior_rows.append(row)

    model_path = WORK / "fit/rival.joblib"
    model = joblib.load(model_path)
    evidence = AssetEvidence(model)
    revised_rows, changes = [], []
    edge_counts = dict(published_mixed_alarms=0, observed_edge_found=0,
                       source_alternative_found=0, source_changed=0,
                       no_edge=0, no_alternative=0)
    for idx, (raw, prev_row) in enumerate(zip(records, prior_rows, strict=True)):
        revised = []
        for alarm_number, old in enumerate(prev_row.get("alarms", [])):
            alarm = dict(old)
            if int(alarm.get("code", -1)) != 6:
                revised.append(alarm)
                continue
            edge_counts["published_mixed_alarms"] += 1
            pub = int(old["published"])
            pmu = str(old.get("pmu", ""))
            edge = latest_falling_edge(raw[:pub+1], pub, pmu=pmu)
            selected = None
            alternatives = ()
            if edge is not None:
                edge_counts["observed_edge_found"] += 1
                prefix = np.asarray(raw[:pub+1])
                _, alternatives = evidence._accumulate_torque(
                    prefix, pub, base_onset=int(edge["report"]),
                    loss_onset=int(edge["report"]))
                if alternatives:
                    edge_counts["source_alternative_found"] += 1
                    selected = alternatives[0]["site"]
                else:
                    edge_counts["no_alternative"] += 1
            else:
                edge_counts["no_edge"] += 1
            # Only the asset source is eligible to change; family, timing and PMU stay latched.
            if selected is not None:
                alarm["source"] = str(selected)
                if alarm["source"] != str(old.get("source", "")):
                    edge_counts["source_changed"] += 1
            changes.append(dict(record=idx, alarm_index=alarm_number,
                published=pub, source_before=str(old.get("source", "")),
                source_after=str(alarm.get("source", "")), pmu=pmu,
                edge=edge, alternatives=alternatives,
                changed=alarm.get("source") != old.get("source")))
            revised.append(alarm)
        revised_rows.append(revised)

    # Source-only differences must preserve all event matching and false alarms.
    old_exact = new_exact = improved = harmed = retained_exact = retained_wrong = 0
    false_mixed = false_any = 0
    event_details = []
    for i, (row, old_row, new_row) in enumerate(zip(design, prior_rows, revised_rows, strict=True)):
        pairs_old, extras_old = _event_match(row["truth"], old_row.get("alarms", []), 30., 1.5)
        pairs_new, extras_new = _event_match(row["truth"], new_row, 30., 1.5)
        if [(e.get("code"), a.get("published") if a else None) for e, a in pairs_old] != [
                (e.get("code"), a.get("published") if a else None) for e, a in pairs_new]:
            raise AssertionError("Source-only update changed family/time event matching")
        if extras_old != extras_new:
            raise AssertionError("Source-only update changed false alarm matching")
        false_any += len(extras_old)
        false_mixed += sum(int(a.get("code", -1)) == 6 for j, a in enumerate(old_row.get("alarms", []))
                           if j in extras_old)
        for event, before in pairs_old:
            if int(event.get("code", -1)) != 6 or before is None:
                continue
            after = new_row[old_row["alarms"].index(before)]
            b, a = exact(event, before), exact(event, after)
            old_exact += int(b); new_exact += int(a)
            improved += int(not b and a); harmed += int(b and not a)
            retained_exact += int(b and a); retained_wrong += int(not b and not a)
            event_details.append(dict(record=i, block=row.get("global_block_index", row.get("block")),
                event_source=event.get("source"),
                event_pmu=event.get("pmu"), published=before.get("published"),
                source_before=before.get("source"), source_after=after.get("source"),
                exact_before=b, exact_after=a))

    # At +33/+39, inspect all ten mixed truths as diagnostics only. Neither edge
    # detection nor the latched candidate call below receives event labels.
    offset_rows = {33: [], 39: []}
    for i, (raw_full, row) in enumerate(zip(records, design, strict=True)):
        for event in row["truth"]:
            if int(event["code"]) != 6:
                continue
            for offset in (33, 39):
                target = int(event["onset"]) + offset
                # Use the same publication grid as the causal control and the
                # latest publication at or before the requested report offset.
                pub = 75 + ((target - 75) // 3) * 3
                if pub < 75:
                    continue
                prefix = np.asarray(raw_full[:pub+1])
                observed_edge = latest_falling_edge(prefix, pub, pmu=None)
                # Current diagnostic uses the unchanged evidence output at this pub.
                _, _, _, current = evidence.evaluate(prefix, np.asarray([pub]))
                current_sources = current["ranked"][0, 6] or ()
                current_site = str(current["sites"][0, 6])
                current_pmu = str(current["pmus"][0, 6])
                latched = ()
                if observed_edge is not None:
                    _, latched = evidence._accumulate_torque(prefix, pub,
                        base_onset=int(observed_edge["report"]),
                        loss_onset=int(observed_edge["report"]))
                truth_source = str(event["source"])
                truth_pmu = str(event["pmu"])
                offset_rows[offset].append(dict(record=i,
                    block=row.get("global_block_index", row.get("block")), target_report=target, report=pub,
                    observed_edge=observed_edge,
                    current_correct_source_available=any(x["site"] == truth_source for x in current_sources),
                    current_top_source=current_site,
                    current_top_source_correct=(current_site == truth_source),
                    current_exact_pair=(current_site == truth_source and current_pmu == truth_pmu),
                    latched_correct_source_available=any(x["site"] == truth_source for x in latched),
                    latched_top_source=latched[0]["site"] if latched else "",
                    latched_top_source_correct=bool(latched and latched[0]["site"] == truth_source),
                    latched_exact_pair=bool(latched and latched[0]["site"] == truth_source
                                            and observed_edge is not None
                                            and observed_edge["pmu"] == truth_pmu)))

    summary_offsets = {}
    for offset, rows in offset_rows.items():
        summary_offsets[str(offset)] = dict(events=len(rows),
            observed_edge_found=sum(r["observed_edge"] is not None for r in rows),
            current_correct_source_available=sum(r["current_correct_source_available"] for r in rows),
            latched_correct_source_available=sum(r["latched_correct_source_available"] for r in rows),
            current_top_source_correct=sum(r["current_top_source_correct"] for r in rows),
            latched_top_source_correct=sum(r["latched_top_source_correct"] for r in rows),
            current_exact_pair=sum(r["current_exact_pair"] for r in rows),
            latched_exact_pair=sum(r["latched_exact_pair"] for r in rows),
            rows=rows)

    result = dict(scope="Retrospective conditional source-only diagnostic on previous sealed held rows; no retuning, no cohort change, and no elapsed validation.",
        panel=dict(path=str(PANEL.relative_to(ROOT)), records=len(design),
            events=sum(len(r["truth"]) for r in design),
            mixed_truths=sum(int(e["code"]) == 6 for r in design for e in r["truth"])),
        seals=dict(prior_prediction_seal_sha256=sha(seal_path),
            design_sha256=sha(design_path), prior_row_count=len(prior_rows),
            all_prior_rows_verified=True),
        published_mixed_alarms=edge_counts,
        exact_mixed=dict(before=old_exact, after=new_exact, improved=improved,
            harmed=harmed, retained_exact=retained_exact, retained_wrong=retained_wrong,
            unmatched_false_mixed_alarms=false_mixed,
            matched_wrong_asset_before=(retained_wrong+improved),
            matched_wrong_asset_after=(retained_wrong+harmed),
            unmatched_false_alarms_total=false_any),
        changes=changes, matched_event_details=event_details,
        offset_diagnostics=summary_offsets,
        limitations=["Source replacement is conditional on the already published family, PMU, and publication time.",
            "The held truth labels are used only for scoring and the +33/+39 diagnostic summaries.",
            "This is retrospective and uses the frozen panel; it is not a new elapsed-time validation or calibrated policy."])
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(jsonable(result), indent=2, allow_nan=False)+"\n", encoding="utf-8")
    print(json.dumps({"mixed_alarm_sources": edge_counts,
        "exact_mixed": result["exact_mixed"], "offsets": {k:{kk:vv for kk,vv in v.items() if kk != "rows"}
            for k,v in summary_offsets.items()}}, indent=2))


if __name__ == "__main__":
    main()
