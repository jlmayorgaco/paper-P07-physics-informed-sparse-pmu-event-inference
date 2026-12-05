"""A finite-duration ANDES intervention, with a shared scale at both switches."""
from pathlib import Path
import json

import joblib
import numpy as np
from scipy.linalg import solve_triangular

from models.rival_reader import CADENCE, FIRST

ROOT = Path(__file__).resolve().parents[1]
WIDTH = 3
DURATIONS = np.arange(6, 19)
SCALE = np.array([.001, .001, 4.])
GAP = 2.


def edge_vectors(raw):
    """Mean post-minus-pre increments, indexed by the first post-switch report."""
    x = np.asarray(raw[..., :3], dtype=float)
    jumps = np.zeros_like(x)
    if len(x) < 2*WIDTH:
        return jumps
    delta = x[WIDTH:] - x[:-WIDTH]
    delta[..., 1] = (delta[..., 1] + np.pi) % (2*np.pi) - np.pi
    means = np.lib.stride_tricks.sliding_window_view(delta, WIDTH, axis=0).mean(axis=-1)
    jumps[WIDTH:len(x)-WIDTH+1] = means / SCALE
    return jumps


def fit_covariance(raws, design):
    """Give each distinct training parent at most 48 valid background samples."""
    sample, parents = [], set()
    for raw, row in zip(raws, design, strict=True):
        if row['parent'] in parents or any(e['code'] >= 5 for e in row['truth']):
            continue
        parents.add(row['parent'])
        t = np.arange(WIDTH, len(raw)-WIDTH, WIDTH)
        for e in row['truth']:
            t = t[(t < e['onset']-WIDTH) | (t >= e['end']+WIDTH)]
        if len(t):
            t = t[np.linspace(0, len(t)-1, min(len(t), 48), dtype=int)]
            good = np.array([np.all(raw[j-WIDTH:j+WIDTH, :, 4] > .5) for j in t])
            sample.extend(edge_vectors(raw)[t[good]].reshape(-1, 24))
    x = np.asarray(sample)
    if len(x) < 25 or not np.isfinite(x).all():
        raise ValueError("Insufficient finite training edge increments")
    covariance = np.cov(x, rowvar=False)
    shrunk = .95*covariance + np.diag(.05*np.diag(covariance) + 1e-4)
    return shrunk, len(x), len(parents)


def load_bank(templates, covariance):
    """Use the fixed-state return approximation where no training pair was integrated."""
    from reproducibility.bootstrap import DEFAULT_RUNTIME
    with np.load(templates, allow_pickle=False) as pairs:
        arrays = {name:pairs[name].copy() for name in ('codes','sites','durations','on','off')}
    measured = set(zip(arrays['codes'].tolist(),arrays['sites'].tolist()))
    with np.load(DEFAULT_RUNTIME/'src/bayes_v3/native_bank.npz',allow_pickle=False) as native:
        codes,sites = native['codes'],native['sites']
        keep = np.array([c in (1,2) and (c,s) not in measured and n>=WIDTH
                         for c,s,n in zip(codes,sites,native['valid_reports'],strict=True)])
        onset = native['response'][keep,:WIDTH].mean(axis=1)
        extra = dict(codes=codes[keep],sites=sites[keep],on=onset,off=-onset,
                     durations=np.full(int(keep.sum()),DURATIONS[0]))
    bank = SwitchBank({key:np.concatenate([value,extra[key]]) for key,value in arrays.items()},covariance)
    bank.simulated_sites = sorted(f'{int(c)}/{s}' for c,s in measured)
    bank.approximate_sites = sorted(f'{c}/{s}' for c,s in zip(extra['codes'],extra['sites'],strict=True))
    return bank


