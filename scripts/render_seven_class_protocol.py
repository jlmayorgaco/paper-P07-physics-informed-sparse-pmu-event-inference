"""Regenerate the protocol receipt and TeX table from the sealed primary ZIP.

Run from the repository root with the project Python environment:
    python scripts/render_seven_class_protocol.py
This only reads sealed evidence and writes the receipt/table. It does not
simulate or inspect a model's predictions.
"""
from __future__ import annotations

import collections
import hashlib
import json
import zipfile
from pathlib import Path

import andes
import numpy as np
from scipy.linalg import block_diag, solve_discrete_lyapunov

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "reproducibility/andes7/clocked-alarms.zip"
OUT_JSON = ROOT / "tables/generated/seven_class_protocol_receipt.json"
OUT_TEX = ROOT / "tables/generated/seven_class_protocol.tex"
PMUS = [2, 5, 6, 10, 19, 22, 29, 39]


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def development_split(rows: list[dict]) -> dict:
    class_events = {c: [] for c in range(1, 8)}
    parents: dict[str, list[dict]] = {}
    for row in rows:
        parent = str(row["parent"])
        parents.setdefault(parent, []).append(row)
        for event in row.get("truth", []):
            class_events[int(event["code"])].append((row, event))

    assets = {}
    parent_ids_by_class = {}
    event_counts = {}
    for code, pairs in class_events.items():
        pools = {"bus": set(), "branch": set(), "pmu": set()}
        parent_ids = set()
        for row, event in pairs:
            parent_ids.add(str(row["parent"]))
            source = str(event.get("source", ""))
            if code in (1, 3, 4):
                pools["bus"].add(source)
            elif code == 2:
                pools["branch"].add(source)
            elif code in (5, 7):
                pools["pmu"].add(str(event.get("pmu", source)))
            elif code == 6:
                pools["bus"].add(source)
                pools["pmu"].add(str(event.get("pmu", "")))
        assets[str(code)] = {key: sorted(values) for key, values in pools.items() if values}
        parent_ids_by_class[str(code)] = sorted(parent_ids)
        event_counts[str(code)] = len(pairs)

    def describe(event: dict) -> dict:
        code = int(event["code"])
        return {
            "code": code,
            "source": str(event.get("source", "")),
            "pmu": str(event.get("pmu", "")) if event.get("pmu") is not None else None,
            "bus": int(event["bus"]) if event.get("bus") is not None else None,
            "line": str(event.get("line", "")) if event.get("line") is not None else None,
        }

    parent_rows = []
    def parent_sort_key(value: str) -> tuple[int, int, str]:
        head, _, tail = value.rpartition("-")
        order = {"sequence": 0, "shunt": 1, "quiet": 2}.get(head, 3)
        return order, int(tail) if tail.isdigit() else -1, value

    for parent, views in sorted(parents.items(), key=lambda item: parent_sort_key(item[0])):
        base_views = [row for row in views if row.get("observation") == "as recorded"]
        overlays = [row for row in views if row.get("observation") != "as recorded"]
        parent_rows.append({
            "parent": parent,
            "rows_views": len(views),
            "base_truth": [describe(event) for row in base_views for event in row.get("truth", [])],
            "overlay_views": [{
                "observation": row.get("observation"),
                "truth": [describe(event) for event in row.get("truth", [])],
            } for row in overlays],
        })
    observation_counts = collections.Counter(str(row.get("observation", "")) for row in rows)
    return {
        "rows_views": len(rows),
        "unique_parents": len(parents),
        "event_slots_by_class_across_views": event_counts,
        "unique_parents_by_class": {str(code): len(parent_ids_by_class[str(code)]) for code in range(1, 8)},
        "parent_ids_by_class": parent_ids_by_class,
        "assets_by_class": assets,
        "observation_view_counts": dict(observation_counts),
        "parents": parent_rows,
    }


