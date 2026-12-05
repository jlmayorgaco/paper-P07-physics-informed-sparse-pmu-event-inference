"""TRAIN-fitted causal seven-family reader over physical bank evidence.

The analytic response-bank projection and amplitude profiling live in
``models.rival_evidence``. This module learns compact, source-agnostic
likelihood-ratio surrogates on those candidate-conditioned physical margins.
The supervised scores are discriminative log scores.
"""
from __future__ import annotations

import numpy as np

CADENCE, FIRST, PERSIST = 3, 75, 5
CLASSES = tuple(range(1, 8))


def _read(view):
    if isinstance(view, tuple) and len(view) == 2:
        return np.asarray(view[0]), view[1]
    from pathlib import Path
    import json
    p = Path(view)
    return np.load(p / 'pmu.npy', mmap_mode='r', allow_pickle=False), json.loads((p / 'design.json').read_text(encoding='utf-8'))


def _labels(row, pubs):
    """Multi-label event state plus pair indicator from TRAIN truth only."""
    events = row.get('truth', [])
    y = np.zeros((len(pubs), 8), dtype=np.int8)
    pair = np.zeros(len(pubs), dtype=np.int8)
    for j, pub in enumerate(pubs):
        active = [e for e in events if int(e['onset']) <= int(pub) <= int(e['end'])]
        recent = [e for e in active if int(pub) <= int(e['onset']) + 45]
        for event in recent: y[j, int(event['code'])] = 1
        pair[j] = int(len(recent) > 1)
    return y, pair


def _model_features(features):
    """Log-compress margins and expose rival-family competition to each fit."""
    z = np.sign(features) * np.log1p(np.abs(features))
    # One margin per candidate plus a contrast against the best rival; retain
    # the full profile signature so integrity and physical explanations compete.
    margins = z[:, :, 0]
    rival = np.max(np.where(np.eye(8, dtype=bool)[None, :, :], -np.inf, margins[:, None, :]), axis=2)
    advantage = margins - rival
    return np.concatenate((z.reshape(len(z), -1), advantage), axis=1)


def _extract(evidence, raw, pubs, mode):
    feat, sites, onsets = evidence.evaluate(raw, pubs, channels=mode)
    feat = np.asarray(feat, dtype=np.float32)
    if feat.ndim != 3 or feat.shape[:2] != (len(pubs), 8):
        raise ValueError(f'PhysicalEvidence returned unexpected features {feat.shape}; expected (n,8,D)')
    return feat, np.asarray(sites), np.asarray(onsets)


def fit(train, *, stride=9, channels='both'):
    """Fit from TRAIN folder or (records, design). No CAL/blind files are read."""
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from models.rival_evidence import PhysicalEvidence

    records, design = _read(train)
    if records.ndim != 4 or records.shape[1:] != (720, 8, 5) or len(records) != len(design):
        raise ValueError('expected TRAIN pmu records (N,720,8,5) and matching design')
    if channels not in ('both', 'v', 'i'):
        raise ValueError("channels must be 'both', 'v', or 'i'")
    evidence = PhysicalEvidence()
    # Estimate the causal recovery/continuation background exclusively from
    # TRAIN, before creating any candidate event evidence.
    evidence.fit_background(records, design)
    pubs = np.arange(FIRST, records.shape[1], int(stride), dtype=np.int64)
    X, Y, PAIR = [], [], []
    for i, row in enumerate(design):
        f, _, _ = _extract(evidence, records[i], pubs, {'v':'V','i':'I'}.get(channels, channels))
        y, pair = _labels(row, pubs)
        X.append(f); Y.append(y); PAIR.append(pair)
    features = np.concatenate(X); labels = np.concatenate(Y); pairs = np.concatenate(PAIR)
    joint = _model_features(features)
    models = {}
    for c in CLASSES:
        yy = labels[:, c]
        if yy.sum() < 2: raise ValueError(f'TRAIN has fewer than two unmasked class {c} windows')
        model = make_pipeline(StandardScaler(), LogisticRegression(C=.35, class_weight='balanced',
            max_iter=300, solver='liblinear', random_state=20261204+c))
        model.fit(joint, yy)
        models[c] = model
    meta = {'train_records': len(design), 'train_windows': int(len(labels)),
        'class_counts': {str(c): (int((labels[:, 1:].sum(axis=1) == 0).sum()) if c == 0 else int(labels[:, c].sum())) for c in range(8)},
        'pair_windows': int(pairs.sum()), 'channels': channels,
        'continuation_fit': dict(evidence.background_fit),
        'feature_dimension': int(features.shape[2]),
        'method': 'candidate-conditioned profiled physical margins + one-vs-rest logistic likelihood-ratio surrogate',
        'score_interpretation': 'discriminative log scores learned with balanced class weights'}
    return FittedRivalReader(evidence, models, meta, channels)


