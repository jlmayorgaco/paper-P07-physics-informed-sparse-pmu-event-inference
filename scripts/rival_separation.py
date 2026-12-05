"""Mechanistic, development-only bus-35/bus-36 torque separation study.

Uses the frozen v3 torque operators, their weighted temporal detrending and
post-electrical recovery subspace. Event windows are aligned to the simulated
secondary onset, so window results are conditional diagnostics, not blind
stream or oracle-free event-reader performance.
"""
from __future__ import annotations

import argparse
import hashlib
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from sklearn.covariance import LedoitWolf
from sklearn.discriminant_analysis import LinearDiscriminantAnalysis
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score, confusion_matrix
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "output/reproducibility/runtime/src"
sys.path.insert(0, str(RUNTIME))
from bayes_v3 import torque_innovation as ti  # noqa: E402

ARM = {"quiet": 0, "no_second": 0, "torque35": 1, "torque35_089": 1, "torque35_110": 1,
       "torque36": 2, "torque36_089": 2, "torque36_110": 2}
CHANNELS = {"V": (0, 1), "Iangle": (3,), "Iangle22": (3,), "I": (2, 3), "both": (0, 1, 2, 3)}
VIEW_NAMES = ("native_noise", "dropout", "bias", "mixed")
_OPERATOR_CACHE = {}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def rows_from_design(d):
    if isinstance(d, list):
        return d
    for key in ("records", "design", "rows"):
        if isinstance(d.get(key), list):
            return d[key]
    raise ValueError("unrecognized pair_design.json row schema")


def get_onset(row, fallback=300):
    if row.get("second_onset_reports") is not None:
        return int(row["second_onset_reports"])
    for ev in row.get("truth", []):
        if isinstance(ev, dict) and (ev.get("code") == 3 or "torque" in str(ev.get("kind", "")).lower()):
            return int(ev["onset"])
    return int(row.get("onset", fallback))


def get_split_rows(rows, split, n):
    selected = [r for r in rows if str(r.get("split", split)).lower() == split]
    # A split-local design file has no split field and exactly n rows.
    if not selected and len(rows) == n:
        selected = rows
    if len(selected) != n:
        raise ValueError(f"{split}: expected {n} design rows, found {len(selected)}")
    return selected


def build_subset_operator(mask, cov, subset, recovery):
    """Rebuild frozen bases in the selected, whitened metric from raw sources.

    Rebuilding before P/U avoids projecting full-channel templates and then
    projecting them a second time after modality ablation or whitening.
    """
    key = (mask.astype(np.uint8).tobytes(), subset, bool(recovery), hashlib.sha256(cov.tobytes()).digest())
    if key in _OPERATOR_CACHE:
        return _OPERATOR_CACHE[key]
    history = RUNTIME / "bayes_v3/torque_history.npz"
    cols_all = np.flatnonzero(mask.ravel())
    pmu_all = np.repeat(np.arange(8), 4)[cols_all]
    channel_all = np.tile(np.arange(4), 8)[cols_all]
    keep = np.isin(channel_all, CHANNELS[subset])
    if subset == "Iangle22":
        keep &= pmu_all == 5
    cols = cols_all[keep]
    if not len(cols):
        raise ValueError("channel subset unavailable")
    subcov = cov[np.ix_(cols, cols)]
    eigval, eigvec = np.linalg.eigh(subcov)
    whitener = (eigvec * (1.0 / np.sqrt(np.maximum(eigval, 1e-8)))) @ eigvec.T
    with np.load(history) as f:
        sites = f["sites"].copy()
        response = f["response"][:, :, mask] / np.broadcast_to(ti.SD, (8, 4))[mask]
    response = response[:, :, keep] @ whitener.T
    impulse = np.diff(response, axis=1)
    samples = np.concatenate([impulse[:, s:s+ti.L] for s in range(5, 170, 8)], axis=0)
    projected = np.einsum("ij,njc->nic", ti.P, samples).reshape(len(samples), -1)
    _, sv, vr = np.linalg.svd(projected, full_matrices=False)
    nphys = min(20, np.count_nonzero(sv > .002*sv[0])) if len(sv) and sv[0] else 0
    spans = [vr[:nphys]] if nphys else []
    if recovery:
        with np.load(RUNTIME / "bayes_v3/recovery_training.npz") as f:
            tails = f["window"][:, :, mask] / np.broadcast_to(ti.SD, (8, 4))[mask]
        tails = tails[:, :, keep] @ whitener.T
        d = np.einsum("ij,njc->nic", ti.P, tails).reshape(len(tails), -1)
        _, vals, basis = np.linalg.svd(d, full_matrices=False)
        ndev = min(20, np.count_nonzero(vals > .025*vals[0])) if len(vals) and vals[0] else 0
        if ndev:
            spans.append(basis[:ndev])
    span = np.vstack(spans) if spans else np.empty((0, ti.L*len(cols)))
    if len(span):
        _, s, v = np.linalg.svd(span, full_matrices=False)
        rank = min(40 if recovery else 20, np.count_nonzero(s > .002*s[0])) if s[0] else 0
        u = v[:rank]
    else:
        u = span
    built = (keep, cols, whitener, sites, u, response)
    _OPERATOR_CACHE[key] = built
    return built


