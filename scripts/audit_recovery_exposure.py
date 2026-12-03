from __future__ import annotations

import hashlib
import json
import math
import random
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from statistics import NormalDist

ROOT = Path(__file__).resolve().parents[1]
STUDIES = {
    "andes7": {
        "zip": ROOT / "reproducibility/andes7/clocked-alarms.zip",
        "results": ROOT / "reproducibility/andes7/results.json",
        "arms": ["physics", "trees", "cnnf"],
        "published_extras": {"physics": 100, "trees": 11, "cnnf": 10},
        "reference_contrasts": {"physics_minus_trees": -89, "physics_minus_cnnf": -90},
        "seed": 380523,
    },
    "torque_recovery": {
        "zip": ROOT / "reproducibility/torque_recovery/clocked-alarms.zip",
        "results": ROOT / "reproducibility/torque_recovery/results.json",
        "arms": ["current", "candidate"],
        "published_extras": {"current": 63, "candidate": 34},
        "reference_contrasts": {"candidate_minus_current": -29},
        "seed": 380524,
    },
}
HZ = 30
BOOTSTRAP_REPLICATES = 12000
BLOCK_COUNT_EXPECTED = 30


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def qlinear(values: list[float], p: float) -> float:
    values = sorted(values)
    if not values:
        raise ValueError("empty quantile sample")
    x = (len(values) - 1) * p
    lo, hi = math.floor(x), math.ceil(x)
    if lo == hi:
        return float(values[lo])
    return float(values[lo] + (x - lo) * (values[hi] - values[lo]))


def bca_interval(block_values: list[float], seed: int) -> dict:
    """Paired-block BCa interval for the sum; explicitly fail on degeneracy."""
    n = len(block_values)
    point = sum(block_values)
    result = {"point_estimate_total": point, "n_paired_blocks": n,
              "bootstrap_replicates_requested": BOOTSTRAP_REPLICATES}
    if n < 3:
        return {**result, "status": "failed", "failure": "fewer than 3 paired blocks"}
    jack = [point - x for x in block_values]
    jm = sum(jack) / n
    deviations = [jm - x for x in jack]
    denom = 6.0 * (sum(x * x for x in deviations) ** 1.5)
    if denom == 0 or not math.isfinite(denom):
        return {**result, "status": "failed", "failure": "degenerate jackknife acceleration"}
    accel = sum(x ** 3 for x in deviations) / denom
    rng = random.Random(seed)
    boots = [sum(block_values[rng.randrange(n)] for _ in range(n))
             for _ in range(BOOTSTRAP_REPLICATES)]
    less = sum(x < point for x in boots)
    equal = sum(x == point for x in boots)
    z0p = (less + 0.5 * equal) / len(boots)
    eps = 1.0 / (2 * len(boots))
    z0 = NormalDist().inv_cdf(min(1 - eps, max(eps, z0p)))
    adjusted = []
    for alpha in (0.025, 0.975):
        za = NormalDist().inv_cdf(alpha)
        divisor = 1.0 - accel * (z0 + za)
        if divisor == 0:
            return {**result, "status": "failed", "failure": "singular BCa probability adjustment"}
        p = NormalDist().cdf(z0 + (z0 + za) / divisor)
        if not math.isfinite(p) or p <= 0 or p >= 1:
            return {**result, "status": "failed", "failure": "BCa adjusted probability outside (0,1)"}
        adjusted.append(p)
    return {**result, "status": "ok", "ci95_bca_total": [qlinear(boots, p) for p in adjusted],
            "acceleration": accel, "bias_correction_z0": z0,
            "adjusted_tail_probabilities": adjusted,
            "interpretation": "Descriptive paired-block BCa interval; n=30 does not guarantee nominal coverage."}


