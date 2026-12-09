"""Versioned P07 forensic reader with report-resolution event onset proposals."""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import forensic_stress as stress
from cli.forensic_stress import base, topology, NoiseModel, Information
from models.forensic_onset import neighborhood, profile_curve
from models.forensic_dynamic_state import filter_history, moving_coordinates
from models.forensic_pmu import evaluate_until_bounded, phasor_difference
import numpy as np
from scipy.special import logsumexp

BEFORE, AFTER, TORQUE_AFTER = 12, 75, 180
PARENTS = (
    ("electrical", (.0045, -.002), ((172, 1, "BUS29", 1.), (416, 2, "LINE1-39", 1.)), ()),
    ("torque_load", (-.003, .004), ((206, 3, "BUS36", .108), (409, 4, "BUS27", .093)), ()),
    ("load_fault", (.004, .0035), ((174, 4, "BUS21", .115), (418, 1, "BUS35", 1.)), ()),
    ("instrument", (-.005, .003), (), ((196, 5, 22, 34, 1.), (388, 7, 6, 36, 1.06))),
    ("mixed", (.004, -.0035), ((286, 3, "BUS35", .108),), ((290, 5, 19, 29, 1.),)),
    ("quiet", (-.0035, -.0045), (), ()),
)


def catalogue(plant):
    return {**base.PROPOSAL_BANK, 4: tuple(sorted(plant.loads))}


def protocol(plant):
    doc = stress.protocol(plant)
    doc.update(scope="six new 24-second parent schedules, four paired conditions, offline",
               parents=[stress.nominal_parent(plant, row, 946840+i) for i, row in enumerate(PARENTS)])
    for file in ("cli/forensic_onset.py", "models/forensic_onset.py"):
        doc["sources"][file] = base.sha(ROOT / file)
    doc["screen"].update(physical=catalogue(plant), timing_grid=1, pre_reports=BEFORE,
                         ordinary_length=AFTER, torque_length=TORQUE_AFTER,
                         nuisance="intercept and slope in each complete channel",
                         coordinates="diagonal native AR innovation variance for proposals")
    doc["assessment"] = dict(primary="fault and load joint onset/class/site by arm",
        target="both faults and both loads exact in each arm for both readers; report every miss",
        secondary="all seven classes and unmatched calls, both readers; paired by parent",
        boundary="prior failed inertia control and unequal-support unit regression in development",
        rule="score all scheduled records including failures; no tuning after freeze")
    return doc


def training_bank(plant, bank):
    quiet = bank.get([[]])[0][0]
    quiet_noise = [phasor_difference(plant.simulate([], noise_seed=i), quiet) for i in base.TRAIN_NOISE]
    noise = NoiseModel.fit(np.stack(quiet_noise))
    events = [base.Event(base.TEMPLATE_START, code, site)
              for code, sites in catalogue(plant).items() for site in sites]
    arms = bank.get([[plant.spec(e)] for e in events])
    shapes = {(e.code, e.source): phasor_difference(item[0], quiet)
              for e, item in zip(events, arms, strict=True)}
    shapes.update(stress.templates_for_bias())
    templates = {}
    for identity, response in shapes.items():
        after = TORQUE_AFTER if identity[0] == 3 else AFTER
        values = noise.innovations(response, np.ones_like(response, dtype=bool))
        templates[identity] = (values / np.sqrt(noise.covariance.diagonal()))[
            base.TEMPLATE_START-BEFORE:base.TEMPLATE_START+after]
    return quiet, noise, templates


def propose(plant, bank, measured, quiet, noise, templates):
    observed = stress.observability_mask(measured)
    # Both samples used in an AR innovation must exist for this screen.
    usable = observed.copy()
    usable[0] = False
    usable[1:] &= observed[:-1]
    center, bias = quiet, 0.
    phases = []
    for _ in range(2):
        raw = phasor_difference(measured, center) - bias
        innovation = noise.innovations(raw, observed) / np.sqrt(noise.covariance.diagonal())
        curves = {site: profile_curve(innovation, usable, shape, BEFORE, stress.START)
                  for site, shape in templates.items()}
        excluded = phases[0][0] if phases else None
        phase = neighborhood(curves, excluded, base.MIN_SEPARATION, base.NEIGHBORHOOD, stress.KEEP)
        if phase is None:
            break
        anchor, ranked = phase
        choices = [base.Event(report, *identity) for score, report, identity in ranked]
        phases.append((anchor, choices))
        if len(phases) == 1:
            leader = choices[0]
            center = bank.get([stress.physical_schedule(plant, [leader])])[0][0]
            bias = stress.bias_shape(leader)
    ordered = sorted(phases)
    histories = [()] + [(e,) for _, choices in ordered for e in choices]
    if len(ordered) == 2:
        histories.extend((a, b) for a in ordered[0][1] for b in ordered[1][1])
    return histories, [anchor for anchor, _ in ordered]