def feature_and_templates(record, row, subset, cov, recovery=True, offset_adjust=0, onset_fallback=300):
    """Build detrended/whitened response plus frozen subspace/template data."""
    onset = get_onset(row, onset_fallback) + int(offset_adjust)
    left, right = ti.LEFT, ti.RIGHT
    raw = np.asarray(record[max(0, onset-left):onset+right], dtype=float)
    if len(raw) != left+right:
        raise ValueError(f"event window out of range at report {onset}")
    avail = (raw[:, :, 4] > .5).all(axis=0)
    bits = sum(1 << j for j in np.flatnonzero(avail))
    if bits == 0:
        raise ValueError("no PMU remained available in the event window")
    mask = np.repeat(np.array([bool(bits & (1 << i)) for i in range(8)])[:, None], 4, axis=1)
    mask[-1, 3] = False
    keep, cols, whitener, sites, u, response = build_subset_operator(mask, cov, subset, recovery)
    y = raw[:, :, :4].copy()
    y[:, :, 1] = np.unwrap(y[:, :, 1], axis=0)
    y[:, :, 3] = np.rad2deg(np.unwrap(np.deg2rad(y[:, :, 3]), axis=0))
    scale = np.broadcast_to(ti.SD, (8, 4)).ravel()[cols]
    z = y.reshape(len(y), -1)[:, cols] / scale
    pre = ((ti.P @ z) @ whitener.T).reshape(-1)
    post = pre - u.T @ (u @ pre) if len(u) else pre.copy()
    # Build unprojected physical step signatures; apply P and U once in this
    # selected, TRAIN-whitened metric. Keep physical gains both before and
    # after the recovery projection so disappearance can be measured.
    def scores_for(observation, project_u):
        def one(offset):
            start = left + int(offset)
            steps = np.zeros((len(sites), left+right, len(cols)))
            steps[:, start:] = response[:, :left+right-start]
            templates = np.einsum("ij,njc->nic", ti.P, steps).reshape(len(sites), -1)
            if project_u and len(u):
                templates = templates - (templates @ u.T) @ u
            dot = np.maximum(0., templates @ observation)
            return dot**2 / np.maximum(np.sum(templates*templates, axis=1), 1e-12)
        gains = np.stack([one(0)] + [one(k) for k in range(-8, 17, 2) if k != 0])
        per_site = gains.max(axis=0)
        scores = [0., -np.inf, -np.inf]
        for j, site in enumerate(sites):
            bus = int(str(site).replace("BUS", ""))
            if bus == 35: scores[1] = float(per_site[j])
            if bus == 36: scores[2] = float(per_site[j])
        return scores

    class_scores = {"pre_U": scores_for(pre, False), "post_U": scores_for(post, True)}
    epre = float(pre @ pre); epost = float(post @ post)
    return np.r_[pre, post], class_scores, {"pmus": int(avail.sum()), "selected_channels": int(len(cols)),
        "recovery_rank": int(len(u)), "pre_projection_energy": epre, "post_projection_energy": epost,
        "retained_energy_fraction": epost/max(epre, 1e-12)}


