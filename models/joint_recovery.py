"""Training and Gaussian algebra for the joint-window torque candidate."""
from __future__ import annotations

from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import multiprocessing
import os
from pathlib import Path
import numpy as np
from scipy.linalg import solve_triangular
from sklearn.covariance import LedoitWolf

PRE, POST, LENGTH = 24, 24, 48
SCALE = np.array([.0015, .0015, 5., .012])
NATIVE_TORQUE_DOSE = 0.10  # build_native_bank.py sets gen.tm.e += 0.10
NATIVE_LOAD_FRACTION = 0.10  # build_native_bank.py uses load multiplier 1.10
BIAS_LOG_VOLTAGE = 0.015
BIAS_CURRENT_A = 25.0
_TIME = np.arange(LENGTH, dtype=float) - PRE
_TREND = np.stack((np.ones(LENGTH), _TIME), axis=1)
_Q = np.linalg.qr(_TREND, mode="complete")[0]
QNULL = _Q[:, 2:]
_FULL_MASK = np.ones((8, 4), dtype=bool)
_FULL_MASK[-1, 3] = False
FULL_SPATIAL = np.flatnonzero(_FULL_MASK.ravel())
N_FULL_CHANNELS = len(FULL_SPATIAL)
_DEFAULT_RUNTIME = Path(__file__).resolve().parents[1] / "output/reproducibility/runtime"
RUNTIME = Path(os.environ.get("P07_RUNTIME_ROOT", _DEFAULT_RUNTIME)) / "src/bayes_v3"


def native_amplitude_ratio(code, strength):
    """Convert physical schedule labels to multipliers of native bank dose."""
    dose = NATIVE_TORQUE_DOSE if int(code) == 3 else NATIVE_LOAD_FRACTION if int(code) == 4 else None
    if dose is None:
        raise ValueError("native amplitude ratios are defined for torque (3) and load (4)")
    return float(strength) / dose


def trend_basis():
    return QNULL.copy()


def observation_mask(window):
    avail = np.asarray(window[:, :, 4] > .5, dtype=bool).all(axis=0)
    mask = np.repeat(avail[:, None], 4, axis=1)
    mask[-1, 3] = False
    return avail, mask


def project(values, mask):
    """Apply the orthonormal trend complement, then select live channels."""
    x = np.asarray(values, dtype=float)
    if x.shape != (LENGTH, 8, 4) or np.asarray(mask).shape != (8, 4):
        raise ValueError("expected a 48 x 8 x 4 window and 8 x 4 mask")
    return QNULL.T @ (x[:, mask])


def _feature_indices(mask):
    spatial = np.flatnonzero(np.asarray(mask, dtype=bool).ravel())
    compact = np.searchsorted(FULL_SPATIAL, spatial)
    if np.any(compact >= N_FULL_CHANNELS) or not np.array_equal(FULL_SPATIAL[compact], spatial):
        raise ValueError("mask includes an unsupported coordinate (PMU 39 current phase is excluded)")
    return (np.arange(LENGTH-2)[:, None] * N_FULL_CHANNELS + compact[None, :]).ravel()


def feature_indices(mask):
    return _feature_indices(mask)


def masked_covariance(full_covariance, mask):
    """Return selected principal covariance block in reduced coordinates."""
    ix = _feature_indices(mask)
    return np.asarray(full_covariance)[np.ix_(ix, ix)]


class LowRankGaussian:
    """N(0, rho I+F F.T) with exact Woodbury solves and log determinant."""
    def __init__(self, factors, noise_variance=1.0):
        f = np.asarray(factors, dtype=float)
        if f.ndim != 2:
            raise ValueError("factors must be a matrix")
        rho = float(noise_variance)
        if not np.isfinite(rho) or rho <= 0:
            raise ValueError("noise_variance must be finite and positive")
        self.factors = f
        self.noise_variance = rho
        self.k = np.eye(f.shape[1]) + (f.T @ f)/rho
        self.chol = np.linalg.cholesky(self.k)
        self.logdet = float(f.shape[0]*np.log(rho) + 2*np.log(np.diag(self.chol)).sum())

    def solve(self, value):
        y = np.asarray(value, dtype=float)
        rhs = self.factors.T @ y
        corr = solve_triangular(self.chol.T,
                                solve_triangular(self.chol, rhs, lower=True),
                                lower=False)
        rho = self.noise_variance
        return y/rho - (self.factors @ corr)/(rho*rho)

    def logpdf(self, value):
        y = np.asarray(value, dtype=float)
        return float(-0.5*(len(y)*np.log(2*np.pi) + self.logdet + y @ self.solve(y)))


