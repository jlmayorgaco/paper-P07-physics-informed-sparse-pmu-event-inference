"""Frozen P07 campaign for a moving native state in forensic reconstruction."""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import importlib
import importlib.metadata
import json
import os
from pathlib import Path
import sys
from time import perf_counter
from unittest.mock import patch

for variable in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ.setdefault(variable, "1")

import numpy as np
from scipy.special import logsumexp

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli.forensic_andes import (
    ALTERNATIVES, COUNT_PRIOR, MIN_SEPARATION, NEIGHBORHOOD, PMUS, PREFIX,
    PRIOR_SD, PROPOSAL_BANK, RATE, REPORTS, TEMPLATE_LENGTH, TEMPLATE_START,
    TORQUE_TEMPLATE_LENGTH, TOLERANCE, TRAIN_NOISE, Event, Plant, propose, score_events, sha,
)
from models.forensic_dynamic_state import filter_history, moving_coordinates
from models.forensic_pmu import Information, NoiseModel, evaluate_until_bounded, phasor_difference

START = 45
BRANCH_CANDIDATES = 3
NUISANCE_STRENGTH = .006
NUISANCE = (Event(8, 3, "BUS35"), Event(11, 3, "BUS38"))
TRIALS = (
    ("line_then_torque", 918301, (.004, -.003),
     ((176, 2, "LINE1-39", 1.), (335, 3, "BUS36", .108))),
    ("fault_then_recovery", 918302, (-.004, .003),
     ((213, 1, "BUS29", 1.),)),
    ("no_new_event", 918303, (.003, .005), ()),
)
SOURCE = ("cli/forensic_topology.py", "cli/forensic_andes.py",
          "models/forensic_dynamic_state.py", "models/forensic_pmu.py")


def write_json(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, indent=2, allow_nan=False)
        stream.write("\n")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def nuisance_spec(plant, event, strength):
    return {**plant.spec(event, strength), "duration": 10, "end": event.onset + 10}


def make_protocol(plant):
    return dict(
        scope="fixed development campaign at the nominal IEEE-39 operating point",
        source={path: sha(ROOT / path) for path in SOURCE},
        native=plant.runtime_hashes, case_sha256=plant.case_hash,
        versions={name: importlib.metadata.version(name) for name in ("andes", "numpy", "scipy")},
        observations=dict(pmus=PMUS, rate=RATE, reports=REPORTS, hidden_initial_reports=START),
        screen=dict(proposal_bank=PROPOSAL_BANK, alternatives_before_truncation=ALTERNATIVES,
                    alternatives_per_neighborhood=BRANCH_CANDIDATES, neighborhood=NEIGHBORHOOD,
                    min_separation=MIN_SEPARATION, template_start=TEMPLATE_START,
                    ordinary_reports=TEMPLATE_LENGTH, torque_reports=TORQUE_TEMPLATE_LENGTH),
        dynamic_model=dict(standard_deviation_pu=NUISANCE_STRENGTH, process_noise=0,
                           initialization=[nuisance_spec(plant, e, NUISANCE_STRENGTH)
                                           for e in NUISANCE], amplitude_sd=PRIOR_SD),
        scoring=dict(matching_tolerance_reports=8, prefix_report=PREFIX,
                     prune_tolerance=TOLERANCE, count_prior=COUNT_PRIOR,
                     comparisons=["switching_state", "fixed_native_states"],
                     failed_history="fail the record and retain simulation error"),
        train_noise=list(TRAIN_NOISE),
        records=[dict(name=name, noise_seed=seed, prehistory=[
            nuisance_spec(plant, event, strength) for event, strength in zip(NUISANCE, values, strict=True)],
            truth=[plant.spec(Event(onset, code, site), strength)
                   for onset, code, site, strength in events])
                 for name, seed, values, events in TRIALS],
    )


def verify_protocol(path, plant):
    expected = json.loads(json.dumps(make_protocol(plant)))
    if read_json(path) != expected:
        raise ValueError("configuration or source differs from the frozen protocol")
    return expected


