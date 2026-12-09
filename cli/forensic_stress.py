"""Frozen four-arm retrospective ANDES check of all seven P07 classes."""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import sys
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import forensic_andes as base
from cli import forensic_topology as topology

import andes
import numpy as np
from scipy.special import logsumexp

from models.forensic_dynamic_state import filter_history, moving_coordinates
from models.forensic_pmu import Information, NoiseModel, evaluate_until_bounded, phasor_difference

START = topology.START
KEEP, GRID, MIX_RADIUS = 2, 3, 8
BIAS_LENGTH = 36
BIAS = (.015, 25.)
RHO, AR = .001, .65
ARMS = dict(nominal=(1., 0.), noise=(1., RHO), inertia=(1.2, 0.), joint=(1.2, RHO))
PARENTS = (
    ("electrical", (.003, -.004), ((151, 1, "BUS32", 1.), (389, 2, "LINE16-17", 1.)), ()),
    ("mechanical_demand", (-.004, .005), ((184, 3, "BUS35", .106), (393, 4, "BUS27", .10)), ()),
    ("instrument", (.005, .003), (), ((158, 5, 10, 30, 1.), (355, 7, 29, BIAS_LENGTH, .95))),
    ("mixed", (-.003, -.004), ((245, 3, "BUS38", .112),), ((248, 5, 5, 33, 1.),)),
    ("quiet", (.002, -.005), (), ()),
)
SOURCE = ("cli/forensic_stress.py", *topology.SOURCE)
METHODS = ("switching_state", "fixed_native_states")
TOTAL_FIELDS = ("events", "detected", "correct_class", "exact", "extras")


def json_read(path):
    return topology.read_json(path)


def json_write(path, value):
    topology.write_json(path, value)


def key(events):
    return json.dumps(events, sort_keys=True, separators=(",", ":"))


def spec(plant, event):
    if event.code != 7:
        return plant.spec(event)
    return dict(code=7, source=event.source, pmu=event.source, onset=event.onset,
                end=event.onset + BIAS_LENGTH, duration=BIAS_LENGTH)


def observability_mask(reports):
    return np.repeat(reports[..., 4] == 1, 4, axis=1)


def dropouts(reports):
    gaps = []
    for col, bus in enumerate(base.PMUS):
        missing = reports[START:, col, 4] == 0
        edges = np.flatnonzero(np.diff(np.r_[False, missing, False])) + START
        gaps.extend(dict(code=5, source=f"PMU{bus}", pmu=f"PMU{bus}",
                         onset=int(a), end=int(b))
                    for a, b in zip(edges[::2], edges[1::2], strict=True))
    return sorted(gaps, key=lambda row: (row["onset"], row["source"]))


def compose(physical, gaps):
    """Combine a torque and an observed loss once, using both asset IDs."""
    loss = list(gaps)
    out = []
    for event in sorted(physical, key=lambda row: (row["onset"], row["code"])):
        eligible = [i for i, gap in enumerate(loss)
                    if event["code"] == 3 and abs(gap["onset"] - event["onset"]) <= MIX_RADIUS]
        if eligible:
            index = min(eligible, key=lambda i: (abs(loss[i]["onset"] - event["onset"]), i))
            gap = loss.pop(index)
            out.append({**event, "code": 6, "pmu": gap["pmu"],
                        "torque_onset": event["onset"], "mask_onset": gap["onset"],
                        "onset": min(event["onset"], gap["onset"]), "end": max(event["end"], gap["end"])})
        else:
            out.append(event)
    return sorted(out + loss, key=lambda row: (row["onset"], row["source"]))


def overlay(array, rows):
    result = array.copy()
    for onset, code, bus, duration, amplitude in rows:
        column = base.PMUS.index(bus)
        window = slice(onset, onset + duration)
        if code == 5:
            result[window, column, :] = 0
        else:
            result[window, column, 0] += BIAS[0] * amplitude
            result[window, column, 2] += BIAS[1] * amplitude
    return result


def templates_for_bias():
    for channel, bus in enumerate(base.PMUS):
        shape = np.zeros((base.REPORTS, 32))
        shape[base.TEMPLATE_START:base.TEMPLATE_START + BIAS_LENGTH, 4*channel] = BIAS[0]
        shape[base.TEMPLATE_START:base.TEMPLATE_START + BIAS_LENGTH, 4*channel+2] = BIAS[1]
        yield (7, f"PMU{bus}"), shape


def bias_shape(event):
    shape = np.zeros((base.REPORTS, 32))
    if event.code == 7:
        channel = base.PMUS.index(int(event.source[3:]))
        shape[event.onset:event.onset+BIAS_LENGTH, 4*channel] = BIAS[0]
        shape[event.onset:event.onset+BIAS_LENGTH, 4*channel+2] = BIAS[1]
    return shape