class FittedRivalReader:
    # Thresholds are in estimated log-odds units (hybrid) or profile log
    # likelihood units (physical); TRAIN-only calibration can override them.
    thresholds = {'hybrid': 0., 'physical': 0.}

    def __init__(self, evidence, models, metadata, channels):
        self.evidence, self.models = evidence, models
        self.metadata, self.channels = metadata, channels

    def new_stream(self, mode='hybrid', threshold=None):
        return RivalStream(self, mode, threshold)

    def tuning_scores(self, raw, mode='hybrid', channels=None):
        """Return causal pubs and per-class estimated log scores [n,8], col0 unused."""
        if mode not in ('hybrid', 'physical'): raise ValueError("mode must be 'hybrid' or 'physical'")
        pubs = np.arange(FIRST, len(raw), CADENCE, dtype=np.int64)
        if not len(pubs): return pubs, np.empty((0, 8), np.float32)
        feats, sites, _ = _extract(self.evidence, raw, pubs, {'v':'V','i':'I'}.get(channels or self.channels, channels or self.channels))
        scores = self._score_features(feats, mode)
        scores[np.asarray(sites) == ''] = -np.inf
        return pubs, scores

    def _score_features(self, feats, mode):
        scores = np.zeros((len(feats), 8), dtype=np.float32)
        if mode == 'physical':
            scores[:, 1:] = feats[:, 1:, 0]
            return scores
        joint = _model_features(feats)
        for c in CLASSES:
            model = self.models[c]
            margin = model.decision_function(joint)
            scores[:, c] = margin
        # Gate hypotheses absent under the shared live mask. Physical mode
        # retains all seven candidate families, including integrity events.
        return scores

    def physical_score(self, raw, end):
        pubs = np.asarray([int(end)-1], dtype=np.int64)
        feats, _, _ = _extract(self.evidence, raw, pubs, {'v':'V','i':'I'}.get(self.channels, self.channels))
        return float(np.max(feats[0, 1:8, 0]))


class RivalStream:
    def __init__(self, fitted, mode='hybrid', threshold=None):
        if mode not in ('hybrid', 'physical'): raise ValueError("mode must be 'hybrid' or 'physical'")
        self.fitted, self.mode = fitted, mode
        self.threshold = float(fitted.thresholds[mode] if threshold is None else threshold)
        self.raw = None; self.cursor = FIRST; self.state = None

    def predict(self, prefix):
        x = np.asarray(prefix, dtype=np.float32)
        if x.ndim != 3 or x.shape[1:] != (8, 5) or len(x) < FIRST: return []
        if self.raw is not None and len(x) < len(self.raw):
            self.__init__(self.fitted, self.mode, self.threshold)
        self.raw = x
        pubs = np.arange(self.cursor, len(x), CADENCE, dtype=np.int64)
        if not len(pubs): return [dict(a) for a in (self.state or {}).get('alarms', [])]
        feats, sites, onsets = _extract(self.fitted.evidence, x, pubs, {'v':'V','i':'I'}.get(self.fitted.channels, self.fitted.channels))
        scores = self.fitted._score_features(feats, self.mode)
        scores[np.asarray(sites) == ''] = -np.inf
        alarms, self.state = publish_from_scores(pubs, scores, sites, onsets,
            threshold=self.threshold, state=self.state, mode=self.mode)
        self.cursor = int(pubs[-1] + CADENCE)
        return [dict(a) for a in (self.state or {}).get('alarms', [])]


def publish_from_scores(pubs, scores, sites, onsets, *, threshold=0., state=None, mode='hybrid'):
    """Shared causal declaration kernel for live streams and threshold tuning."""
    pubs = np.asarray(pubs, dtype=int); scores = np.asarray(scores, dtype=float)
    sites = np.asarray(sites); onsets = np.asarray(onsets)
    if scores.shape != (len(pubs), 8) or sites.shape != scores.shape or onsets.shape != scores.shape:
        raise ValueError('expected pubs and matching (n,8) scores/sites/onsets')
    if state is None:
        state = {'active':{c:False for c in CLASSES},
            'quiet':{c:0 for c in CLASSES}, 'run_code':0, 'last_pub':None, 'alarms':[]}
    alarms=[]
    for i, pub in enumerate(pubs):
        row=scores[i]
        supported=np.asarray([bool(str(sites[i,c])) for c in range(8)])
        candidates=np.where(supported, row, -np.inf)
        code=int(np.argmax(candidates[1:])+1); value=float(candidates[code])
        if value >= threshold:
            state['run_code'] = state['run_code'] + 1 if state.get('run_winner') == code else 1
            state['run_winner'] = code
        else:
            state['run_code'] = 0; state['run_winner'] = 0
        for c in CLASSES:
            state['quiet'][c]=state['quiet'][c]+1 if state['active'][c] and row[c] < threshold-np.log(2.) else 0
            if state['quiet'][c]>=15: state['active'][c]=False; state['quiet'][c]=0
        if value<threshold or state['run_code']<PERSIST or state['active'][code]:
            state['last_pub']=int(pub); continue
        source=str(sites[i,code]); onset=int(onsets[i,code])
        # One event episode gets one winning explanation. A different family
        # can win after its onset moves beyond the 10-report association radius.
        if any(abs(int(a['onset_est'])-onset)<=10 for a in state['alarms']):
            state['last_pub']=int(pub); continue
        alarm={'code':code,'source':source,'detected':int(pub),'published':int(pub),
               'onset_est':onset,'estimated_log_score':value}
        if code in (5,6,7): alarm['pmu']=str(sites[i,5]) if code==6 else source
        alarms.append(alarm); state['active'][code]=True; state['run_code']=0
        state['alarms'].append(alarm)
        state['last_pub']=int(pub)
    return alarms,state