def derive() -> dict:
    archive_sha = hashlib.sha256(ARCHIVE.read_bytes()).hexdigest()
    freeze = json.loads((ROOT / "reproducibility/andes7/freeze.json").read_text(encoding="utf-8"))
    development = {}
    development_design_sha256 = {}
    for split in ("train", "cal"):
        design_path = ROOT / "output/andes7_comparison/development" / split / "design.json"
        design_bytes = design_path.read_bytes()
        actual = sha(design_bytes)
        expected = freeze["material"]["development_sha256"][f"{split}/design.json"]
        if actual != expected:
            raise ValueError(f"{split}/design.json hash differs from frozen development manifest")
        development_design_sha256[split] = actual
        development[split] = development_split(json.loads(design_bytes))

    with zipfile.ZipFile(ARCHIVE) as zf:
        names = set(zf.namelist())
        manifest = json.loads(zf.read("manifest.json"))
        data_seal = json.loads(zf.read("data_seal.json"))
        if manifest["closure_sha256"] != freeze["closure_sha256"]:
            raise ValueError("primary archive closure does not match frozen study closure")
        if data_seal["closure_sha256"] != freeze["closure_sha256"]:
            raise ValueError("test data seal does not match frozen study closure")
        if manifest["members"].get("design.json") != data_seal["sha256"].get("design.json"):
            raise ValueError("test design hash differs between archive manifest and data seal")
        for name, expected in manifest["members"].items():
            actual = sha(zf.read(name))
            if actual != expected:
                raise ValueError(f"archive member hash mismatch: {name}")
        design_bytes = zf.read("design.json")
        design = json.loads(design_bytes)
        if sha(design_bytes) != data_seal["sha256"]["design.json"]:
            raise ValueError("design.json does not match data seal")
        if data_seal["closure_sha256"] != manifest["closure_sha256"]:
            raise ValueError("data seal and archive closure differ")
        if data_seal["sha256"]["pmu.npy"] != manifest["panel_sha256"]:
            raise ValueError("panel hash differs from data seal")
        if names != set(manifest["members"]) | {"manifest.json"}:
            raise ValueError("unexpected archive member set")

    held = json.loads((ROOT / "output/reproducibility/runtime/src/experiments/graph_intervention/results/freeze.json").read_text())
    held_sites = set(held["held"])
    rows_by_class = {c: [] for c in range(1, 8)}
    for row in design:
        for event in row.get("truth", []):
            rows_by_class[int(event["code"])].append((row, event))
    counts = {str(c): len(rows_by_class[c]) for c in range(1, 8)}
    if counts != data_seal["class_counts"]:
        raise ValueError("class counts disagree with data seal")

    observed = {}
    pools = {}
    for c, class_rows in rows_by_class.items():
        events = [event for _row, event in class_rows]
        onsets = [int(event["onset"]) for event in events]
        durations = [int(event.get("duration", event["end"] - event["onset"])) for event in events]
        ends = [int(event["end"]) for event in events]
        source_values = {str(event.get("source", event.get("pmu"))) for event in events}
        observed[str(c)] = {
            "n": len(events),
            "onset": [min(onsets), max(onsets)],
            "duration": [min(durations), max(durations)],
            "end": [min(ends), max(ends)],
            "sources": sorted(source_values),
        }
        pools[str(c)] = sorted(source_values)
        if c == 7:
            amp = [float(row["integrity"]["amplitude"]) for row, _event in class_rows]
            observed[str(c)]["bias_multiplier"] = [min(amp), max(amp)]
        if c in (1, 2, 3, 4, 6):
            strengths = [float(event["strength"]) for event in events]
            observed[str(c)]["strength"] = [min(strengths), max(strengths)]

    conditions = [row["operating_condition"] for row in design if row.get("operating_condition")]
    operating_ranges = {key: [min(float(c[key]) for c in conditions), max(float(c[key]) for c in conditions)]
                        for key in ("load_scale", "tau", "droop")}

    case = andes.get_case("ieee39/ieee39_full.xlsx")
    system = andes.load(case, no_output=True, setup=False)
    catalog = {
        "buses": len(system.Bus.idx.v),
        "active_branches": sum(int(x) for x in system.Line.u.v),
        "active_PQ_loads": sum(int(x) for x in system.PQ.u.v),
        "GENROU_generators": len(system.GENROU.bus.v),
    }
    if catalog != {"buses": 39, "active_branches": 46, "active_PQ_loads": 19, "GENROU_generators": 10}:
        raise ValueError(f"unexpected IEEE39 catalogue: {catalog}")
    expected_pools = {
        "1": {f"BUS{int(bus)}" for bus in system.Bus.idx.v if f"BUS{int(bus)}" in held_sites},
        "2": set(),
        "3": {f"BUS{int(bus)}" for bus in system.GENROU.bus.v if f"BUS{int(bus)}" in held_sites},
        "4": {f"BUS{int(bus)}" for bus, active in zip(system.PQ.bus.v, system.PQ.u.v)
              if int(active) and f"BUS{int(bus)}" in held_sites},
    }
    for idx, a, b, active in zip(system.Line.idx.v, system.Line.bus1.v, system.Line.bus2.v, system.Line.u.v):
        if int(active):
            source = "LINE" + "-".join(str(x) for x in sorted((int(a), int(b))))
            if source in held_sites:
                expected_pools["2"].add(source)
    for code in (1, 2, 3, 4):
        if set(pools[str(code)]) != expected_pools[str(code)]:
            raise ValueError(f"sealed event sources do not match held/case pool for class {code}")
    for code in (5, 6, 7):
        pmu_sources = {str(event.get("pmu")) for _row, event in rows_by_class[code]}
        if pmu_sources != {f"PMU{x}" for x in PMUS}:
            raise ValueError(f"class {code} does not cover the eight monitored PMUs")

    pools_by_split = {"F": {}, "C": {}, "T": {}}
    for code in range(1, 8):
        code_key = str(code)
        for split, split_key in (("F", "train"), ("C", "cal")):
            pools_by_split[split][code_key] = development[split_key]["assets_by_class"].get(code_key, {})
        test_pool = {"bus": [], "branch": [], "pmu": []}
        class_rows = rows_by_class[code]
        for _row, event in class_rows:
            source = str(event.get("source", ""))
            if code in (1, 3, 4):
                test_pool["bus"].append(source)
            elif code == 2:
                test_pool["branch"].append(source)
            elif code in (5, 7):
                test_pool["pmu"].append(str(event.get("pmu", source)))
            elif code == 6:
                test_pool["bus"].append(source)
                test_pool["pmu"].append(str(event.get("pmu", "")))
        pools_by_split["T"][code_key] = {key: sorted(set(values)) for key, values in test_pool.items() if values}

    test_assets_excluded_by_class = {}
    for code in range(1, 8):
        key = str(code)
        test_roles = pools_by_split["T"].get(key, {})
        f_roles = pools_by_split["F"].get(key, {})
        c_roles = pools_by_split["C"].get(key, {})
        test_assets_excluded_by_class[key] = {
            role: sorted(set(values) - set(f_roles.get(role, [])) - set(c_roles.get(role, [])))
            for role, values in test_roles.items()
        }

    expected_pmus = {f"PMU{x}" for x in PMUS}
    for code in (5, 6, 7):
        for split in ("F", "C", "T"):
            if set(pools_by_split[split][str(code)].get("pmu", [])) != expected_pmus:
                raise ValueError(f"class {code} split {split} does not cover all eight PMUs")
    for split in ("F", "C", "T"):
        if pools_by_split[split]["6"].get("bus", []) != pools_by_split[split]["3"].get("bus", []):
            raise ValueError(f"class-6 torque buses differ from class-3 buses in split {split}")

    train_parent_ids = {parent["parent"] for parent in development["train"]["parents"]}
    cal_parent_ids = {parent["parent"] for parent in development["cal"]["parents"]}
    if train_parent_ids & cal_parent_ids:
        raise ValueError("a primary development parent occurs in both fit and calibration")

    stochastic_path = ROOT / "output/reproducibility/runtime/data/andes_reference/stochastic_model.json"
    stochastic_bytes = stochastic_path.read_bytes()
    stochastic = json.loads(stochastic_bytes)
    noise_rms = {}
    noise_corr = {}
    for family in ("current_magnitude", "current_angle"):
        spec = stochastic["families"][family]
        a = block_diag(np.asarray(spec["VAR1_transition"], float), np.diag(spec["PMU_local_AR1"]))
        q = block_diag(np.asarray(spec["innovation_covariance"], float),
                       np.asarray(spec["PMU_local_innovation_covariance"], float))
        h = np.vstack([np.asarray(spec["loadings"], float), np.eye(8)])
        cov = h.T @ solve_discrete_lyapunov(a, q) @ h * float(spec["normalization_scale"]) ** 2
        sd = np.sqrt(np.diag(cov))
        noise_rms[family] = sd.tolist()
        noise_corr[family] = (cov / np.outer(sd, sd)).tolist()

    plants_path = ROOT / "output/reproducibility/runtime/src/bayes_v2/plants.py"
    receipt = {
        "archive_sha256": archive_sha,
        "freeze_sha256": sha((ROOT / "reproducibility/andes7/freeze.json").read_bytes()),
        "frozen_study_closure_sha256": freeze["closure_sha256"],
        "archive_closure_sha256": manifest["closure_sha256"],
        "panel_sha256": manifest["panel_sha256"],
        "design_sha256": data_seal["sha256"]["design.json"],
        "test_design_hash_chain": {
            "freeze_closure_sha256": freeze["closure_sha256"],
            "archive_manifest_closure_sha256": manifest["closure_sha256"],
            "data_seal_closure_sha256": data_seal["closure_sha256"],
            "manifest_design_sha256": manifest["members"]["design.json"],
            "data_seal_design_sha256": data_seal["sha256"]["design.json"],
            "actual_design_sha256": sha(design_bytes),
        },
        "design_rows": len(design),
        "event_slots": int(data_seal["event_slots"]),
        "quiet_records": int(data_seal["quiet"]),
        "blocks": int(data_seal["blocks"]),
        "reports": int(data_seal["reports"]),
        "report_hz": int(data_seal["report_hz"]),
        "pmus": PMUS,
        "class_counts": counts,
        "development_design_sha256": development_design_sha256,
        "development_parent_splits": {
            "F": development["train"],
            "C": development["cal"],
            "parent_id_overlap": sorted(train_parent_ids & cal_parent_ids),
            "test_parent_count": "not reported; no test parent count inferred",
        },
        "pools_by_split_and_class": pools_by_split,
        "test_assets_excluded_from_F_C_by_class_and_asset_role": test_assets_excluded_by_class,
        "pool_glossary": {"F": "fit/train", "C": "calibration", "T": "primary test"},
        "catalog": catalog,
        "held_pool_validation": "passed: sealed event source sets equal the frozen held-site list intersected with the active IEEE39 ANDES catalog; classes5-7 cover all eight PMUs",
        "held_sites": sorted(held_sites),
        "operating_condition_ranges": operating_ranges,
        "test_sources": pools,
        "observed_ranges": observed,
        "andes_version": andes.__version__,
        "stochastic_model_sha256": sha(stochastic_bytes),
        "stochastic_model": stochastic,
        "stationary_noise_scope": "Analytic stationary covariance before the generator's +/-8 standardized clipping; generator uses 199 burn-in reports. Not a post-clipping empirical RMS.",
        "stationary_noise_rms_by_pmu": {
            "current_magnitude_A": noise_rms["current_magnitude"],
            "current_angle_deg": noise_rms["current_angle"],
        },
        "stationary_noise_correlation_by_pmu": {
            "current_magnitude": noise_corr["current_magnitude"],
            "current_angle": noise_corr["current_angle"],
        },
        "plants_source_sha256": sha(plants_path.read_bytes()),
        "source_laws": {
            "physical_pairs": [[1, 3], [1, 3], [2, 3], [1, 4]],
            "following_onset": "min(max(raw_onset, preceding_end + G), 719 - duration), G uniform integers25..69; realized gap need not be uniform",
            "physical_onset_reports": "numpy Generator.integers(75, 480), inclusive support 75..479",
            "physical_duration_reports": {"class1": "integers(8,55), support 8..54", "classes2to4": "integers(25,65), support 25..64"},
            "integrity_onset_reports": "integers(85,570), support 85..569",
            "integrity_duration_reports": "integers(20,61), support 20..60",
            "torque_increment_pu": "uniform(0.08,0.12)",
            "load_step_fraction": "uniform(0.06,0.18)",
            "class7_multiplier": "uniform(0.7,1.3)",
            "class6_mask_offset_reports": "integers(-4,9), support -4..8",
            "strength_note": "class1/2 logged strength is not used by ANDES event amplitude; class1 uses fixed Rf=.01/Xf=.10 pu; class2 toggles the full branch",
        },
    }
    return receipt