def add_error(array, rho, seed, current_center):
    """Add stationary complex relative error before instrument overlays."""
    if rho == 0:
        return array.copy(), 0.
    rng = np.random.default_rng(seed)
    shape = array.shape[:2]
    white = (rng.normal(size=shape) + 1j*rng.normal(size=shape)) * (rho / np.sqrt(2.))
    error = white.copy()
    for k in range(1, len(error)):
        error[k] = AR * error[k-1] + np.sqrt(1 - AR**2) * white[k]
    voltage, current = 1 + error, 1 + error / 2
    result = array.astype(float)
    result[..., 0] += np.log(np.abs(voltage))
    result[..., 1] += np.angle(voltage)
    result[..., 2] = (result[..., 2] - current_center) * np.abs(current) + current_center
    result[..., 3] = (result[..., 3] + np.rad2deg(np.angle(current)) + 180) % 360 - 180
    return result.astype(np.float32), float(np.sqrt(np.mean(np.abs(error)**2)))


def nominal_parent(plant, row, seed):
    name, prehistory, physical, overlays = row
    events = [plant.spec(base.Event(onset, code, source), strength)
              for onset, code, source, strength in physical]
    prior = [topology.nuisance_spec(plant, event, value)
             for event, value in zip(topology.NUISANCE, prehistory, strict=True)]
    gaps, biases = [], []
    for onset, code, bus, duration, amplitude in overlays:
        sensor = f"PMU{bus}"
        item = dict(code=code, source=sensor, pmu=sensor, onset=onset,
                    end=onset+duration, strength=amplitude)
        (gaps if code == 5 else biases).append(item)
    truth = sorted(compose(events, gaps) + biases, key=lambda event: event["onset"])
    return dict(name=name, prehistory=prior, physical=events, overlays=overlays,
                truth=truth, native_seed=seed, added_noise_seed=seed+100000)


def protocol(plant):
    return dict(
        scope="four paired retrospective arms on five new ANDES physical parents",
        sources={name: base.sha(ROOT / name) for name in SOURCE},
        native=plant.runtime_hashes, case_sha256=plant.case_hash,
        versions={k: version(k) for k in ("andes", "numpy", "scipy")},
        parents=[nominal_parent(plant, row, 926010 + i) for i, row in enumerate(PARENTS)],
        arms=ARMS, noise=dict(ar=AR, voltage_relative_rms=RHO, current_ratio=.5),
        screen=dict(physical=base.PROPOSAL_BANK, bias_pmus=base.PMUS, bias_length=BIAS_LENGTH,
                    bias_vector=BIAS, timing_grid=GRID, candidates=KEEP, hidden_reports=START,
                    template_origin=base.TEMPLATE_START, ordinary_length=base.TEMPLATE_LENGTH,
                    torque_length=base.TORQUE_TEMPLATE_LENGTH, separation=base.MIN_SEPARATION,
                    neighborhood=base.NEIGHBORHOOD, mixed_match_reports=MIX_RADIUS),
        inference=dict(count_prior=base.COUNT_PRIOR, amplitude_sd=base.PRIOR_SD,
                       hidden_state_sd=topology.NUISANCE_STRENGTH, prior_noise=base.TRAIN_NOISE,
                       max_omitted_posterior=base.TOLERANCE, prefix=base.PREFIX,
                       report_matching_tolerance=8, score_entire_retrospective_record=True,
                       failed_record="retain all scheduled events in denominator"),
    )


def verify(plant, path):
    document = json_read(path)
    if document != json.loads(json.dumps(protocol(plant))):
        raise ValueError("current source or configuration differs from freeze")
    return document


def init_worker(runtime):
    topology.worker_init(runtime)


def generate_native(parent, inertia):
    plant = topology.simulator
    original = andes.load
    actual = {}

    def modified_load(*args, **kwargs):
        system = original(*args, **kwargs)
        if kwargs.get("setup") is not False:
            raise ValueError("inertia must be changed before native system setup")
        old = np.array(system.GENROU.M.v, dtype=float)
        system.GENROU.M.v[:] = (inertia * old).tolist()
        actual.update(old=old.tolist(), applied=list(system.GENROU.M.v))
        return system

    with patch.object(andes, "load", modified_load):
        reports = plant.simulate(parent["prehistory"] + parent["physical"],
                                 noise_seed=parent["native_seed"])
    if not np.allclose(actual["applied"], inertia * np.array(actual["old"]), atol=0., rtol=1e-12):
        raise AssertionError("inertia multiplier was not applied")
    return reports, dict(plant.audit.pop()["native"], inertia=actual)