def fit_whitener(records, rows):
    """Estimate channel residual covariance from TRAIN no-second continuations."""
    samples = []
    for x, row in zip(records, rows):
        if row.get("arm") != "no_second":
            continue
        # After the primary event clears and before the late quiet tail ends.
        chunk = np.asarray(x[330:700, :, :4], float).copy()
        chunk[:, :, 1] = np.unwrap(chunk[:, :, 1], axis=0)
        chunk[:, :, 3] = np.rad2deg(np.unwrap(np.deg2rad(chunk[:, :, 3]), axis=0))
        scaled = chunk.reshape(len(chunk), -1) / np.broadcast_to(ti.SD, (8, 4)).ravel()
        # First differences reduce residual operating-point/slow-swing content.
        d = np.diff(scaled, axis=0)
        avail = (x[331:700, :, 4] > .5).all(axis=0)
        good = np.repeat(avail, 4)
        if good.sum():
            padded = np.zeros((len(d), 32))
            padded[:, good] = d[:, good]
            samples.append(padded)
    if not samples:
        raise ValueError("TRAIN no-second continuation unavailable for whitening")
    data = np.vstack(samples)
    fitted = LedoitWolf().fit(data)
    return fitted.covariance_, {"samples": int(len(data)),
        "estimator": "Ledoit-Wolf on TRAIN no-second post-event first differences",
        "interpretation": "empirical correlated residual covariance; includes remaining plant variation and is not a sensor-only calibration certificate",
        "shrinkage": float(fitted.shrinkage_)}