def render(receipt: dict) -> str:
    # Four compact columns; numeric ranges and F/C/T pools are receipt-derived.
    def span(code: int, key: str) -> str:
        a, b = receipt["observed_ranges"][str(code)][key]
        return f"{a}--{b}"

    def compact_values(values: list[str], prefix: str) -> str:
        if prefix in ("BUS", "GENROU", "PQ"):
            values = sorted(values, key=lambda value: int(value.replace("BUS", "").replace("GENROU", "").replace("PQ", "")))
        elif prefix == "LINE":
            values = sorted(values, key=lambda value: tuple(map(int, value.replace("LINE", "").split("-"))))
        return ", ".join(value.replace(prefix, "") for value in values)

    def pool_cell(code: int) -> str:
        all_pools = receipt["pools_by_split_and_class"]
        key = str(code)
        pmu_macro = r"PMUs $\mathcal{P}$ (Eq.~(3))"
        if code in (5, 7):
            return f"F=C=T: {pmu_macro}"
        if code == 6:
            parts = []
            for split in ("F", "C", "T"):
                bus_vals = all_pools[split][key].get("bus", [])
                buses = compact_values(bus_vals, "BUS")
                parts.append(f"{split} torque buses {buses}")
            return "; ".join(parts) + f"; {pmu_macro} in F/C/T"
        if code == 2:
            return "; ".join(f"{split} branches {compact_values(all_pools[split][key].get('branch', []), 'LINE')}" for split in ("F", "C", "T"))
        prefix = "generator buses" if code == 3 else ("PQ buses" if code == 4 else "buses")
        return "; ".join(f"{split} {prefix} {compact_values(all_pools[split][key].get('bus', []), 'BUS')}" for split in ("F", "C", "T"))

    rows = [
        (1, "Bus fault", r"Onset $U\{75,\ldots,479\}$; duration $U\{8,\ldots,54\}$; fixed $R_f=0.01$, $X_f=0.10$ p.u."),
        (2, "Line open", r"Onset $U\{75,\ldots,479\}$; duration $U\{25,\ldots,64\}$; full branch toggle."),
        (3, "Torque pulse", r"Raw onset $U\{75,\ldots,479\}$; duration $U\{25,\ldots,64\}$; $\Delta T_m\sim U[0.08,0.12]$ p.u."),
        (4, "Load step", r"Raw onset $U\{75,\ldots,479\}$; duration $U\{25,\ldots,64\}$; $\Delta(P,Q)=\lambda_L(P^0,Q^0)$, $\lambda_L\sim U[0.06,0.18]$."),
        (5, "Missing PMU", r"Onset $U\{85,\ldots,569\}$; duration $U\{20,\ldots,60\}$ reports; channel cycles through $\mathcal{P}$."),
        (6, "Torque+loss", r"Class-3 torque; mask offset $U\{-4,\ldots,8\}$ reports, duration $U\{20,\ldots,60\}$; truth is interval union."),
        (7, "PMU bias", r"Onset $U\{85,\ldots,569\}$; duration $U\{20,\ldots,60\}$; $\beta\in U[0.7,1.3]$ scales 0.015 log-$V$ and 25 A current offsets."),
    ]
    row_end = chr(92) * 2
    tex = [
        "% Generated by scripts/render_seven_class_protocol.py from verified primary evidence.",
        "\\begin{table*}[t]", "\\centering", "\\caption{Primary seven-class simulation design. Asset pools are reported separately for fitting, calibration and test; event laws and observed timing ranges describe the test panel.}",
        "\\label{tab:seven-class-protocol}", "\\footnotesize", "\\setlength{\\tabcolsep}{2pt}", "\\renewcommand{\\arraystretch}{1.08}",
        "\\begin{tabular}{@{}>{\\raggedright\\arraybackslash}p{0.10\\textwidth}>{\\raggedright\\arraybackslash}p{0.27\\textwidth}>{\\raggedright\\arraybackslash}p{0.34\\textwidth}>{\\raggedright\\arraybackslash}p{0.19\\textwidth}@{}}",
        "\\hline", "Class ($n$) & Realized pools F/C/T & Event draw law (T) & Observed onset / duration / end (T reports) " + row_end, "\\hline",
    ]
    for c, label, law in rows:
        obs = receipt["observed_ranges"][str(c)]
        empirical = f"{span(c, 'onset')}; {span(c, 'duration')}; {span(c, 'end')}"
        if c == 6:
            empirical += "; union"
        tex.append(f"{c} {label} ({obs['n']}) & {pool_cell(c)} & {law} & {empirical} " + row_end)
    load_scale = receipt["operating_condition_ranges"]["load_scale"]
    rms_m = ", ".join(f"{x:.3f}" for x in receipt["stationary_noise_rms_by_pmu"]["current_magnitude_A"])
    rms_a = ", ".join(f"{x:.5f}" for x in receipt["stationary_noise_rms_by_pmu"]["current_angle_deg"])
    split = receipt["development_parent_splits"]
    fit = split["F"]
    cal = split["C"]
    tex.extend([
        "\\hline", "\\end{tabular}", "\\vspace{2pt}",
        f"\\parbox{{0.99\\textwidth}}{{\\footnotesize F=fit/train; C=calibration; T=test. These are realized asset pools; F/C do not necessarily follow T event draw laws. Test physical assets are excluded from fitting/calibration for classes 1--4 and the class-6 torque; instrument overlays reuse $\\mathcal{{P}}$. F: {fit['unique_parents']} parents/{fit['rows_views']} views; C: {cal['unique_parents']}/{cal['rows_views']}; parent IDs are disjoint. Instrument overlays are views grouped with their physical parent. Inputs clear/reconnect, demand returns, machine motion continues, and overlays end independently. Equilibrium start; the mixed-event mask may precede torque (at least 71 healthy reports). Class-1/2 logged strength $U[0.7,1.3]$ is unused. Load scale $U[0.94,1.06]$ (realized {load_scale[0]:.4f}--{load_scale[1]:.4f}). Recorded governor-time/droop fields are metadata. Voltage log-magnitude and angle (rad) noise is $N(0,0.001^2)$. Frozen colored-current model ANDES {receipt['andes_version']}; PMU-order analytic stationary RMS before clipping at $\\pm8$ (199 burn-in reports): magnitude (A) [{rms_m}], angle (deg) [{rms_a}]. Full covariance and parent/view details are in the released numerical receipt. T: {receipt['blocks']} blocks, {receipt['design_rows']} streams, {receipt['event_slots']} events, {receipt['quiet_records']} quiet, 720 reports at 30 Hz.}}",
        "\\end{table*}", "",
    ])
    return "\n".join(tex)


if __name__ == "__main__":
    receipt = derive()
    OUT_JSON.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_TEX.write_text(render(receipt), encoding="utf-8")
    print(json.dumps({"archive_sha256": receipt["archive_sha256"], "design_sha256": receipt["design_sha256"],
                      "table": str(OUT_TEX), "receipt": str(OUT_JSON)}, indent=2))
