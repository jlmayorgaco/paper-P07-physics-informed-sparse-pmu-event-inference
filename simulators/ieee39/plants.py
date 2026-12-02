"""Paired seven-class plant input protocol (development/preflight only).

The prospective primary entry points are deliberately closed until a frozen
closure manifest is supplied.  Development/preflight entry points are separate
and never create blind seeds or data.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from functools import partial
from pathlib import Path
from unittest.mock import patch

for _thread_var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_thread_var, "1")

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "bayes_v2"
PMUS = (2, 5, 6, 10, 19, 22, 29, 39)
REPORTS = 720
RATE = 30
CLASS_PER_BLOCK = {1: 4, 2: 4, 3: 4, 4: 2, 5: 1, 6: 1, 7: 1}
PHYSICAL_PAIRS = ((1, 3), (1, 3), (2, 3), (1, 4))


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")


def _physical_event(code: int, source: str, onset: int, duration: int, strength: float) -> dict:
    return {"code": code, "source": source, "onset": onset, "end": onset + duration,
            "strength": strength, "sensors": [2, 5]}


def validate_block_schedule(plan: dict) -> None:
    classes = {c: 0 for c in range(1, 5)}
    if len(plan["physical"]) != 10 or sum(len(r) for r in plan["physical"]) != 14:
        raise ValueError("physical block must contain ten records and fourteen event slots")
    if len(plan["integrity"]) != 3 or [x["code"] for x in plan["integrity"]] != [5, 6, 7]:
        raise ValueError("integrity schedule must contain exactly classes 5, 6 and 7")
    for row in plan["physical"]:
        for event in row:
            code = int(event["code"])
            classes[code] += 1
            onset = int(event["onset"])
            end = int(event.get("end", onset + int(event.get("duration", 0))))
            if onset < 0 or end <= onset or end > REPORTS or onset + 45 >= REPORTS:
                raise ValueError(f"event timing outside 720-report/45-report publication horizon: {event}")
    if classes != {1: 4, 2: 4, 3: 4, 4: 2}:
        raise ValueError(f"physical class counts differ from protocol: {classes}")
    for item in plan["integrity"]:
        onset = int(item["onset"])
        end = onset + int(item["duration"])
        if onset < 0 or end > REPORTS or onset + 45 >= REPORTS:
            raise ValueError(f"integrity timing outside report/prefix horizon: {item}")


def draw_block(sim, rng: np.random.Generator, block: int, *, reserved: bool = False) -> dict:
    """Draw the fixed 13-active-record/17-slot seven-class block schedule.

    Event sites are sampled without replacement within each family where
    possible.  Four composite records carry the second event of each prespecified
    physical pair.  Integrity class 6 duplicates a generator trajectory and is
    masked only after its clean counterfactual has been retained.
    """
    held = set()
    try:
        from rotor_projection import core
        held = set(core.load(core.SOURCE / "results/freeze.json")["held"])
    except (ImportError, FileNotFoundError, KeyError):
        if reserved:
            raise RuntimeError("reserved sites require the frozen reduced-plant site manifest")

    def sites(code):
        pool = sorted(sim.catalog[code])
        pool = [s for s in pool if (s in held) == reserved]
        if not pool:
            raise RuntimeError(f"empty site pool for class {code}, reserved={reserved}")
        return pool

    event_specs = []
    # Seven single-event physical records: one fault, three lines, one generator,
    # one load, plus the complement needed after composites below.
    counts = {1: 4, 2: 4, 3: 4, 4: 2}
    events = {}
    for code, n in counts.items():
        pool = sites(code)
        chosen = rng.choice(pool, size=n, replace=len(pool) < n).tolist()
        events[code] = []
        for j, site in enumerate(chosen):
            onset = int(rng.integers(75, 480))
            duration = int(rng.integers(8, 55)) if code == 1 else int(rng.integers(25, 65))
            strength = float(rng.uniform(.70, 1.30))
            events[code].append(_physical_event(code, str(site), onset, duration, strength))

    # One event of each class-1..4 collection is paired according to this fixed
    # matching; this leaves 6 singles and four double-event records.
    composites = []
    used = {1: 0, 2: 0, 3: 0, 4: 0}
    for left, right in PHYSICAL_PAIRS:
        a = events[left][used[left]]
        b = events[right][used[right]]
        used[left] += 1
        used[right] += 1
        duration = b["end"] - b["onset"]
        b["onset"] = max(b["onset"], a["end"] + int(rng.integers(25, 70)))
        b["onset"] = min(b["onset"], REPORTS - duration - 1)
        b["end"] = b["onset"] + duration
        composites.append([dict(a), dict(b)])

    physical = []
    for code in (1, 2, 3, 4):
        physical.extend([[dict(e)] for e in events[code][used[code]:]])
    physical.extend(composites)
    if len(physical) != 10 or sum(len(x) for x in physical) != 14:
        raise AssertionError("physical block schedule must have 10 records and 14 event slots")

    integrity = []
    for code in (5, 6, 7):
        integrity.append({"code": code, "onset": int(rng.integers(85, 570)),
                          "duration": int(rng.integers(20, 61)),
                          "channel": int((block + code) % len(PMUS))})
    plan = {"physical": physical, "integrity": integrity,
            "quiet_count": 5 + (block >= 15),
            "operating_condition": {"network_operating_point": "reduced calibrated baseline (fixed)",
                                    "tau": float(rng.uniform(.35, 1.05)),
                                    "droop": float(rng.uniform(.035, .085))}}
    validate_block_schedule(plan)
    return plan


def validate_panel_design(rows: list[dict], blocks: int = 30) -> dict:
    class_counts = {str(c): sum(sum(int(e["code"]) == c for e in row["truth"]) for row in rows)
                    for c in range(1, 8)}
    quiet = sum(not row["truth"] for row in rows)
    event_slots = sum(len(row["truth"]) for row in rows)
    expected_quiet = 5 * blocks + max(0, blocks - 15)
    expected_records = 13 * blocks + expected_quiet
    expected_slots = 17 * blocks
    if len(rows) != expected_records or quiet != expected_quiet or event_slots != expected_slots:
        raise ValueError(f"panel count mismatch: n={len(rows)}, quiet={quiet}, slots={event_slots}")
    expected = {str(k): blocks * v for k, v in CLASS_PER_BLOCK.items()}
    if class_counts != expected:
        raise ValueError(f"class-count mismatch: {class_counts} != {expected}")
    return {"records": len(rows), "event_slots": event_slots, "quiet": quiet,
            "class_counts": class_counts, "blocks": blocks}


def preview_panel_design(sim, seed: int, blocks: int = 30) -> list[dict]:
    """Build and validate the shared 30-block design without simulating PMUs."""
    rng = np.random.default_rng(seed)
    rows = []
    for block in range(blocks):
        plan = draw_block(sim, rng, block)
        rows.extend({"block": block, "arm": f"physical_{j}", "truth": truth}
                    for j, truth in enumerate(plan["physical"])
                    )
        rows.extend({"block": block, "arm": f"integrity_{x['code']}",
                     "truth": [{"code": x["code"], "source": "scheduled_integrity"}]}
                    for x in plan["integrity"])
        rows.extend({"block": block, "arm": "quiet", "truth": []}
                    for _ in range(plan["quiet_count"]))
    validate_panel_design(rows, blocks)
    return rows


def source_overlap_audit() -> dict:
    """Compare prospective reserved physical sources with historical train/dev labels."""
    sys.path.insert(0, str(ROOT / "src"))
    from rotor_projection import core

    held = set(core.load(core.SOURCE / "results/freeze.json")["held"])
    historical: dict[int, set[str]] = {k: set() for k in range(1, 5)}
    for split in ("train", "development"):
        rows = json.loads((ROOT / "output/seven_trial" / split / "design.json").read_text(encoding="utf-8"))
        for row in rows:
            for event in (*row.get("truth", []), *row.get("physical_truth", [])):
                code = int(event.get("code", 0))
                source = str(event.get("source", ""))
                if code in historical and source:
                    historical[code].add(source)
    known_historical = {"BUS32": "previous ANDES development exposure",
                        "BUS35": "previous ANDES targeted development exposure",
                        "BUS36": "previous ANDES targeted development exposure; not in reserved catalog",
                        "BUS38": "no source-labeled train/dev fit found in the audited files; strict site holdout candidate"}
    return {"prospective_reserved_assets": sorted(held),
            "historical_train_dev_sources_by_class": {str(k): sorted(v) for k, v in historical.items()},
            "reserved_overlap_by_class": {str(k): sorted(held & v) for k, v in historical.items()},
            "known_historical_andes_development_exposure": known_historical,
            "strict_generator_site_candidate": "BUS38",
            "bus36_is_reserved": "BUS36" in held,
            "scope": "compared the inherited held catalog with source labels in output/seven_trial/train and development; older ANDES development exposure is noted separately"}


def andes_event_mechanism_smoke() -> dict:
    """Exercise native ANDES fault, line and targeted demand-step events."""
    import andes
    import importlib.metadata

    andes.config_logger(stream_level=40, file=False)
    case = Path(andes.get_case("ieee39/ieee39_full.xlsx"))
    system = andes.load(str(case), no_output=True, setup=False)
    branch = system.Line.idx.v[0]
    bus = system.Bus.idx.v[4]
    load = system.PQ.idx.v[0]
    system.add("Fault", idx="V2_F1", bus=bus, tf=.50, tc=.75, xf=.10, rf=.01)
    system.add("Toggle", idx="V2_LINE_OFF", model="Line", dev=branch, t=.50)
    system.add("Toggle", idx="V2_LINE_ON", model="Line", dev=branch, t=.75)
    system.add("Alter", idx="V2_LOAD_UP_P", model="PQ", dev=load, src="Ppf", attr="v",
               t=1.00, method="*", amount=1.10)
    system.add("Alter", idx="V2_LOAD_UP_Q", model="PQ", dev=load, src="Qpf", attr="v",
               t=1.00, method="*", amount=1.10)
    system.add("Alter", idx="V2_LOAD_RESTORE_P", model="PQ", dev=load, src="Ppf", attr="v",
               t=1.25, method="*", amount=1 / 1.10)
    system.add("Alter", idx="V2_LOAD_RESTORE_Q", model="PQ", dev=load, src="Qpf", attr="v",
               t=1.25, method="*", amount=1 / 1.10)
    system.PQ.config.p2p, system.PQ.config.p2i, system.PQ.config.p2z = 1., 0., 0.
    system.PQ.config.q2q, system.PQ.config.q2i, system.PQ.config.q2z = 1., 0., 0.
    if not system.setup():
        raise RuntimeError("ANDES setup failed with native physical events")
    if not system.PFlow.run():
        raise RuntimeError("ANDES initial power flow did not converge")
    initial_load_scale = 1.03
    system.PQ.p0.v[:] *= initial_load_scale
    system.PQ.q0.v[:] *= initial_load_scale
    if not system.PFlow.run():
        raise RuntimeError("ANDES randomized load-condition power flow did not converge")
    system.TDS.config.fixt = 1
    system.TDS.config.tstep = 1 / 128
    system.TDS.config.tf = 1.5
    system.TDS.config.no_tqdm = 1
    system.TDS.init()
    if not system.TDS.run() or abs(float(system.dae.t) - 1.5) > 1e-8:
        raise RuntimeError("ANDES physical-event trajectory failed or ended at wrong time")
    if int(system.Fault.uf.v[0]) != 0 or int(system.Line.u.v[0]) != 1 or int(system.PQ.u.v[0]) != 1:
        raise AssertionError("fault, line or load event did not return to its initial status")
    return {"case_sha256": sha(case), "andes_version": importlib.metadata.version("andes"),
            "initial_and_randomized_pflow": "converged", "load_scale": initial_load_scale,
            "tf_tc_s": [.50, .75], "line_toggle_s": [.50, .75],
            "demand_increment_restore_s": [1.00, 1.25],
            "trajectory_end_s": float(system.dae.t), "line_restored": True, "load_restored": True,
            "fault_cleared": True, "demand_step": 0.10, "demand_restored": True,
            "reports_for_this_mechanism_smoke": int(round(1.5 * 30)),
            "scope": "event-mechanism smoke only; not seven-class PMU panel data"}


def andes_catalog(case: Path) -> dict:
    """Read physical source pools from a fresh full IEEE-39 ANDES system."""
    import andes
    s = andes.load(str(case), no_output=True, setup=False)
    lines = []
    for idx, u, v, status in zip(s.Line.idx.v, s.Line.bus1.v, s.Line.bus2.v, s.Line.u.v):
        if int(status):
            a, b = sorted((int(u), int(v)))
            lines.append({"idx": str(idx), "source": f"LINE{a}-{b}", "a": a, "b": b})
    pq = [{"idx": str(idx), "bus": int(bus)} for idx, bus, status in zip(s.PQ.idx.v, s.PQ.bus.v, s.PQ.u.v) if int(status)]
    gen = [{"idx": str(bus), "bus": int(bus)} for bus in s.GENROU.bus.v]
    buses = [int(x) for x in s.Bus.idx.v]
    return {"case": str(case), "lines": lines, "loads": pq, "generators": gen, "buses": buses}


def draw_andes_block(catalog: dict, rng: np.random.Generator, block: int, *, reserved: bool) -> dict:
    """Draw a network-native independent schedule for ANDES."""
    sys.path.insert(0, str(ROOT / "src"))
    from rotor_projection import core
    held = set(core.load(core.SOURCE / "results/freeze.json")["held"])

    def bus_pool(pool):
        return [p for p in pool if (f"BUS{p['bus']}" in held) == reserved]

    def line_pool():
        return [p for p in catalog["lines"] if (p["source"] in held) == reserved]

    faults = [dict(code=1, source=f"BUS{x}", bus=x) for x in catalog["buses"]
              if (f"BUS{x}" in held) == reserved]
    lines = line_pool()
    gens = [dict(code=3, source=f"BUS{x['bus']}", bus=x["bus"])
            for x in catalog["generators"] if (f"BUS{x['bus']}" in held) == reserved]
    loads = [dict(code=4, source=f"BUS{x['bus']}", bus=x["bus"], idx=x["idx"])
             for x in catalog["loads"] if (f"BUS{x['bus']}" in held) == reserved]
    pools = {1: faults, 2: [dict(code=2, source=x["source"], line=x["idx"], a=x["a"], b=x["b"]) for x in lines],
             3: gens, 4: loads}
    for c, pool in pools.items():
        if not pool:
            raise RuntimeError(f"ANDES reserved-site pool empty for class {c}; cannot form primary split")
    event_groups = {}
    for code, n in ((1, 4), (2, 4), (3, 4), (4, 2)):
        pool = pools[code]
        ids = rng.choice(len(pool), size=n, replace=len(pool) < n)
        event_groups[code] = []
        for site_i in ids:
            e = dict(pool[int(site_i)])
            e["onset"] = int(rng.integers(75, 480))
            e["duration"] = int(rng.integers(8, 55) if code == 1 else rng.integers(25, 65))
            e["end"] = e["onset"] + e["duration"]
            e["strength"] = float(rng.uniform(.06, .18) if code == 4 else
                                   rng.uniform(.08, .12) if code == 3 else rng.uniform(.70, 1.30))
            event_groups[code].append(e)
    used = {1: 0, 2: 0, 3: 0, 4: 0}
    composites = []
    for left, right in PHYSICAL_PAIRS:
        a = event_groups[left][used[left]]
        b = event_groups[right][used[right]]
        used[left] += 1
        used[right] += 1
        dur = b["duration"]
        b["onset"] = max(b["onset"], a["onset"] + a["duration"] + int(rng.integers(25, 70)))
        b["duration"] = dur
        b["onset"] = min(b["onset"], REPORTS - dur - 1)
        b["end"] = b["onset"] + dur
        composites.append([dict(a), dict(b)])
    physical = []
    for code in (1, 2, 3, 4):
        physical.extend([[dict(x)] for x in event_groups[code][used[code]:]])
    physical.extend(composites)
    integrities = [{"code": code, "onset": int(rng.integers(85, 570)),
                    "duration": int(rng.integers(20, 61)),
                    "channel": int((block + code) % len(PMUS))} for code in (5, 6, 7)]
    plan = {"physical": physical, "integrity": integrities,
            "quiet_count": 5 + (block >= 15),
            "operating_condition": {"load_scale": float(rng.uniform(.94, 1.06)),
                                    "tau": float(rng.uniform(.35, 1.05)),
                                    "droop": float(rng.uniform(.035, .085))}}
    validate_block_schedule(plan)
    return plan


def simulate_andes_record(truth: list[dict], condition: dict, *, seed: int,
                          noise_seed: int) -> tuple[np.ndarray, dict]:
    """Run one independent full DAE record and return noisy causal 30 Hz PMUs."""
    import andes
    import importlib.metadata
    import csv
    import scipy.linalg

    sys.path.insert(0, str(ROOT / "src"))
    import andes_paired_torque_dec01 as calibration

    andes.config_logger(stream_level=40, file=False)
    s = andes.load(str(calibration.CASE), no_output=True, setup=False)
    lines_by_name = {str(k): i for i, k in enumerate(s.Line.idx.v)}
    gen_bus = [int(x) for x in s.GENROU.bus.v]
    base_p, base_q = np.asarray(s.PQ.p0.v, dtype=float).copy(), np.asarray(s.PQ.q0.v, dtype=float).copy()

    active_physical = [e for e in truth if int(e["code"]) in (1, 2, 3, 4)]
    for j, event in enumerate(active_physical):
        code = int(event["code"])
        duration = int(event["duration"] if "duration" in event else int(event["end"]) - int(event["onset"]))
        start, end = int(event["onset"]) / RATE, (int(event["onset"]) + duration) / RATE
        if code == 1:
            # A finite impedance keeps clearing/reclosure numerically stable on
            # the full network while retaining a measurable bus fault response.
            s.add("Fault", idx=f"V2F{j}", bus=int(event["bus"]), tf=start, tc=end, xf=.10, rf=.01)
        elif code == 2:
            if str(event["line"]) not in lines_by_name:
                raise ValueError(f"unknown ANDES line identifier {event['line']}")
            for suffix, time in (("off", start), ("on", end)):
                s.add("Toggle", idx=f"V2L{j}{suffix}", model="Line", dev=event["line"], t=time)
        elif code == 4:
            fraction = float(event["strength"])
            for field in ("Ppf", "Qpf"):
                s.add("Alter", idx=f"V2LOAD{j}_UP_{field}", model="PQ", dev=event["idx"],
                      src=field, attr="v", t=start, method="*", amount=1 + fraction)
                s.add("Alter", idx=f"V2LOAD{j}_RESTORE_{field}", model="PQ", dev=event["idx"],
                      src=field, attr="v", t=end, method="*", amount=1 / (1 + fraction))
    # ANDES defaults convert PQ loads to constant impedance in TDS.  A scheduled
    # demand increment requires constant-power weight so Ppf/Qpf Alter events
    # act on the chosen bus; the same load law is used for every record.
    s.PQ.config.p2p, s.PQ.config.p2i, s.PQ.config.p2z = 1.0, 0.0, 0.0
    s.PQ.config.q2q, s.PQ.config.q2i, s.PQ.config.q2z = 1.0, 0.0, 0.0
    if not s.setup() or not s.PFlow.run():
        raise RuntimeError("ANDES nominal initialization power flow failed")
    s.PQ.p0.v[:] = base_p * float(condition["load_scale"])
    s.PQ.q0.v[:] = base_q * float(condition["load_scale"])
    if not s.PFlow.run():
        raise RuntimeError("ANDES randomized operating-condition power flow failed")
    equilibrium_load_scale = float(np.sum(s.PQ.p0.v) / np.sum(base_p))
    if not np.isclose(equilibrium_load_scale, condition["load_scale"], atol=1e-10, rtol=0):
        raise AssertionError("ANDES initial load setpoints do not match requested randomized equilibrium")
    ppf_before, qpf_before = np.asarray(s.PQ.Ppf.v, float).copy(), np.asarray(s.PQ.Qpf.v, float).copy()

    gen = s.GENROU
    altered = []
    if getattr(s.Alter, "n", 0):
        alter_callback = s.Alter.t.callback
        def record_alter(is_time):
            result = alter_callback(is_time)
            for i in np.flatnonzero(is_time):
                model = s.__dict__[s.Alter.model.v[i]]
                altered.append({"time_s": float(s.dae.t), "model": s.Alter.model.v[i],
                                "device": s.Alter.dev.v[i], "source": s.Alter.src.v[i],
                                "value": float(model.get(src=s.Alter.src.v[i], idx=s.Alter.dev.v[i], attr=s.Alter.attr.v[i]))})
            return result
        s.Alter.t.callback = record_alter
    standard_update = gen.g_update
    def update_mechanical_and_loads():
        standard_update()
        t = float(s.dae.t)
        for event in active_physical:
            duration = int(event["duration"] if "duration" in event else int(event["end"]) - int(event["onset"]))
            if int(event["code"]) == 3 and int(event["bus"]) in gen_bus:
                if int(event["onset"]) / RATE <= t < (int(event["onset"]) + duration) / RATE:
                    gen.tm.e[gen_bus.index(int(event["bus"]))] += float(event["strength"])
    gen.g_update = update_mechanical_and_loads

    s.TDS.config.fixt = 1
    s.TDS.config.tstep = 1 / 128
    s.TDS.config.tf = 24
    s.TDS.config.no_tqdm = 1
    s.TDS.init()
    if not s.TDS.run() or abs(float(s.dae.t) - 24) > 1e-8:
        raise RuntimeError("ANDES DAE run failed or did not reach 24 seconds")
    if np.any(np.asarray(s.Fault.uf.v, float) != 0):
        raise AssertionError("ANDES fault remained uncleared after its scheduled end")
    for event in active_physical:
        if int(event["code"]) == 2:
            if int(s.Line.u.v[lines_by_name[str(event["line"])]]) != 1:
                raise AssertionError("ANDES branch did not reconnect after its scheduled line event")
    if not np.allclose(s.PQ.Ppf.v, ppf_before, atol=1e-10, rtol=1e-10) or not np.allclose(s.PQ.Qpf.v, qpf_before, atol=1e-10, rtol=1e-10):
        raise AssertionError("ANDES scheduled load increments failed to restore nominal demand")
    ts = s.dae.ts
    t = np.asarray(ts.t, dtype=float)
    if len(t) < 3072 or not np.all(np.diff(t) > 0):
        raise AssertionError("ANDES trajectory lacks stable 128 Hz integration history")
    grid = np.arange(REPORTS) / RATE
    def sample(x):
        x = np.asarray(x)
        return np.column_stack([np.interp(grid, t, col) for col in x.T])
    voltage = sample(ts.y[:, s.Bus.v.a]) * np.exp(1j * sample(np.unwrap(ts.y[:, s.Bus.a.a], axis=0)))
    B, mapping = calibration.terminal_operators(s)
    stochastic = json.loads((calibration.REFERENCE / "stochastic_model.json").read_text())
    current_center = np.array(stochastic["families"]["current_magnitude"]["normalization_center"])
    clean = calibration.clean_measurements(s, voltage, B, current_center)
    opened_current_channels = []
    for event in active_physical:
        if int(event["code"]) != 2:
            continue
        ends = {int(event["a"]), int(event["b"])}
        for j, mapping_row in enumerate(mapping):
            if {int(mapping_row["src"]), int(mapping_row["dst"])} == ends:
                first = int(event["onset"])
                last = int(event["onset"]) + int(event["duration"])
                clean[first:last, j, 2] = current_center[j]
                clean[first:last, j, 3] = 0.0
                opened_current_channels.append({"pmu": f"PMU{PMUS[j]}", "reports": [first, last],
                                                "current_center_A": float(current_center[j]),
                                                "branch_current_A": 0.0, "uses_tap_and_phase_operator": True})
    # Fresh noise per condition/noise block, shared by all matched event arms.
    rng = np.random.default_rng(noise_seed)
    noise = np.zeros_like(clean)
    noise[:, :, 0:2] = rng.normal(0, .001, size=(REPORTS, len(PMUS), 2))
    families = stochastic["families"]
    for field, key in ((2, "current_magnitude"), (3, "current_angle")):
        noise[:, :, field] = calibration.noise_family(families[key], rng)
    noisy = clean + noise
    noisy[:, :, 2] = np.maximum(noisy[:, :, 2], 0)
    noisy[:, :, 3] = (noisy[:, :, 3] + 180) % 360 - 180
    noisy[:, :, 4] = 1.0
    return noisy.astype(np.float32), {"pflow": True, "load_scale": equilibrium_load_scale,
        "tds_end_s": float(s.dae.t), "integrator_step_s": 1 / 128,
        "integration_samples": len(t), "report_samples": len(grid), "event_count": len(active_physical),
        "load_alter_actions": altered, "opened_current_channels": opened_current_channels,
        "faults_cleared": True, "branches_reconnected": True, "load_restored": True,
        "pflow_load_pu_before_tds": float(np.sum(ppf_before)),
        "case_sha256": sha(calibration.CASE), "andes_version": importlib.metadata.version("andes")}


def andes_seven_class_prefix_smoke(seed: int = 193712) -> tuple[np.ndarray, list[dict], dict]:
    """Exercise all seven input classes on 24 s independent ANDES trajectories."""
    andes = __import__("andes")
    catalog = andes_catalog(Path(andes.get_case("ieee39/ieee39_full.xlsx")))
    rng = np.random.default_rng(seed)
    plan = draw_andes_block(catalog, rng, 0, reserved=True)
    condition = plan["operating_condition"]
    by_class = {}
    for row in plan["physical"]:
        for event in row:
            by_class.setdefault(int(event["code"]), (row, event))
    quiet, qa = simulate_andes_record([], condition, seed=seed, noise_seed=seed + 1)
    all_records = [quiet]
    design = [{"arm": "quiet", "truth": [], "block": 0}]
    checks = {"quiet": qa}
    physical = {}
    for code in (1, 2, 3, 4):
        truth, event = by_class[code]
        record, audit = simulate_andes_record(truth, condition, seed=seed + code, noise_seed=seed + 1)
        onset = int(event["onset"])
        delta = float(np.max(np.abs(record[onset:] - quiet[onset:])))
        if delta <= 1e-7:
            raise AssertionError(f"ANDES class {code} had no observed post-event change")
        if not np.array_equal(record[:onset], quiet[:onset]):
            raise AssertionError(f"ANDES class {code} differs from matched control before onset")
        physical[code] = record
        all_records.append(record)
        design.append({"arm": f"class_{code}", "truth": truth, "block": 0})
        checks[str(code)] = {**audit, "matched_prefix_reports": onset, "post_event_max_delta": delta,
                             "source": event["source"]}
        if code == 2 and not audit["opened_current_channels"]:
            raise AssertionError("ANDES smoke line event did not zero a monitored terminal current")
    integrity_rng = np.random.default_rng(seed + 5)
    integrity_items = []
    for code in (5, 6, 7):
        channel = (code + 1) % len(PMUS)
        if code == 6:
            truth, event = by_class[3]
            clean = physical[3].copy()
            onset = max(1, min(REPORTS - 1, int(event["onset"]) + int(integrity_rng.integers(-4, 9))))
            end = min(REPORTS, onset + int(integrity_rng.integers(20, 61)))
            out = clean.copy()
            out[onset:end, channel, :] = 0
            event6 = {"code": 6, "source": event["source"], "pmu": f"PMU{PMUS[channel]}",
                      "onset": min(int(event["onset"]), onset), "end": max(int(event["onset"] + event["duration"]), end),
                      "strength": event["strength"]}
            if not np.array_equal(out[:onset], clean[:onset]) or not np.all(out[onset:end, channel, :] == 0):
                raise AssertionError("ANDES class 6 failed matched-prefix/dropout invariants")
            physical_truth = truth
            integrity_meta = {"mask_onset": onset, "mask_end": end, "matched_seed": seed + 4}
        elif code == 5:
            clean = quiet.copy()
            onset = int(integrity_rng.integers(85, 570))
            end = min(REPORTS, onset + int(integrity_rng.integers(20, 61)))
            out = clean.copy()
            out[onset:end, channel, :] = 0
            event6 = {"code": 5, "source": f"PMU{PMUS[channel]}", "pmu": f"PMU{PMUS[channel]}",
                      "onset": onset, "end": end, "strength": 1.0}
            if not np.array_equal(out[:onset], clean[:onset]) or not np.all(out[onset:end, channel, :] == 0):
                raise AssertionError("ANDES class 5 failed dropout invariants")
            physical_truth, integrity_meta = [], {"mask_onset": onset, "mask_end": end}
        else:
            clean = quiet.copy()
            onset = int(integrity_rng.integers(85, 570))
            end = min(REPORTS, onset + int(integrity_rng.integers(20, 61)))
            amp = float(integrity_rng.uniform(.7, 1.3))
            out = clean.copy()
            out[onset:end, channel, 0] += .015 * amp
            out[onset:end, channel, 2] += 25 * amp
            event6 = {"code": 7, "source": f"PMU{PMUS[channel]}", "pmu": f"PMU{PMUS[channel]}",
                      "onset": onset, "end": end, "strength": 1.0}
            if not np.array_equal(out[onset:end, channel, 1], clean[onset:end, channel, 1]) or not np.array_equal(out[onset:end, channel, 3:], clean[onset:end, channel, 3:]):
                raise AssertionError("ANDES class 7 changed angle or availability")
            physical_truth, integrity_meta = [], {"corrupt_onset": onset, "corrupt_end": end, "amplitude": amp}
        all_records.append(out.astype(np.float32))
        design.append({"arm": f"class_{code}", "truth": [event6], "physical_truth": physical_truth,
                       "integrity": integrity_meta, "block": 0})
        checks[str(code)] = {"source_prefix": "exact clean physical/control trajectory",
                             "onset": onset, "end": end, "channel": channel}
    arr = np.stack(all_records).astype(np.float32)
    if arr.shape != (8, REPORTS, len(PMUS), 5) or not np.isfinite(arr).all() or not np.isin(arr[..., 4], (0., 1.)).all():
        raise AssertionError("ANDES seven-class smoke produced invalid PMUs")
    return arr, design, {"classes": checks, "records": len(arr), "reports": REPORTS,
                         "report_hz": RATE, "condition": condition,
                         "independent_trajectories": 5,
                         "scope": "one representative 24-second development smoke per physical class; class 6 reuses clean generator counterfactual"}


def _integrity_record(clean: np.ndarray, code: int, rng: np.random.Generator, channel: int,
                      physical_truth: list[dict] | None = None) -> tuple[np.ndarray, dict, dict]:
    """Create one integrity class while retaining an immutable clean source copy."""
    source = np.array(clean, copy=True)
    onset = int(rng.integers(85, 570))
    duration = int(rng.integers(20, 61))
    end = min(REPORTS, onset + duration)
    physical_truth = physical_truth or []
    if code == 6 and physical_truth:
        first = min(int(x["onset"]) for x in physical_truth)
        onset = max(1, min(REPORTS - 1, first + int(rng.integers(-4, 9))))
        end = min(REPORTS, onset + duration)
    view = source.copy()
    if code in (5, 6):
        view[onset:end, channel, :] = 0.0
        physical = physical_truth[0] if code == 6 and physical_truth else None
        truth = {"code": code,
                 "source": physical["source"] if physical else f"PMU{PMUS[channel]}",
                 "pmu": f"PMU{PMUS[channel]}",
                 "onset": min(int(physical["onset"]), onset) if physical else onset,
                 "end": max(int(physical["end"]), end) if physical else end,
                 "strength": float(physical.get("strength", 1.0)) if physical else 1.0}
        if not np.all(view[onset:end, channel, :] == 0):
            raise AssertionError("dropout must zero every PMU field including availability")
        meta = {"kind": "dropout" if code == 5 else "torque_dropout", "channel": channel,
                "pmu_source": f"PMU{PMUS[channel]}", "mask_onset": onset, "mask_end": end}
    elif code == 7:
        amp = float(rng.uniform(.7, 1.3))
        view[onset:end, channel, 0] += .015 * amp
        view[onset:end, channel, 2] += 25 * amp
        truth = {"code": 7, "source": f"PMU{PMUS[channel]}", "pmu": f"PMU{PMUS[channel]}",
                 "onset": onset, "end": end, "strength": 1.0}
        if not np.array_equal(view[onset:end, channel, 1], source[onset:end, channel, 1]) or not np.array_equal(view[onset:end, channel, 3:], source[onset:end, channel, 3:]):
            raise AssertionError("corruption must preserve angle and availability")
        meta = {"kind": "corrupt_pmu", "channel": channel, "corrupt_onset": onset,
                "corrupt_end": end, "amplitude": amp}
    else:
        raise ValueError(f"unsupported integrity class {code}")
    return view.astype(np.float32), truth, {**meta, "source_record_sha256": hashlib.sha256(source.tobytes()).hexdigest()}


def _read_block(folder: Path, block: int, *, plant: str, block_seed: int,
                closure_sha256: str) -> tuple[list[np.ndarray], list[np.ndarray], list[dict]] | None:
    directory = folder / "blocks" / f"block_{block:03d}"
    if not directory.exists():
        return None
    seal_path = directory / "block_seal.json"
    if not seal_path.is_file():
        raise RuntimeError(f"incomplete checkpoint block requires manual inspection: {directory}")
    seal = json.loads(seal_path.read_text(encoding="utf-8"))
    if (seal.get("plant") != plant or seal.get("block") != block or
            seal.get("block_seed") != block_seed or seal.get("closure_sha256") != closure_sha256):
        raise RuntimeError(f"checkpoint block provenance differs; refusing reuse: {directory}")
    for name, digest in seal["sha256"].items():
        if sha(directory / name) != digest:
            raise RuntimeError(f"checkpoint block checksum failed: {directory / name}")
    manifest_path = folder / "blocks_manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("plant") != plant or manifest.get("closure_sha256") != closure_sha256:
            raise RuntimeError("checkpoint manifest provenance differs")
        recorded = manifest.get("blocks", {}).get(str(block))
        if recorded is not None and recorded != sha(seal_path):
            raise RuntimeError(f"checkpoint manifest checksum mismatch for block {block}")
    x = np.load(directory / "pmu.npy")
    source = np.load(directory / "source_pmu.npy")
    rows = json.loads((directory / "design.json").read_text(encoding="utf-8"))
    if x.shape[0] != len(rows) or source.shape != x.shape:
        raise RuntimeError(f"checkpoint block array/design mismatch: {directory}")
    return list(x), list(source), rows


def _write_block(folder: Path, block: int, block_seed: int, *, plant: str,
                 closure_sha256: str, records: list[np.ndarray], sources: list[np.ndarray],
                 rows: list[dict]) -> tuple[list[np.ndarray], list[np.ndarray], list[dict]]:
    old = _read_block(folder, block, plant=plant, block_seed=block_seed,
                      closure_sha256=closure_sha256)
    if old is not None:
        seal_sha = sha(folder / "blocks" / f"block_{block:03d}" / "block_seal.json")
        manifest_path = folder / "blocks_manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {
            "plant": plant, "closure_sha256": closure_sha256, "blocks": {}}
        if manifest.get("plant") != plant or manifest.get("closure_sha256") != closure_sha256:
            raise RuntimeError("checkpoint manifest provenance differs")
        prior = manifest["blocks"].get(str(block))
        if prior is not None and prior != seal_sha:
            raise RuntimeError("checkpoint manifest block checksum changed")
        manifest["blocks"][str(block)] = seal_sha
        _json(manifest_path, manifest)
        return old
    root = folder / "blocks"
    root.mkdir(parents=True, exist_ok=True)
    directory = root / f"block_{block:03d}"
    tmp = root / f"block_{block:03d}.building"
    if tmp.exists():
        raise RuntimeError(f"interrupted temporary block exists; refusing overwrite: {tmp}")
    tmp.mkdir()
    np.save(tmp / "pmu.npy", np.stack(records).astype(np.float32))
    np.save(tmp / "source_pmu.npy", np.stack(sources).astype(np.float32))
    _json(tmp / "design.json", rows)
    _json(tmp / "block_seal.json", {
        "plant": plant, "block": block, "block_seed": block_seed,
        "closure_sha256": closure_sha256, "records": len(rows),
        "event_slots": sum(len(r["truth"]) for r in rows),
        "sha256": {name: sha(tmp / name) for name in ("pmu.npy", "source_pmu.npy", "design.json")}})
    tmp.replace(directory)
    seal_sha = sha(directory / "block_seal.json")
    manifest_path = folder / "blocks_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {
        "plant": plant, "closure_sha256": closure_sha256, "blocks": {}}
    if manifest.get("plant") != plant or manifest.get("closure_sha256") != closure_sha256:
        raise RuntimeError("checkpoint manifest provenance differs")
    prior = manifest["blocks"].get(str(block))
    if prior and prior != seal_sha:
        raise RuntimeError("checkpoint manifest block checksum changed")
    manifest["blocks"][str(block)] = seal_sha
    _json(manifest_path, manifest)
    return _read_block(folder, block, plant=plant, block_seed=block_seed,
                       closure_sha256=closure_sha256)


def _final_seal(folder: Path, *, plant: str, seed: int, closure_sha256: str) -> dict | None:
    seal_path = folder / "data_seal.json"
    if not seal_path.is_file():
        return None
    seal = json.loads(seal_path.read_text(encoding="utf-8"))
    if seal.get("plant") != plant or seal.get("seed") != seed or seal.get("closure_sha256") != closure_sha256:
        raise RuntimeError(f"completed panel seal provenance differs: {seal_path}")
    for name, digest in seal["sha256"].items():
        if sha(folder / name) != digest:
            raise RuntimeError(f"completed panel checksum failed: {folder / name}")
    return seal


def _seal_records(folder: Path, records: list[np.ndarray], sources: list[np.ndarray], rows: list[dict],
                  *, plant: str, seed: int, closure: dict, blocks: int) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    existing = _final_seal(folder, plant=plant, seed=seed, closure_sha256=closure["closure_sha256"])
    if existing is not None:
        return existing
    unexpected = [p.name for p in folder.iterdir()
                  if p.name not in ("blocks", "blocks_manifest.json", ".final_building")]
    if unexpected:
        raise FileExistsError(f"refusing to overwrite incomplete final panel artifacts: {unexpected}")
    x = np.stack(records).astype(np.float32)
    src = np.stack(sources).astype(np.float32)
    expected_quiet = 5 * blocks + max(0, blocks - 15)
    expected_records = 13 * blocks + expected_quiet
    if x.shape != (expected_records, REPORTS, len(PMUS), 5) or not np.isfinite(x).all():
        raise AssertionError(f"{plant} PMU panel shape/nonfinite violation: {x.shape}")
    if not np.isin(x[..., 4], (0.0, 1.0)).all():
        raise AssertionError(f"{plant} availability must remain binary")
    if len(sources) != len(rows):
        raise AssertionError("source stream/design row alignment failure")
    summary = validate_panel_design(rows, blocks)
    stage = folder / ".final_building"
    stage.mkdir(exist_ok=True)
    stage_seal_path = stage / "data_seal.json"
    if not stage_seal_path.exists():
        staged_final = [p.name for p in stage.iterdir()]
        if staged_final:
            raise RuntimeError(f"incomplete final staging directory requires inspection: {stage}")
        np.save(stage / "pmu.npy", x)
        np.save(stage / "source_pmu.npy", src)
        _json(stage / "design.json", rows)
        seal = {"schema": 1, "plant": plant, "seed": int(seed), "closure_sha256": closure["closure_sha256"],
                **summary, "PMU_IDS": list(PMUS), "reports": REPORTS, "report_hz": RATE,
                "labels_opened": False,
                "sha256": {name: sha(stage / name) for name in ("pmu.npy", "source_pmu.npy", "design.json")}}
        _json(stage_seal_path, seal)
    else:
        seal = json.loads(stage_seal_path.read_text(encoding="utf-8"))
        if seal.get("plant") != plant or seal.get("seed") != seed or seal.get("closure_sha256") != closure["closure_sha256"]:
            raise RuntimeError("staged final panel provenance differs")
        for name, digest in seal["sha256"].items():
            if sha(stage / name) != digest:
                raise RuntimeError(f"staged final panel checksum failed: {stage / name}")
    for name in ("pmu.npy", "source_pmu.npy", "design.json", "data_seal.json"):
        staged, target = stage / name, folder / name
        if target.exists():
            if sha(target) != sha(staged):
                raise RuntimeError(f"partial final panel file conflicts with staged file: {target}")
            staged.unlink()
        else:
            staged.replace(target)
    stage.rmdir()
    return seal


def _generate_reduced_panel(seed: int, folder: Path, closure: dict, *, blocks: int = 30) -> dict:
    completed = _final_seal(folder, plant="reduced", seed=seed,
                            closure_sha256=closure["closure_sha256"])
    if completed is not None:
        return completed
    sys.path.insert(0, str(ROOT / "src"))
    from weak_fault_bank_trial import simulator
    import rotor_campaign as plant_trial

    sim = simulator()
    all_rows, all_records, all_sources = [], [], []
    used_block_seeds = set()
    for block in range(blocks):
        rng = np.random.default_rng(np.random.SeedSequence([int(seed), block, 2101]))
        plan = draw_block(sim, rng, block, reserved=True)
        condition = plan["operating_condition"]
        block_seed = int(rng.integers(1, 2**31 - 1))
        if block_seed in used_block_seeds:
            raise AssertionError("duplicate reduced block seed")
        used_block_seeds.add(block_seed)
        old_block = _read_block(folder, block, plant="reduced", block_seed=block_seed,
                                closure_sha256=closure["closure_sha256"])
        if old_block is not None:
            x, source_x, rows = old_block
            all_records.extend(x); all_sources.extend(source_x); all_rows.extend(rows)
            continue
        block_records, block_sources, block_rows = [], [], []
        generator_clean = None
        generator_truth = None
        used_seeds = {block_seed}
        with patch.object(plant_trial.plant, "integrate",
                          partial(plant_trial.integrate, tau=condition["tau"], droop=condition["droop"])):
            for j, truth in enumerate(plan["physical"]):
                record = sim.simulate(truth, np.random.default_rng(block_seed)).astype(np.float32)
                block_records.append(record)
                block_sources.append(record.copy())
                block_rows.append({"plant": "reduced", "block": block, "arm": f"physical_{j}",
                                   "truth": truth, "physical_truth": truth,
                                   "operating_condition": condition, "noise_seed": block_seed,
                                   "integrity": None})
                if generator_clean is None and any(int(e["code"]) == 3 for e in truth):
                    generator_clean, generator_truth = record.copy(), truth
            if generator_clean is None:
                raise AssertionError("block has no generator trajectory for class 6 counterfactual")
            quiet_seed = int(rng.integers(1, 2**31 - 1))
            while quiet_seed in used_seeds:
                quiet_seed = int(rng.integers(1, 2**31 - 1))
            used_seeds.add(quiet_seed)
            quiet_source = sim.simulate([], np.random.default_rng(quiet_seed)).astype(np.float32)
            for item in plan["integrity"]:
                code = item["code"]
                clean = generator_clean if code == 6 else quiet_source
                masked, event, meta = _integrity_record(clean, code, rng, item["channel"], generator_truth if code == 6 else None)
                block_records.append(masked)
                block_sources.append(clean.copy())
                block_rows.append({"plant": "reduced", "block": block, "arm": f"integrity_{code}",
                                   "truth": [event], "physical_truth": generator_truth if code == 6 else [],
                                   "operating_condition": condition, "noise_seed": block_seed if code == 6 else quiet_seed,
                                   "integrity": meta})
            for j in range(plan["quiet_count"]):
                qseed = int(rng.integers(1, 2**31 - 1))
                while qseed in used_seeds:
                    qseed = int(rng.integers(1, 2**31 - 1))
                used_seeds.add(qseed)
                record = sim.simulate([], np.random.default_rng(qseed)).astype(np.float32)
                block_records.append(record)
                block_sources.append(record.copy())
                block_rows.append({"plant": "reduced", "block": block, "arm": "quiet", "truth": [],
                                   "physical_truth": [], "operating_condition": condition, "noise_seed": qseed,
                                   "integrity": None})
        checkpoint = _write_block(folder, block, block_seed, plant="reduced",
                                  closure_sha256=closure["closure_sha256"], records=block_records,
                                  sources=block_sources, rows=block_rows)
        x, source_x, rows = checkpoint
        all_records.extend(x); all_sources.extend(source_x); all_rows.extend(rows)
    return _seal_records(folder, all_records, all_sources, all_rows, plant="reduced", seed=seed,
                         closure=closure, blocks=blocks)


def _generate_andes_panel(seed: int, folder: Path, closure: dict, *, workers: int = 1,
                           blocks: int = 30) -> dict:
    completed = _final_seal(folder, plant="andes", seed=seed,
                            closure_sha256=closure["closure_sha256"])
    if completed is not None:
        return completed
    import andes
    andes.config_logger(stream_level=40, file=False)
    case = Path(andes.get_case("ieee39/ieee39_full.xlsx"))
    catalog = andes_catalog(case)
    all_rows, all_records, all_sources = [], [], []
    from concurrent.futures import ProcessPoolExecutor
    pool = ProcessPoolExecutor(max_workers=workers) if workers > 1 else None
    for block in range(blocks):
        rng = np.random.default_rng(np.random.SeedSequence([int(seed), block, 3101]))
        plan = draw_andes_block(catalog, rng, block, reserved=True)
        condition = plan["operating_condition"]
        block_noise_seed = int(rng.integers(1, 2**31 - 1))
        old_block = _read_block(folder, block, plant="andes", block_seed=block_noise_seed,
                                closure_sha256=closure["closure_sha256"])
        if old_block is not None:
            x, source_x, rows = old_block
            all_records.extend(x); all_sources.extend(source_x); all_rows.extend(rows)
            continue
        used_seeds = {block_noise_seed}
        qseed = int(rng.integers(1, 2**31 - 1))
        while qseed in used_seeds:
            qseed = int(rng.integers(1, 2**31 - 1))
        used_seeds.add(qseed)
        quiet_seeds = []
        for _ in range(plan["quiet_count"]):
            q = int(rng.integers(1, 2**31 - 1))
            while q in used_seeds:
                q = int(rng.integers(1, 2**31 - 1))
            used_seeds.add(q)
            quiet_seeds.append(q)
        tasks = ([(truth, condition, block_noise_seed + j + 1, block_noise_seed)
                  for j, truth in enumerate(plan["physical"])] +
                 [([], condition, qseed, qseed)] +
                 [([], condition, q, q) for q in quiet_seeds])
        # Each solver gets a fresh ANDES System.  Process isolation permits
        # independent trajectories to run concurrently without shared DAE state.
        results = list(pool.map(_andes_record_task, tasks, chunksize=1)) if pool else [
            _andes_record_task(task) for task in tasks]
        block_records, block_sources, block_rows = [], [], []
        physical_results = results[:len(plan["physical"])]
        quiet_source, quiet_audit = results[len(plan["physical"])]
        quiet_controls = results[len(plan["physical"]) + 1:]
        generator_i = next((i for i, truth in enumerate(plan["physical"])
                            if any(int(e["code"]) == 3 for e in truth)), None)
        if generator_i is None:
            raise AssertionError("ANDES block has no generator trajectory for class 6 counterfactual")
        gen_truth = plan["physical"][generator_i]
        generator_clean = physical_results[generator_i][0].copy()
        for j, (truth, (record, audit)) in enumerate(zip(plan["physical"], physical_results)):
            block_records.append(record)
            block_sources.append(record.copy())
            block_rows.append({"plant": "andes", "block": block, "arm": f"physical_{j}",
                               "truth": truth, "physical_truth": truth,
                               "operating_condition": condition, "noise_seed": block_noise_seed,
                               "simulation_audit": audit, "integrity": None})
        for item in plan["integrity"]:
            code = int(item["code"])
            clean = generator_clean if code == 6 else quiet_source
            masked, event, meta = _integrity_record(clean, code, rng, int(item["channel"]), gen_truth if code == 6 else None)
            block_records.append(masked)
            block_sources.append(clean.copy())
            block_rows.append({"plant": "andes", "block": block, "arm": f"integrity_{code}",
                               "truth": [event], "physical_truth": gen_truth if code == 6 else [],
                               "operating_condition": condition, "noise_seed": block_noise_seed if code == 6 else qseed,
                               "simulation_audit": quiet_audit if code != 6 else physical_results[generator_i][1],
                               "integrity": meta})
        for j, (record, audit) in enumerate(quiet_controls):
            block_rows.append({"plant": "andes", "block": block, "arm": "quiet", "truth": [],
                               "physical_truth": [], "operating_condition": condition,
                               "noise_seed": quiet_seeds[j], "simulation_audit": audit, "integrity": None})
            block_records.append(record); block_sources.append(record.copy())
        checkpoint = _write_block(folder, block, block_noise_seed, plant="andes",
                                  closure_sha256=closure["closure_sha256"], records=block_records,
                                  sources=block_sources, rows=block_rows)
        x, source_x, rows = checkpoint
        all_records.extend(x); all_sources.extend(source_x); all_rows.extend(rows)
    if pool:
        pool.shutdown(wait=True)
    return _seal_records(folder, all_records, all_sources, all_rows, plant="andes", seed=seed,
                         closure=closure, blocks=blocks)


def _andes_record_task(task) -> tuple[np.ndarray, dict]:
    truth, condition, seed, noise_seed = task
    return simulate_andes_record(truth, condition, seed=seed, noise_seed=noise_seed)


def _generate_pair(seed: int, *, closure_manifest: Path, output: Path | None,
                   blocks: int, workers: int, qualification: bool) -> dict:
    """Shared, resume-safe paired-panel assembly behind both public entries."""
    if not closure_manifest.is_file():
        raise RuntimeError("primary panel generation is locked: frozen closure manifest is missing")
    closure = json.loads(closure_manifest.read_text(encoding="utf-8"))
    if closure.get("status") != "frozen" or not closure.get("closure_sha256"):
        raise RuntimeError("primary panel generation is locked until status=frozen with a closure hash")
    panel_root = Path(output) if output is not None else OUT / ("qualification" if qualification else "primary")
    panel_root.mkdir(parents=True, exist_ok=True)
    top_seal = panel_root / "panel_seal.json"
    if top_seal.is_file():
        old = json.loads(top_seal.read_text(encoding="utf-8"))
        if old.get("closure_sha256") != closure["closure_sha256"] or old.get("seed") != int(seed):
            raise RuntimeError("completed paired panel has different seed or closure provenance")
        for plant, payload in old["plants"].items():
            child_dir = panel_root / plant
            seal = _final_seal(child_dir, plant=plant, seed=payload["seed"],
                               closure_sha256=closure["closure_sha256"])
            if seal is None:
                raise RuntimeError(f"top panel seal points to missing {plant} child seal")
        return old
    protocol_src = OUT / "protocol_inputs" / "protocol.json"
    if not protocol_src.is_file():
        raise RuntimeError("shared protocol input is missing; run preflight before generation")
    protocol_dst = panel_root / "protocol.json"
    if protocol_dst.exists():
        if sha(protocol_dst) != sha(protocol_src):
            raise RuntimeError("existing panel protocol differs; refusing overwrite")
    else:
        protocol_dst.write_bytes(protocol_src.read_bytes())
    child = np.random.SeedSequence(int(seed)).spawn(2)
    reduced_seed = int(child[0].generate_state(1, dtype=np.uint32)[0])
    andes_seed = int(child[1].generate_state(1, dtype=np.uint32)[0])
    reduced = _generate_reduced_panel(reduced_seed, panel_root / "reduced", closure, blocks=blocks)
    worker_count = max(1, int(workers))
    andes_seal = _generate_andes_panel(andes_seed, panel_root / "andes", closure,
                                       workers=worker_count, blocks=blocks)
    summary = {"schema": 1, "seed": int(seed), "closure_sha256": closure["closure_sha256"],
               "protocol_sha256": sha(protocol_dst), "plants": {"reduced": reduced, "andes": andes_seal},
               "blocks": blocks, "qualification": qualification, "labels_opened": False}
    _json(top_seal, summary)
    print(json.dumps({"output": str(panel_root), "records_per_plant": reduced["records"],
                      "reduced_seed": reduced_seed, "andes_seed": andes_seed,
                      "andes_workers": worker_count, "blocks": blocks,
                      "closure_sha256": closure["closure_sha256"]}, indent=2))
    return summary


def generate_panel(seed: int, *, closure_manifest: Path, output: Path | None = None,
                   andes_workers: int = 4) -> dict:
    """Generate both sealed 30-block primary panels, only after closure freeze."""
    return _generate_pair(seed, closure_manifest=closure_manifest, output=output,
                          blocks=30, workers=andes_workers, qualification=False)


def generate_qualification_panel(seed: int, *, closure_manifest: Path,
                                 output: Path | None = None, andes_workers: int = 4) -> dict:
    """Generate one reserved 18-record/17-event qualification block per plant."""
    return _generate_pair(seed, closure_manifest=closure_manifest, output=output,
                          blocks=1, workers=andes_workers, qualification=True)


def main() -> None:
    """Run only the small reduced development smoke and write protocol inputs."""
    for name in ("development", "preflight", "protocol_inputs"):
        (OUT / name).mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(ROOT / "src"))
    from weak_fault_bank_trial import simulator

    rng = np.random.default_rng(24012026)
    sim = simulator()
    import rotor_campaign as plant_trial
    schedule = draw_block(sim, rng, 0)
    op = schedule["operating_condition"]

    def simulate(truth, seed):
        with patch.object(plant_trial.plant, "integrate",
                          partial(plant_trial.integrate, tau=op["tau"], droop=op["droop"])):
            return sim.simulate(truth, np.random.default_rng(seed))

    rows = []
    records = []
    for index, truth in enumerate(schedule["physical"]):
        arr = simulate(truth, 100000 + index)
        if arr.shape != (REPORTS, len(PMUS), 5) or not np.isfinite(arr).all():
            raise AssertionError("reduced smoke emitted malformed PMU record")
        records.append(arr.astype(np.float32))
        rows.append({"block": 0, "arm": f"physical_{index}", "truth": truth,
                     "operating_condition": schedule["operating_condition"], "labels_opened": False})
    quiet_source = simulate([], 200000).astype(np.float32)
    for item in schedule["integrity"]:
        code, channel = item["code"], item["channel"]
        onset = item["onset"]
        end = min(REPORTS, onset + item["duration"])
        if code == 6:
            gi = next(i for i, row in enumerate(rows)
                      if row["truth"] and int(row["truth"][0]["code"]) == 3)
            clean = records[gi].copy()
            phys = rows[gi]["truth"]
            first = int(phys[0]["onset"])
            onset = max(1, min(REPORTS - 1, first + int(rng.integers(-4, 9))))
            end = min(REPORTS, onset + item["duration"])
            out = clean.copy()
            out[onset:end, channel, :] = 0
            truth = [dict(code=6, source=phys[0]["source"], pmu=f"PMU{PMUS[channel]}",
                          onset=min(first, onset), end=max(int(phys[0]["end"]), end), strength=phys[0]["strength"])]
            if not np.array_equal(out[:onset], clean[:onset]):
                raise AssertionError("class 6 altered its clean prefix")
            phys_truth = phys
        elif code == 5:
            clean = quiet_source.copy()
            out = clean.copy()
            out[onset:end, channel, :] = 0
            truth = [dict(code=5, source=f"PMU{PMUS[channel]}", pmu=f"PMU{PMUS[channel]}",
                          onset=onset, end=end, strength=1.0)]
            phys_truth = []
        else:
            clean = quiet_source.copy()
            out = clean.copy()
            amp = float(rng.uniform(.7, 1.3))
            out[onset:end, channel, 0] += .015 * amp
            out[onset:end, channel, 2] += 25.0 * amp
            if not np.array_equal(out[onset:end, channel, 1], clean[onset:end, channel, 1]) or not np.array_equal(out[onset:end, channel, 3:], clean[onset:end, channel, 3:]):
                raise AssertionError("class 7 changed angle or availability")
            truth = [dict(code=7, source=f"PMU{PMUS[channel]}", pmu=f"PMU{PMUS[channel]}",
                          onset=onset, end=end, strength=1.0)]
            phys_truth = []
        records.append(out.astype(np.float32))
        rows.append({"block": 0, "arm": f"integrity_{code}", "truth": truth,
                     "physical_truth": phys_truth, "integrity_spec": item, "labels_opened": False})
    for j in range(schedule["quiet_count"]):
        arr = simulate([], 300000 + j)
        records.append(arr.astype(np.float32))
        rows.append({"block": 0, "arm": "quiet", "truth": [], "labels_opened": False})
    dev = OUT / "development"
    np.save(dev / "reduced_smoke_pmu.npy", np.stack(records))
    _json(dev / "reduced_smoke_design.json", rows)
    counts = {str(c): sum(sum(int(e["code"]) == c for e in r["truth"]) for r in rows) for c in range(1, 8)}
    _json(dev / "reduced_smoke_seal.json", {
        "records": len(rows), "physical_event_slots": sum(len(r["truth"]) for r in rows),
        "class_counts": counts, "quiet": sum(not r["truth"] for r in rows),
        "pmu_shape": list(np.load(dev / "reduced_smoke_pmu.npy", mmap_mode="r").shape),
        "pmu_sha256": sha(dev / "reduced_smoke_pmu.npy"),
        "design_sha256": sha(dev / "reduced_smoke_design.json"),
        "scope": "development smoke; one operating block; no blind or final seeds"})

    reference = ROOT / "output/noise_replay_v2/c03_stage/runtime/model/physics/reference"
    protocol = {
        "schema": 1, "title": "Paired seven-class primary plant panel",
        "plants": ["reduced IEEE-39", "independent ANDES IEEE-39 full DAE"],
        "shared": {"blocks": 30, "records": 555, "event_slots": 510, "quiet": 165,
                   "reports": REPORTS, "report_hz": 30, "pmu_buses": list(PMUS),
                   "class_event_slots_per_block": CLASS_PER_BLOCK,
                   "physical_pairing_per_block": [list(p) for p in PHYSICAL_PAIRS]},
        "independence": "Distinct randomized event schedules and stochastic/noise seeds for each 30-block plant panel; no cross-plant trajectory reuse.",
        "reserved_sites": "primary sources are separate from source-labeled v2 development/training fits. The inherited reduced catalog marks BUS32/BUS35/BUS38 held, but BUS32 and BUS35 have prior ANDES development exposure; BUS36 is not reserved. See reserved_site_overlap.json; do not describe these as never encountered across all historical work.",
        "quiet": "independent clean ambient records; 5 controls in blocks 0-14 and 6 in blocks 15-29",
        "conditions": {"reduced": "fixed calibrated equilibrium; tau and droop vary independently by block, and scheduled load disturbances are randomized increments",
                       "andes": "fresh randomized equilibrium load scale in [0.94,1.06], tau and droop per block; load events apply scheduled positive demand increments at the selected PQ bus"},
        "causality": "720 reports at 30 Hz; estimator input is chronological PMU prefix only; labels/design are separated from input arrays",
        "integrity": {"5": "PMU dropout with all fields including availability set to zero in its randomized interval",
                      "6": "generator physical trajectory duplicated, then PMU dropout applied to duplicate",
                      "7": "PMU value corruption with angles and availability retained"},
        "calibration": {p.name: sha(p) for p in (reference / "terminal_mapping.csv", reference / "stochastic_model.json")},
        "status": "development protocol; closure not frozen; final generation disabled"}
    _json(OUT / "protocol_inputs" / "protocol.json", protocol)
    panel_design = preview_panel_design(simulator(), 84722026)
    _json(OUT / "protocol_inputs" / "development_schedule_preview.json", {
        "design_validation": validate_panel_design(panel_design),
        "seed_scope": "development-only schedule preview; not used for PMU generation or blind seeding",
        "rows": panel_design})
    _json(OUT / "preflight" / "reserved_site_overlap.json", source_overlap_audit())
    event_smoke = andes_event_mechanism_smoke()
    _json(OUT / "preflight" / "andes_event_mechanism_smoke.json", event_smoke)
    andes_array, andes_rows, andes_checks = andes_seven_class_prefix_smoke()
    np.save(OUT / "development" / "andes_smoke_pmu.npy", andes_array)
    _json(OUT / "development" / "andes_smoke_design.json", andes_rows)
    _json(OUT / "development" / "andes_smoke_checks.json", andes_checks)
    _json(OUT / "development" / "andes_smoke_seal.json", {
        "records": len(andes_rows), "reports": REPORTS, "report_hz": RATE,
        "pmu_shape": list(andes_array.shape),
        "class_counts": {str(c): sum(sum(int(e["code"]) == c for e in r.get("truth", [])) for r in andes_rows)
                          for c in range(1, 8)},
        "pmu_sha256": sha(OUT / "development" / "andes_smoke_pmu.npy"),
        "design_sha256": sha(OUT / "development" / "andes_smoke_design.json"),
        "checks_sha256": sha(OUT / "development" / "andes_smoke_checks.json"),
        "scope": andes_checks["scope"]})
    _json(OUT / "preflight" / "status.json", {
        "reduced_smoke": "passed", "andes_full_seven_class_smoke": "passed on representative 24-second trajectories",
        "andes_case": "bundled IEEE39 full case; class-3 torque smoke and native fault/line/load switch smoke passed",
        "andes_version": "2.0.0", "calibration_files_present": True,
        "calibration_caveat": "terminal map metadata marks several CT identities as hypotheses/unverified",
        "paired_materializer": "implemented with block checkpoints; not executed until closure freeze",
        "outstanding": ["frozen closure manifest"],
        "reserved_site_overlap_audit": "output/bayes_v2/preflight/reserved_site_overlap.json",
        "final_seed_or_blind_data_created": False})
    print(json.dumps({"reduced_records": len(rows), "event_slots": sum(len(r["truth"]) for r in rows),
                      "class_counts": counts, "quiet": sum(not r["truth"] for r in rows),
                      "pmu": str(dev / "reduced_smoke_pmu.npy")}, indent=2))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", nargs="?", choices=("development", "qualification", "primary"), default="development")
    parser.add_argument("--seed", type=int)
    parser.add_argument("--closure", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--andes-workers", type=int, default=4)
    args = parser.parse_args()
    if args.mode == "development":
        main()
    else:
        if args.seed is None or args.closure is None:
            parser.error("qualification/primary requires --seed and --closure")
        if args.mode == "qualification":
            generate_qualification_panel(args.seed, closure_manifest=args.closure,
                                        output=args.output, andes_workers=args.andes_workers)
        else:
            generate_panel(args.seed, closure_manifest=args.closure,
                           output=args.output, andes_workers=args.andes_workers)