def conditional_model(weights, mask, active_signatures=()):
    """Build the finite recovery covariance and pulse-history prior factors."""
    if hasattr(mask, "basis_from_reduced"):
        basis = mask.basis_from_reduced(weights["basis"], QNULL)
        dimension = mask.dimension
    else:
        ix = _feature_indices(mask)
        basis = np.asarray(weights["basis"], dtype=float)[:, ix].T
        dimension = len(ix)
    ev = np.maximum(0.0, np.asarray(weights["eigenvalues"], dtype=float))
    factors = basis * np.sqrt(ev)[None, :]
    hist = []
    var = max(0.0, float(weights["pulse_variance"]))
    if var > 0:
        for sig in active_signatures:
            s = np.asarray(sig, dtype=float)
            if s.shape != (dimension,):
                raise ValueError("active signature has wrong selected dimension")
            hist.append(s[:, None] * np.sqrt(var))
    if hist:
        factors = np.concatenate((factors, *hist), axis=1)
    return LowRankGaussian(factors, float(weights["noise_scale"]))


def _read_design(directory, split):
    root = Path(directory).resolve()
    if any(p.lower() in {"blind", "test", "evaluation"} for p in root.parts):
        raise ValueError("fit/calibration refuse blind, test, or evaluation paths")
    data_root = root if (root / "pmu.npy").is_file() else root / split
    pmu = np.load(data_root / "pmu.npy", mmap_mode="r", allow_pickle=False)
    design = json.loads((data_root / "design.json").read_text(encoding="utf-8"))
    return pmu, design


def _sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _raw_coordinates(raw):
    x = np.asarray(raw[:, :, :4], dtype=float).copy()
    x[:, :, 1] = np.unwrap(x[:, :, 1], axis=0)
    x[:, :, 3] = np.rad2deg(np.unwrap(np.deg2rad(x[:, :, 3]), axis=0))
    return x / SCALE


def _eligible_postclear(row, start):
    events = row.get("truth", [])
    ended = [e for e in events if int(e.get("end", int(e["onset"])+int(e.get("duration", 0)))) <= start]
    if not ended or not any(int(e.get("code", -1)) in (1, 2) for e in ended):
        return False
    return all(int(e["onset"]) >= start+LENGTH or
               int(e.get("end", int(e["onset"])+int(e.get("duration", 0)))) <= start
               for e in events)


def _physical_samples(response, mask):
    # State increments after each step response form a compact physical basis
    # for post-clear free motion. Project exactly as the observed data.
    samples = []
    impulse = np.diff(np.asarray(response, dtype=float) / SCALE[None, None, None, :], axis=1)
    for event in impulse:
        for shift in range(4, min(150, event.shape[0]-LENGTH), 8):
            w = np.zeros((LENGTH, 8, 4))
            w[:] = event[shift:shift+LENGTH]
            samples.append(project(w, mask).ravel())
    return np.asarray(samples)


def _bias_amplitude_moments(values):
    """Return training-view (RMS, mean, sample variance, overlay count).

    The RMS remains the scale of the positive half-normal birth prior. Mean and
    variance summarize code-7 overlay amplitudes for the accepted-bias history
    model. The count is the number of TRAIN overlay views, not unique parents.
    """
    samples = np.asarray(values, dtype=float).reshape(-1)
    if np.any(~np.isfinite(samples)) or np.any(samples <= 0):
        raise ValueError("training code-7 amplitudes must be positive and finite")
    count = int(len(samples))
    if count:
        rms = float(np.sqrt(np.mean(samples*samples)))
        mean = float(np.mean(samples))
        variance = float(np.var(samples, ddof=1)) if count > 1 else 0.0
    else:
        # With no observed overlay views, retain the historical unit
        # half-normal prior and its exact moments as an explicit fallback.
        rms = 1.0
        mean = rms*np.sqrt(2/np.pi)
        variance = rms*rms*(1-2/np.pi)
    return rms, mean, variance, count