def exact_sign_flip(block_differences: list[int]) -> dict:
    """Two-sided exact paired sign-flip randomization test for integer block sums."""
    n = len(block_differences)
    point = sum(block_differences)
    # DP multiplicities for signed sums. This enumerates the exact 2^n sign assignments.
    dist = {0: 1}
    for d in block_differences:
        nxt = defaultdict(int)
        for s, count in dist.items():
            nxt[s + d] += count
            nxt[s - d] += count
        dist = dict(nxt)
    den = 1 << n
    num = sum(count for s, count in dist.items() if abs(s) >= abs(point))
    return {"statistic_total_difference": point, "n_paired_blocks": n,
            "two_sided_exact_sign_flip_p": num / den,
            "extreme_assignments": str(num), "all_assignments": str(den),
            "null": "paired block-level exchangeability under sign flips; descriptive randomized comparison"}


def intersects(start: float, end: float, point: float) -> bool:
    return start <= point < end


def get_source(t: dict) -> str | None:
    return t.get("source") or t.get("pmu")


def event_match(alarm: dict, truths: list[dict]) -> tuple[dict | None, bool]:
    """Return truth attribution and whether the alarm met the primary deadline."""
    detected = alarm.get("detected")
    if detected is None:
        return None, False
    for truth in truths:
        if alarm.get("code") != truth.get("code"):
            continue
        a_source, t_source = get_source(alarm), get_source(truth)
        if a_source is not None and t_source is not None and a_source != t_source:
            continue
        onset = truth.get("onset")
        if onset is None or not (onset <= detected <= onset + 45):
            continue
        if abs(alarm.get("onset_est", onset) - onset) > 45:
            continue
        published = alarm.get("actual_published_report_equivalent", alarm.get("published"))
        return truth, published is not None and published <= onset + 45
    return None, False


def merged_length(intervals: list[tuple[int, int]]) -> int:
    intervals = sorted((a, b) for a, b in intervals if b > a)
    if not intervals:
        return 0
    total, start, end = 0, intervals[0][0], intervals[0][1]
    for a, b in intervals[1:]:
        if a <= end:
            end = max(end, b)
        else:
            total += end - start
            start, end = a, b
    return total + end - start


