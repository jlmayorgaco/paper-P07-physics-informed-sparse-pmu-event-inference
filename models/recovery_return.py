"""Causal arbitration between a new PMU step and a previously observed return."""
from collections import defaultdict
import json
from pathlib import Path

import numpy as np

from models import switch_pair
from models.rival_evidence import BIN, PMUS
from models.rival_reader import CADENCE, FIRST
from models.switch_pair import SCALE, WIDTH, edge_vectors, overlaps

ROOT = Path(__file__).resolve().parents[1]
FIT = ROOT / 'output/recovery_return/fit'


def residual(y, atoms):
    """Least squared residual at amplitudes in [0, 2], one value per atom."""
    norms = np.einsum('ij,ij->i', atoms, atoms)
    dot = atoms @ y
    amp = np.clip(dot / np.maximum(norms, 1e-30), 0., 2.)
    return (y @ y) - amp * (2 * dot - amp * norms)


def joint_residual(y, reversal, atoms):
    """Exact box-constrained two-cause fit, including collinear columns."""
    rr = reversal @ reversal
    nn = np.einsum('ij,ij->i', atoms, atoms)
    rn = atoms @ reversal
    ry, ny = reversal @ y, atoms @ y
    det = rr * nn - rn**2
    independent = det > 1e-12 * np.maximum(rr * nn, 1e-30)
    denom = np.where(independent, det, 1.)
    a, b = (nn*ry-rn*ny)/denom, (rr*ny-rn*ry)/denom
    feasible = independent & (a>=0) & (a<=2) & (b>=0) & (b<=2)
    interior = np.where(feasible, y@y - a*ry - b*ny, np.inf)
    costs = [interior]
    for fixed in (0., 2.):
        costs.append(residual(y-fixed*reversal, atoms))
        diff = y-fixed*atoms
        amp = np.clip((diff @ reversal)/max(rr, 1e-30), 0., 2.)
        diff = diff-amp[:,None]*reversal
        costs.append(np.einsum('ij,ij->i', diff, diff))
    return float(np.min(costs))


class ReturnComparison:
    def __init__(self, bank):
        self.bank = bank

    def compare(self, raw, parent, alarm, known_end):
        """All observations available at the inherited alarm's publication."""
        t, u = parent['onset_est'], alarm['onset_est']
        if (alarm['code'] not in (1,2,7) or parent['code'] not in (1,2,3,4,7)
                or u-t < 2*WIDTH or (known_end is not None and abs(known_end-u)>2*BIN)):
            return None
        ranges = []
        for center in (t,u):
            left = max(WIDTH, center-BIN)
            right = min(len(raw)-WIDTH, center+BIN)
            if right < left:
                return None
            ranges.append((left,right))
        valid = np.ones(len(PMUS), dtype=bool)
        windows = []
        for left,right in ranges:
            segment = raw[left-WIDTH:right+WIDTH]
            valid &= np.all((segment[...,4]>.5) & np.isfinite(segment[...,:3]).all(axis=-1), axis=0)
            windows.append(edge_vectors(segment)[WIDTH:WIDTH+right-left+1].reshape(-1,24))
        bits = int(valid @ (1 << np.arange(len(PMUS))))
        if not bits:
            return None
        cols, white, g, _, _ = self.bank.operators(bits)
        if alarm['code'] in (1,2):
            atoms = g[(self.bank.codes==alarm['code']) & (self.bank.sites==alarm['source'])]
        else:
            sites = np.flatnonzero(np.array([f'PMU{i}' for i in PMUS])==alarm['source'])
            if len(sites)!=1 or not valid[sites[0]]:
                return None
            bias = np.zeros((len(PMUS),3))
            bias[sites[0]] = np.array([.015,0.,25.])/SCALE
            atoms = (bias.reshape(1,-1)[:,cols] @ white)
        if not len(atoms):
            return None
        edges, times = [], []
        for (left,_),window in zip(ranges,windows,strict=True):
            z = window[:,cols] @ white
            k = int(np.argmax(np.einsum('ij,ij->i',z,z)))
            edges.append(z[k])
            times.append(left+k)
        if times[1]-times[0] < 2*WIDTH:
            return None
        x,y = edges
        ret = float(residual(y,-x[None,:])[0])
        new = float(np.min(residual(y,atoms)))
        both = joint_residual(y,-x,atoms)
        return dict(return_advantage=(new-ret)/2, added_event_gain=max(0.,(ret-both)/2),
                    observed_return=times[1])


class RecoveryReader:
    def __init__(self, reference, policy):
        self.reference = reference
        self.policy = policy
        self.comparison = ReturnComparison(reference.bank)
        self.reset()

    def reset(self):
        self.previous = self.reference.fitted.new_stream(mode='hybrid')
        self.accepted, self.ends = [], {}
        self.prior_count, self.cursor, self.seen = 0, FIRST, 0

    def process(self, raw, old, proposals):
        """Process complete causal update ticks in publication order."""
        grouped_old, grouped_pairs = defaultdict(list), defaultdict(list)
        for alarm in old:
            grouped_old[alarm['published']].append(alarm)
        for pair in proposals:
            if pair['pair_score'] >= self.reference.cut:
                grouped_pairs[pair['published']].append(pair)
        for t in sorted(grouped_old.keys() | grouped_pairs.keys()):
            pairs = sorted(grouped_pairs[t], key=lambda a:-a['pair_score'])
            for inherited in grouped_old[t]:
                if any('clearance_est' in prior and overlaps(prior,inherited) for prior in self.accepted):
                    continue
                matches = [p for p in pairs if p['code']==inherited['code'] and overlaps(p,inherited)]
                alarm = dict(inherited)
                if matches:
                    best = matches[0]
                    alarm.update(source=best['source'], paired_source=best['source'],
                                 original_source=inherited['source'], source_pair_score=best['pair_score'])
                elif self.accepted and self.policy['return_advantage'] is not None:
                    idx = len(self.accepted)-1
                    fit = self.comparison.compare(raw[:t+1], self.accepted[idx], inherited, self.ends.get(idx))
                    if (fit and fit['return_advantage']>=self.policy['return_advantage']
                            and fit['added_event_gain']<=self.policy['added_event_gain']):
                        self.ends[idx] = fit['observed_return']
                        continue
                self.accepted.append(alarm)
                if matches:
                    self.ends[len(self.accepted)-1] = matches[0]['clearance_est']
            for pair in pairs:
                idx = next((i for i in range(len(self.accepted)-1,-1,-1)
                            if overlaps(self.accepted[i],pair)), None)
                if idx is None:
                    self.accepted.append(dict(pair))
                    self.ends[len(self.accepted)-1] = pair['clearance_est']
                elif self.accepted[idx]['code']==pair['code'] and self.accepted[idx]['source']==pair['source']:
                    self.ends.setdefault(idx, pair['clearance_est'])

    def predict(self, prefix):
        if len(prefix)<self.seen:
            self.reset()
        self.seen = len(prefix)
        old = self.previous.predict(prefix)
        pubs = np.arange(self.cursor, len(prefix), CADENCE, dtype=int)
        if len(pubs):
            self.process(prefix,old[self.prior_count:],self.reference.bank.proposals(prefix,pubs))
            self.cursor = int(pubs[-1])+CADENCE
            self.prior_count = len(old)
        return [dict(a) for a in self.accepted]


def build():
    return RecoveryReader(switch_pair.build(), json.loads((FIT/'policy.json').read_bytes()))