def generate(plant, document, path, folder, workers):
    folder.mkdir(parents=True, exist_ok=False)
    stochastic = json_read(plant.runtime / "data/andes_reference/stochastic_model.json")
    centers = np.array(stochastic["families"]["current_magnitude"]["normalization_center"])
    rows = []
    with ProcessPoolExecutor(workers, initializer=init_worker, initargs=(plant.runtime,)) as executor:
        jobs = {(p["name"], inertia): executor.submit(generate_native, p, inertia)
                for p in document["parents"] for inertia in (1., 1.2)}
        for arm, (inertia, rho) in ARMS.items():
            for p in document["parents"]:
                name = f"{arm}_{p['name']}"
                entry = dict(record=name, arm=arm, parent=p["name"])
                try:
                    raw, audit = jobs[p["name"], inertia].result()
                except Exception as exc:
                    rows.append(dict(entry, failure=repr(exc)))
                    continue
                processed, rms = add_error(raw, rho, p["added_noise_seed"], centers)
                processed = overlay(processed, p["overlays"])
                processed[:START] = 0.
                file = folder / f"{name}.npy"
                np.save(file, processed, allow_pickle=False)
                rows.append(dict(entry, sha256=base.sha(file), native=audit, added_voltage_rms=rms))
    json_write(folder / "inputs.json", dict(freeze_sha256=base.sha(path), records=rows))


class NativeBank:
    """Reuse nonlinear trajectories across paired arms for identical schedules."""
    def __init__(self, executor, path):
        self.executor = executor
        self.cache = {}
        self.directory = path
        self.directory.mkdir(parents=True, exist_ok=True)

    def get(self, schedules):
        catalog = {key(events): events for events in schedules}
        jobs = {}
        for identity, events in catalog.items():
            if identity in self.cache:
                continue
            file = self.directory / (hashlib.sha256(identity.encode()).hexdigest() + ".npz")
            if file.is_file():
                with np.load(file, allow_pickle=False) as item:
                    self.cache[identity] = (item["report"], item["state"], json.loads(str(item["audit"])))
            else:
                jobs[identity] = (file, self.executor.submit(topology.native_trace, events))
        for identity, (file, future) in jobs.items():
            try:
                reports, states, audit = future.result()
            except Exception as exc:
                raise RuntimeError(f"native schedule {identity}: {exc}") from exc
            temporary = file.with_suffix(".tmp.npz")
            np.savez_compressed(temporary, report=reports, state=states, audit=json.dumps(audit))
            temporary.replace(file)
            self.cache[identity] = reports, states, audit
        return [self.cache[key(events)] for events in schedules]


def physical_schedule(plant, history):
    return [plant.spec(e) for e in history if e.code != 7]


def screen(plant, bank, noisy, noise, quiet, templates):
    mask = observability_mask(noisy)
    first = base.propose(noise.whiten(base.phasor_difference(noisy, quiet), mask), templates)
    leader = first[1][0][1]
    continuation = bank.get([physical_schedule(plant, (leader,))])[0][0]
    residual = base.phasor_difference(noisy, continuation) - bias_shape(leader)
    second = base.propose(noise.whiten(residual, mask), templates, first[0])
    phases = sorted([first] if second is None else [first, second])
    choices = [tuple(base.Event(GRID * round(e.onset / GRID), e.code, e.source)
                     for _, e in alternatives[:KEEP]) for _, alternatives in phases]
    histories = [()] + [(event,) for group in choices for event in group]
    if len(choices) == 2:
        histories.extend((a, b) for a in choices[0] for b in choices[1])
    return list(dict.fromkeys(histories)), [phase[0] for phase in phases]


