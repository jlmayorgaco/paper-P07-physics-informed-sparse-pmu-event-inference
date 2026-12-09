"""Fit and evaluate a bounded retrospective hypothesis catalogue on P07 PMUs."""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
import hashlib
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
from scipy.optimize import linear_sum_assignment
from scipy.signal import correlate
from scipy.special import logsumexp

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from models.forensic_pmu import (
    Information, NoiseModel, backward_evidence, evaluate_until_bounded, phasor_difference,
)

PMUS = (2, 5, 6, 10, 19, 22, 29, 39)
REPORTS, RATE = 720, 30
LOAD_SCALE = 1.0
TRAIN_NOISE = (861010, 861011, 861012)
PILOT_NOISE = 861099
TEMPLATE_START, TEMPLATE_LENGTH, TORQUE_TEMPLATE_LENGTH = 120, 90, 180
NEIGHBORHOOD, MIN_SEPARATION, ALTERNATIVES = 8, 95, 4
PREFIX, BLOCK, PRIOR_SD, TOLERANCE = 180, 60, .25, .01
COUNT_PRIOR = (.4, .4, .2)
PROPOSAL_BANK = {
    1: ("BUS29", "BUS32", "BUS35"),
    2: ("LINE1-39", "LINE16-17"),
    3: ("BUS35", "BUS36", "BUS38"),
    4: ("BUS27",),
}
DURATION = {1: 15, 2: 24, 3: 30, 4: 30}
STRENGTH = {1: 1., 2: 1., 3: .10, 4: .10}


@dataclass(frozen=True, order=True)
class Event:
    onset: int
    code: int
    source: str


class ZeroNoise:
    """Substitute only the native generator's measurement draws."""
    class random:
        @staticmethod
        def default_rng(seed):
            return ZeroNoise()

    def __getattr__(self, name):
        return getattr(np, name)

    def normal(self, loc, scale, size):
        return np.zeros(size)

    def multivariate_normal(self, mean, cov, size):
        return np.zeros((size, len(mean)))