def generate(plant, protocol_path, folder):
    protocol = verify_protocol(protocol_path, plant)
    folder.mkdir(parents=True, exist_ok=False)
    rows = []
    for record in protocol["records"]:
        array = plant.simulate(record["prehistory"] + record["truth"], noise_seed=record["noise_seed"])
        # Hide the whole prehistory from the reader. State uncertainty remains.
        array[:START] = 0
        target = folder / f"{record['name']}.npy"
        np.save(target, array, allow_pickle=False)
        rows.append(dict(record=record["name"], sha256=sha(target), physical=plant.audit[-1]))
    write_json(folder / "inputs.json", dict(protocol_sha256=sha(protocol_path), records=rows))


def worker_init(runtime):
    global simulator
    simulator = Plant(runtime)


def native_trace(events):
    """Capture differential state and PMUs along one full nonlinear replay."""
    reporter = importlib.import_module("andes_paired_torque_dec01")
    observe = reporter.clean_measurements
    physical = {}

    def capture(system, voltage, operator, center):
        ts = system.dae.ts
        times = np.asarray(ts.t)
        grid = np.arange(REPORTS) / RATE
        differential = np.flatnonzero(np.asarray(system.dae.Tf) != 0)
        physical["x"] = np.column_stack([np.interp(grid, times, ts.x[:, i]) for i in differential])
        return observe(system, voltage, operator, center)

    with patch.object(reporter, "clean_measurements", capture):
        reports = simulator.simulate(list(events))
    return reports, physical["x"], simulator.audit.pop()["native"]


def history_edges(history, plant):
    return sorted({report for event in history if event.code in (1, 2)
                   for report in (event.onset, plant.spec(event)["end"])})


def trials_for(plant, executor, histories):
    jobs = []
    for history in histories:
        events = [plant.spec(e) for e in history]
        jobs.append(events)
        jobs.extend(events + [nuisance_spec(plant, e, NUISANCE_STRENGTH)] for e in NUISANCE)
    futures = [executor.submit(native_trace, job) for job in jobs]
    results = []
    for job, future in zip(jobs, futures, strict=True):
        try:
            results.append(future.result())
        except Exception as exc:
            raise RuntimeError(f"native replay failed for {job}: {exc}") from exc
    group = 1 + len(NUISANCE)
    return {history: results[i*group:(i+1)*group] for i, history in enumerate(histories)}