def _fit_covariance(x, physical, rank=64, *, groups=None,
                    covariance_kind="ledoit_wolf", return_diagnostics=False):
    """Fit reduced covariance with legacy or parent-cluster shrinkage.

    ``ledoit_wolf`` preserves the original whitening estimator exactly.
    ``physical_cluster`` shrinks the equal-parent uncentered second moment
    toward the fixed physical target ``I + P.T@P / len(P)``. Its isotropic
    floor is exactly the estimated target weight; discarded residual modes
    are reported rather than folded into that floor.
    """
    n, d = x.shape
    if n < 3:
        raise ValueError(f"need at least 3 eligible post-clear windows, got {n}")
    phys = np.asarray(physical, dtype=float)
    if phys.ndim != 2 or phys.shape[1] != d or len(phys) < 2:
        raise ValueError("physical impulse samples must match the training feature dimension")
    rank = min(int(rank), d-1)
    if covariance_kind == "ledoit_wolf":
        centered = np.asarray(x, dtype=float) - np.asarray(x, dtype=float).mean(axis=0, keepdims=True)
        c_phys = np.eye(d) + (phys.T @ phys)/len(phys)
        chol_phys = np.linalg.cholesky(c_phys)
        white = solve_triangular(chol_phys, centered.T, lower=True).T
        fitted = LedoitWolf(assume_centered=False).fit(white)
        c_total = chol_phys @ fitted.covariance_ @ chol_phys.T
        eig, vec = np.linalg.eigh(0.5*(c_total+c_total.T))
        rho = max(float(np.mean(eig[:d-rank])), 1e-8)
        order = np.arange(d-1, d-rank-1, -1)
        excess = eig[order]-rho
        keep = excess > 1e-9
        if not np.any(keep):
            raise ValueError("Ledoit-Wolf covariance has no modes above its residual variance")
        result = (vec[:, order[keep]].T, excess[keep], float(fitted.shrinkage_), rho)
        diagnostics = {"estimator": "ledoit_wolf", "target": "physical whitening",
                       "physical_target_trace": float(np.trace(c_phys)),
                       "residual_trace_omitted": float(np.sum(eig[:d-rank]))}
    elif covariance_kind == "physical_cluster":
        if groups is None:
            raise ValueError("physical_cluster estimator requires parent-grouped windows")
        parent_groups = [np.asarray(group, dtype=float) for group in groups if len(group)]
        if len(parent_groups) < 2:
            raise ValueError("physical_cluster requires at least two parents with eligible windows")
        if sum(len(group) for group in parent_groups) != n:
            raise ValueError("parent groups must contain every training window exactly once")
        if any(group.ndim != 2 or group.shape[1] != d or not np.isfinite(group).all()
               for group in parent_groups):
            raise ValueError("each parent group must be finite [windows,dimension]")
        if any(not len(group) for group in parent_groups):
            raise ValueError("empty parent group")
        g = len(parent_groups)
        mean_covariance = np.zeros((d, d), dtype=float)
        sum_parent_norm_sq = 0.0
        for group in parent_groups:
            n_group = len(group)
            mean_covariance += (group.T @ group) / n_group
            # ||X.T X / n||_F == ||X X.T / n||_F; the Gram is only
            # n_group x n_group and avoids retaining one d x d matrix/parent.
            gram = group @ group.T
            sum_parent_norm_sq += float(np.sum(gram*gram)) / (n_group*n_group)
        mean_covariance /= g
        target = np.eye(d) + phys.T @ phys / len(phys)
        numerator = sum_parent_norm_sq - g * float(np.sum(mean_covariance*mean_covariance))
        beta = numerator / (g*(g-1))
        delta = mean_covariance-target
        target_distance = float(np.sum(delta*delta))
        shrinkage = 0.0 if target_distance <= np.finfo(float).tiny else float(np.clip(beta/target_distance, 0., 1.))
        # The fixed physical target contributes shrinkage*I as the true floor.
        # Preserve the physical low-rank contribution separately from sample
        # covariance modes so truncation never turns their trace into noise.
        residual_covariance = ((1-shrinkage)*mean_covariance +
                               shrinkage*(phys.T @ phys/len(phys)))
        residual_covariance = 0.5*(residual_covariance+residual_covariance.T)
        eig, vec = np.linalg.eigh(residual_covariance)
        order = np.argsort(eig)[::-1]
        top = order[:rank]
        values = np.maximum(eig[top], 0.)
        keep = values > 1e-10
        if not np.any(keep):
            raise ValueError("physical_cluster covariance has no residual modes above its fixed floor")
        omitted = np.maximum(eig[order[rank:]], 0.)
        rho = max(shrinkage, 1e-8)
        result = (vec[:, top[keep]].T, values[keep], shrinkage, rho)
        diagnostics = {"estimator": "physical_cluster", "parents": g,
            "requested_rank": int(rank), "selected_rank": int(np.count_nonzero(keep)),
            "parent_windows": [int(len(group)) for group in parent_groups],
            "shrinkage_to_fixed_physical_target": shrinkage,
            "physical_target_trace": float(np.trace(target)),
            "sample_second_moment_trace": float(np.trace(mean_covariance)),
            "target_frobenius_distance_sq": target_distance,
            "beta_cluster": float(beta), "sum_parent_covariance_norm_sq": float(sum_parent_norm_sq),
            "residual_trace_retained": float(values[keep].sum()),
            "residual_trace_omitted": float(omitted.sum()),
            "residual_eigenvalues_omitted": omitted.tolist(),
            "floor_is_target_weight": True}
    else:
        raise ValueError(f"unknown covariance estimator: {covariance_kind}")
    return (*result, diagnostics) if return_diagnostics else result