def sha(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def save(path: Path, document) -> None:
    path.write_text(json.dumps(document, indent=2, allow_nan=False) + "\n", encoding="utf-8")


class Plant:
    def __init__(self, runtime: Path, cache: Path | None = None):
        self.runtime = runtime.resolve()
        files = self.runtime / "runtime_manifest.json"
        manifest = json.loads(files.read_text(encoding="utf-8"))["files"]
        tracked = ("src/bayes_v2/plants.py", "src/andes_paired_torque_dec01.py",
                   "data/andes_reference/terminal_mapping.csv",
                   "data/andes_reference/stochastic_model.json")
        self.runtime_hashes = {name: sha(self.runtime / name) for name in tracked}
        if any(self.runtime_hashes[name] != manifest[name] for name in tracked):
            raise ValueError("native runtime inputs differ from their manifest")
        sys.path.insert(0, str(self.runtime / "src"))
        os.environ["P07_RUNTIME_ROOT"] = str(self.runtime)
        os.environ["P07_CALIBRATION_DIR"] = str(self.runtime / "data/andes_reference")
        self.simulator = importlib.import_module("bayes_v2.plants")
        reporter = importlib.import_module("andes_paired_torque_dec01")
        reporter.REFERENCE = self.runtime / "data/andes_reference"
        self.case = reporter.CASE
        self.catalogue = self.simulator.andes_catalog(self.case)
        self.case_hash = sha(self.case)
        self.lines = {row["source"]: row for row in self.catalogue["lines"]}
        self.loads = {f"BUS{row['bus']}": row for row in self.catalogue["loads"]}
        self.audit: list[dict] = []
        self.executor = None
        self.cache = cache

    def spec(self, event: Event, strength: float | None = None) -> dict:
        code, source = event.code, event.source
        row = {**asdict(event), "duration": DURATION[code],
               "end": event.onset + DURATION[code],
               "strength": STRENGTH[code] if strength is None else strength}
        if code == 2:
            line = self.lines[source]
            row.update(line=line["idx"], a=line["a"], b=line["b"])
        else:
            row["bus"] = int(source[3:])
        if code == 4:
            row["idx"] = self.loads[source]["idx"]
        return row

    def simulate(self, events: list[dict], *, noise_seed: int | None = None) -> np.ndarray:
        cache_path = None
        if self.cache is not None:
            identity = dict(events=events, noise_seed=noise_seed, load_scale=LOAD_SCALE,
                            case=self.case_hash, native=self.runtime_hashes,
                            andes=importlib.metadata.version("andes"))
            key = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
            self.cache.mkdir(parents=True, exist_ok=True)
            cache_path = self.cache / f"{key}.npz"
            if cache_path.is_file():
                with np.load(cache_path, allow_pickle=False) as saved:
                    audit = json.loads(str(saved["audit"]))
                    reports = saved["reports"]
                    if (audit["events"] != events or audit["noise_seed"] != noise_seed
                            or audit["native"]["case_sha256"] != self.case_hash
                            or reports.shape != (REPORTS, 8, 5) or not np.isfinite(reports).all()):
                        raise ValueError(f"invalid native trajectory cache entry: {cache_path.name}")
                    self.audit.append({**audit, "cache_hit": True})
                    return reports
        args = dict(seed=860000, noise_seed=0 if noise_seed is None else noise_seed)
        if noise_seed is None:
            with patch.object(self.simulator, "np", ZeroNoise()):
                reports, audit = self.simulator.simulate_andes_record(
                    events, {"load_scale": LOAD_SCALE}, **args)
        else:
            reports, audit = self.simulator.simulate_andes_record(
                events, {"load_scale": LOAD_SCALE}, **args)
        entry = dict(events=events, noise_seed=noise_seed, native=audit)
        self.audit.append(entry)
        if cache_path is not None:
            temporary = cache_path.with_suffix(f".{os.getpid()}.npz")
            np.savez_compressed(temporary, reports=reports, audit=json.dumps(entry))
            os.replace(temporary, cache_path)
        return reports

    def batch(self, jobs):
        if self.executor is None:
            return [self.simulate(events, noise_seed=seed) for events, seed in jobs]
        results = []
        for reports, audit in self.executor.map(simulate_worker, jobs):
            self.audit.append(audit)
            results.append(reports)
        return results

    def graph_audit(self):
        import andes

        andes.config_logger(stream_level=40, file=False)
        system = andes.load(str(self.case), no_output=True)
        system.PQ.p0.v[:] *= LOAD_SCALE
        system.PQ.q0.v[:] *= LOAD_SCALE
        if not system.PFlow.run():
            raise RuntimeError("IEEE-39 graph audit did not find a PFlow equilibrium")
        return dict(buses=len(self.catalogue["buses"]), active_branches=len(self.catalogue["lines"]),
                    generators=len(self.catalogue["generators"]), pmus=list(PMUS),
                    nominal_max_p_mismatch_pu=float(np.max(np.abs(system.dae.g[system.Bus.a.a]))),
                    nominal_max_q_mismatch_pu=float(np.max(np.abs(system.dae.g[system.Bus.v.a]))))


def initialize_worker(runtime, cache):
    global worker_plant
    worker_plant = Plant(runtime, cache)


def simulate_worker(job):
    events, seed = job
    worker_plant.audit.clear()
    reports = worker_plant.simulate(events, noise_seed=seed)
    return reports, worker_plant.audit[-1]


def propose(residual, templates, previous_anchor=None, torque_length=TORQUE_TEMPLATE_LENGTH):
    """Propose a neighborhood from a quiet or full native recovery residual."""
    curves = {}
    for event_id, template in templates.items():
        length = torque_length if event_id[0] == 3 else TEMPLATE_LENGTH
        shape = template[:length]
        projection = correlate(residual, shape, mode="valid", method="fft")[:, 0]
        energy = float(np.sum(shape**2))
        if energy <= 1e-12:
            continue
        objective = .5 * np.maximum(projection, 0)**2 / energy
        objective[:45] = -np.inf
        if previous_anchor is not None:
            objective[max(0, previous_anchor-MIN_SEPARATION):
                      previous_anchor+MIN_SEPARATION+1] = -np.inf
        curves[event_id] = objective
    best = max(curves.values(), key=lambda curve: curve.max())
    anchor = int(best.argmax())
    if not np.isfinite(best[anchor]):
        return None
    low, high = max(0, anchor - NEIGHBORHOOD), anchor + NEIGHBORHOOD + 1
    ranked = []
    for (code, source), curve in curves.items():
        onset = int(low + curve[low:high].argmax())
        if np.isfinite(curve[onset]):
            ranked.append((float(curve[onset]), Event(onset, code, source)))
    return anchor, sorted(ranked, key=lambda row: (-row[0], row[1]))[:ALTERNATIVES]


def score_events(predictions: list[dict], truth: list[dict]) -> dict:
    # Match eligible onsets before evaluating family and location.
    distance = np.abs(np.subtract.outer([row["onset"] for row in truth],
                                        [row["onset"] for row in predictions]))
    costs = np.where(distance <= 8, distance, 10000)
    left, right = linear_sum_assignment(costs)
    pairs = []
    for i, j in zip(left, right):
        if costs[i, j] < 10000:
            expected, actual = truth[i], predictions[j]
            same_class = actual["code"] == expected["code"]
            pairs.append(dict(truth=expected, prediction=actual,
                              onset_error=actual["onset"] - expected["onset"],
                              correct_class=same_class,
                              exact=same_class and actual["source"] == expected["source"]))
    return dict(events=len(truth), detected=len(pairs), correct_class=sum(x["correct_class"] for x in pairs),
                exact=sum(x["exact"] for x in pairs), extras=len(predictions)-len(pairs), matches=pairs)


def run(plant: Plant, measured: np.ndarray) -> dict:
    if measured.shape != (REPORTS, 8, 5) or not np.isfinite(measured).all():
        raise ValueError("expected a finite 720 × 8 × 5 ANDES record")
    if not np.isin(measured[..., 4], [0, 1]).all():
        raise ValueError("availability flags must be binary")
    mask = np.repeat(measured[..., 4] == 1, 4, axis=1)
    prototype_events = [Event(TEMPLATE_START, code, source)
                        for code, sources in PROPOSAL_BANK.items() for source in sources]
    jobs = [([], None)] + [([], seed) for seed in TRAIN_NOISE]
    jobs += [([plant.spec(event)], None) for event in prototype_events]
    training = plant.batch(jobs)
    quiet = training[0]
    train = np.stack([phasor_difference(reports, quiet)
                      for reports in training[1:1+len(TRAIN_NOISE)]])
    noise = NoiseModel.fit(train)
    full_mask = np.ones_like(mask)
    templates = {}
    for event, curve in zip(prototype_events, training[1+len(TRAIN_NOISE):], strict=True):
        templates[event.code, event.source] = noise.whiten(phasor_difference(curve, quiet),
                                                           full_mask)[TEMPLATE_START:]
    first = propose(noise.whiten(phasor_difference(measured, quiet), mask), templates)
    if first is None:
        raise ValueError("no eligible report neighborhood for the template bank")
    first_event = first[1][0][1]
    continuation = plant.simulate([plant.spec(first_event)])
    recovery_residual = noise.whiten(phasor_difference(measured, continuation), mask)
    second = propose(recovery_residual, templates, first[0])
    short_screen = propose(recovery_residual, templates, first[0], torque_length=TEMPLATE_LENGTH)
    neighborhoods = sorted([first] if second is None else [first, second])
    print(f"forensic proposal neighborhoods: {neighborhoods}", flush=True)
    single = [(event,) for _, items in neighborhoods for _, event in items]
    pairs = [(left, right) for _, left in neighborhoods[0][1]
             for _, right in neighborhoods[1][1]] if len(neighborhoods) == 2 else []
    histories = [()] + single + pairs
    counts = np.bincount([len(history) for history in histories], minlength=3)
    count_prior = np.asarray(COUNT_PRIOR) * (counts > 0)
    count_prior /= count_prior.sum()
    means = {(): quiet, (first_event,): continuation}
    pending = [history for history in histories if history not in means]
    evaluated = plant.batch([([plant.spec(event) for event in history], None) for history in pending])
    means.update(zip(pending, evaluated, strict=True))
    upper, prefix_stats, tail_stats, truths, history_log_prior = [], [], [], [], []
    for order, history in enumerate(histories):
        residual = noise.whiten(phasor_difference(measured, means[history]), mask)
        # A native paired secant for torque or demand magnitude. Fault impedance
        # and line status are fixed physical hypotheses, not re-scaled waveforms.
        fitted = [event for event in history if event.code in (3, 4)]
        columns = [noise.whiten(phasor_difference(means[history],
                    means[tuple(e for e in history if e != event)]), mask) for event in fitted]
        signatures = np.stack(columns, axis=-1) if columns else np.empty((*residual.shape, 0))
        first = Information.from_reports(residual[:PREFIX], signatures[:PREFIX])
        suffix = Information.from_reports(residual[PREFIX:], signatures[PREFIX:])
        prior = float(np.log(count_prior[len(history)] / counts[len(history)]))
        limit = prior + first.posterior(PRIOR_SD)[2] + suffix.maximum_log_likelihood()
        upper.append(limit + 1e-9 * (1 + first.energy + suffix.energy))
        prefix_stats.append(first)
        tail_stats.append([Information.from_reports(residual[start:start+BLOCK],
                          signatures[start:start+BLOCK]) for start in range(PREFIX, REPORTS, BLOCK)])
        history_log_prior.append(prior)
        truths.append(fitted)
        print(f"native history {order+1}/{len(histories)}: {history}", flush=True)

    def evaluate(index):
        information = prefix_stats[index]
        for block in tail_stats[index]:
            information = information + block
        return history_log_prior[index] + information.posterior(PRIOR_SD)[2]

    retained, bound, log_bound = evaluate_until_bounded(upper, evaluate, TOLERANCE)
    # Exhaustive recount over the same finite catalogue audits the guarantee.
    exhaustive = np.array([evaluate(i) for i in range(len(histories))])
    probabilities = np.exp(exhaustive - logsumexp(exhaustive))
    if np.any(exhaustive > np.asarray(upper) + 1e-8):
        raise AssertionError("candidate violated conservative likelihood envelope")
    omitted_indices = [i for i in range(len(histories)) if i not in retained]
    log_omitted = float(logsumexp(exhaustive[omitted_indices]) - logsumexp(exhaustive))
    if log_omitted > log_bound + 1e-8:
        raise AssertionError("catalogue recount violated pruning bound")
    winner = max(retained, key=retained.__getitem__)
    if winner != exhaustive.argmax():
        raise AssertionError("pruned and exact catalogue MAP differ on this pilot")
    total = logsumexp(list(retained.values()))
    kept_weights = {index: float(np.exp(value - total)) for index, value in retained.items()}
    smoothed = backward_evidence(prefix_stats[winner], tail_stats[winner], PRIOR_SD)
    adjustment, covariance, evidence = smoothed[-1]
    if any(not np.allclose(mean, adjustment) or not np.allclose(cov, covariance)
           or not np.isclose(log_evidence, evidence) for mean, cov, log_evidence in smoothed):
        raise ArithmeticError("forward and backward amplitude summaries disagree")
    predictions = []
    for event in histories[winner]:
        p = sum(prob for index, prob in kept_weights.items() if event in histories[index])
        row = plant.spec(event)
        if event in truths[winner]:
            j = truths[winner].index(event)
            row["estimated_strength"] = float(row["strength"] * (1. + adjustment[j]))
            row["conditional_strength_sd"] = float(row["strength"] * np.sqrt(covariance[j, j]))
        row["catalogue_probability_interval"] = [
            float(np.nextafter((1-bound)*p, 0.)),
            float(min(1., np.nextafter(p + bound*(1-p), np.inf))),
        ]
        predictions.append(row)
    return dict(
        predictions=predictions,
        proposal_neighborhoods=[dict(anchor=anchor, alternatives=[
            {"score": score, **asdict(event)} for score, event in items])
            for anchor, items in neighborhoods],
        retrospective_proposal_diagnostic=dict(
            short_torque_window=TEMPLATE_LENGTH,
            short_torque_leader=None if short_screen is None else asdict(short_screen[1][0][1]),
            pilot_tuned_screen=True),
        catalogue=dict(histories=len(histories), by_count=counts.tolist(),
                       posterior_count=[float(probabilities[count].sum()) for count in (
                           np.array([len(h) for h in histories]) == length for length in range(3))],
                       rows=[dict(events=[asdict(e) for e in h], log_weight=float(exhaustive[i]),
                                  upper_log_weight=upper[i], exact_probability=float(probabilities[i]),
                                  retained=i in retained) for i, h in enumerate(histories)]),
        pruning=dict(tolerance=TOLERANCE, posterior_omitted_upper=bound,
                     log10_posterior_omitted_upper=None if not omitted_indices else log_bound / np.log(10),
                     log10_exhaustive_omitted_mass=None if not omitted_indices else log_omitted / np.log(10),
                     retained=len(retained),
                     exhaustive_map_agrees=True, prefix_reports=PREFIX,
                     all_native_trajectories_generated=True),
        backward=dict(boundaries=list(range(PREFIX, REPORTS+1, BLOCK)),
                      selected_fractional_amplitude_adjustment=adjustment.tolist(),
                      selected_conditional_covariance=covariance.tolist(),
                      maximum_log_evidence_discrepancy=max(
                          abs(value - evidence) for _, _, value in smoothed)),
        state=dict(physical="native ANDES differential and algebraic state in each integration",
                   retained="fixed event schedule, report cursor, residual energy, information score, Gram matrix",
                   fitted_amplitudes_selected=len(adjustment),
                   max_fitted_amplitudes=max(map(len, truths)),
                   current_observation_coordinates=32,
                   noise_ar=noise.ar.tolist(), noise_covariance_eigenvalues=
                   np.linalg.eigvalsh(noise.covariance).tolist()),
        graph=plant.graph_audit(),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, default=ROOT / "output/reproducibility/runtime")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--record", type=Path, help="unlabelled ANDES .npy, default generates pilot")
    parser.add_argument("--workers", type=int, default=1, help="parallel independent native solves")
    parser.add_argument("--cache", type=Path, help="content-addressed cache of native trajectories")
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be positive")
    out = args.output
    out.mkdir(parents=True, exist_ok=False)
    started = perf_counter()
    plant = Plant(args.runtime, args.cache)
    save(out / "design.json", dict(
        scope="single nominal retrospective development pilot, two physical events at most",
        pmus=PMUS, reports=REPORTS, report_hz=RATE, train_noise_seeds=TRAIN_NOISE,
        pilot_noise_seed=PILOT_NOISE, catalogue=PROPOSAL_BANK, event_durations=DURATION,
        nominal_strength=STRENGTH, count_prior=COUNT_PRIOR, tolerance=TOLERANCE,
        amplitude_prior_sd=PRIOR_SD, template_start=TEMPLATE_START, template_length=TEMPLATE_LENGTH,
        torque_template_length=TORQUE_TEMPLATE_LENGTH,
        neighborhood=NEIGHBORHOOD, minimum_separation=MIN_SEPARATION, alternatives=ALTERNATIVES,
        second_screen_background="full native trajectory of the leading isolated first proposal",
        code_hashes={p.name: sha(p) for p in (Path(__file__), ROOT / "models/forensic_pmu.py")},
        runtime_hashes=plant.runtime_hashes))
    if args.record is None:
        truth = [plant.spec(Event(174, 1, "BUS32")), plant.spec(Event(320, 3, "BUS36"), .114)]
        measured = plant.simulate(truth, noise_seed=PILOT_NOISE)
        save(out / "truth.json", truth)
    else:
        truth = None
        measured = np.load(args.record, allow_pickle=False)
    np.save(out / "pmu.npy", measured, allow_pickle=False)
    try:
        if args.workers == 1:
            result = run(plant, measured)
        else:
            with ProcessPoolExecutor(args.workers, initializer=initialize_worker,
                                     initargs=(args.runtime, args.cache)) as executor:
                plant.executor = executor
                result = run(plant, measured)
    finally:
        save(out / "native_audit.json", plant.audit)
    save(out / "predictions.json", result)
    save(out / "receipt.json", dict(
        predictions_sha256=sha(out / "predictions.json"), input_sha256=sha(out / "pmu.npy"),
        design_sha256=sha(out / "design.json"), native_audit_sha256=sha(out / "native_audit.json"),
        native_trajectories_used=len(plant.audit),
        native_integrations_this_run=sum(not row.get("cache_hit", False) for row in plant.audit),
        wall_seconds=perf_counter() - started))
    if truth is not None:
        # Scoring is downstream of the stored prediction file.
        score = score_events(json.loads((out / "predictions.json").read_text())["predictions"],
                             json.loads((out / "truth.json").read_text()))
        save(out / "score.json", score)
        print({key: value for key, value in score.items() if key != "matches"}, flush=True)


if __name__ == "__main__":
    main()