def infer(plant, bank, noisy, noise, quiet, templates):
    mask = observability_mask(noisy)
    histories, anchors = screen(plant, bank, noisy, noise, quiet, templates)
    counts = np.bincount([len(h) for h in histories], minlength=3)
    prior_count = np.asarray(base.COUNT_PRIOR) * (counts > 0)
    prior_count /= prior_count.sum()
    nuisance = [[topology.nuisance_spec(plant, e, topology.NUISANCE_STRENGTH)] for e in topology.NUISANCE]
    all_jobs = []
    for h in histories:
        schedule = physical_schedule(plant, h)
        all_jobs.extend([schedule, *(schedule + n for n in nuisance)])
    traces = bank.get(all_jobs)
    group_count = 1 + len(nuisance)
    centers = {h: traces[i*group_count][0] for i, h in enumerate(histories)}
    stats = []
    for i, h in enumerate(histories):
        center, state, _ = traces[i*group_count]
        perturbed = traces[i*group_count+1:(i+1)*group_count]
        dynamics = [noise.whiten(base.phasor_difference(pm, center), mask) for pm, _, _ in perturbed]
        secants = np.stack([x - state for _, x, _ in perturbed], axis=-1)[START:]
        # Fit static event amplitude uncertainty in both arms.
        amplitudes = []
        local_bias = np.zeros((base.REPORTS, 32))
        for event in h:
            if event.code in (3, 4):
                counterpart = tuple(other for other in h if other != event)
                response = base.phasor_difference(center, centers[counterpart])
                amplitudes.append(base.PRIOR_SD * noise.whiten(response, mask))
            if event.code == 7:
                response = bias_shape(event)
                local_bias += response
                amplitudes.append(base.PRIOR_SD * noise.whiten(response, mask))
        signatures = np.stack(dynamics + amplitudes, axis=-1)[START:]
        residual = noise.whiten(base.phasor_difference(noisy, center) - local_bias, mask)[START:]
        cutoff = base.PREFIX - START
        early = Information.from_reports(residual[:cutoff], signatures[:cutoff])
        late = Information.from_reports(residual[cutoff:], signatures[cutoff:])
        prior = float(np.log(prior_count[len(h)] / counts[len(h)]))
        upper = prior + early.posterior(1.)[2] + late.maximum_log_likelihood()
        upper += 1e-8 * (1. + early.energy + late.energy)
        exact = prior + (early + late).posterior(1.)[2]
        fixed = Information.from_reports(residual, signatures[:, :, len(nuisance):]).posterior(1.)[2]
        stats.append(dict(upper=upper, exact=exact, fixed=prior+fixed, prior=prior,
                          residual=residual, signatures=signatures, secants=secants))
    recursions = {}

    def expand(i):
        row = stats[i]
        coordinates = moving_coordinates(row["secants"], row["signatures"].shape[2] - len(nuisance))
        result = filter_history(row["residual"], row["signatures"], coordinates,
                                topology.history_edges(histories[i], plant), START)
        recursions[i] = result
        value = result["log_likelihood"] + row["prior"]
        if abs(value - row["exact"]) > 2e-8 * (1. + abs(row["exact"])):
            raise ArithmeticError("moving filter differs from batch")
        return value

    upper = [r["upper"] for r in stats]
    kept, bound, log_bound = evaluate_until_bounded(upper, expand, base.TOLERANCE)
    exact = np.array([r["exact"] for r in stats])
    omitted = [i for i in range(len(stats)) if i not in kept]
    actual = float(logsumexp(exact[omitted]) - logsumexp(exact)) if omitted else None
    winner = max(kept, key=kept.__getitem__)
    if winner != int(exact.argmax()) or (actual is not None and actual > log_bound + 1e-7):
        raise ArithmeticError("exhaustive catalogue contradicts pruning")
    stationary = int(np.argmax([row["fixed"] for row in stats]))
    gaps = dropouts(noisy)
    result = recursions[winner]
    return dict(
        anchors=anchors, missing_streams=gaps,
        histories=[dict(events=[spec(plant, e) for e in h], moving=r["exact"],
                        fixed=r["fixed"], upper=r["upper"], retained=i in kept)
                   for i, (h, r) in enumerate(zip(histories, stats, strict=True))],
        switching_state=compose([spec(plant, e) for e in histories[winner]], gaps),
        fixed_native_states=compose([spec(plant, e) for e in histories[stationary]], gaps),
        pruning=dict(bound=bound, log10_bound=log_bound / np.log(10) if omitted else None,
                     log10_actual=actual / np.log(10) if omitted else None,
                     kept=len(kept), candidates=len(stats), exhaustive_map_agrees=True),
        state=dict(coefficients=result["coefficients"].tolist(), covariance=result["covariance"].tolist(),
                   switch_transports=result["switches"], native_dimension=stats[winner]["secants"].shape[1]),
    )


