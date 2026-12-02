"""Paired physical validation of second-generator torque during recovery.

The trajectories are integrated by ANDES 2.0.0 on its bundled IEEE-39 case.
For each initiating event (a cleared bus fault or a cleared line opening),
each generator site is run twice from the same equilibrium: once with no second
input and once with an actual GENROU shaft-torque increment. No estimator,
validation stream, or fitted template is used.
"""
from __future__ import annotations

import os
for _key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[_key] = "1"

import csv
import hashlib
import importlib.metadata
import json
import sys
from pathlib import Path

import andes
import numpy as np
import psutil

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
OUT = ROOT / "reproducibility" / "torque_validation"
sys.path.insert(0, str(SRC))
import andes_paired_torque_dec01 as cal

PMUS = (2, 5, 6, 10, 19, 22, 29, 39)
RATE = 30
REPORTS = 720
PRIMARY = (180, 210)  # 6–7 s: fault or line outage
SECONDARY = (240, 270)  # 8–9 s: torque during subsequent recovery
SITES = (32, 35, 36, 38)
TORQUE_PU = 0.10
FAULT_BUS = 32
LINE_ENDS = (16, 17)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def event_setup(system, kind: str, line_id: str) -> None:
    start, stop = (x / RATE for x in PRIMARY)
    if kind == "fault":
        system.add("Fault", idx="TV_FAULT", bus=FAULT_BUS, tf=start, tc=stop, xf=.10, rf=.01)
    else:
        system.add("Toggle", idx="TV_LINE_OFF", model="Line", dev=line_id, t=start)
        system.add("Toggle", idx="TV_LINE_ON", model="Line", dev=line_id, t=stop)


def run_one(kind: str, site: int | None, line_id: str, B: np.ndarray, terminals: list[dict], center: np.ndarray):
    andes.config_logger(stream_level=50, file=False)
    s = andes.load(str(cal.CASE), no_output=True, setup=False)
    event_setup(s, kind, line_id)
    if not s.setup() or not s.PFlow.run():
        raise RuntimeError(f"Initial power flow failed: {kind}/{site}")
    g = s.GENROU
    buses = list(map(int, g.bus.v))
    ordinary = g.g_update
    def with_torque():
        ordinary()
        t = float(s.dae.t)
        if site is not None and SECONDARY[0] / RATE <= t < SECONDARY[1] / RATE:
            g.tm.e[buses.index(site)] += TORQUE_PU
    g.g_update = with_torque
    s.TDS.config.fixt = 1
    s.TDS.config.tstep = 1 / 128
    s.TDS.config.tf = 24
    s.TDS.config.no_tqdm = 1
    s.TDS.init()
    if not s.TDS.run() or abs(float(s.dae.t) - 24) > 1e-8:
        raise RuntimeError(f"Integration failed: {kind}/{site}")
    if kind == "fault" and np.any(np.asarray(s.Fault.uf.v, float) != 0):
        raise AssertionError("Fault did not clear")
    if kind == "line" and int(s.Line.u.v[list(s.Line.idx.v).index(line_id)]) != 1:
        raise AssertionError("Line did not reconnect")

    ts = s.dae.ts
    time = np.asarray(ts.t, dtype=float)
    grid = np.arange(REPORTS) / RATE
    def sample(array):
        return np.column_stack([np.interp(grid, time, col) for col in np.asarray(array).T])
    voltage = sample(ts.y[:, s.Bus.v.a]) * np.exp(1j * sample(np.unwrap(ts.y[:, s.Bus.a.a], axis=0)))
    clean = cal.clean_measurements(s, voltage, B, center)

    # Record physical machine variables at the simulator's native 128 Hz grid.
    # GENROU omega is the actual speed state; tm is the actual applied shaft input.
    speed = np.asarray(ts.x[:, g.omega.a], dtype=float)
    tm = np.asarray(ts.y[:, g.tm.a], dtype=float)
    governor = s.TGOV1N
    order = [list(governor.syn.v).index(k) for k in g.idx.v]
    pout = np.asarray(ts.y[:, governor.pout.a][:, order], dtype=float)
    idx = buses.index(site) if site is not None else None
    native_grid = np.arange(0, 24 + 1e-12, 1 / 128)
    # ts.x/y rows may omit the last endpoint; interpolate onto a shared grid.
    native_time = time
    physical = {
        "generator_buses": buses,
        "speed": np.column_stack([np.interp(native_grid, native_time, speed[:, j]) for j in range(speed.shape[1])]),
        "tm": np.column_stack([np.interp(native_grid, native_time, tm[:, j]) for j in range(tm.shape[1])]),
        "pout": np.column_stack([np.interp(native_grid, native_time, pout[:, j]) for j in range(pout.shape[1])]),
    }
    return s, clean, physical, native_grid