class SwitchBank:
    def __init__(self, bank, covariance):
        self.codes = np.asarray(bank['codes'], dtype=int)
        self.sites = np.asarray(bank['sites'], dtype=str)
        durations = np.asarray(bank['durations'], dtype=int)
        self.on = (np.asarray(bank['on'])[..., :3]/SCALE).reshape(-1, 24)
        self.off = (np.asarray(bank['off'])[..., :3]/SCALE).reshape(-1, 24)
        if (not len(self.codes) or not np.isfinite([self.on, self.off]).all() or
                any(len(x) != len(self.codes) for x in (self.on, self.off, self.sites, durations))):
            raise ValueError("Incomplete pair-response bank")
        ids = [f'{c}/{s}' for c,s in zip(self.codes,self.sites,strict=True)]
        _, self.group = np.unique(ids, return_inverse=True)
        distance = abs(DURATIONS[:, None]-durations[None, :])
        self.allowed = np.zeros(distance.shape, bool)
        for k in np.unique(self.group):
            same = self.group==k
            self.allowed[:,same] = distance[:,same] == distance[:,same].min(axis=1,keepdims=True)
        self.covariance = np.asarray(covariance)
        self.cache = {}

    def operators(self, mask):
        if mask not in self.cache:
            cols = np.repeat(((1 << np.arange(8)) & mask) != 0, 3)
            factor = np.linalg.cholesky(self.covariance[np.ix_(cols,cols)])
            whiten = solve_triangular(factor, np.eye(len(factor)), lower=True).T
            g,h = self.on[:,cols] @ whiten, self.off[:,cols] @ whiten
            norm = np.sum(g*g+h*h,axis=1).clip(min=1e-20)
            self.cache[mask] = cols, whiten, g, h, norm
        return self.cache[mask]

    def proposals(self, raw, pubs):
        """One causal decision per candidate return, published on the reader's cadence."""
        if not len(pubs):
            return []
        # A cadence tick processes each newly completed return window exactly once.
        times = np.repeat(pubs, CADENCE)
        ends = times - (WIDTH-1) - np.tile(np.arange(CADENCE-1,-1,-1),len(pubs))
        start = int(ends.min()-DURATIONS.max()-WIDTH)
        if start < 0:
            raise ValueError("Incomplete pre-switch window")
        frame = np.asarray(raw[start:int(times[-1])+1])
        edge = edge_vectors(frame).reshape(len(frame),24)
        live = (frame[...,4] > .5) & np.all(np.isfinite(frame[...,:3]),axis=-1)
        missing = np.vstack([np.zeros(8,int), (~live).cumsum(axis=0)])
        local = ends-start
        mask = ((missing[local+WIDTH]-missing[local-DURATIONS.max()-WIDTH])==0) @ (1 << np.arange(8))
        result = []
        for bits in np.unique(mask):
            if bits == 0:
                continue
            rows = np.flatnonzero(mask == bits)
            cols, white, g, h, norms = self.operators(int(bits))
            y = edge[local[rows]][:,cols] @ white
            x = edge[local[rows,None]-DURATIONS][:,:,cols] @ white
            on_energy = np.sum(x*x,axis=-1)
            off_energy = np.sum(y*y,axis=-1)[:,None]
            # Alternatives: one unrestricted edge, or an equal increment at both times.
            background = np.minimum(np.minimum(on_energy,off_energy),
                                    .5*np.sum((x-y[:,None,:])**2,axis=-1))
            dot = x @ g.T + (y @ h.T)[:,None,:]
            amplitude = np.clip(dot/norms, 0., 2.)
            cost = (on_energy+off_energy)[:,:,None] - amplitude*(2*dot-amplitude*norms)
            scores = np.where(self.allowed[None,:,:], .5*(background[:,:,None]-cost), -np.inf)
            for j,row in enumerate(rows):
                d,k = np.unravel_index(np.argmax(scores[j]),scores[j].shape)
                value = float(scores[j,d,k])
                if value <= 0:
                    continue
                rivals = self.group != self.group[k]
                gap = value-float(np.max(scores[j][:,rivals])) if np.any(rivals) else 0.
                if gap >= GAP:
                    result.append(dict(code=int(self.codes[k]),source=str(self.sites[k]),
                        onset_est=int(ends[row]-DURATIONS[d]),clearance_est=int(ends[row]),
                        published=int(times[row]),detected=int(times[row]),pair_score=value,
                        asset_gap=gap,amplitude=float(amplitude[j,d,k]),route='switch_pair'))
        return sorted(result,key=lambda a:(a['published'],-a['pair_score']))


def overlaps(a,b):
    """Two transition descriptions refer to the same episode if both time it together."""
    pair = a if 'clearance_est' in a else b
    other = b if pair is a else a
    if other['code'] not in (1,2):
        return False
    # The inherited onset search moves in four-report bins.
    return (pair['onset_est']-4 <= other['onset_est'] <= pair['clearance_est']+4 or
            pair['onset_est'] <= other['detected'] <= pair['clearance_est']+WIDTH)


def merge_calls(prior_calls, pair_calls, cut, accepted):
    candidates = [(a['published'],0,0.,a) for a in prior_calls]
    candidates.extend((a['published'],1,-a['pair_score'],a) for a in pair_calls if a['pair_score']>=cut)
    for _,route,_,alarm in sorted(candidates,key=lambda item:item[:3]):
        if any(('clearance_est' in old or route) and overlaps(old,alarm) for old in accepted):
            continue
        accepted.append(dict(alarm))
    return accepted


class SwitchReader:
    def __init__(self, fitted, bank, cut):
        self.fitted, self.bank, self.cut = fitted, bank, cut
        self.reset()

    def reset(self):
        self.previous = self.fitted.new_stream(mode='hybrid')
        self.accepted, self.prior_count, self.cursor, self.seen = [], 0, FIRST, 0

    def predict(self, prefix):
        if len(prefix)<self.seen:
            self.reset()
        self.seen = len(prefix)
        old = self.previous.predict(prefix)
        pubs = np.arange(self.cursor,len(prefix),CADENCE,dtype=int)
        if len(pubs):
            proposals = self.bank.proposals(prefix,pubs)
            merge_calls(old[self.prior_count:], proposals, self.cut, self.accepted)
            self.cursor = int(pubs[-1])+CADENCE
            self.prior_count = len(old)
        return [a.copy() for a in self.accepted]


def build(fit_dir=None):
    fit_dir = Path(fit_dir or ROOT/'output/switch_pair/fit')
    policy = json.loads((fit_dir/'policy.json').read_text(encoding='utf8'))
    fitted = joblib.load(ROOT/'output/rival_study/weights/rival/rival.joblib')
    bank = load_bank(fit_dir/'bank.npz',policy['covariance'])
    return SwitchReader(fitted,bank,float(policy['cut']))