def fit(train_dir, destination, covariance_kind="ledoit_wolf", include_current_phase39=False,
        changepoint_decoder=False):
    """Fit post-clear covariance using only ``train/pmu.npy`` and design.

    ``ledoit_wolf`` remains the compatibility default. The explicitly selected
    ``physical_cluster`` estimator uses equal-weight parent covariance groups.
    """
    pmu, design = _read_design(train_dir, "train")
    allmask = np.ones((8, 4), dtype=bool)
    allmask[-1, 3] = bool(include_current_phase39)
    rows, strengths, load_strengths, bias_strengths, parents = [], [], [], [], set()
    covariance_groups = []
    for ordinal, (raw, row) in enumerate(zip(pmu, design, strict=True)):
        overlay = row.get("overlay", {})
        if int(overlay.get("code", -1)) == 7 and float(overlay.get("amplitude", 0.0)) > 0:
            # The overlay amplitude is already normalized by the physical
            # measurement dose (.015 log|V|, 25 A), so its train RMS is tau_bias.
            bias_strengths.append(float(overlay["amplitude"]))
        observation = row.get("observation", row.get("arm", "physical"))
        if observation not in {"as recorded", "physical", "quiet", "nominal"}:
            continue
        parent = row.get("parent", row.get("record", ordinal))
        if parent in parents:
            continue
        parents.add(parent)
        coords = _raw_coordinates(raw)
        parent_windows = []
        # Select spaced windows only after a completed electrical clear, with
        # no physical intervention active anywhere in the candidate support.
        for start in range(0, len(raw)-LENGTH+1, 24):
            w = raw[start:start+LENGTH]
            if not np.all(w[:, :, 4] > .5) or not _eligible_postclear(row, start):
                continue
            sample = project(coords[start:start+LENGTH], allmask).ravel()
            rows.append(sample)
            parent_windows.append(sample)
        if parent_windows:
            covariance_groups.append(np.asarray(parent_windows, dtype=float))
        strengths.extend(native_amplitude_ratio(3, e.get("strength", NATIVE_TORQUE_DOSE))
                         for e in row.get("truth", [])
                         if int(e.get("code", -1)) == 3 and float(e.get("strength", 1.0)) > 0)
        load_strengths.extend(abs(native_amplitude_ratio(4, e.get("strength", NATIVE_LOAD_FRACTION)))
                              for e in row.get("truth", [])
                              if int(e.get("code", -1)) == 4 and float(e.get("strength", 1.0)) != 0)
    if not rows:
        raise ValueError("training split contains no eligible post-clear windows")
    with np.load(RUNTIME / "torque_history.npz", allow_pickle=False) as native:
        native_response = np.asarray(native["response"], dtype=float)
        sites = np.asarray(native["sites"]).astype(str)
    physical = _physical_samples(native_response, allmask)
    bias_scale, bias_mean, bias_variance, bias_strength_count = _bias_amplitude_moments(bias_strengths)
    if bias_strength_count > 1:
        bias_moment_provenance = "empirical code-7 TRAIN overlay views; variance ddof=1; views are not deduplicated by parent"
    elif bias_strength_count == 1:
        bias_moment_provenance = "one empirical code-7 TRAIN overlay view; sample variance unavailable, stored as zero"
    else:
        bias_moment_provenance = "no code-7 TRAIN overlay views; exact unit half-normal moment fallback"
    basis, eigenvalues, shrinkage, noise_variance, covariance_diagnostics = _fit_covariance(
        np.asarray(rows), physical, groups=covariance_groups,
        covariance_kind=covariance_kind, return_diagnostics=True)
    amp_mean = float(np.median(strengths)) if strengths else 1.0
    amp_var = float(np.var(strengths, ddof=1)) if len(strengths) > 1 else 0.25
    # Load signatures are optional competing responses and come only from the
    # native training catalogue, transformed by the same Qnull and mask.
    with np.load(RUNTIME / "native_bank.npz", allow_pickle=False) as bank:
        pick = (bank["codes"] == 4) & (bank["valid_reports"] >= POST)
        native_load_response = np.asarray(bank["response"][pick], dtype=float)
        native_load_sites = np.asarray(bank["sites"][pick]).astype(str)
        load_sigs = []
        for response in native_load_response[:, :POST]:
            w = np.zeros((LENGTH, 8, 4))
            w[PRE:PRE+POST] = response / SCALE
            sig = project(w, allmask).ravel()
            load_sigs.extend((sig, -sig))
    dst = Path(destination)
    dst.parent.mkdir(parents=True, exist_ok=True)
    data_root = Path(train_dir).resolve()
    if not (data_root / "pmu.npy").is_file():
        data_root = data_root / "train"
    train_pmu_sha256 = _sha256_file(data_root / "pmu.npy")
    train_design_sha256 = _sha256_file(data_root / "design.json")
    np.savez_compressed(dst, basis=basis, eigenvalues=eigenvalues,
                        changepoint_decoder=bool(changepoint_decoder),
                        fast_electrical_only=bool(changepoint_decoder),
                        include_current_phase39=bool(include_current_phase39),
                        pending_electrical_rivals=bool(include_current_phase39),
                        native_response=native_response, native_sites=sites,
                        native_load_response=native_load_response,
                        native_load_sites=native_load_sites,
                        load_signatures=np.asarray(load_sigs), pulse_mean=amp_mean,
                        pulse_variance=amp_var,
                        pulse_scale=float(np.sqrt(np.mean(np.square(strengths)))) if strengths else 1.0,
                        load_scale=float(np.sqrt(np.mean(np.square(load_strengths)))) if load_strengths else 1.0,
                        load_mean=float(np.mean(load_strengths)) if load_strengths else 1.0,
                        load_variance=float(np.var(load_strengths, ddof=1)) if len(load_strengths)>1 else 0.25,
                        native_load_dose=NATIVE_LOAD_FRACTION,
                        native_torque_dose=NATIVE_TORQUE_DOSE,
                        native_load_fraction=NATIVE_LOAD_FRACTION,
                        bias_scale=bias_scale, bias_mean=bias_mean, bias_variance=bias_variance,
                        bias_strength_count=bias_strength_count,
                        bias_moment_provenance=bias_moment_provenance,
                        bias_log_voltage=BIAS_LOG_VOLTAGE, bias_current_A=BIAS_CURRENT_A,
                        native_dose_provenance="bayes_v3/build_native_bank.py: gen.tm.e += 0.10; load multiplier=1.10",
                        threshold=np.inf, noise_scale=noise_variance,
                        training_windows=len(rows), training_parents=len(parents),
                        shrinkage=shrinkage, trend_rank=2, reduction_rank=POST-2,
                        covariance_estimator=covariance_kind,
                        covariance_diagnostics_json=json.dumps(covariance_diagnostics, sort_keys=True),
                        inspected_physical_parents=len(parents),
                        covariance_parents=len(covariance_groups),
                        train_path=str(Path(train_dir).resolve()),
                        train_pmu_sha256=train_pmu_sha256,
                        train_design_sha256=train_design_sha256)
    return {"windows": len(rows), "parents": len(parents),
            "changepoint_decoder": bool(changepoint_decoder),
            "include_current_phase39": bool(include_current_phase39),
            "pending_electrical_rivals": bool(include_current_phase39),
            "inspected_physical_parents": len(parents), "covariance_parents": len(covariance_groups),
            "covariance_estimator": covariance_kind, "covariance_diagnostics": covariance_diagnostics,
            "rank": len(eigenvalues),
            "shrinkage_to_physical": float(shrinkage if covariance_kind == "physical_cluster" else 1-shrinkage),
            "trend_rank": 2,
            "pulse_mean": amp_mean, "pulse_variance": amp_var,
            "load_scale": float(np.sqrt(np.mean(np.square(load_strengths)))) if load_strengths else 1.0,
            "load_mean": float(np.mean(load_strengths)) if load_strengths else 1.0,
            "load_variance": float(np.var(load_strengths, ddof=1)) if len(load_strengths)>1 else 0.25,
            "bias_scale": bias_scale, "bias_mean": bias_mean,
            "bias_variance": bias_variance, "bias_strength_count": bias_strength_count,
            "bias_moment_provenance": bias_moment_provenance,
            "noise_variance": float(noise_variance),
            "train_pmu_sha256": train_pmu_sha256,
            "train_design_sha256": train_design_sha256,
            "sha256": hashlib.sha256(dst.read_bytes()).hexdigest()}