def reconstruct(plant, freeze, inputs, output, workers):
    rows = json_read(inputs / "inputs.json")
    if rows["freeze_sha256"] != base.sha(freeze):
        raise ValueError("observations do not match freeze")
    output.mkdir(parents=True, exist_ok=False)
    start = perf_counter()
    with ProcessPoolExecutor(workers, initializer=init_worker, initargs=(plant.runtime,)) as executor:
        bank = NativeBank(executor, output / "native_cache")
        quiet = bank.get([[]])[0][0]
        training = np.stack([base.phasor_difference(plant.simulate([], noise_seed=seed), quiet)
                             for seed in base.TRAIN_NOISE])
        noise = NoiseModel.fit(training)
        prototypes = [base.Event(base.TEMPLATE_START, code, source)
                      for code, sites in base.PROPOSAL_BANK.items() for source in sites]
        arms = bank.get([[plant.spec(e)] for e in prototypes])
        full = np.ones((base.REPORTS, 32), dtype=bool)
        templates = {(event.code, event.source): noise.whiten(base.phasor_difference(trace[0], quiet),
                                                             full)[base.TEMPLATE_START:]
                     for event, trace in zip(prototypes, arms, strict=True)}
        templates.update({site: noise.whiten(shape, full)[base.TEMPLATE_START:]
                          for site, shape in templates_for_bias()})
        sealed = []
        for row in rows["records"]:
            name = row["record"]
            print(f"Forensic reconstruction {name}", flush=True)
            try:
                if "failure" in row:
                    raise RuntimeError(row["failure"])
                source = inputs / f"{name}.npy"
                if base.sha(source) != row["sha256"]:
                    raise ValueError("input digest differs")
                result = infer(plant, bank, np.load(source, allow_pickle=False), noise, quiet, templates)
            except (RuntimeError, ValueError, ArithmeticError, AssertionError, np.linalg.LinAlgError) as exc:
                result = dict(failure=str(exc), switching_state=[], fixed_native_states=[])
            destination = output / f"{name}.json"
            json_write(destination, result)
            sealed.append(dict(record=name, arm=row["arm"], parent=row["parent"], sha256=base.sha(destination)))
        audit = {hashlib.sha256(identity.encode()).hexdigest(): dict(events=json.loads(identity), native=data[2])
                 for identity, data in bank.cache.items()}
    json_write(output / "native_audit.json", audit)
    json_write(output / "seal.json", dict(freeze_sha256=base.sha(freeze),
        inputs_sha256=base.sha(inputs / "inputs.json"), predictions=sealed,
        native_audit_sha256=base.sha(output / "native_audit.json"),
        wall_seconds=perf_counter()-start, native_schedules=len(audit)))


def score_events(predictions, truth):
    result = base.score_events(predictions, truth)
    for match in result["matches"]:
        if match["truth"]["code"] == 6:
            match["exact"] &= match["truth"].get("pmu") == match["prediction"].get("pmu")
    result["exact"] = sum(m["exact"] for m in result["matches"])
    return result


def score(freeze, output):
    document = json_read(freeze)
    seal = json_read(output / "seal.json")
    if seal["freeze_sha256"] != base.sha(freeze):
        raise ValueError("prediction freeze differs")
    records = []
    for row in seal["predictions"]:
        file = output / f"{row['record']}.json"
        if base.sha(file) != row["sha256"]:
            raise ValueError("prediction digest differs")
        values = json_read(file)
        truth = next(p["truth"] for p in document["parents"] if p["name"] == row["parent"])
        records.append(dict(record=row["record"], arm=row["arm"], parent=row["parent"],
                            failure=values.get("failure"), truth=truth,
                            **{m: score_events(values[m], truth) for m in METHODS}))
    totals = {}
    for arm in ARMS:
        rows = [r for r in records if r["arm"] == arm]
        classes = Counter(t["code"] for r in rows for t in r["truth"])
        totals[arm] = dict(records=len(rows), failed=sum(r["failure"] is not None for r in rows),
                           classes=dict(sorted(classes.items())),
                           **{m: {f: sum(r[m][f] for r in rows) for f in TOTAL_FIELDS} for m in METHODS})
    json_write(output / "scores.json", dict(totals=totals, records=records))
    print(json.dumps(totals), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("freeze", "generate", "reconstruct", "score"))
    parser.add_argument("--freeze", type=Path, required=True)
    parser.add_argument("--runtime", type=Path, default=ROOT / "output/reproducibility/runtime")
    parser.add_argument("--inputs", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--workers", type=int, default=7)
    args = parser.parse_args()
    if args.stage in ("generate", "reconstruct") and args.inputs is None:
        parser.error("--inputs is required")
    if args.stage in ("reconstruct", "score") and args.output is None:
        parser.error("--output is required")
    if args.stage == "score":
        score(args.freeze, args.output)
        return
    plant = base.Plant(args.runtime)
    if args.stage == "freeze":
        json_write(args.freeze, protocol(plant))
        return
    document = verify(plant, args.freeze)
    if args.stage == "generate":
        generate(plant, document, args.freeze, args.inputs, args.workers)
    else:
        reconstruct(plant, args.freeze, args.inputs, args.output, args.workers)


if __name__ == "__main__":
    main()