def infer(plant, executor, noisy, noise, quiet, templates):
    if noisy.shape != (REPORTS, len(PMUS), 5) or not np.isfinite(noisy).all():
        raise ValueError("invalid PMU report matrix")
    mask = np.repeat(noisy[..., 4] == 1, 4, axis=1)
    first = propose(noise.whiten(phasor_difference(noisy, quiet), mask), templates)
    leader = first[1][0][1]
    continuation = executor.submit(native_trace, [plant.spec(leader)]).result()[0]
    second = propose(noise.whiten(phasor_difference(noisy, continuation), mask), templates, first[0])
    neighborhoods = sorted([first] if second is None else [first, second])
    choices = [[event for _, event in scored[:BRANCH_CANDIDATES]] for _, scored in neighborhoods]
    histories = [()] + [(event,) for group in choices for event in group]
    if len(choices) == 2:
        histories += [(a, b) for a in choices[0] for b in choices[1]]
    print(f"Frozen screen anchors: {[a for a, _ in neighborhoods]}, histories: {len(histories)}", flush=True)
    traces = trials_for(plant, executor, histories)
    counts = np.bincount([len(h) for h in histories], minlength=3)
    prior_count = np.asarray(COUNT_PRIOR) * (counts > 0)
    prior_count /= prior_count.sum()
    cutoff = PREFIX - START
    stats = []
    for h in histories:
        center, state, audit = traces[h][0]
        perturbed = traces[h][1:]
        physical_columns = [noise.whiten(phasor_difference(pm, center), mask)
                            for pm, _, _ in perturbed]
        native_secants = np.stack([x - state for _, x, _ in perturbed], axis=-1)[START:]
        amplitude_columns = [PRIOR_SD * noise.whiten(phasor_difference(
            center, traces[tuple(other for other in h if other != e)][0][0]), mask)
            for e in h if e.code in (3, 4)]
        all_columns = np.stack(physical_columns + amplitude_columns, axis=-1)[START:]
        residual = noise.whiten(phasor_difference(noisy, center), mask)[START:]
        chart = moving_coordinates(native_secants, len(amplitude_columns))
        prefix = Information.from_reports(residual[:cutoff], all_columns[:cutoff])
        suffix = Information.from_reports(residual[cutoff:], all_columns[cutoff:])
        prior = float(np.log(prior_count[len(h)] / counts[len(h)]))
        limit = prior + prefix.posterior(1.)[2] + suffix.maximum_log_likelihood()
        limit += 1e-8 * (1. + prefix.energy + suffix.energy)
        exact = prior + (prefix + suffix).posterior(1.)[2]
        fixed = Information.from_reports(residual, all_columns[..., len(NUISANCE):]).posterior(1.)[2]
        stats.append(dict(limit=limit, exact=exact, fixed=prior + fixed, prior=prior,
                          residual=residual, signatures=all_columns, coordinates=chart,
                          audit=audit, perturbed_audits=[a for _, _, a in perturbed],
                          state_shape=list(state.shape)))
    filtered = {}

    def expand(i):
        row = stats[i]
        result = filter_history(row["residual"], row["signatures"], row["coordinates"],
                                history_edges(histories[i], plant), START)
        filtered[i] = result
        value = row["prior"] + result["log_likelihood"]
        if abs(value - row["exact"]) > 2e-8 * (1. + abs(row["exact"])):
            raise ArithmeticError("moving-coordinate evidence differs from batch evidence")
        return value

    retained, bound, log_bound = evaluate_until_bounded([r["limit"] for r in stats], expand, TOLERANCE)
    exact_values = np.array([row["exact"] for row in stats])
    if np.any(exact_values > np.array([r["limit"] for r in stats]) + 1e-7):
        raise ArithmeticError("native catalogue violated its suffix evidence envelope")
    omitted = [i for i in range(len(histories)) if i not in retained]
    log_actual = float(logsumexp(exact_values[omitted]) - logsumexp(exact_values)) if omitted else None
    if log_actual is not None and log_actual > log_bound + 1e-7:
        raise ArithmeticError("pruned mass violated its a priori bound")
    winner = max(retained, key=retained.__getitem__)
    if winner != int(exact_values.argmax()):
        raise ArithmeticError("moving and exhaustive MAP disagree")
    fixed = int(np.argmax([row["fixed"] for row in stats]))
    return dict(
        neighborhoods=[dict(anchor=anchor, alternatives=[plant.spec(e) for e in events])
                       for (anchor, _), events in zip(neighborhoods, choices, strict=True)],
        switching_state=[plant.spec(e) for e in histories[winner]],
        fixed_native_states=[plant.spec(e) for e in histories[fixed]],
        pruning=dict(tolerance=TOLERANCE, numeric_upper=bound,
                     log10_upper=log_bound / np.log(10) if omitted else None,
                     log10_actual=log_actual / np.log(10) if omitted else None,
                     retained=len(retained), proposed=len(histories), exhaustive_map_agrees=True),
        state=dict(native_differential_coordinates=stats[winner]["state_shape"][1],
                   moving_dimensions=len(NUISANCE),
                   static_amplitudes=len(filtered[winner]["coefficients"]) - len(NUISANCE),
                   coefficients=filtered[winner]["coefficients"].tolist(),
                   covariance=filtered[winner]["covariance"].tolist(),
                   switch_transports=filtered[winner]["switches"],
                   log_likelihood_discrepancy=retained[winner] - stats[winner]["exact"]),
        catalogue=[dict(events=[plant.spec(e) for e in h], exact_state=row["exact"],
                        fixed_state=row["fixed"], upper=row["limit"], audit=row["audit"],
                        perturbed_audits=row["perturbed_audits"]) for h, row in zip(histories, stats, strict=True)],
    )


