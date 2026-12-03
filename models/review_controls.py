"""Trainable review controls for causal event, family, and site inference.

The spectral reader here is an independently implemented causal baseline. It is
not a reproduction of Li and Wang. Training/calibration folders must be made
from physically simulated parents and split before any parent augmentation.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import warnings
from pathlib import Path

import numpy as np

FIRST, CADENCE, PMUS = 75, 3, (2, 5, 6, 10, 19, 22, 29, 39)


def _read(folder):
    folder = Path(folder)
    x = np.load(folder / "pmu.npy", mmap_mode="r", allow_pickle=False)
    design = json.loads((folder / "design.json").read_text(encoding="utf-8"))
    if x.ndim != 4 or x.shape[1:] != (720, 8, 5) or len(x) != len(design):
        raise ValueError(f"expected records [N,720,8,5] with matching design: {folder}")
    parents = [str(r.get("parent", f"record-{i}")) for i, r in enumerate(design)]
    return x, design, set(parents)


def _target(events, pub):
    # A causal target is positive for 45 reports from the recorded onset. It
    # never consults event end. Sensor-integrity overlays 5/6/7 are composite
    # labels and take precedence over their underlying physical event; all
    # other concurrent onsets are unknown rather than quiet.
    recent = [e for e in events if int(e["onset"]) <= pub <= int(e["onset"]) + 45]
    integrity = [e for e in recent if int(e["code"]) in (5, 6, 7)]
    if len(integrity) == 1:
        return int(integrity[0]["code"])
    if len(integrity) > 1 or len(recent) > 1:
        return -1
    return int(recent[0]["code"]) if recent else 0


def _electrical_features(record, ends):
    """Same causal electrical summary used by the existing tree control."""
    from models.andes_controls import _runtime_check
    import seven_trees
    _runtime_check(seven_trees)
    return seven_trees.features_many(np.asarray(record), np.asarray(ends, dtype=np.int64))


def _spectral_features(record, ends, width=30):
    """Causal log-band powers of voltage, frequency, and signed active power."""
    x = np.asarray(record, dtype=np.float64)
    rows = []
    for end in np.asarray(ends, dtype=int):
        w = x[max(0, end - width):end]
        valid = w[:, :, 4] > .5
        v = np.exp(np.clip(w[:, :, 0], -2, 2))
        angle = np.unwrap(w[:, :, 1], axis=0)
        freq = np.zeros_like(angle)
        if len(w) > 1:
            freq[1:] = np.diff(angle, axis=0) * 30 / (2 * np.pi)
        current = np.maximum(w[:, :, 2], 0)
        ia = np.unwrap(np.deg2rad(w[:, :, 3]), axis=0)
        power = v[:, :7] * current[:, :7] * np.cos(angle[:, :7] - ia[:, :7]) / 100.
        sig = np.column_stack((v, np.clip(freq, -4, 4), np.clip(power, -8, 8)))
        sig[~np.column_stack((valid, valid, valid[:, :7]))] = np.nan
        with np.errstate(invalid="ignore"), warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            sig = sig - np.nanmedian(sig[:min(30, len(sig))], axis=0)
        sig = np.nan_to_num(sig, nan=0., posinf=0., neginf=0.)
        if len(sig) < width:
            sig = np.pad(sig, ((width-len(sig), 0), (0, 0)), mode="edge")
        sig = sig[-width:]
        spec = np.abs(np.fft.rfft(sig * np.hanning(width)[:, None], axis=0)) / width
        # Exclude DC: summarize low, mid and high temporal frequency bands.
        bands = np.array_split(np.arange(1, spec.shape[0]), 3)
        rows.append(np.concatenate([np.log1p(spec[b].mean(axis=0)) for b in bands]))
    return np.asarray(rows, dtype=np.float32)


def _examples(folder, feature_fn, stride=9):
    records, design, _ = _read(folder)
    xx, yy = [], []
    for i, row in enumerate(design):
        pubs = np.arange(FIRST, 720, stride, dtype=np.int64)
        ends = pubs + 1
        feats = feature_fn(records[i], ends)
        events = row.get("truth", [])
        for j, pub in enumerate(pubs):
            target = _target(events, int(pub))
            if target < 0:  # overlapping-event/unknown prefixes are not quiet examples
                continue
            xx.append(feats[j]); yy.append(target)
    return np.asarray(xx, np.float32), np.asarray(yy, np.int64)


def _pmu_examples(folder, feature_fn, stride=9):
    """Causal PMU identity examples during the onset-conditioned 5/6/7 window."""
    records, design, _ = _read(folder)
    xx, yy = [], []
    for i, row in enumerate(design):
        events = row.get("truth", [])
        pubs = np.arange(FIRST, 720, stride, dtype=np.int64)
        feats = feature_fn(records[i], pubs + 1)
        for j, pub in enumerate(pubs):
            code = _target(events, int(pub))
            if code not in (5, 6, 7):
                continue
            active = [e for e in events if int(e["code"]) == code
                      and int(e["onset"]) <= pub <= int(e["onset"]) + 45]
            if len(active) != 1:
                continue
            label = str(active[0].get("pmu", active[0].get("source", ""))).upper()
            if not label.startswith("PMU"):
                continue
            yy.append(label); xx.append(feats[j])
    return np.asarray(xx, np.float32), np.asarray(yy)


def _event_threshold(probabilities, design, labels):
    """Choose a persistent alarm threshold by event F1 on CAL only.

    The frontier reports trigger recall independently from correct-family
    matches. The selection rule is maximum event F1 (correct code matches as
    TP; unmatched alarms and events as FP/FN), with fewer extras then higher
    threshold as deterministic tie breaks.
    """
    thresholds = np.linspace(.05, .95, 37)
    labels = list(map(int, labels)); zero = labels.index(0)
    front = []
    for threshold in thresholds:
        n_events = trigger_hits = class_hits = extras = 0
        for probs, row in zip(probabilities, design):
            truth = sorted(row.get("truth", []), key=lambda e: int(e["onset"]))
            alarms = []; active = {c: False for c in range(1, 8)}
            quiet = {c: 0 for c in range(1, 8)}; run = {c: 0 for c in range(1, 8)}
            for j, p in enumerate(probs):
                pub = FIRST + j * CADENCE
                k = int(np.argmax(p)); code = labels[k]; score = float(p[k])
                for c in range(1, 8):
                    cp = float(p[labels.index(c)]) if c in labels else 0.
                    if active[c]:
                        quiet[c] = quiet[c] + 1 if cp < threshold * .5 else 0
                        if quiet[c] >= 15: active[c] = False; quiet[c] = 0
                    run[c] = run[c] + 1 if c == code and score >= threshold and score > float(p[zero]) else 0
                if code and run[code] >= 5 and not active[code]:
                    alarms.append((code, pub)); active[code] = True; run[code] = 0
            used = set(); n_events += len(truth)
            for event in truth:
                onset = int(event["onset"])
                match = next((i for i, (_, pub) in enumerate(alarms)
                              if i not in used and onset <= pub <= onset + 45), None)
                if match is None: continue
                used.add(match); trigger_hits += 1
                if alarms[match][0] == int(event["code"]): class_hits += 1
            extras += len(alarms) - len(used)
        f1 = 2 * class_hits / max(1, n_events + trigger_hits + extras)
        front.append({"threshold": float(threshold), "events": n_events,
                      "trigger_hits": trigger_hits, "class_hits": class_hits,
                      "extras": extras, "event_f1": f1})
    selected = max(front, key=lambda r: (r["event_f1"], -r["extras"], r["threshold"]))
    return selected["threshold"], {"frontier": front, "selected": selected,
        "selection": "maximum CAL event F1; tie-break fewer extra alarms, then higher threshold",
        "scope": "calibration only; trigger matching ignores predicted family; class_hits requires exact family"}


def _fit_one(train_dir, cal_dir, output, kind):
    import joblib
    from sklearn.ensemble import ExtraTreesClassifier
    feature_fn = _electrical_features if kind == "trees" else _spectral_features
    x, y = _examples(train_dir, feature_fn)
    if set(np.unique(y)) != set(range(8)):
        raise ValueError(f"TRAIN must include quiet and all seven event families; got {np.unique(y)}")
    px, py = _pmu_examples(train_dir, feature_fn)
    required_pmus = {f"PMU{p}" for p in PMUS}
    if not len(py) or not required_pmus.issubset(set(map(str, py))):
        raise ValueError(f"TRAIN PMU identity head must include all eight PMUs; found {sorted(set(map(str, py)))}")
    family = ExtraTreesClassifier(n_estimators=400, min_samples_leaf=2, max_features="sqrt",
        class_weight="balanced", random_state=20261203, n_jobs=1).fit(x, y)
    pmu = ExtraTreesClassifier(n_estimators=300, min_samples_leaf=2, max_features="sqrt",
        class_weight="balanced", random_state=20261204, n_jobs=1).fit(px, py)
    cal_records, cal_design, _ = _read(cal_dir)
    cal_probs = []
    for rec in cal_records:
        ends = np.arange(FIRST, 720, CADENCE, dtype=np.int64) + 1
        cal_probs.append(family.predict_proba(feature_fn(rec, ends)))
    threshold, calibration = _event_threshold(cal_probs, cal_design, family.classes_)
    pmu_counts = {str(c): {"events": 0, "correct": 0} for c in (5, 6, 7)}
    for rec, row in zip(cal_records, cal_design):
        for event in row.get("truth", []):
            onset, code = int(event["onset"]), int(event["code"])
            if code not in (5, 6, 7) or onset < FIRST or onset >= 720:
                continue
            end = min(720, onset + 46)
            pred = str(pmu.predict(feature_fn(rec, np.array([end])))[0])
            target = str(event.get("pmu", event.get("source", ""))).upper()
            if target.startswith("PMU"):
                pmu_counts[str(code)]["events"] += 1
                pmu_counts[str(code)]["correct"] += int(pred == target)
    calibration["pmu_identity_by_family"] = pmu_counts
    bundle = {"kind": kind, "family": family, "pmu": pmu, "threshold": threshold,
        "calibration": calibration, "feature_version": "causal-bandpower-v1" if kind == "spectral" else "seven-trees-runtime"}
    out = Path(output); out.mkdir(parents=True, exist_ok=True)
    path = out / f"{kind}.joblib"; joblib.dump(bundle, path, compress=3)
    return {"kind": kind, "artifact": path.name, "artifact_sha256": _sha(path),
        "train_records": len(_read(train_dir)[1]), "train_windows": len(y),
        "train_pmu_windows": len(py), "train_class_counts": {str(c): int((y == c).sum()) for c in range(8)},
        "train_pmu_counts": {k: int((py == k).sum()) for k in sorted(set(map(str, py)))},
        "threshold": threshold, "calibration": calibration}


def _sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()


class Reader:
    """Causal event/family reader with learned PMU identity and open-set sites."""
    def __init__(self, bundle):
        self.bundle = bundle
        self.kind = bundle["kind"]
        self.cursor = FIRST
        self.raw = None
        self.run = {c: 0 for c in range(1, 8)}
        self.active = {c: False for c in range(1, 8)}
        self.quiet = {c: 0 for c in range(1, 8)}
        self.alarms = []

    def predict(self, prefix):
        x = np.asarray(prefix, dtype=np.float32)
        if x.ndim != 3 or x.shape[1:] != (8, 5) or len(x) < FIRST or not np.isfinite(x).all(): return []
        if self.raw is not None and (len(x) < len(self.raw) or not np.array_equal(x[:len(self.raw)], self.raw)):
            self.cursor = FIRST; self.alarms = []
            self.run = {c: 0 for c in range(1, 8)}
            self.active = {c: False for c in range(1, 8)}
            self.quiet = {c: 0 for c in range(1, 8)}
        self.raw = x.copy()
        fn = _electrical_features if self.kind == "trees" else _spectral_features
        for pub in range(self.cursor, len(x), CADENCE):
            feat = fn(x, np.array([pub + 1]))
            p = self.bundle["family"].predict_proba(feat)[0]
            labels = list(self.bundle["family"].classes_)
            code = int(labels[int(np.argmax(p))]); confidence = float(np.max(p))
            baseline = float(p[labels.index(0)])
            for c in range(1, 8):
                cp = float(p[labels.index(c)]) if c in labels else 0.
                if self.active[c]:
                    self.quiet[c] = self.quiet[c] + 1 if cp < self.bundle["threshold"] * .5 else 0
                    if self.quiet[c] >= 15: self.active[c] = False; self.quiet[c] = 0
                self.run[c] = self.run[c] + 1 if c == code and confidence >= self.bundle["threshold"] and confidence > baseline else 0
            if code == 0 or self.run[code] < 5 or self.active[code] or confidence < self.bundle["threshold"] or confidence <= baseline:
                continue
            pmu = str(self.bundle["pmu"].predict(feat)[0]) if code in (5, 6, 7) else ""
            source, onset = _rank_physical_source(x, pub, code) if code in (1, 2, 3, 4, 6) else (pmu, max(0, pub - 30))
            alarm = {"code": code, "source": source, "detected": pub,
                     "published": pub, "onset_est": int(onset),
                     "class_confidence": confidence}
            if code in (5, 6, 7): alarm["pmu"] = pmu
            self.alarms.append(alarm)
            self.active[code] = True; self.quiet[code] = 0; self.run[code] = 0
        self.cursor += max(0, (len(x) - self.cursor + CADENCE - 1) // CADENCE) * CADENCE
        return [dict(a) for a in self.alarms]


def _rank_physical_source(raw, pub, code):
    """Use shared open-set physical response banks, never a closed-set site head."""
    from models.andes_controls import _best_native_source, _best_torque_source
    if code in (1, 2, 4):
        return _best_native_source(raw, pub, code)
    if code in (3, 6):
        return _best_torque_source(raw, pub)
    return "", max(0, int(pub) - 30)


def build(weights, kind="trees"):
    """Load a review reader from a folder created by :func:`train`."""
    # Accept build("trees", weights_dir) as a convenience matching the older
    # ANDES adapter API while keeping build(weights, kind=...) canonical.
    if str(weights) in ("trees", "spectral") and kind not in ("trees", "spectral"):
        weights, kind = kind, str(weights)
    import joblib
    path = Path(weights) / f"{kind}.joblib"
    if kind not in ("trees", "spectral"): raise ValueError("kind must be trees or spectral")
    return Reader(joblib.load(path))


def train(train_dir, cal_dir, output):
    """Fit both readers from parent-disjoint TRAIN and CAL folders."""
    tr = _read(train_dir)[2]; ca = _read(cal_dir)[2]
    if tr & ca: raise ValueError(f"parent leakage between TRAIN and CAL: {sorted(tr & ca)[:5]}")
    results = {kind: _fit_one(train_dir, cal_dir, output, kind) for kind in ("trees", "spectral")}
    manifest = {"status": "DEVELOPMENT_ONLY", "train_parents": sorted(tr), "cal_parents": sorted(ca),
        "readers": results, "claim_scope": "independently trainable controls; spectral baseline is not a Li-Wang reproduction"}
    out = Path(output); (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--train", required=True); ap.add_argument("--cal", required=True); ap.add_argument("--output", required=True)
    args = ap.parse_args(); print(json.dumps(train(args.train, args.cal, args.output), indent=2))