def evaluate_classifier(train_x, train_y, test_x, test_y, test_arms, test_onsets):
    out = {}
    for name, model in {
        "trained_discriminant": make_pipeline(StandardScaler(), LogisticRegression(C=.1, max_iter=2000, class_weight="balanced")),
        "trained_gaussian_discriminant": LinearDiscriminantAnalysis(solver="lsqr", shrinkage="auto"),
    }.items():
        model.fit(train_x, train_y)
        pred = model.predict(test_x)
        out[name] = {"balanced_accuracy": float(balanced_accuracy_score(test_y, pred)),
                     "confusion_matrix": confusion_matrix(test_y, pred, labels=[0, 1, 2]).tolist(),
                     "label_order": ["no_second_or_quiet", "torque35", "torque36"],
                     "cal_accuracy_by_exact_arm": {arm: float(np.mean(pred[np.asarray(test_arms) == arm] == test_y[np.asarray(test_arms) == arm]))
                                                   for arm in sorted(set(test_arms))},
                     "cal_accuracy_by_simulated_onset": {str(onset): float(np.mean(pred[np.asarray(test_onsets) == onset] == test_y[np.asarray(test_onsets) == onset]))
                                                         for onset in sorted(set(test_onsets))}}
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", type=Path, default=ROOT / "output/rival_study/v2")
    ap.add_argument("--design", type=Path, default=ROOT / "output/rival_study/v2/pair_design.json")
    ap.add_argument("--output", type=Path, default=ROOT / "reproducibility/rival_study/channel_diagnostic_corrected.json")
    ap.add_argument("--window-onset-offsets", type=int, nargs="*", default=[-15, 0, 15])
    args = ap.parse_args()
    if args.output.exists():
        raise FileExistsError(f"preserving prior result: {args.output}")
    design = json.loads(args.design.read_text(encoding="utf-8"))
    all_rows = rows_from_design(design)
    arrays, row_sets, views = {}, {}, {}
    for split in ("train", "cal"):
        folder = args.data / split
        arrays[split] = np.load(folder / "pmu.npy", mmap_mode="r")
        row_sets[split] = get_split_rows(all_rows, split, len(arrays[split]))
        view_path = folder / "pmu_views.npy"
        views[split] = np.load(view_path, mmap_mode="r") if view_path.exists() else None
    active_views = list(enumerate(VIEW_NAMES)) if all(views[s] is not None for s in ("train", "cal")) else [(0, "native_noise")]
    trparents = {str(r.get("parent")) for r in row_sets["train"]}
    caparents = {str(r.get("parent")) for r in row_sets["cal"]}
    overlap = trparents & caparents
    if overlap:
        raise ValueError(f"parent leakage across TRAIN/CAL: {sorted(overlap)}")
    train_classes = {ARM[r["arm"]] for r in row_sets["train"] if r.get("arm") in ARM}
    if train_classes != {0, 1, 2}:
        raise ValueError("TRAIN lacks one or more classes")
    cov, noise_receipt = fit_whitener(arrays["train"], row_sets["train"])
    parent_onsets = {}
    for split in ("train", "cal"):
        for row in row_sets[split]:
            arm = str(row.get("arm", ""))
            if arm.startswith("torque35") or arm.startswith("torque36"):
                parent_onsets.setdefault((split, str(row.get("parent"))), []).append(get_onset(row))
    summaries, classifiers, matched = {}, {}, {}
    for view_i, view_name in active_views:
      for subset in CHANNELS:
       for recovery in (False, True):
        tag = f"{view_name}/{subset}/{'post_recovery_U' if recovery else 'pre_recovery_U'}"
        feature_sets = {}
        score_rows = []
        energy_rows = []
        for split in ("train", "cal"):
            xx = arrays[split] if views[split] is None else views[split][:, view_i]
            feats, labels, groups = [], [], []
            for i, row in enumerate(row_sets[split]):
                arm = row.get("arm")
                if arm not in ARM: continue
                fallback = int(np.median(parent_onsets.get((split, str(row.get("parent"))), [300])))
                z, scores, diag = feature_and_templates(xx[i], row, subset, cov, recovery, onset_fallback=fallback)
                feats.append(z); labels.append(ARM[arm]); groups.append(str(row.get("parent")))
                score_rows.append((split, arm, scores, str(row.get("parent"))))
                energy_rows.append({"split": split, "arm": arm, **diag})
            feature_sets[split] = (np.asarray(feats), np.asarray(labels), groups)
        tx, ty, tg = feature_sets["train"]
        cx, cy, cg = feature_sets["cal"]
        cal_arms = [r["arm"] for r in row_sets["cal"] if r.get("arm") in ARM]
        cal_onsets = [get_onset(r, int(np.median(parent_onsets.get(("cal", str(r.get("parent"))), [300])))) for r in row_sets["cal"] if r.get("arm") in ARM]
        classifiers[tag] = evaluate_classifier(tx, ty, cx, cy, cal_arms, cal_onsets)
        # Physical Gaussian likelihood with source, onset and nonnegative
        # amplitude nuisance profiled over frozen v3 templates, before and
        # after the recovery projection.
        classifiers[tag]["profiled_physical_gaussian"] = {}
        for stage in ("pre_U", "post_U"):
            ps, py, par = [], [], []
            for split, arm, scores, parent in score_rows:
                if split != "cal": continue
                ps.append(int(np.argmax(scores[stage]))); py.append(ARM[arm]); par.append(arm)
            classifiers[tag]["profiled_physical_gaussian"][stage] = {
                "balanced_accuracy": float(balanced_accuracy_score(py, ps)),
                "confusion_matrix": confusion_matrix(py, ps, labels=[0, 1, 2]).tolist(),
                "cal_accuracy_by_exact_arm": {arm: float(np.mean(np.asarray(ps)[np.asarray(par) == arm] == np.asarray(py)[np.asarray(par) == arm]))
                                               for arm in sorted(set(par))},
                "nuisance": "nonnegative amplitude profiled; frozen source and onset templates; true intervention window supplied",
            }
        # Report explicit matched-pair contrasts and amplitude/onset design.
        by_parent = {}
        for split, arm, scores, parent in score_rows:
            if split != "cal": continue
            by_parent.setdefault(parent, {}).setdefault(ARM[arm], []).append(scores)
        pair_rows = []
        for parent, ss in by_parent.items():
            if all(a in ss for a in (0, 1, 2)):
                nscore = np.mean([v["post_U"] for v in ss[0]], axis=0)
                s35 = np.mean([v["post_U"] for v in ss[1]], axis=0)
                s36 = np.mean([v["post_U"] for v in ss[2]], axis=0)
                npre = np.mean([v["pre_U"] for v in ss[0]], axis=0)
                s35pre = np.mean([v["pre_U"] for v in ss[1]], axis=0)
                s36pre = np.mean([v["pre_U"] for v in ss[2]], axis=0)
                pair_rows.append({"parent": parent, "post_U_margin_35_minus_36": float(s35[1]-s35[2]),
                                  "post_U_margin_36_minus_35": float(s36[2]-s36[1]),
                                  "no_second_max_torque_gain_post_U": float(max(nscore[1:])),
                                  "pre_U_margin_35_minus_36": float(s35pre[1]-s35pre[2]),
                                  "pre_U_margin_36_minus_35": float(s36pre[2]-s36pre[1]),
                                  "no_second_max_torque_gain_pre_U": float(max(npre[1:]))})
        matched[tag] = pair_rows
        energy_summary = {}
        for split in ("train", "cal"):
            for arm in sorted(ARM):
                entries = [e for e in energy_rows if e["split"] == split and ARM[e["arm"]] == ARM[arm]]
                if entries:
                    energy_summary[f"{split}/class{ARM[arm]}"] = {
                        "records": len(entries),
                        "median_pre_projection_energy": float(np.median([e["pre_projection_energy"] for e in entries])),
                        "median_post_projection_energy": float(np.median([e["post_projection_energy"] for e in entries])),
                        "median_retained_energy_fraction": float(np.median([e["retained_energy_fraction"] for e in entries])),
                    }
        summaries[tag] = {"train_records": len(tx), "cal_records": len(cx), "train_parents": len(set(tg)), "cal_parents": len(set(cg)),
                          "projection_energy": energy_summary, "calibration_noise_whitening": noise_receipt}
        # Onset nuisance check is evaluated separately below.
    onset_sensitivity = {}
    for offset in args.window_onset_offsets:
        per = []
        for i, row in enumerate(row_sets["cal"]):
            if row.get("arm") not in ARM: continue
            fallback = int(np.median(parent_onsets.get(("cal", str(row.get("parent"))), [300])))
            z, scores, _ = feature_and_templates(arrays["cal"][i], row, "both", cov, True, offset_adjust=offset, onset_fallback=fallback)
            per.append({"arm": row["arm"], "parent": row.get("parent"), "predicted_arm": ["no_second", "torque35", "torque36"][int(np.argmax(scores["post_U"]))]})
        y = [ARM[p["arm"]] for p in per]; pred = [ARM[p["predicted_arm"]] for p in per]
        onset_sensitivity[str(offset)] = {"balanced_accuracy": float(balanced_accuracy_score(y, pred)), "records": len(y)}
    # Strength/onset describe only the development design; crossed strengths
    # make amplitude an explicit nuisance rather than a site proxy.
    nuisance = {}
    for split in ("train", "cal"):
        for row in row_sets[split]:
            if row.get("arm") not in ("torque35", "torque35_089", "torque35_110", "torque36", "torque36_089", "torque36_110"): continue
            item = nuisance.setdefault(f"{split}/{row['arm']}", {"onsets": [], "strengths": []})
            events = row.get("truth", [])
            torque = next((e for e in events if isinstance(e, dict) and int(e.get("code", -1)) == 3), {})
            item["onsets"].append(get_onset(row, int(np.median(parent_onsets.get((split, str(row.get("parent"))), [300])))))
            item["strengths"].append(row.get("secondary_strength_pu_or_fraction", torque.get("strength")))
    strength_crossing = {}
    for split in ("train", "cal"):
        by_site = {"35": set(), "36": set()}
        for row in row_sets[split]:
            arm = str(row.get("arm", ""))
            site = "35" if arm.startswith("torque35") else "36" if arm.startswith("torque36") else None
            events = row.get("truth", [])
            torque = next((e for e in events if isinstance(e, dict) and int(e.get("code", -1)) == 3), {})
            strength = row.get("secondary_strength_pu_or_fraction", torque.get("strength"))
            if site and strength is not None:
                by_site[site].add(float(strength))
        strength_crossing[split] = {"strengths_by_site_pu": {k: sorted(v) for k, v in by_site.items()},
                                    "same_strength_set_at_both_sites": by_site["35"] == by_site["36"],
                                    "at_least_two_strengths_per_site": min(map(len, by_site.values())) >= 2}
    result = {
        "status": "complete", "scope": "new ANDES development paired rival study",
        "accuracy_scope": "TRAIN-fit, CAL parent-disjoint; event-window diagnostics supply simulated onset for window extraction",
        "claim_limit": "Not a blind onset/source detector and not a seven-class evaluation. Source separation is tested at two crossed torque strengths; event-window extraction still uses simulated onset.",
        "inputs": {"design_sha256": sha(args.design), "train_sha256": sha(args.data/"train"/"pmu.npy"),
                   "cal_sha256": sha(args.data/"cal"/"pmu.npy"), "runtime_torque_operator_sha256": sha(RUNTIME/"bayes_v3/torque_innovation.py"),
                   "torque_history_sha256": sha(RUNTIME/"bayes_v3/torque_history.npz"),
                   "recovery_training_sha256": sha(RUNTIME/"bayes_v3/recovery_training.npz")},
        "protocol": {"event_window": [ti.LEFT, ti.RIGHT], "sample_rate_hz": 30,
                     "channel_subsets": {k: list(v) for k, v in CHANNELS.items()},
                     "pmu_order_bus": [2, 5, 6, 10, 19, 22, 29, 39],
                     "Iangle22": "Current-angle-only features from PMU bus 22 (array index 5)",
                     "detrend": "frozen torque_innovation P, applied once after TRAIN-only correlated channel whitening",
                     "post_recovery_projection": "U rebuilt rank-revealing from raw torque_history and recovery_training after channel restriction/whitening, then P; no full-channel projection is reused",
                     "whitening": noise_receipt, "views": [n for _, n in active_views],
                     "grouping": "TRAIN and CAL parent sets disjoint; classifiers fit TRAIN only"},
        "intervention_nuisance": nuisance, "crossed_strength_check": strength_crossing,
        "onset_window_sensitivity": onset_sensitivity,
        "response_and_classifier_summary": summaries, "held_out_classification": classifiers,
        "paired_template_margins": matched,
        "notable_scope": "Profiled physical Gaussian uses frozen source/onset templates and nonnegative amplitude fit; onset window is supplied, so it is a conditional rival test.",
        "analysis_sha256": sha(Path(__file__)),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    print(json.dumps({"status": result["status"], "tags": len(classifiers), "parent_overlap": len(overlap), "onset_sensitivity": onset_sensitivity}, indent=2))


if __name__ == "__main__":
    main()