def signal_metrics(control: np.ndarray, active: np.ndarray) -> dict:
    # Measurement coordinates are log|V|, angle(V/V0), |I|, angle(I/I0), mask.
    delta = np.asarray(active - control, dtype=float)
    sl_postfault = slice(PRIMARY[1], SECONDARY[0])
    sl_torque = slice(SECONDARY[0], SECONDARY[1] + 45)
    post = delta[sl_postfault, :, :4]
    sig = delta[sl_torque, :, :4]
    # For the voltage-angle channels, the frozen generator noise model uses
    # 0.001 rad iid floor. This is a signal/noise scale, not a fitted threshold.
    angle = sig[:, :, 1]
    sigma = .001
    return {
        "post_fault_or_line_pre_torque_rms_all_report_channels": float(np.sqrt(np.mean(post**2))),
        "torque_window_rms_all_report_channels": float(np.sqrt(np.mean(sig**2))),
        "torque_window_voltage_angle_rms_rad": float(np.sqrt(np.mean(angle**2))),
        "voltage_angle_rms_over_0p001_rad_noise_floor": float(np.sqrt(np.mean(angle**2)) / sigma),
        "max_abs_voltage_angle_delta_rad": float(np.max(np.abs(angle))),
        "rms_by_channel": {
            "log_voltage_magnitude": float(np.sqrt(np.mean(sig[:, :, 0]**2))),
            "voltage_angle_rad": float(np.sqrt(np.mean(sig[:, :, 1]**2))),
            "current_magnitude_A_center_cancels": float(np.sqrt(np.mean(sig[:, :, 2]**2))),
            "current_angle_deg": float(np.sqrt(np.mean(sig[:, :, 3]**2))),
        },
    }


def control_recovery_metrics(control: np.ndarray, physical_control: dict, native_time: np.ndarray) -> dict:
    """Measure primary-event recovery against each control's own initial state."""
    pre_time = native_time < PRIMARY[0] / RATE
    recovery_time = (native_time >= PRIMARY[1] / RATE) & (native_time < SECONDARY[0] / RATE)
    speed = physical_control["speed"]
    speed_base = np.mean(speed[pre_time], axis=0)
    speed_departure = speed[recovery_time] - speed_base[None, :]
    angle_base = np.mean(control[:PRIMARY[0], :, 1], axis=0)
    angle_departure = control[PRIMARY[1]:SECONDARY[0], :, 1] - angle_base[None, :]
    angle_common_removed = angle_departure - np.mean(angle_departure, axis=1, keepdims=True)
    return {
        "baseline": {"pre_event_reports": [0, PRIMARY[0]], "speed_state": "GENROU omega (per unit)",
                     "voltage_angle": "each PMU relative to its own initial phasor; radians"},
        "post_clearance_pre_torque": {"reports": [PRIMARY[1], SECONDARY[0]],
            "all_machine_speed_departure_rms_pu": float(np.sqrt(np.mean(speed_departure**2))),
            "max_abs_machine_speed_departure_pu": float(np.max(np.abs(speed_departure))),
            "pmu_angle_departure_rms_relative_to_own_pre_event_mean_rad": float(np.sqrt(np.mean(angle_departure**2))),
            "pmu_angle_departure_max_abs_rad": float(np.max(np.abs(angle_departure))),
            "pmu_angle_departure_rms_after_removing_per_report_common_phase_rad": float(np.sqrt(np.mean(angle_common_removed**2)))},
    }