def decision_marginals(calls, retained, omitted_bound, winner):
    """Event count and site support including observed gaps and mixed episodes."""
    total = logsumexp(list(retained.values()))
    weights = {i: float(np.exp(ell-total)) for i, ell in retained.items()}

    def interval(predicate):
        p = min(1., sum(w for i, w in weights.items() if predicate(calls[i])))
        return [max(0., float(np.nextafter((1.-omitted_bound)*p, -np.inf))),
                min(1., float(np.nextafter(p+omitted_bound*(1.-p), np.inf)))]

    counts = {str(n): interval(lambda events: len(events) == n)
              for n in sorted({len(events) for events in calls} | {0})}
    diagnoses = []
    for event in calls[winner]:
        def same_episode(row):
            return row["code"] == event["code"] and abs(row["onset"]-event["onset"]) <= 8

        def same_site(row):
            return row["source"] == event["source"] and row.get("pmu") == event.get("pmu")

        diagnoses.append(dict(code=event["code"], source=event["source"], onset=event["onset"],
            pmu=event.get("pmu"), class_and_time=interval(lambda es: any(same_episode(e) for e in es)),
            class_time_all_sites=interval(lambda es: any(same_episode(e) and same_site(e) for e in es))))
    return dict(count=counts, diagnoses=diagnoses)


def evaluate(plant, bank, measured, noise, histories, anchors):
    mask = stress.observability_mask(measured)
    counts = np.bincount([len(h) for h in histories], minlength=3)
    count_prior = np.asarray(base.COUNT_PRIOR) * (counts > 0)
    count_prior /= count_prior.sum()
    prehistory = [topology.nuisance_spec(plant, e, topology.NUISANCE_STRENGTH)
                  for e in topology.NUISANCE]
    schedules = {h: stress.physical_schedule(plant, h) for h in histories}
    centers = dict(zip(histories, bank.get(schedules.values()), strict=True))
    variations = bank.get([events + [p] for events in schedules.values() for p in prehistory])
    n = len(prehistory)
    rows, work = [], []
    for i, h in enumerate(histories):
        center, state, _ = centers[h]
        variation = variations[i*n:(i+1)*n]
        dynamics = [noise.whiten(phasor_difference(report, center), mask) for report, _, _ in variation]
        secants = np.stack([x-state for _, x, _ in variation], axis=-1)[stress.START:]
        bias = np.zeros_like(dynamics[0])
        amplitudes = []
        for event in h:
            if event.code in (3, 4):
                other = tuple(e for e in h if e != event)
                response = phasor_difference(center, centers[other][0])
            elif event.code == 7:
                response = stress.bias_shape(event)
                bias += response
            else:
                continue
            amplitudes.append(base.PRIOR_SD * noise.whiten(response, mask))
        design = np.stack(dynamics + amplitudes, axis=-1)[stress.START:]
        r = noise.whiten(phasor_difference(measured, center)-bias, mask)[stress.START:]
        split = base.PREFIX - stress.START
        left = Information.from_reports(r[:split], design[:split])
        right = Information.from_reports(r[split:], design[split:])
        prior = float(np.log(count_prior[len(h)] / counts[len(h)]))
        upper = prior + left.posterior(1.)[2] + right.maximum_log_likelihood()
        upper += 1e-8 * (1. + left.energy + right.energy)
        rows.append(dict(events=[stress.spec(plant, e) for e in h], prior=prior,
                         moving=prior+(left+right).posterior(1.)[2], upper=upper,
                         fixed=prior+Information.from_reports(r, design[:, :, n:]).posterior(1.)[2]))
        work.append((r, design, secants))
    recursions = {}

    def expand(i):
        r, design, secants = work[i]
        chart = moving_coordinates(secants, design.shape[-1]-n)
        result = filter_history(r, design, chart, topology.history_edges(histories[i], plant), stress.START)
        recursions[i] = result
        value = rows[i]["prior"] + result["log_likelihood"]
        if not np.isclose(value, rows[i]["moving"], rtol=2e-8, atol=2e-8):
            raise ArithmeticError("recursive evidence disagrees with batch")
        return value

    kept, bound, log_bound = evaluate_until_bounded([row["upper"] for row in rows], expand, base.TOLERANCE)
    exact = np.array([row["moving"] for row in rows])
    winner = max(kept, key=kept.__getitem__)
    missing = [i for i in range(len(rows)) if i not in kept]
    actual = float(logsumexp(exact[missing]) - logsumexp(exact)) if missing else None
    if winner != exact.argmax() or (actual is not None and actual > log_bound + 1e-7):
        raise ArithmeticError("exhaustive check failed")
    gaps = stress.dropouts(measured)
    calls = [stress.compose(row["events"], gaps) for row in rows]
    result = recursions[winner]
    return dict(anchors=anchors, histories=rows, missing_streams=gaps,
                switching_state=calls[winner],
                fixed_native_states=calls[int(np.argmax([row["fixed"] for row in rows]))],
                moving_marginals=decision_marginals(calls, kept, bound, winner),
                state=dict(mean=result["coefficients"].tolist(), covariance=result["covariance"].tolist(),
                           switches=result["switches"], native_dimension=work[winner][2].shape[1]),
                pruning=dict(bound=bound, kept=list(kept), candidates=len(rows),
                             log_bound=log_bound if missing else None, log_actual=actual,
                             exhaustive_map_agrees=True))