def load_weights(path):
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"joint torque weights not found: {p}; run fit() first")
    with np.load(p, allow_pickle=False) as f:
        out = {k: f[k] for k in f.files}
    tau = float(np.asarray(out.get("bias_scale", 1.0)))
    if not np.isfinite(tau) or tau <= 0:
        raise ValueError("candidate weight bias_scale must be positive and finite")
    # Existing frozen V1/V2 files omit these keys. Their birth model was
    # HalfNormal(tau), so recover its exact prior mean and variance without
    # rewriting those files.
    out.setdefault("bias_mean", np.asarray(tau*np.sqrt(2/np.pi)))
    out.setdefault("bias_variance", np.asarray(tau*tau*(1-2/np.pi)))
    out.setdefault("bias_strength_count", np.asarray(0, dtype=np.int64))
    out.setdefault("bias_moment_provenance", np.asarray("legacy_half_normal_moment_fallback"))
    required = {"basis", "eigenvalues", "native_response", "native_sites",
                "native_load_response", "native_load_sites", "load_mean", "load_variance",
                "native_load_dose",
                "load_signatures", "pulse_mean", "pulse_variance", "pulse_scale",
                "load_scale", "native_torque_dose", "native_load_fraction",
                "bias_scale", "bias_mean", "bias_variance", "bias_strength_count",
                "bias_log_voltage", "bias_current_A",
                "threshold", "noise_scale"}
    missing = required - out.keys()
    if missing:
        raise ValueError(f"candidate weight file missing {sorted(missing)}")
    return out


