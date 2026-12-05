"""Causal commitment to an event and asset using frozen phasor profiles."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import json
from pathlib import Path

import joblib
import numpy as np
from scipy.special import logsumexp

from models.rival_reader import CADENCE, FIRST


@dataclass(frozen=True)
class Policy:
    history: int
    family_cut: float
    source_gap: float
    minimum_age: int


def family_support(scores, supported):
    """Log score against a quiet reference and all competing families."""
    valid = np.where(supported, scores, -np.inf).copy()
    valid[:, 0] = 0.
    rivals = np.broadcast_to(valid[:, None, :], (len(valid), 8, 8))
    norm = logsumexp(np.where(np.eye(8, dtype=bool), -np.inf, rivals), axis=-1)
    return np.clip(valid - norm, -12., 12.)


def extract(fitted, source_model, raw, pubs):
    features, original, _, candidates = source_model.evaluate(raw, pubs)
    logits = fitted._score_features(np.asarray(features, np.float32), 'hybrid')
    return dict(pubs=np.asarray(pubs), support=family_support(logits, original != ''),
                sites=candidates['sites'], onsets=candidates['onsets'],
                margin=candidates['margin'], pmus=candidates['pmus'])


def pooled_support(support, width):
    """Average correlated window scores; no independence assumption on prefixes."""
    padded = np.pad(support, ((width-1, 0), (0, 0)), constant_values=-12.)
    return np.lib.stride_tricks.sliding_window_view(padded, width, axis=0).mean(axis=-1)


@dataclass
class Ledger:
    alarms: list
    active: set
    below: np.ndarray

    @classmethod
    def empty(cls):
        return cls([], set(), np.zeros(8, dtype=int))


def proposals(data, pooled):
    # Decisions require a current, instrument-compatible source hypothesis.
    usable = (data['sites'] != '') & (data['support'] > 0.)
    code = np.argmax(np.where(usable[:, 1:], pooled[:, 1:], -np.inf), axis=1) + 1
    indices = np.arange(len(code)), code
    return (data['pubs'], code, np.where(usable[indices], pooled[indices], -np.inf),
            data['sites'][indices], data['onsets'][indices], data['margin'][indices],
            data['pmus'][indices], pooled)


def publish(candidate, policy, ledger):
    pubs, codes, confidence, sites, onsets, gaps, pmus, all_scores = candidate
    for j, pub in enumerate(pubs):
        code, site, onset = int(codes[j]), str(sites[j]), int(onsets[j])
        ledger.below = np.where(all_scores[j] < policy.family_cut-np.log(2.), ledger.below+1, 0)
        if ledger.active:
            ledger.active = {key for key in ledger.active if ledger.below[key[0]] < 15}
        if confidence[j] < policy.family_cut or not site:
            continue
        instrument = str(pmus[j]) if code == 6 else ''
        if code == 6 and not instrument:
            continue
        if code in (3, 6) and (pub-onset < policy.minimum_age or gaps[j] < policy.source_gap):
            continue
        identity = code, site, instrument
        if identity in ledger.active:
            continue
        # Successive source estimates from one waveform can move by the width
        # of its 28-report physical window. A later opening on another branch
        # has its own identity even while the earlier branch is still active.
        if any(abs(onset-a['onset_est']) <= (28 if a['code'] == code else 10) for a in ledger.alarms):
            continue
        alarm = dict(code=code, source=site, detected=int(pub), published=int(pub),
                     onset_est=onset, family_support=float(confidence[j]), asset_margin=float(gaps[j]))
        if code in (5, 6, 7):
            alarm['pmu'] = instrument if code == 6 else site
        ledger.alarms.append(alarm)
        ledger.active.add(identity)
        ledger.below[code] = 0
    return ledger.alarms


class AssetReader:
    def __init__(self, fitted, source_model, policy):
        self.fitted = fitted
        self.source_model = source_model
        self.policy = policy
        self.reset()

    def reset(self):
        self.cursor = FIRST
        self.seen = 0
        self.history = deque(maxlen=self.policy.history-1)
        self.ledger = Ledger.empty()

    def predict(self, prefix):
        if len(prefix) < self.seen:
            self.reset()
        self.seen = len(prefix)
        pubs = np.arange(self.cursor, len(prefix), CADENCE)
        if len(pubs):
            data = extract(self.fitted, self.source_model, prefix, pubs)
            old = len(self.history)
            scores = np.vstack([*self.history, data['support']])
            pooled = pooled_support(scores, self.policy.history)[old:]
            publish(proposals(data, pooled), self.policy, self.ledger)
            self.history.extend(data['support'])
            self.cursor = int(pubs[-1])+CADENCE
        return [a.copy() for a in self.ledger.alarms]


def build(weights_dir):
    from models.asset_evidence import AssetEvidence

    weights = Path(weights_dir)
    fitted = joblib.load(weights/'rival.joblib')
    policy = Policy(**json.loads((weights/'policy.json').read_text(encoding='utf-8')))
    return AssetReader(fitted, AssetEvidence(fitted), policy)