def effective_input_metrics(physical_control: dict, physical_active: dict,
                             native_time: np.ndarray, site: int) -> dict:
    """Check the governor-subtracted mechanical input contrast in paired runs."""
    tm_delta = physical_active["tm"] - physical_control["tm"]
    governor_delta = physical_active["pout"] - physical_control["pout"]
    effective_delta = tm_delta - governor_delta
    generator_buses = physical_active["generator_buses"]
    target_index = generator_buses.index(site)
    before = native_time < SECONDARY[0] / RATE
    pulse = (native_time >= SECONDARY[0] / RATE) & (native_time < SECONDARY[1] / RATE)
    after = native_time >= SECONDARY[1] / RATE
    return {
        "quantity": "(GENROU tm active - control) - (TGOV1N pout active - control), pu",
        "target_generator_bus": site,
        "pre_second_onset_max_abs_pu": float(np.max(np.abs(effective_delta[before, target_index]))),
        "during_torque_mean_pu": float(np.mean(effective_delta[pulse, target_index])),
        "during_torque_min_pu": float(np.min(effective_delta[pulse, target_index])),
        "during_torque_max_pu": float(np.max(effective_delta[pulse, target_index])),
        "after_torque_max_abs_pu": float(np.max(np.abs(effective_delta[after, target_index]))),
        "target_interval_s": [SECONDARY[0] / RATE, SECONDARY[1] / RATE],
        "expected": {"pre_second_onset": 0.0, "during_torque": TORQUE_PU},
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    process = psutil.Process()
    available = process.cpu_affinity()
    process.cpu_affinity(available[:1])
    assert len(process.cpu_affinity()) == 1
    static = andes.load(str(cal.CASE), no_output=True, setup=False)
    matches = [str(idx) for idx, a, b in zip(static.Line.idx.v, static.Line.bus1.v, static.Line.bus2.v)
               if {int(a), int(b)} == set(LINE_ENDS)]
    if len(matches) != 1:
        raise RuntimeError(f"Expected unique line {LINE_ENDS}, found {matches}")
    line_id = matches[0]
    B, terminals = cal.terminal_operators(static)
    stochastic = json.loads((cal.REFERENCE / "stochastic_model.json").read_text())
    center = np.asarray(stochastic["families"]["current_magnitude"]["normalization_center"], dtype=float)
    protocol = {
        "plant": "ANDES bundled IEEE-39 full model; native GENROU/TGOV1N; 100 MVA",
        "andes_version": importlib.metadata.version("andes"),
        "case_sha256": sha(cal.CASE),
        "source_sha256": sha(Path(__file__)),
        "calibration_simulator_sha256": sha(SRC / "andes_paired_torque_dec01.py"),
        "terminal_mapping_sha256": sha(cal.REFERENCE / "terminal_mapping.csv"),
        "stochastic_model_sha256": sha(cal.REFERENCE / "stochastic_model.json"),
        "events": {"fault": {"bus": FAULT_BUS, "reports": list(PRIMARY), "rf_pu": .01, "xf_pu": .10},
                   "line": {"ends": list(LINE_ENDS), "device": line_id, "reports": list(PRIMARY), "reconnect": True},
                   "second_torque": {"sites": list(SITES), "reports": list(SECONDARY), "increment_pu": TORQUE_PU}},
        "design": "paired same-event same-equilibrium trajectories, no second torque vs actual GENROU shaft input at each site; deterministic noise-free contrasts",
        "measurement": "eight calibrated PMUs, channels are relative voltage magnitude/angle and terminal current magnitude/angle",
        "sample_rate_hz": RATE,
        "solver_step_s": 1/128,
        "cpu_affinity_count": 1,
        "blas_threads": 1,
        "fit_or_tuning": "none; no validation or blind stream loaded",
    }
    (OUT / "protocol.json").write_text(json.dumps(protocol, indent=2) + "\n", encoding="utf-8")
    traces, summaries, recovery = {}, [], {}
    for kind in ("fault", "line"):
        _, control, physical_control, native_time = run_one(kind, None, line_id, B, terminals, center)
        recovery[kind] = control_recovery_metrics(control, physical_control, native_time)
        for site in SITES:
            _, active, physical_active, _ = run_one(kind, site, line_id, B, terminals, center)
            key = f"{kind}_BUS{site}"
            traces[key] = {
                "pmu_delta": active - control,
                "speed_delta": physical_active["speed"] - physical_control["speed"],
                "shaft_input_delta": physical_active["tm"] - physical_control["tm"],
                "governor_output_delta": physical_active["pout"] - physical_control["pout"],
            }
            ts = SECONDARY[0] / RATE
            te = SECONDARY[1] / RATE
            native_active = (native_time >= ts) & (native_time < te)
            speed_delta = traces[key]["speed_delta"][native_active]
            gen_buses = list(map(int, static.GENROU.bus.v))
            gen_idx = gen_buses.index(site)
            torque_delta = traces[key]["shaft_input_delta"][native_active, gen_idx]
            summaries.append({
                "pair": key,
                "initiating_event": kind,
                "site": site,
                "physical": {
                    "shaft_input_delta_mean_pu_at_target_machine": float(np.mean(torque_delta)),
                    "shaft_input_delta_max_abs_pu_at_target_machine": float(np.max(np.abs(torque_delta))),
                    "target_machine_speed_delta_rms_pu": float(np.sqrt(np.mean(speed_delta[:, gen_idx]**2))),
                    "all_machine_speed_delta_rms_pu": float(np.sqrt(np.mean(speed_delta**2))),
                    "max_abs_all_machine_speed_delta_pu": float(np.max(np.abs(speed_delta))),
                    "governor_subtracted_effective_input": effective_input_metrics(
                        physical_control, physical_active, native_time, site),
                },
                "pmu": signal_metrics(control, active),
            })
            print(f"completed {key}", flush=True)
    np.savez_compressed(OUT / "paired_deltas.npz", **traces)
    summary = {
        "protocol_sha256": sha(OUT / "protocol.json"),
        "paired_deltas_sha256": sha(OUT / "paired_deltas.npz"),
        "no_second_event_recovery": recovery,
        "records": summaries,
        "interpretation": "All conclusions are paired forward-simulation contrasts on one nominal operating point. PMU contrasts are measured against the common no-second-input trajectory. Angle SNR uses the declared 0.001 rad noise floor only; it is not an estimator threshold or detection rate.",
    }
    (OUT / "results.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    lines = ["# ANDES physical torque and recovery validation", "",
             "Reproduce with `python simulators/torque_validation.py`. The design pairs each cleared fault or line outage with a control trajectory that has no second input, then repeats the identical event with a 0.10 pu torque increment applied to GENROU at buses 32, 35, 36, or 38 during reports 240–269. Simulations use one CPU core and one BLAS thread. No estimator is fitted or tuned, and no blind/validation stream is read.", "",
             "The initiating fault is a finite ANDES shunt at bus 32 (reports 180–209); the line event opens and recloses the 16–17 branch over the same reports. The second input occurs after the initiating event has cleared. The simulator record includes actual GENROU speed and shaft input, alongside TGOV1N output and calibrated eight-PMU measurements.", "",
             "## Recovery in no-second-input controls", "",
             "For each initiating event, the no-second-input control is compared with its own pre-event mean (reports 0–179) during post-clearance reports 210–239. Voltage angles are relative to each PMU's initial phasor; the report includes both that measured departure and its value after removing the per-report common phase. Neither is an absolute network phase reference.", "",
             "| Initiating event | Control speed RMS departure (pu) | Control max speed departure (pu) | PMU angle RMS departure (rad) | PMU angle RMS, common phase removed (rad) |", "|---|---:|---:|---:|---:|"]
    for event, row in recovery.items():
        x = row["post_clearance_pre_torque"]
        lines.append(f"| {event} | {x['all_machine_speed_departure_rms_pu']:.6g} | {x['max_abs_machine_speed_departure_pu']:.6g} | {x['pmu_angle_departure_rms_relative_to_own_pre_event_mean_rad']:.6g} | {x['pmu_angle_departure_rms_after_removing_per_report_common_phase_rad']:.6g} |")
    lines += ["", "## Paired results", "",
              "| Initiating event | Torque site | Shaft input mean Δ (pu) | Target speed RMS Δ (pu) | All-machine speed RMS Δ (pu) | PMU voltage-angle RMS Δ (rad) | RMS / 0.001 rad floor | Effective-input max before pulse (pu) | Effective-input mean during pulse (pu) |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r in summaries:
        effective = r["physical"]["governor_subtracted_effective_input"]
        lines.append(f"| {r['initiating_event']} | {r['site']} | {r['physical']['shaft_input_delta_mean_pu_at_target_machine']:.4f} | {r['physical']['target_machine_speed_delta_rms_pu']:.6g} | {r['physical']['all_machine_speed_delta_rms_pu']:.6g} | {r['pmu']['torque_window_voltage_angle_rms_rad']:.6g} | {r['pmu']['voltage_angle_rms_over_0p001_rad_noise_floor']:.2f} | {effective['pre_second_onset_max_abs_pu']:.3g} | {effective['during_torque_mean_pu']:.4f} |")
    lines += ["", "The channel RMS values and maximum PMU excursion are in `results.json`; the full paired PMU/state differences are in `paired_deltas.npz`. The angle noise-floor ratio is descriptive signal scale, not a fitted decision threshold. With one operating point, this study does not establish population-level detectability or source localization. The available RAW0001 digital-twin replay represents its generation episode as an equivalent active/reactive-power pulse; it therefore does not supply independently measured GENROU shaft torque for a direct torque-truth comparison.", ""]
    (OUT / "README.md").write_text("\n".join(lines), encoding="utf-8")
    manifest = {name: sha(OUT / name) for name in ("protocol.json", "paired_deltas.npz", "results.json", "README.md")}
    (OUT / "SHA256.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(OUT), "records": len(summaries), "sha256": manifest}, indent=2), flush=True)


if __name__ == "__main__":
    main()