def _contiguous_null_peaks(stream, torque_onsets, radius=45):
    """Extract local peaks only from uninterrupted candidate windows.

    Entries are ``(candidate_onset, score)``; ``None`` marks a veto or an
    unavailable score and breaks the three-window confirmation sequence.
    Candidate onsets must advance by two reports, matching the online reader.
    """
    run, peaks = [], []
    onsets = tuple(int(t) for t in torque_onsets)
    for item in stream:
        if item is None:
            run.clear()
            continue
        k, score = int(item[0]), float(item[1])
        if run and k != run[-1][0] + 2:
            run.clear()
        run.append((k, score))
        if len(run) > 3:
            run.pop(0)
        if len(run) < 3:
            continue
        left, (center, value), right = run
        nearest = min((abs(center - t) for t in onsets), default=10**9)
        if nearest > int(radius) and value >= left[1] and value >= right[1]:
            peaks.append((center, value))
    return peaks


def _calibration_event_matches(truth, alarms, rate_hz=30.0, deadline_s=1.5):
    """Apply the release event gate using observed detection/publication time."""
    available = set(range(len(alarms)))
    matched = []
    for event in sorted(truth, key=lambda e: (int(e["onset"]), int(e.get("code", 0)))):
        onset = int(event["onset"])
        options = []
        for j in available:
            alarm = alarms[j]
            detected, published = alarm.get("detected"), alarm.get("published")
            if detected is None or published is None:
                continue
            detected, published = int(detected), int(published)
            if (0 <= detected-onset <= 45
                    and detected/rate_hz <= published/rate_hz <= onset/rate_hz+deadline_s):
                options.append((detected, published, j))
        if options:
            _, _, selected = min(options)
            available.remove(selected)
            matched.append((event, alarms[selected]))
        else:
            matched.append((event, None))
    return matched, available


_CALIBRATION_RUNTIME = None


def _calibration_worker_init(runtime):
    """Activate the selected runtime once in each calibration worker."""
    global _CALIBRATION_RUNTIME
    _CALIBRATION_RUNTIME = str(runtime) if runtime else None
    from reproducibility import bootstrap
    bootstrap.activate(Path(_CALIBRATION_RUNTIME) if _CALIBRATION_RUNTIME else None)