def analyze(study_name: str, cfg: dict) -> dict:
    with zipfile.ZipFile(cfg["zip"]) as z:
        design = json.loads(z.read("design.json"))
        draws = {arm: [json.loads(line) for line in z.read(f"{arm}.jsonl").decode("utf-8").splitlines()]
                 for arm in cfg["arms"]}
        manifest = json.loads(z.read("manifest.json"))
    if len(design) != 555 or any(len(v) != len(design) for v in draws.values()):
        raise ValueError(f"unexpected record count for {study_name}")
    record_hz = HZ
    per_arm_block_extras = {arm: Counter() for arm in cfg["arms"]}
    per_arm_extra_labels = {arm: Counter() for arm in cfg["arms"]}
    recovery_alarm_counts = {arm: Counter() for arm in cfg["arms"]}
    per_arm_family_extras = {
        arm: Counter() for arm in cfg["arms"]
    }
    all_physical, all_sustained, all_sustained_post, all_instrument, all_recovery = {}, {}, {}, {}, {}
    record_duration_counts = Counter()
    event_counts = Counter()
    unknown_window_records = []
    output_match_totals = Counter()
    block_names = set()

    for idx, record in enumerate(design):
        block = int(record["block"])
        block_names.add(block)
        audit = record.get("simulation_audit") or {}
        nreports = audit.get("report_samples")
        if not isinstance(nreports, int) or nreports <= 0:
            unknown_window_records.append(idx)
            continue
        record_duration_counts[nreports] += 1
        truths = record.get("truth") or []
        events = sorted(truths, key=lambda t: (t.get("onset", 0), t.get("end", 0)))
        event_counts.update(str(t.get("code", "unknown")) for t in events)
        physical, sustained, sustained_post, instrument, recovery = [], [], [], [], []
        for j, truth in enumerate(events):
            onset, end = truth.get("onset"), truth.get("end")
            if onset is None or end is None:
                continue
            next_onset = next((x.get("onset") for x in events[j + 1:] if x.get("onset") is not None), nreports)
            next_onset = min(int(next_onset), nreports)
            end = min(max(int(end), int(onset)), nreports)
            onset = min(max(int(onset), 0), nreports)
            code = truth.get("code")
            # The hold interval is reported separately; code 3 is a sustained input,
            # and code 6 combines the same input with a PMU loss.
            if code in (3, 6):
                sustained.append((onset, end))
            # Recovery begins only after the scheduled event clearance/end, and is
            # truncated at the next event onset or the 720-report record boundary.
            if end < next_onset:
                interval = (end, next_onset)
                recovery.append(interval)
                if code in (1, 2, 4):
                    physical.append(interval)
                if code in (5, 6, 7):
                    instrument.append(interval)
                if code in (3, 6):
                    sustained_post.append(interval)
        all_physical[idx] = physical
        all_sustained[idx] = sustained
        all_sustained_post[idx] = sustained_post
        all_instrument[idx] = instrument
        all_recovery[idx] = recovery

        for arm, rows in draws.items():
            result = rows[idx]
            if int(result.get("record", idx)) != idx:
                raise ValueError(f"record ordering mismatch: {study_name} {arm} {idx}")
            alarms = result.get("alarms") or []
            matched_alarm_indices = set()
            # Reproduce the public scorer's time-only greedy assignment. Semantic
            # class/site attribution is evaluated separately for unmatched alarms.
            ordered_truths = sorted(events, key=lambda t: t.get("onset", 0))
            for truth in ordered_truths:
                candidates = []
                for ai, alarm in enumerate(alarms):
                    if ai in matched_alarm_indices:
                        continue
                    detected = alarm.get("detected")
                    onset = truth.get("onset")
                    actual_published = alarm.get("actual_published_report_equivalent", alarm.get("published"))
                    if (detected is not None and onset is not None
                            and onset <= detected <= onset + 45
                            and actual_published is not None
                            and detected <= actual_published <= onset + 45):
                        candidates.append((detected, actual_published, ai))
                if candidates:
                    matched_alarm_indices.add(min(candidates)[2])
            for ai, alarm in enumerate(alarms):
                if ai in matched_alarm_indices:
                    continue
                pub = alarm.get("published")
                if pub is None:
                    per_arm_extra_labels[arm]["missing_reported_pmu_time"] += 1
                    continue
                per_arm_block_extras[arm][block] += 1
                attribution, _timely = event_match(alarm, events)
                if attribution is not None:
                    if not _timely:
                        per_arm_extra_labels[arm]["correct_late_alarm"] += 1
                    else:
                        per_arm_extra_labels[arm]["duplicate_correct_alarm"] += 1
                else:
                    per_arm_extra_labels[arm]["spurious_or_wrong_class_site"] += 1
                point = float(pub)
                # Count membership independently for each requested interval family.
                # Families can overlap (notably code 6); each family uses its own
                # within-record union and contributes at most one count per alarm.
                if any(intersects(start, stop, point) for start, stop in physical):
                    per_arm_family_extras[arm]["physical_transient_clearance_codes_1_2_4"] += 1
                if any(intersects(start, stop, point) for start, stop in sustained_post):
                    per_arm_family_extras[arm]["sustained_input_postclearance_codes_3_6"] += 1
                if any(intersects(start, stop, point) for start, stop in instrument):
                    per_arm_family_extras[arm]["instrument_clearance_codes_5_6_7"] += 1
                if any(intersects(start, stop, point) for start, stop in recovery):
                    per_arm_family_extras[arm]["union_postclearance_recovery_all_codes"] += 1
                if any(intersects(start, stop, point) for start, stop in sustained):
                    per_arm_family_extras[arm]["sustained_input_hold_codes_3_6"] += 1
                category = "outside_postclearance_recovery"
                for start, stop in physical:
                    if intersects(start, stop, point):
                        category = "physical_transient_recovery"
                        break
                if category == "outside_postclearance_recovery":
                    for start, stop in sustained_post:
                        if intersects(start, stop, point):
                            category = "sustained_input_postclearance"
                            break
                if category == "outside_postclearance_recovery":
                    for start, stop in instrument:
                        if intersects(start, stop, point):
                            category = "instrument_clearance"
                            break
                for start, stop in sustained:
                    if intersects(start, stop, point):
                        category = "sustained_input_hold"
                        break
                recovery_alarm_counts[arm][category] += 1
                output_match_totals[(arm, "extras")] += 1

    blocks = sorted(block_names)
    if len(blocks) != BLOCK_COUNT_EXPECTED:
        raise ValueError(f"expected 30 blocks; found {len(blocks)}")
    results = json.loads(cfg["results"].read_text(encoding="utf-8"))
    arms_output = {}
    for arm in cfg["arms"]:
        total = sum(per_arm_block_extras[arm].values())
        expected = cfg["published_extras"][arm]
        if total != expected:
            raise ValueError(f"reconstructed extras for {study_name}/{arm}: {total}, published {expected}")
        arms_output[arm] = {
            "reconstructed_unmatched_alarms": total,
            "classification_by_alarm_identity": dict(sorted(per_arm_extra_labels[arm].items())),
            "unmatched_alarms_by_reported_pmu_prefix": dict(sorted(recovery_alarm_counts[arm].items())),
            "unmatched_alarms_in_interval_families_nonexclusive": dict(sorted(per_arm_family_extras[arm].items())),
            "per_block_unmatched_alarm_counts": [per_arm_block_extras[arm][b] for b in blocks],
            "agreement_with_public_results_json": True,
        }

    interval_counts = {
        "physical_transient_clearance_codes_1_2_4": all_physical,
        "sustained_input_hold_codes_3_6": all_sustained,
        "sustained_input_postclearance_codes_3_6": all_sustained_post,
        "instrument_clearance_codes_5_6_7": all_instrument,
        "union_postclearance_recovery_all_codes": all_recovery,
    }
    exposure = {}
    for name, intervals_by_record in interval_counts.items():
        ticks = sum(merged_length(intervals) for intervals in intervals_by_record.values())
        n_intervals = sum(len(intervals) for intervals in intervals_by_record.values())
        exposure[name] = {"union_report_ticks": ticks,
                          "union_seconds": ticks / record_hz,
                          "union_hours": ticks / record_hz / 3600,
                          "intervals_before_union": n_intervals,
                          "overlap_is_counted_once_within_each_record": True,
                          "independent_record_timelines_are_summed": True}
    rate_families = [
        "physical_transient_clearance_codes_1_2_4",
        "sustained_input_postclearance_codes_3_6",
        "instrument_clearance_codes_5_6_7",
        "union_postclearance_recovery_all_codes",
        "sustained_input_hold_codes_3_6",
    ]
    for arm in cfg["arms"]:
        rates = {}
        for family in rate_families:
            hours = exposure[family]["union_hours"]
            count = per_arm_family_extras[arm][family]
            rates[family] = {
                "unmatched_alarms_with_published_prefix_in_union": count,
                "exposure_hours": hours,
                "unmatched_alarms_per_hour": count / hours if hours > 0 else None,
                "interval_family_overlap_counting": "nonexclusive across families; one alarm counted at most once within this family",
                "role": "separate_non_postclearance_context" if family == "sustained_input_hold_codes_3_6" else "postclearance_rate",
            }
        arms_output[arm]["rates_by_interval_family"] = rates
    exposure["scheduled_record_observation"] = {
        "records": len(design), "report_counts": dict(sorted(record_duration_counts.items())),
        "report_hz": HZ, "record_seconds_from_design": {str(k): k / HZ for k in record_duration_counts},
        "total_report_seconds": sum(k * v for k, v in record_duration_counts.items()) / HZ,
        "total_hours": sum(k * v for k, v in record_duration_counts.items()) / HZ / 3600,
    }
    unknown_n = len(unknown_window_records)

    contrasts = {}
    if study_name == "andes7":
        pairs = [("physics_minus_trees", "physics", "trees"), ("physics_minus_cnnf", "physics", "cnnf")]
    else:
        pairs = [("candidate_minus_current", "candidate", "current")]
    for contrast, left, right in pairs:
        diffs = [per_arm_block_extras[left][b] - per_arm_block_extras[right][b] for b in blocks]
        contrasts[contrast] = {
            "endpoint": "paired difference in total unmatched-alarm counts only; no BCa accuracy endpoint",
            "block_level_differences": diffs,
            "point_estimate_total_difference": sum(diffs),
            "bca95": bca_interval(diffs, cfg["seed"] + len(contrasts)),
            "exact_paired_sign_flip": exact_sign_flip(diffs),
            "percentile_ci95_from_existing_results_json": results["physics_minus_comparator"][right]["extras"]["ci95"]
              if study_name == "andes7" else results["candidate_minus_current"]["extras"]["ci95"],
            "existing_interval_estimand_note": "The archived interval is retained alongside this audit; the interval methods may differ."}

    source_files = [cfg["zip"], cfg["results"], ROOT / ("reproducibility/andes7_protocol.json" if study_name == "andes7" else "reproducibility/torque_recovery_protocol.json")]
    return {
        "study": study_name,
        "status": "reconstructed_from_public_archived_design_and_predictions" if unknown_n == 0 else "partially_unidentified",
        "public_sources": [{"path": str(p.relative_to(ROOT)).replace("\\", "/"), "sha256": sha256(p), "bytes": p.stat().st_size} for p in source_files],
        "archive_manifest": manifest,
        "record_count": len(design), "block_ids": blocks, "block_count": len(blocks),
        "unknown_window_records": unknown_window_records,
        "event_truth_counts_by_code": dict(sorted(event_counts.items())),
        "exposure_definition": {
            "clock": "reported PMU prefix index in alarms[].published, at 30 reports/s; no wall-clock delivery timestamp is used for exposure membership",
            "record_length": "simulation_audit.report_samples (720 reports = 24 s when present)",
            "postclearance_interval": "[event.end, min(next event onset in same record, report_samples)); unioned per exposure family before duration is summed",
            "physical_transient_codes": [1, 2, 4],
            "sustained_input_hold_codes": [3, 6],
            "sustained_input_postclearance_codes": [3, 6],
            "instrument_clearance_codes": [5, 6, 7],
            "rate_family_counts": "For each arm, unmatched alarms whose published prefix belongs to each family's within-record union are counted independently; family counts may overlap. The active sustained-input hold is reported separately and is not post-clearance.",
            "rate_formula": "unmatched alarms in family / that family's union exposure hours; no Poisson interval is calculated",
            "alarm_definition": "reconstructed unmatched declaration under time-only greedy primary match; event-attributed late alarms and correct duplicate alarms are separated from spurious/wrong-class/site declarations",
            "limitations": "Temporal association is descriptive and does not establish causation. Exposure intervals are audit denominators, not confidence intervals or Poisson assumptions."
        },
        "exposure": exposure,
        "arms": arms_output,
        "paired_block_contrasts": contrasts,
        "counts_reconciled_to_public_results_json": True,
    }


def main() -> None:
    output = {
        "title": "Recovery-exposure audit for archived clocked alarms",
        "generated_by": "scripts/audit_recovery_exposure.py",
        "method_version": "1.0",
        "studies": {name: analyze(name, cfg) for name, cfg in STUDIES.items()},
        "global_notes": [
            "No simulation, training, or multigigabyte source replay was performed; only the small public clocked-alarms ZIPs and published results/protocol files were read.",
            "Existing quiet-record post-hoc bound of 2.72 alarms/hour is not replaced or interpreted as a Poisson recovery confidence interval.",
            "Paired-block BCa intervals apply only to paired differences in unmatched-alarm counts, not accuracy endpoints; with 30 blocks they are exploratory and do not guarantee nominal coverage. Failures are recorded rather than silently falling back.",
            "Exact sign-flip p-values require block-level sign-exchangeability and are inferential summaries, not proof of causal recovery effects."
        ]
    }
    target = ROOT / "tables/generated/recovery_exposure_audit.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(output, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {target.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
