"""Reproducible, non-blind ANDES robustness campaign generator.

This module is intentionally separate from the frozen blind-panel generator.
It writes only beneath ``output/review_campaign_20261203`` by default.
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
import hashlib
import importlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import time
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output/review_campaign_20261203"
PMUS = (2, 5, 6, 10, 19, 22, 29, 39)
REPORTS, RATE = 720, 30
THREAD_KEYS = ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS")
for _key in THREAD_KEYS:
    os.environ.setdefault(_key, "1")


def _canonical_hash(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _allow_partial_population(split: str) -> bool:
    """Partial sealed populations are allowed only for non-primary train/cal."""
    return split in {"train", "cal"}


def _population_denominators(planned_rows: list[dict], succeeded_rows: list[dict],
                             failures: list[dict]) -> dict:
    """Count planned/succeeded/failed rows and class events without metrics."""
    failed_rows = [row for failure in failures for row in failure.get("design_rows", [])]
    if len(planned_rows) != len(succeeded_rows) + len(failed_rows):
        raise RuntimeError("campaign denominator mismatch: planned rows do not equal succeeded + failed")
    succeeded_ids = {row["parent"] for row in succeeded_rows}
    failed_ids = {row["parent"] for row in failed_rows}
    if succeeded_ids & failed_ids:
        raise RuntimeError("campaign parent appears in both succeeded and failed populations")
    counts = {}
    for code in range(1, 8):
        def count(rows):
            return sum(1 for row in rows for event in row.get("truth", []) if int(event["code"]) == code)
        counts[str(code)] = {"planned": count(planned_rows), "succeeded": count(succeeded_rows),
                             "failed": count(failed_rows)}
        if counts[str(code)]["planned"] != counts[str(code)]["succeeded"] + counts[str(code)]["failed"]:
            raise RuntimeError(f"class {code} campaign denominator mismatch")
    return {"planned": {"records": len(planned_rows), "parents": len({r["parent"] for r in planned_rows})},
            "succeeded": {"records": len(succeeded_rows), "parents": len(succeeded_ids)},
            "failed": {"records": len(failed_rows), "parents": len(failed_ids)},
            "events_by_class": counts}


def _atomic_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    try:
        with tmp.open("x", encoding="utf-8", newline="\n") as f:
            json.dump(obj, f, indent=2, sort_keys=True, allow_nan=False)
            f.write("\n")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _plants(runtime: Path):
    runtime = Path(runtime).expanduser().resolve()
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(runtime / "src"))
    spec = importlib.util.spec_from_file_location("review_campaign_bootstrap", ROOT / "reproducibility/bootstrap.py")
    if spec is None or spec.loader is None:
        raise ImportError("cannot load reproducibility/bootstrap.py")
    bootstrap = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bootstrap)
    bootstrap.activate(runtime)
    module = importlib.import_module("bayes_v2.plants")
    try:
        Path(module.__file__).resolve().relative_to(runtime / "src")
    except ValueError as exc:
        raise ImportError("plants.py did not load from the selected authenticated runtime") from exc
    return module


def build_design(catalog: dict, *, seed: int, split: str, blocks: int = 1,
                 parents_per_block: int = 20, reserved: bool = False,
                 stress: bool = False, plants_module=None,
                 layout: str = "parents") -> list[dict]:
    """Create deterministic physical parents and controlled instrument overlays.

    ``train``/``cal``/``development_check`` use non-reserved catalog sites;
    ``blind`` uses reserved sites. A parent row is one physical simulation;
    overlay rows refer to that parent and are synthesized after measurement.
    """
    if split not in {"train", "cal", "development_check", "blind"}:
        raise ValueError("split must be train, cal, development_check, or blind")
    if layout not in {"parents", "compact7"}:
        raise ValueError("layout must be parents or compact7")
    if blocks < 1 or parents_per_block < 1:
        raise ValueError("blocks and parents_per_block must be positive")
    if layout == "parents" and parents_per_block < 4:
        raise ValueError("parents layout needs at least four parents per block to include physical classes 1–4")
    global _plants_for_design
    if plants_module is not None:
        _plants_for_design = plants_module
    if _plants_for_design is None:
        raise RuntimeError("build_design needs plants_module to draw verified ANDES assets")
    rows: list[dict] = []
    for block in range(blocks):
        rng = np.random.default_rng(np.random.SeedSequence([int(seed), block, _split_code(split)]))
        # This routine retains the validated event classes, source, onset/end,
        # and event pairing logic already used by the ANDES plant implementation.
        plan = _plants_draw_only(catalog, rng, block, reserved)
        if layout == "compact7":
            rows.extend(_compact7_block(plan, rng, split, block, stress))
            continue
        templates = {code: [event for record in plan["physical"] for event in record
                            if int(event["code"]) == code] for code in range(1,5)}
        if any(not values for values in templates.values()):
            raise RuntimeError("ANDES block lacks one or more physical class asset pools")
        class_cursor = {code: 0 for code in range(1,5)}
        for index in range(parents_per_block):
            code = (index % 4) + 1
            options = templates[code]
            event = dict(options[class_cursor[code] % len(options)])
            class_cursor[code] += 1
            if "end" not in event:
                event["end"] = int(event["onset"]) + _event_duration(event)
            cond_rng = np.random.default_rng(np.random.SeedSequence([int(seed), block, index, 811]))
            condition = {"load_scale": float(cond_rng.uniform(.94, 1.06))}
            if stress:
                # Per-parent deterministic multipliers are applied by the solver wrapper.
                inertia = float(cond_rng.uniform(.8, 1.2))
                control_time = float(cond_rng.uniform(.8, 1.2))
                control_gain = float(cond_rng.uniform(.8, 1.2))
                zip_mix = float(cond_rng.uniform(0, 1))
            else:
                inertia = control_time = control_gain = 1.0
                zip_mix = 0.0
            parent = f"{split}-b{block:03d}-p{index:04d}"
            parent_row = {"split": split, "block": block, "parent": parent,
                         "arm": "physical", "truth": [event], "physical_truth": [event],
                         "condition": condition,
                         "stress": {"inertia_scale": inertia, "governor_exciter_time_scale": control_time,
                                    "governor_exciter_gain_scale": control_gain,
                                    "zip_constant_impedance_fraction": zip_mix},
                         "seed": int(rng.integers(1, 2**31-1)),
                         "noise_seed": int(rng.integers(1, 2**31-1))}
            rows.append(parent_row)
            # Class 6 is a PMU dropout aligned to a physical generator event.
            if int(event["code"]) == 3:
                overlay_rng = np.random.default_rng(np.random.SeedSequence([int(seed), block, index, 6, 912]))
                channel = int(overlay_rng.integers(0, len(PMUS)))
                onset = max(1, int(event["onset"]) + int(overlay_rng.integers(-4, 9)))
                end = min(REPORTS, max(int(event["end"]), onset + int(overlay_rng.integers(20, 61))) )
                event_truth = {"code": 6, "source": event["source"], "pmu": f"PMU{PMUS[channel]}",
                               "onset": min(int(event["onset"]), onset), "end": end, "strength": event["strength"]}
                rows.append({"split": split, "block": block, "parent": parent,
                             "arm": "overlay_6", "truth": [event_truth],
                             "physical_truth": [event], "overlay": {"code": 6, "channel": channel,
                                 "onset": onset, "end": end, "amplitude": None},
                             "condition": condition, "stress": parent_row["stress"],
                             "seed": parent_row["seed"], "noise_seed": parent_row["noise_seed"]})
        quiet_id = f"{split}-b{block:03d}-quiet"
        quiet_rng = np.random.default_rng(np.random.SeedSequence([seed, block, 991]))
        qseed, noise_seed = int(quiet_rng.integers(1, 2**31-1)), int(quiet_rng.integers(1,2**31-1))
        qcondition = {"load_scale": float(quiet_rng.uniform(.94,1.06))}
        qstress = _stress_draw(quiet_rng, stress)
        rows.append({"split": split, "block": block, "parent": quiet_id, "arm": "quiet",
                     "truth": [], "physical_truth": [], "condition": qcondition, "stress": qstress,
                     "seed": qseed, "noise_seed": noise_seed})
        for code in (5, 7):
            overlay_rng = np.random.default_rng(np.random.SeedSequence([seed, block, code, 992]))
            channel = int(overlay_rng.integers(0,len(PMUS)))
            onset = int(overlay_rng.integers(85,570))
            end = min(REPORTS,onset+int(overlay_rng.integers(20,61)))
            ev = {"code":code,"source":f"PMU{PMUS[channel]}","pmu":f"PMU{PMUS[channel]}",
                  "onset":onset,"end":end,"strength":1.0}
            rows.append({"split":split,"block":block,"parent":quiet_id,"arm":f"overlay_{code}",
                         "truth":[ev],"physical_truth":[],"overlay":{"code":code,"channel":channel,
                         "onset":onset,"end":end,"amplitude":float(overlay_rng.uniform(.7,1.3)) if code==7 else None},
                         "condition":qcondition,"stress":qstress,"seed":qseed,"noise_seed":noise_seed})
    validate_design(rows, expected_split=split)
    return rows


def validate_design(rows: list[dict], *, expected_split: str | None = None) -> dict:
    """Validate family targets, sensor/source semantics, and parent linkage."""
    if not rows:
        raise ValueError("design is empty")
    class_counts = {str(code): 0 for code in range(1,8)}
    parent_splits: dict[str, str] = {}
    pmu_set = {f"PMU{b}" for b in PMUS}
    for row in rows:
        if expected_split and row.get("split") != expected_split:
            raise ValueError("design row has a different split tag")
        parent = row.get("parent")
        if not parent:
            raise ValueError("design row lacks parent id")
        old = parent_splits.setdefault(parent, row["split"])
        if old != row["split"]:
            raise ValueError("one physical parent appears in multiple splits")
        for event in row.get("truth", []):
            code = int(event["code"])
            class_counts[str(code)] += 1
            if not event.get("source") or not isinstance(event.get("onset"), int) or not isinstance(event.get("end"), int):
                raise ValueError(f"event metadata incomplete: {event}")
            if not (0 <= event["onset"] < event["end"] <= REPORTS):
                raise ValueError(f"event timing out of range: {event}")
            if code == 6:
                if event.get("pmu") not in pmu_set or not row.get("physical_truth") or event["source"] != row["physical_truth"][0]["source"]:
                    raise ValueError("class 6 must retain its physical source and a separate PMU identifier")
            if code in (5,7) and (event.get("pmu") not in pmu_set or event["source"] != event.get("pmu")):
                raise ValueError(f"class {code} source must identify its PMU")
    missing = [code for code, count in class_counts.items() if count == 0]
    if missing:
        raise ValueError(f"design omits class targets: {missing}")
    return {"rows": len(rows), "parents": len(parent_splits), "class_counts": class_counts,
            "split": expected_split, "scope": "design-only validation; no simulation executed"}


def smoke_design(runtime: Path, *, seed: int = 319733) -> dict:
    """Load the pinned ANDES catalog and validate both layouts without DAE runs."""
    plants = _plants(runtime)
    global _plants_for_design
    _plants_for_design = plants
    import andes
    catalog = plants.andes_catalog(Path(andes.get_case("ieee39/ieee39_full.xlsx")))
    normal = build_design(catalog, seed=seed, split="development_check", blocks=1,
                          parents_per_block=8, reserved=False, plants_module=plants)
    compact = build_design(catalog, seed=seed+1, split="development_check", blocks=1,
                           parents_per_block=1, reserved=False, plants_module=plants, layout="compact7")
    return {"andes_version": __import__("importlib.metadata", fromlist=["version"]).version("andes"),
            "catalog_counts": {key: len(catalog[key]) for key in ("buses", "lines", "loads", "generators")},
            "parents_layout": validate_design(normal, expected_split="development_check"),
            "compact7_layout": validate_design(compact, expected_split="development_check"),
            "scope": "catalog/design smoke only; no DAE simulation or PMU records created"}


def _compact7_block(plan: dict, rng: np.random.Generator, split: str, block: int,
                    stress: bool) -> list[dict]:
    """Create three mixed physical arms, one class-6 arm, two quiet overlays, control."""
    pools = {c: [dict(e) for rec in plan["physical"] for e in rec if int(e["code"]) == c]
             for c in (1, 2, 3, 4)}
    if len(pools[1]) < 1 or len(pools[2]) < 1 or len(pools[4]) < 1 or len(pools[3]) < 4:
        raise RuntimeError("ANDES schedule needs fault≥1, line≥1, load≥1, and torque≥4 for compact7")
    torque_choices = pools[3][:3]
    pair_specs = ((pools[1][0], torque_choices[0]), (pools[2][0], torque_choices[1]),
                  (pools[4][0], torque_choices[2]))
    rows = []
    for j, (leading, torque) in enumerate(pair_specs):
        leading, torque = dict(leading), dict(torque)
        duration = _event_duration(torque)
        leading_end = int(leading["end"]) if "end" in leading else int(leading["onset"])+_event_duration(leading)
        torque["onset"] = min(max(int(torque["onset"]), leading_end+35), REPORTS-duration-50)
        torque["duration"], torque["end"] = duration, int(torque["onset"])+duration
        truth = [leading, torque]
        rows.append({"split": split, "block": block, "parent": f"{split}-b{block:03d}-mix{j}",
                     "arm": "physical", "truth": truth, "physical_truth": truth,
                     "condition": {"load_scale": float(rng.uniform(.94,1.06))},
                     "stress": _stress_draw(rng, stress), "seed": int(rng.integers(1,2**31-1)),
                     "noise_seed": int(rng.integers(1,2**31-1))})
    torque = dict(pools[3][3])
    parent, channel = f"{split}-b{block:03d}-class6", int(rng.integers(0,len(PMUS)))
    onset = max(1, int(torque["onset"])-int(rng.integers(0,5)))
    end = min(REPORTS, max(int(torque["end"]) if "end" in torque else int(torque["onset"])+_event_duration(torque), onset+int(rng.integers(20,61))))
    ev = {"code": 6, "source": torque["source"], "pmu": f"PMU{PMUS[channel]}",
          "onset": min(int(torque["onset"]),onset), "end": end, "strength": torque.get("strength",1.0)}
    rows.append({"split": split, "block": block, "parent": parent, "arm": "overlay_6",
                 "truth": [ev], "physical_truth": [torque],
                 "overlay": {"code": 6, "channel": channel, "onset": onset, "end": end, "amplitude": None},
                 "condition": {"load_scale": float(rng.uniform(.94,1.06))}, "stress": _stress_draw(rng,stress),
                 "seed": int(rng.integers(1,2**31-1)), "noise_seed": int(rng.integers(1,2**31-1))})
    parent = f"{split}-b{block:03d}-quiet"
    condition, stress_spec = {"load_scale": float(rng.uniform(.94,1.06))}, _stress_draw(rng,stress)
    qseed, noise_seed = int(rng.integers(1,2**31-1)), int(rng.integers(1,2**31-1))
    rows.append({"split":split,"block":block,"parent":parent,"arm":"quiet","truth":[],"physical_truth":[],
                 "condition":condition,"stress":stress_spec,"seed":qseed,"noise_seed":noise_seed})
    for code in (5,7):
        channel, onset = int(rng.integers(0,len(PMUS))), int(rng.integers(85,570))
        end = min(REPORTS,onset+int(rng.integers(20,61)))
        ev = {"code":code,"source":f"PMU{PMUS[channel]}","pmu":f"PMU{PMUS[channel]}",
              "onset":onset,"end":end,"strength":1.0}
        rows.append({"split":split,"block":block,"parent":parent,"arm":f"overlay_{code}","truth":[ev],
                     "physical_truth":[],"overlay":{"code":code,"channel":channel,"onset":onset,"end":end,
                         "amplitude":float(rng.uniform(.7,1.3)) if code==7 else None},
                     "condition":condition,"stress":stress_spec,"seed":qseed,"noise_seed":noise_seed})
    return rows


def _event_duration(event: dict) -> int:
    if "duration" in event:
        return int(event["duration"])
    if "end" in event:
        return int(event["end"]) - int(event["onset"])
    raise ValueError(f"physical event lacks duration and end: {event}")


def _stress_draw(rng: np.random.Generator, enabled: bool) -> dict:
    if enabled:
        return {"inertia_scale": float(rng.uniform(.8,1.2)),
                "governor_exciter_time_scale": float(rng.uniform(.8,1.2)),
                "governor_exciter_gain_scale": float(rng.uniform(.8,1.2)),
                "zip_constant_impedance_fraction": float(rng.uniform(0,1))}
    return {"inertia_scale":1.,"governor_exciter_time_scale":1.,
            "governor_exciter_gain_scale":1.,"zip_constant_impedance_fraction":0.}


def _split_code(split: str) -> int:
    return {"train": 101, "cal": 103, "development_check": 107, "blind": 109}[split]


def _plants_draw_only(catalog, rng, block, reserved):
    """Draw a plant schedule without loading models or running simulations."""
    # draw_andes_block only needs rotor_projection's frozen held-site manifest.
    return _plants_for_design.draw_andes_block(catalog, rng, block, reserved=reserved)


_plants_for_design = None


def apply_observer(raw: np.ndarray, rng: np.random.Generator | None = None, *, tve_rms: float = 0.0,
                   angular_noise_rms_rad: float = 0.0, correlation: float = 0.65,
                   filter_alpha: float = 1.0) -> tuple[np.ndarray, dict]:
    """Apply causal complex voltage/current errors and a first-order causal filter.

    ``tve_rms`` sets the expected RMS magnitude of the *additional complex
    relative-voltage error before filtering*. It is not rescaled per record.
    The post-filter error is only measured and audited. This is a research
    observer, not a standards-conformant P/M class PMU model.
    """
    x = np.asarray(raw, dtype=np.float64)
    if x.shape != (REPORTS, len(PMUS), 5) or not np.isfinite(x).all():
        raise ValueError("raw must be finite [720,8,5] PMU data")
    if not (0 <= correlation < 1 and 0 < filter_alpha <= 1 and tve_rms >= 0 and angular_noise_rms_rad >= 0):
        raise ValueError("invalid observer parameters")
    if rng is None:
        rng = np.random.default_rng(0)
    if tve_rms == 0 and angular_noise_rms_rad == 0 and filter_alpha == 1:
        return observer_identity(x)
    out = x.copy()
    v = np.exp(x[..., 0] + 1j*x[..., 1])
    cur = x[..., 2] * np.exp(1j*np.deg2rad(x[..., 3]))
    # Stationary unit-variance AR(1), initialized from its stationary law.
    # Innovation amplitude is fixed before the stream; no future sample or
    # per-record normalization feeds back into measurement generation.
    state = np.empty((REPORTS, len(PMUS), 2), dtype=np.float64)
    state[0] = rng.normal(size=(len(PMUS), 2))
    for t in range(1, REPORTS):
        state[t] = correlation*state[t-1] + np.sqrt(1-correlation**2)*rng.normal(size=(len(PMUS), 2))
    complex_noise = (state[..., 0] + 1j*state[..., 1]) * (tve_rms/np.sqrt(2))
    angular = rng.normal(0, angular_noise_rms_rad, v.shape) if angular_noise_rms_rad else 0.0
    v_meas = v * (1 + complex_noise) * np.exp(1j*angular)
    # Current gets the same temporally correlated relative complex perturbation,
    # at a fixed documented 0.5× voltage-error amplitude.
    i_meas = cur * (1 + complex_noise*.5)
    # Causal one-pole filtering, with initialized state at first report.
    vf, iff = v_meas.copy(), i_meas.copy()
    for t in range(1, REPORTS):
        vf[t] = filter_alpha*v_meas[t] + (1-filter_alpha)*vf[t-1]
        iff[t] = filter_alpha*i_meas[t] + (1-filter_alpha)*iff[t-1]
    available = x[..., 4] > 0
    observed_prefilter = float(np.sqrt(np.mean(np.abs(v_meas[available]-v[available])**2 / np.abs(v[available])**2)))
    observed_postfilter = float(np.sqrt(np.mean(np.abs(vf[available]-v[available])**2 / np.abs(v[available])**2)))
    out[..., 0] = np.log(np.maximum(np.abs(vf), 1e-12))
    out[..., 1] = np.angle(vf)
    out[..., 2] = np.abs(iff)
    out[..., 3] = np.rad2deg(np.angle(iff))
    out[..., 4] = x[..., 4]
    out[~available] = 0
    return out.astype(np.float32), {"observer": "correlated complex voltage/current error + causal one-pole filter",
        "voltage_tve_rms_definition": "expected RMS magnitude of additional complex relative-voltage error before filtering; not per-record normalized",
        "voltage_noise_rms_observed_prefilter": observed_prefilter,
        "voltage_error_rms_observed_postfilter": observed_postfilter,
        "target_additional_voltage_error_rms_prefilter": float(tve_rms),
        "angular_noise_rms_rad": float(angular_noise_rms_rad), "temporal_correlation_ar1": float(correlation),
        "causal_filter_alpha": float(filter_alpha), "standards_compliance_claimed": False}


def _apply_overlay(record: np.ndarray, overlay: dict) -> np.ndarray:
    out = np.asarray(record).copy()
    a, b, ch, code = int(overlay["onset"]), int(overlay["end"]), int(overlay["channel"]), int(overlay["code"])
    if code in (5, 6):
        out[a:b, ch, :] = 0.0
    elif code == 7:
        amp = float(overlay["amplitude"])
        out[a:b, ch, 0] += .015*amp
        out[a:b, ch, 2] += 25*amp
    else:
        raise ValueError(f"unsupported instrument overlay class {code}")
    return out


def observer_identity(raw: np.ndarray) -> tuple[np.ndarray, dict]:
    """Return calibrated plant output without additional noise/filtering."""
    x = np.asarray(raw, dtype=np.float32)
    out = x.copy()
    out[out[..., 4] <= 0] = 0
    return out, {"observer": "none; calibrated legacy plant measurement retained",
        "additional_tve_rms": 0.0, "additional_angular_noise_rms_rad": 0.0,
        "causal_filter_alpha": 1.0, "standards_compliance_claimed": False}


def _observer_from_config(raw: np.ndarray, rng: np.random.Generator,
                          config: dict | None) -> tuple[np.ndarray, dict]:
    if config is None or config.get("enabled", True) is False:
        return observer_identity(raw)
    allowed = {"tve_rms", "angular_noise_rms_rad", "correlation", "filter_alpha"}
    extra = set(config) - allowed - {"enabled", "name"}
    if extra:
        raise ValueError(f"unknown observer options: {sorted(extra)}")
    options = {"tve_rms": 0.0, "angular_noise_rms_rad": 0.0, "correlation": 0.65, "filter_alpha": 1.0}
    options.update({k:v for k,v in config.items() if k in allowed})
    result, audit = apply_observer(raw, rng, **options)
    audit["observer_name"] = config.get("name", "custom")
    audit["enabled"] = True
    return result, audit


def _modify_system(s, stress: dict) -> dict:
    """Modify validated ANDES parameter vectors; fail if expected parameters absent."""
    audit = {"requested": dict(stress), "modified": []}
    if stress["inertia_scale"] != 1.0:
        model = s.GENROU
        inertia_param = "M" if "M" in model.params else "H" if "H" in model.params else None
        if inertia_param is None:
            raise RuntimeError("ANDES GENROU inertia parameter (M/H) unavailable; inertia stress cannot be applied")
        inertia = getattr(model, inertia_param)
        before = np.asarray(inertia.v, float).copy()
        inertia.v[:] = (before * stress["inertia_scale"]).tolist()
        audit["modified"].append({"model": "GENROU", "parameter": inertia_param, "before": before.tolist(), "after": np.asarray(inertia.v, float).tolist()})
    mapping = (("TGOV1N", ("T1", "T2", "T3"), stress["governor_exciter_time_scale"], "time"),
               ("IEEEX1", ("TR", "TA", "TC", "TB", "TE", "TF1"), stress["governor_exciter_time_scale"], "time"),
               ("IEEEST", ("T1", "T2", "T3", "T4", "T5", "T6"), stress["governor_exciter_time_scale"], "time"),
               ("TGOV1N", ("R", "Dt"), stress["governor_exciter_gain_scale"], "gain"),
               ("IEEEX1", ("KA", "KF1", "KE"), stress["governor_exciter_gain_scale"], "gain"),
               ("IEEEST", ("KS",), stress["governor_exciter_gain_scale"], "gain"))
    for model_name, params, factor, kind in mapping:
        model = getattr(s, model_name, None)
        if model is None:
            continue
        for name in params:
            if name not in model.params or factor == 1.0:
                continue
            p = getattr(model, name)
            before = np.asarray(p.v, float).copy()
            p.v[:] = (before * factor).tolist()
            audit["modified"].append({"model": model_name, "parameter": name, "kind": kind,
                                      "before": before.tolist(), "after": np.asarray(p.v, float).tolist()})
    if stress["governor_exciter_time_scale"] != 1.0 and not any(x.get("kind") == "time" for x in audit["modified"]):
        raise RuntimeError("ANDES governor/exciter time parameters were not found")
    if stress["governor_exciter_gain_scale"] != 1.0 and not any(x.get("kind") == "gain" for x in audit["modified"]):
        raise RuntimeError("ANDES governor/exciter gain parameters were not found")
    zip_z = float(stress["zip_constant_impedance_fraction"])
    if zip_z:
        # ANDES PQ supports p2p/p2i/p2z and q2q/q2i/q2z model weights.
        pq = s.PQ
        required = ("p2p", "p2i", "p2z", "q2q", "q2i", "q2z")
        if not all(hasattr(pq.config, key) for key in required):
            raise RuntimeError("ANDES PQ ZIP weights unavailable; refusing ZIP stress substitution")
        pq.config.p2p = pq.config.q2q = 1-zip_z
        pq.config.p2i = pq.config.q2i = 0.0
        pq.config.p2z = pq.config.q2z = zip_z
        audit["modified"].append({"model": "PQ", "parameter": "ZIP weights", "after": {k: getattr(pq.config,k) for k in required}})
        # The plant generator resets ZIP to constant-power before TDS.init.
        # Reapply the requested mix at the exact TDS initialization boundary.
        original_init = s.TDS.init
        def init_with_requested_zip(*args, **kwargs):
            pq.config.p2p = pq.config.q2q = 1-zip_z
            pq.config.p2i = pq.config.q2i = 0.0
            pq.config.p2z = pq.config.q2z = zip_z
            return original_init(*args, **kwargs)
        s.TDS.init = init_with_requested_zip
    return audit


def generate_campaign(runtime: Path, *, seed: int, split: str, blocks: int = 1,
                      parents_per_block: int = 20, workers: int = 1, stress: bool = False,
                      output: Path | None = None, resume: bool = True,
                      layout: str = "parents", observer: dict | None = None) -> dict:
    """Generate split rows with per-block atomic checkpoints; failed simulations persist."""
    if workers not in (1, 2):
        raise ValueError("workers must be 1 or 2 to bound memory and CPU use")
    reserved = split == "blind"
    out = Path(output or (OUT / split)).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    plants = _plants(runtime)
    global _plants_for_design
    _plants_for_design = plants
    import andes
    case = Path(andes.get_case("ieee39/ieee39_full.xlsx"))
    catalog = plants.andes_catalog(case)
    rows = build_design(catalog, seed=seed, split=split, blocks=blocks,
                        parents_per_block=parents_per_block, reserved=reserved, stress=stress,
                        plants_module=plants, layout=layout)
    design_path, full_design_path, data_path = out / "design.json", out / "design_full.json", out / "pmu.npy"
    runtime_receipt = Path(runtime).expanduser().resolve() / "runtime_install.json"
    def file_sha(path: Path):
        return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
    configuration = {"schema": 1, "seed": int(seed), "split": split, "reserved": reserved,
        "blocks": int(blocks), "parents_per_block": int(parents_per_block), "stress": bool(stress),
        "layout": layout, "workers_requested": int(workers), "observer_config": observer,
        "runtime_receipt_sha256": file_sha(runtime_receipt),
        "plants_source_sha256": file_sha(Path(runtime).expanduser().resolve()/"src/bayes_v2/plants.py"),
        "simulation_source_sha256": file_sha(Path(runtime).expanduser().resolve()/"src/andes_paired_torque_dec01.py"),
        "retry_source_sha256": file_sha(Path(runtime).expanduser().resolve()/"src/bayes_v3/andes_solver.py")}
    campaign_uid = _canonical_hash(configuration)
    configuration["campaign_uid"] = campaign_uid
    config_path = out / "campaign_config.json"
    if config_path.is_file():
        prior_config = json.loads(config_path.read_text(encoding="utf-8"))
        if prior_config != configuration:
            raise RuntimeError("campaign configuration differs from existing artifacts; preserving them")
    else:
        _atomic_json(config_path, configuration)
    if resume and full_design_path.is_file():
        prior = json.loads(full_design_path.read_text(encoding="utf-8"))
        if _canonical_hash(prior) != _canonical_hash(rows):
            raise RuntimeError("existing full design provenance differs; preserving checkpoint")
    elif full_design_path.exists():
        raise FileExistsError(f"preserving existing full design: {full_design_path}")
    else:
        _atomic_json(full_design_path, rows)
    manifest_path = out / "manifest.json"
    if resume and manifest_path.is_file() and data_path.is_file() and design_path.is_file():
        old = json.loads(manifest_path.read_text(encoding="utf-8"))
        source_path = out / "source_pmu.npy"
        actual = {"pmu_sha256": hashlib.sha256(data_path.read_bytes()).hexdigest(),
                  "source_pmu_sha256": hashlib.sha256(source_path.read_bytes()).hexdigest(),
                  "design_sha256": hashlib.sha256(design_path.read_bytes()).hexdigest(),
                  "full_design_sha256": hashlib.sha256(full_design_path.read_bytes()).hexdigest()}
        if old.get("split") == split and old.get("seed") == int(seed) and old.get("observer_config") == observer and all(old.get(k) == v for k, v in actual.items()):
            return old
        raise RuntimeError("existing completed campaign checksum/provenance mismatch; preserving artifacts")
    records, source_records = [], []
    successful_rows = []
    failures = []
    # Each physical parent simulated once. A per-parent directory checkpoint makes
    # interruption restartable without erasing nonconvergence evidence.
    by_parent: dict[str, list[dict]] = {}
    for row in rows:
        by_parent.setdefault(row["parent"], []).append(row)
    for block in range(blocks):
        stage = out / f"block_{block:03d}.building"
        final = out / f"block_{block:03d}"
        if final.is_dir() and resume:
            seal = json.loads((final / "seal.json").read_text(encoding="utf-8"))
            if (seal.get("campaign_uid") != campaign_uid or
                seal.get("observer_config_sha256") != _canonical_hash(observer)):
                raise RuntimeError(f"checkpoint campaign UID mismatch: {final}")
            arr = np.load(final / "pmu.npy", allow_pickle=False)
            if hashlib.sha256((final / "pmu.npy").read_bytes()).hexdigest() != seal["pmu_sha256"]:
                raise RuntimeError(f"checkpoint checksum mismatch: {final}")
            src_arr = np.load(final / "source_pmu.npy", allow_pickle=False)
            if hashlib.sha256((final / "source_pmu.npy").read_bytes()).hexdigest() != seal["source_pmu_sha256"]:
                raise RuntimeError(f"source checkpoint checksum mismatch: {final}")
            if hashlib.sha256((final / "design.json").read_bytes()).hexdigest() != seal["design_sha256"]:
                raise RuntimeError(f"design checkpoint checksum mismatch: {final}")
            records.extend(arr)
            source_records.extend(src_arr)
            successful_rows.extend(json.loads((final / "design.json").read_text(encoding="utf-8")))
            failures.extend(seal.get("failures", []))
            if seal.get("failures") and not _allow_partial_population(split):
                raise RuntimeError(f"checkpoint block {block} records nonconverged parents; see {final / 'seal.json'}")
            continue
        if stage.exists() and not resume:
            raise RuntimeError(f"interrupted staging directory requires resume: {stage}")
        stage.mkdir(exist_ok=True)
        block_records, block_sources, block_rows, block_failures = [], [], [], []
        for parent_index, (parent, parent_rows) in enumerate(by_parent.items()):
            if parent_rows[0]["block"] != block:
                continue
            cache = stage / f"parent_{parent_index:05d}.npz"
            receipt_path = stage / f"parent_{parent_index:05d}.json"
            if cache.exists() != receipt_path.exists():
                raise RuntimeError(f"incomplete parent checkpoint requires inspection: {cache}")
            if cache.is_file():
                receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
                if receipt.get("campaign_uid") != campaign_uid or receipt.get("parent") != parent or receipt.get("seed") != parent_rows[0]["seed"]:
                    raise RuntimeError(f"parent checkpoint provenance mismatch: {cache}")
                if receipt.get("status") == "failed":
                    block_failures.append(receipt["failure"])
                    continue
                if hashlib.sha256(cache.read_bytes()).hexdigest() != receipt.get("npz_sha256"):
                    raise RuntimeError(f"parent checkpoint checksum mismatch: {cache}")
                with np.load(cache, allow_pickle=False) as saved:
                    raw, observed = saved["source"], saved["observed"]
                audit, observer_audit = receipt["simulation_audit"], receipt["observer_audit"]
            else:
                rng = np.random.default_rng(np.random.SeedSequence([seed, block, parent_index, 778]))
                parent_row = parent_rows[0]
                t0 = time.perf_counter()
                try:
                    raw, audit = _simulate_one(plants, parent_row, stress)
                    observed, observer_audit = _observer_from_config(raw, rng, observer)
                    tmp_cache = stage / f"parent_{parent_index:05d}.npz.tmp"
                    with tmp_cache.open("xb") as stream:
                        np.savez(stream, source=raw, observed=observed)
                    os.replace(tmp_cache, cache)
                    _atomic_json(receipt_path, {"status": "complete", "parent": parent,
                        "seed": parent_row["seed"], "campaign_uid": campaign_uid,
                        "npz_sha256": hashlib.sha256(cache.read_bytes()).hexdigest(),
                        "elapsed_seconds": float(time.perf_counter()-t0),
                        "simulation_audit": audit, "observer_audit": observer_audit})
                except Exception as exc:
                    failure = {"parent": parent, "error_type": type(exc).__name__, "error": str(exc),
                               "elapsed_seconds": float(time.perf_counter() - t0),
                               "retry_attempts": getattr(exc, "retry_attempts", []), "design_rows": parent_rows}
                    _atomic_json(receipt_path, {"status": "failed", "parent": parent,
                                                "seed": parent_row["seed"], "campaign_uid": campaign_uid,
                                                "failure": failure})
                    block_failures.append(failure)
                    continue
            for row in parent_rows:
                arr = observed if row["arm"] in ("physical", "quiet") else _apply_overlay(observed, row["overlay"])
                block_records.append(arr)
                block_sources.append(raw)
                row["simulation_audit"] = audit
                row["observer_audit"] = observer_audit
                block_rows.append(row)
        arr = np.stack(block_records).astype(np.float32) if block_records else np.zeros((0, REPORTS, len(PMUS), 5), np.float32)
        src_arr = np.stack(block_sources).astype(np.float32) if block_sources else np.zeros((0, REPORTS, len(PMUS), 5), np.float32)
        np.save(stage / "pmu.npy", arr)
        np.save(stage / "source_pmu.npy", src_arr)
        _atomic_json(stage / "design.json", block_rows)
        digest = hashlib.sha256((stage / "pmu.npy").read_bytes()).hexdigest()
        source_digest = hashlib.sha256((stage / "source_pmu.npy").read_bytes()).hexdigest()
        design_digest = hashlib.sha256((stage / "design.json").read_bytes()).hexdigest()
        _atomic_json(stage / "seal.json", {"schema": 1, "split": split, "block": block,
                    "seed": seed, "campaign_uid": campaign_uid, "observer_config": observer,
                    "observer_config_sha256": _canonical_hash(observer),
                    "records_succeeded": len(arr), "failures": block_failures,
                    "pmu_sha256": digest, "source_pmu_sha256": source_digest,
                    "design_sha256": design_digest})
        stage.replace(final)
        records.extend(arr)
        source_records.extend(src_arr)
        successful_rows.extend(block_rows)
        failures.extend(block_failures)
        if block_failures and not _allow_partial_population(split):
            raise RuntimeError(f"ANDES failed to converge for {len(block_failures)} parent(s); exact design, elapsed time, and successful peers are preserved in {final}")
    if design_path.exists() and not resume:
        raise FileExistsError(f"preserving existing campaign design: {design_path}")
    _atomic_json(design_path, successful_rows)
    all_data = np.stack(records).astype(np.float32) if records else np.zeros((0, REPORTS, len(PMUS), 5), np.float32)
    all_source_data = np.stack(source_records).astype(np.float32) if source_records else np.zeros((0, REPORTS, len(PMUS), 5), np.float32)
    if data_path.exists():
        raise FileExistsError(f"preserving existing campaign data: {data_path}")
    np.save(data_path, all_data)
    source_path = out / "source_pmu.npy"
    if source_path.exists():
        raise FileExistsError(f"preserving existing source measurements: {source_path}")
    np.save(source_path, all_source_data)
    population = _population_denominators(rows, successful_rows, failures)
    summary = {"schema": 1, "campaign_uid": campaign_uid, "split": split, "seed": int(seed),
               "population": population, "records_succeeded": len(all_data),
               "failed_parents": population["failed"]["parents"],
               "records_failed": population["failed"]["records"], "failures": failures,
               "workers": workers, "design_sha256": hashlib.sha256(design_path.read_bytes()).hexdigest(),
               "full_design_sha256": hashlib.sha256(full_design_path.read_bytes()).hexdigest(),
               "pmu_sha256": hashlib.sha256(data_path.read_bytes()).hexdigest(),
               "source_pmu_sha256": hashlib.sha256(source_path.read_bytes()).hexdigest(),
               "observer_config": observer,
               "status": ("partial_train_cal; failed designs retained; no redraw or substitution"
                          if failures and _allow_partial_population(split) else
                          "complete; no failures" if not failures else "failed-closed; no partial population")}
    _atomic_json(out / "manifest.json", summary)
    return summary


def _simulate_one(plants, row: dict, stress: bool):
    """Patch model parameters and retry finer steps on the same realization."""
    import andes
    from unittest.mock import patch
    original = andes.load
    audit_box = {}
    def loaded(*args, **kwargs):
        s = original(*args, **kwargs)
        stress_spec = row["stress"] if stress else {"inertia_scale": 1., "governor_exciter_time_scale": 1.,
            "governor_exciter_gain_scale": 1., "zip_constant_impedance_fraction": 0.}
        audit_box["parameter_audit"] = _modify_system(s, stress_spec)
        return s
    task_truth = row.get("physical_truth", row["truth"])
    attempts = []
    record = audit = None
    with patch.object(andes, "load", loaded):
        load_with_parameters = andes.load
        for rate in (128, 256, 512):
            started = time.perf_counter()
            def load_case(*args, **kwargs):
                system = load_with_parameters(*args, **kwargs)
                original_init = system.TDS.init
                def initialize_with_step(*a, **kw):
                    system.TDS.config.tstep = 1/rate
                    return original_init(*a, **kw)
                system.TDS.init = initialize_with_step
                return system
            try:
                with patch.object(andes, "load", load_case):
                    record, audit = plants.simulate_andes_record(task_truth, row["condition"],
                            seed=row["seed"], noise_seed=row["noise_seed"])
                attempts.append({"step_s": 1/rate, "status": "converged",
                                 "elapsed_seconds": time.perf_counter()-started})
                audit["integrator_step_s"] = 1/rate
                audit["retry_attempts"] = attempts
                break
            except RuntimeError as exc:
                attempts.append({"step_s": 1/rate, "status": "failed",
                                 "elapsed_seconds": time.perf_counter()-started, "error": str(exc)})
                if "DAE run failed" not in str(exc) or rate == 512:
                    exc.retry_attempts = attempts
                    raise
        if audit is None:
            error = RuntimeError("no ANDES integration attempt produced a trajectory")
            error.retry_attempts = attempts
            raise error
    audit["parameter_audit"] = audit_box["parameter_audit"]
    if record.shape != (REPORTS, len(PMUS), 5) or not np.isfinite(record).all():
        raise RuntimeError("ANDES returned malformed/nonfinite PMU record")
    return record, audit


def render_observer_variants(source_pmu: np.ndarray | Path, design: list[dict] | Path,
                             variants: dict[str, dict | None], *, output: Path,
                             seed: int = 0) -> dict:
    """Render observer variants from identical saved physical records, without ANDES.

    ``source_pmu`` is the saved pre-observer array whose rows align with design.
    Rows sharing a parent receive exactly the same observer realization before
    their integrity overlay, enabling measurement-ablation comparisons on the
    same native trajectory.
    """
    x = np.load(source_pmu, allow_pickle=False) if isinstance(source_pmu, (str, Path)) else np.asarray(source_pmu)
    rows = json.loads(Path(design).read_text(encoding="utf-8")) if isinstance(design, (str, Path)) else design
    if x.shape != (len(rows), REPORTS, len(PMUS), 5) or not np.isfinite(x).all():
        raise ValueError("source_pmu must be finite [N,720,8,5] and aligned to design")
    root = Path(output).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    result = {}
    groups: dict[str, list[int]] = {}
    for i, row in enumerate(rows):
        groups.setdefault(row["parent"], []).append(i)
    for name, config in variants.items():
        if not name or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-" for ch in name):
            raise ValueError(f"invalid observer variant name: {name!r}")
        target = root / name
        target.mkdir(parents=True, exist_ok=True)
        arr = np.empty_like(x, dtype=np.float32)
        out_rows = [dict(r) for r in rows]
        audits = {}
        for parent, indices in groups.items():
            base = x[indices[0]]
            rng = np.random.default_rng(np.random.SeedSequence([int(seed), _split_code(rows[indices[0]].get("split", "development_check")),
                                                                 int(rows[indices[0]].get("block", 0)), len(audits), 772]))
            measured, audit = _observer_from_config(base, rng, config)
            audits[parent] = audit
            for idx in indices:
                row = rows[idx]
                arr[idx] = measured if row["arm"] in ("physical", "quiet") else _apply_overlay(measured, row["overlay"])
                out_rows[idx]["observer_audit"] = audit
        data_path, design_path = target / "pmu.npy", target / "design.json"
        if data_path.exists() or design_path.exists():
            raise FileExistsError(f"preserving existing observer variant artifacts: {target}")
        np.save(data_path, arr)
        _atomic_json(design_path, out_rows)
        manifest = {"schema": 1, "variant": name, "seed": int(seed), "observer_config": config,
                    "records": len(arr), "source_pmu_sha256": hashlib.sha256(np.ascontiguousarray(x).tobytes()).hexdigest(),
                    "pmu_sha256": hashlib.sha256(data_path.read_bytes()).hexdigest(),
                    "design_sha256": hashlib.sha256(design_path.read_bytes()).hexdigest(),
                    "parent_observer_audits": audits,
                    "scope": "post-measurement observer variant; source physical trajectories shared"}
        _atomic_json(target / "manifest.json", manifest)
        result[name] = manifest
    return result