def _ordered_calibration_map(worker, jobs, workers):
    """Map record jobs with stable order and a spawn-safe process pool."""
    if int(workers) < 1:
        raise ValueError("workers must be at least 1")
    jobs = list(jobs)
    if int(workers) == 1:
        return [worker(job) for job in jobs]
    runtime = os.environ.get("P07_RUNTIME_ROOT")
    with ProcessPoolExecutor(max_workers=int(workers),
                             mp_context=multiprocessing.get_context("spawn"),
                             initializer=_calibration_worker_init,
                             initargs=(runtime,)) as pool:
        return list(pool.map(worker, jobs, chunksize=1))


def _calibration_null_record(job):
    """Extract contiguous null peaks for one record, including E gates."""
    raw, row, source_path = job
    from models.joint_window import JointTorque
    from bayes_v3.electrical import ElectricalObserver
    coords = np.asarray(raw)
    events = row.get("truth", [])
    torque_onsets = {int(e["onset"]) for e in events if int(e.get("code", -1)) in (3, 6)}
    source_reader = JointTorque(source_path)
    electrical = ElectricalObserver()
    stream = []
    baseline_windows = 0
    for end in range(1, len(coords)+1):
        electrical.update(coords[:end])
        if end < LENGTH or (end-POST) % 2:
            continue
        onset, start = end-POST, end-LENGTH
        if any(start <= int(t[0]) < end for t in electrical.transitions):
            stream.append(None)
            continue
        result = source_reader._score(coords[start:end], start)
        if result is None:
            stream.append(None)
            continue
        baseline_windows += 1
        stream.append((onset, float(result[1])))
    peaks = [score for _, score in _contiguous_null_peaks(stream, torque_onsets)]
    return peaks, baseline_windows


def _calibration_prediction_record(job):
    """Replay stateful E and torque readers for one record and threshold."""
    raw, threshold, source_path = job
    from models.joint_window import JointTorque
    from bayes_v3.electrical import ElectricalObserver
    coords = np.asarray(raw)
    reader = JointTorque(source_path)
    reader.weights["threshold"] = np.asarray(threshold)
    electrical = ElectricalObserver()
    predicted = []
    for end in range(1, len(coords)+1):
        electrical.update(coords[:end])
        predicted.extend(reader.update(coords[:end], electrical.transitions))
    return predicted