def reconstruct(plant, protocol_path, inputs, output, workers):
    protocol = verify_protocol(protocol_path, plant)
    sealed = read_json(inputs / "inputs.json")
    if sealed["protocol_sha256"] != sha(protocol_path):
        raise ValueError("inputs belong to a different freeze")
    output.mkdir(parents=True, exist_ok=False)
    start = perf_counter()
    predictions = []
    with ProcessPoolExecutor(workers, initializer=worker_init, initargs=(plant.runtime,)) as executor:
        quiet = executor.submit(native_trace, []).result()[0]
        training = np.stack([phasor_difference(plant.simulate([], noise_seed=seed), quiet)
                             for seed in TRAIN_NOISE])
        noise = NoiseModel.fit(training)
        prototypes = [Event(TEMPLATE_START, code, source)
                      for code, sources in PROPOSAL_BANK.items() for source in sources]
        submitted = [executor.submit(native_trace, [plant.spec(e)]) for e in prototypes]
        full = np.ones((REPORTS, 32), dtype=bool)
        templates = {(e.code, e.source): noise.whiten(phasor_difference(f.result()[0], quiet),
                                                     full)[TEMPLATE_START:]
                     for e, f in zip(prototypes, submitted, strict=True)}
        for entry in sealed["records"]:
            expected = next(r for r in protocol["records"] if r["name"] == entry["record"])
            name = expected["name"]
            print(f"Reconstructing {name}", flush=True)
            source = inputs / f"{name}.npy"
            if sha(source) != entry["sha256"]:
                raise ValueError(f"bad PMU digest for {name}")
            try:
                result = infer(plant, executor, np.load(source, allow_pickle=False), noise, quiet, templates)
            except (ValueError, RuntimeError, ArithmeticError, AssertionError, np.linalg.LinAlgError) as exc:
                result = dict(failure=str(exc), switching_state=[], fixed_native_states=[])
            destination = output / f"{name}.json"
            write_json(destination, result)
            predictions.append(dict(name=name, sha256=sha(destination)))
    write_json(output / "seal.json", dict(protocol_sha256=sha(protocol_path),
                                         inputs_sha256=sha(inputs / "inputs.json"),
                                         wall_seconds=perf_counter() - start, predictions=predictions))


def score(protocol_path, output):
    protocol = read_json(protocol_path)
    seal = read_json(output / "seal.json")
    if seal["protocol_sha256"] != sha(protocol_path):
        raise ValueError("predictions belong to a different freeze")
    records = []
    for entry in seal["predictions"]:
        file = output / f"{entry['name']}.json"
        if sha(file) != entry["sha256"]:
            raise ValueError(f"unsealed prediction {entry['name']}")
        row = read_json(file)
        truth = next(r["truth"] for r in protocol["records"] if r["name"] == entry["name"])
        records.append(dict(record=entry["name"], failure=row.get("failure"),
                            **{key: score_events(row[key], truth)
                               for key in ("switching_state", "fixed_native_states")}))
    keys = ("events", "detected", "correct_class", "exact", "extras")
    totals = {method: {key: sum(row[method][key] for row in records) for key in keys}
              for method in ("switching_state", "fixed_native_states")}
    write_json(output / "scores.json", dict(records=records, totals=totals))
    print(totals, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("freeze", "generate", "reconstruct", "score"))
    parser.add_argument("--protocol", type=Path, required=True)
    parser.add_argument("--runtime", type=Path, default=ROOT / "output/reproducibility/runtime")
    parser.add_argument("--inputs", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    if args.stage in ("generate", "reconstruct") and args.inputs is None:
        parser.error("--inputs is required")
    if args.stage in ("reconstruct", "score") and args.output is None:
        parser.error("--output is required")
    if args.stage == "score":
        score(args.protocol, args.output)
        return
    plant = Plant(args.runtime)
    if args.stage == "freeze":
        write_json(args.protocol, make_protocol(plant))
    elif args.stage == "generate":
        generate(plant, args.protocol, args.inputs)
    else:
        reconstruct(plant, args.protocol, args.inputs, args.output, args.workers)


if __name__ == "__main__":
    main()