def reconstruct(plant, freeze, inputs, output, workers):
    manifest = stress.json_read(inputs / "inputs.json")
    if manifest["freeze_sha256"] != base.sha(freeze):
        raise ValueError("input manifest belongs to a different freeze")
    records = manifest["records"]
    expected = {(arm, row[0]) for arm in stress.ARMS for row in PARENTS}
    if (len(records) != len(expected) or {(r["arm"], r["parent"]) for r in records} != expected
            or any(r["record"] != r["arm"]+"_"+r["parent"] for r in records)):
        raise ValueError("incomplete or ambiguous paired input manifest")
    output.mkdir(parents=True, exist_ok=False)
    started = perf_counter()
    sealed = []
    with ProcessPoolExecutor(workers, initializer=stress.init_worker, initargs=(plant.runtime,)) as pool:
        bank = stress.NativeBank(pool, output / "native_cache")
        quiet, noise, templates = training_bank(plant, bank)
        for row in records:
            name = row["record"]
            print(name, flush=True)
            try:
                if "failure" in row:
                    raise RuntimeError(row["failure"])
                path = inputs / (name+".npy")
                if base.sha(path) != row["sha256"]:
                    raise IOError(f"input hash differs for {name}")
                measured = np.load(path, allow_pickle=False)
                histories, anchors = propose(plant, bank, measured, quiet, noise, templates)
                result = evaluate(plant, bank, measured, noise, histories, anchors)
            except (RuntimeError, ValueError, ArithmeticError, AssertionError, np.linalg.LinAlgError) as exc:
                result = dict(failure=repr(exc), switching_state=[], fixed_native_states=[])
            path = output / (name+".json")
            stress.json_write(path, result)
            sealed.append(dict(record=name, arm=row["arm"], parent=row["parent"], sha256=base.sha(path)))
        audit = [dict(events=json.loads(identity), native=trace[2]) for identity, trace in bank.cache.items()]
    stress.json_write(output / "native_audit.json", audit)
    stress.json_write(output / "seal.json", dict(freeze_sha256=base.sha(freeze),
        inputs_sha256=base.sha(inputs / "inputs.json"), predictions=sealed, native_schedules=len(audit),
        native_audit_sha256=base.sha(output / "native_audit.json"), wall_seconds=perf_counter()-started))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("freeze", "generate", "reconstruct", "score"))
    parser.add_argument("--freeze", type=Path, required=True)
    parser.add_argument("--runtime", type=Path, default=ROOT / "output/reproducibility/runtime")
    parser.add_argument("--inputs", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    plant = base.Plant(args.runtime)
    expected = protocol(plant)
    if args.stage == "freeze":
        stress.json_write(args.freeze, expected)
        return
    if stress.json_read(args.freeze) != json.loads(json.dumps(expected)):
        raise ValueError("code, runtime or configuration differs from freeze")
    if args.stage in ("generate", "reconstruct") and args.inputs is None:
        parser.error("--inputs required")
    if args.stage in ("reconstruct", "score") and args.output is None:
        parser.error("--output required")
    if args.stage == "generate":
        stress.generate(plant, expected, args.freeze, args.inputs, args.workers)
    elif args.stage == "reconstruct":
        reconstruct(plant, args.freeze, args.inputs, args.output, args.workers)
    else:
        stress.score(args.freeze, args.output)


if __name__ == "__main__":
    main()