def calibrate(cal_dir, destination, weights_path=None, workers=1):
    """Select a peak threshold by replaying the full causal reader on cal only."""
    root = Path(cal_dir).resolve()
    if any(p.lower() in {"blind", "test", "evaluation"} for p in root.parts):
        raise ValueError("calibration refuses blind, test, or evaluation paths")
    pmu, design = _read_design(root, "cal")
    from reproducibility import bootstrap
    selected_runtime = os.environ.get("P07_RUNTIME_ROOT")
    bootstrap.activate(Path(selected_runtime) if selected_runtime else None)
    source = Path(weights_path) if weights_path else DEFAULT_CANDIDATE_PATH
    parent_null_peaks = defaultdict(list)
    records = []
    calibration_parent_ids = set()
    baseline_windows = 0
    for ordinal, (raw, row) in enumerate(zip(pmu, design, strict=True)):
        observation = row.get("observation", row.get("arm", "physical"))
        parent = row.get("parent", row.get("record", ordinal))
        calibration_parent_ids.add(str(parent))
        observation = str(observation)
        coords = np.asarray(raw)
        records.append((coords, row, parent, observation))
    null_jobs = [(raw, row, str(source)) for raw, row, _, _ in records]
    null_results = _ordered_calibration_map(_calibration_null_record, null_jobs, workers)
    for (_, row, parent, _), (peaks, window_count) in zip(records, null_results, strict=True):
        baseline_windows += int(window_count)
        parent_null_peaks[parent].extend(peaks)
    # Parents, rather than augmented views, are the independent units used to
    # propose threshold candidates. All views remain in the full replay below.
    null_peaks = [max(values) for values in parent_null_peaks.values() if values]
    if not null_peaks:
        raise ValueError("calibration has no non-torque local peaks after electrical gates")
    # Candidate thresholds come from null local-peak quantiles. Each candidate
    # is then replayed through the complete stateful online reader, including
    # accepted-pulse memory and explicit end/continue competitors.
    thresholds = sorted(set(float(np.quantile(null_peaks, q, method="higher"))
                            for q in (.95, .99)))
    total_targets = sum(1 for _, row, _, _ in records for e in row.get("truth", [])
                        if int(e.get("code", -1)) in (3, 6))
    target_parents = {str(parent) for _, row, parent, _ in records
                      if any(int(e.get("code", -1)) in (3, 6) for e in row.get("truth", []))}
    feasible = []
    trials = []
    for threshold_try in thresholds:
        exact, extras = 0, 0
        exact_parents, extra_parents = set(), set()
        by_view = defaultdict(lambda: {"targets": 0, "exact_torque": 0, "extras": 0})
        by_code = defaultdict(lambda: {"targets": 0, "exact_torque": 0, "extras": 0})
        prediction_jobs = [(raw, threshold_try, str(source)) for raw, _, _, _ in records]
        prediction_results = _ordered_calibration_map(
            _calibration_prediction_record, prediction_jobs, workers)
        for (raw, row, parent, observation), predicted in zip(records, prediction_results, strict=True):
            unmatched = [e for e in row.get("truth", []) if int(e.get("code", -1)) in (3, 6)]
            by_view[observation]["targets"] += len(unmatched)
            for event in unmatched:
                by_code[str(event.get("code"))]["targets"] += 1
            matched, unused_predictions = _calibration_event_matches(unmatched, predicted)
            for event, item in matched:
                if item is not None:
                    if str(item["source"]) == str(event.get("source", "")):
                        exact += 1
                        exact_parents.add(str(parent))
                        by_view[observation]["exact_torque"] += 1
                        by_code[str(event.get("code"))]["exact_torque"] += 1
                    else:
                        extras += 1
                        extra_parents.add(str(parent))
                        by_view[observation]["extras"] += 1
                        by_code[str(event.get("code"))]["extras"] += 1
            for i in sorted(unused_predictions):
                extras += 1
                extra_parents.add(str(parent))
                by_view[observation]["extras"] += 1
                by_code["background"]["extras"] += 1
        limit = max(1, int(np.ceil(.05*max(1, len(target_parents)))))
        trials.append({"threshold": threshold_try, "exact_torque": exact,
                       "exact_parents": len(exact_parents), "extras": extras,
                       "extra_parents": len(extra_parents), "extra_parent_limit": limit,
                       "targets": total_targets,
                       "by_observation": dict(by_view), "by_true_code": dict(by_code)})
        if len(extra_parents) <= limit:
            feasible.append((len(exact_parents), exact, -len(extra_parents), -extras, threshold_try))
    if feasible:
        _, _, _, _, threshold = max(feasible)
    else:
        chosen = min(trials, key=lambda p: (p["extra_parents"], -p["exact_parents"],
                                            -p["exact_torque"], -p["threshold"]))
        threshold = chosen["threshold"]
    with np.load(source, allow_pickle=False) as f:
        payload = {k: f[k] for k in f.files}
    cal_root = root if (root / "pmu.npy").is_file() else root / "cal"
    cal_pmu_sha256 = _sha256_file(cal_root / "pmu.npy")
    cal_design_sha256 = _sha256_file(cal_root / "design.json")
    payload["threshold"] = np.asarray(threshold)
    payload["calibration_thresholds"] = np.asarray(thresholds)
    payload["cal_pmu_sha256"] = cal_pmu_sha256
    payload["cal_design_sha256"] = cal_design_sha256
    dst = Path(destination)
    dst.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(dst, **payload)
    return {"threshold": threshold, "baseline_windows": baseline_windows,
            "calibration_parents": len(calibration_parent_ids),
            "calibration_parent_ids": sorted(calibration_parent_ids),
            "calibration_views": len(records),
            "null_local_peaks": len(null_peaks),
            "targets": total_targets, "trials": trials,
            "cal_pmu_sha256": cal_pmu_sha256,
            "cal_design_sha256": cal_design_sha256,
            "calibration_path": str(root),
            "sha256": hashlib.sha256(dst.read_bytes()).hexdigest()}


DEFAULT_CANDIDATE_PATH = Path(__file__).resolve().parents[1] / "output/review_campaign_20261203/weights/joint_torque.npz"


def _main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="Calibrate the joint torque threshold on CAL only")
    parser.add_argument("cal_dir", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--weights", type=Path, default=None)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args(argv)
    result = calibrate(args.cal_dir, args.destination, args.weights, workers=args.workers)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    _main()
