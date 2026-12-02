"""Detect and identify signed electrical changes in a moving PMU window."""
from functools import lru_cache
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
PRE, POST = 7, 4
WINDOW = PRE + POST
# Relative short-window measurement scales. The angular current scale includes
# model discrepancy in the terminal-angle response.
SCALE = np.array([.002, .002, 7., .015])
TIME = np.arange(-PRE, POST, dtype=float)
Q = np.linalg.qr(np.stack([TIME ** i for i in range(3)], axis=1))[0]
PROJECT = np.eye(WINDOW) - Q @ Q.T


@lru_cache(maxsize=1)
def bank():
    with np.load(HERE / "native_bank.npz") as f:
        selected = np.isin(f["codes"], (1, 2, 4)) & (f["valid_reports"] >= POST + 1)
        codes, sites = f["codes"][selected], f["sites"][selected]
        responses = f["response"][selected, :POST + 1] / SCALE
    # Event switching may coincide with a report or precede its first
    # post-switch sample by one integration step. Compare both alignments.
    seq = []
    for offset in (0, 1):
        s = np.zeros((len(codes), WINDOW, 8, 4))
        s[:, PRE:] = responses[:, offset:offset + POST]
        seq.append(np.einsum("ij,njpc->nipc", PROJECT, s))
    b = np.ascontiguousarray(np.vstack(seq))
    return np.tile(codes, 2), np.tile(sites, 2), b


def coordinates(raw):
    y = raw[:, :, :4].astype(float)
    y[:, :, 1] = np.unwrap(y[:, :, 1], axis=0)
    y[:, :, 3] = np.rad2deg(np.unwrap(np.deg2rad(y[:, :, 3]), axis=0))
    return y / SCALE


@lru_cache(maxsize=1)
def monitored_branches():
    with np.load(HERE / "native_bank.npz") as f:
        return {str(site): np.flatnonzero(mask) for code, site, mask in
                zip(f["codes"], f["sites"], f["open_mask"], strict=True)
                if code == 2 and np.any(mask)}


class ElectricalObserver:
    def __init__(self):
        self.codes, self.sites, self.templates = bank()
        self.cursor = WINDOW
        self.last_transition = -WINDOW
        self.active = {}
        self.transitions = []
        self.flat_cache = {}
        self.terminals = monitored_branches()

    def _breaker(self, window):
        # Under an open branch the signed terminal-current operator is zero.
        # Its amplitude before the switch is directly observed on this stream.
        # Check that an independent live terminal also measured a disturbance.
        pre = window[:PRE, :, 2]
        post = window[PRE:, :, 2]
        live = (window[:, :, 4] > .5).all(axis=0)
        for site, js in self.terminals.items():
            js = js[live[js]]
            if not len(js):
                continue
            was_open = (2, site) in self.active
            low, high = (pre, post) if was_open else (post, pre)
            if np.max(low[:, js]) > 3*SCALE[2] or np.min(high[:, js]) < 10*SCALE[2]:
                continue
            other = live.copy()
            other[js] = False
            other[-1] = False
            if not other.any():
                continue
            dv = window[-1, other, :2] - np.median(window[:PRE, other, :2], axis=0)
            di = window[-1, other, 3] - np.median(window[:PRE, other, 3], axis=0)
            di = (di + 180) % 360 - 180
            if np.max(abs(dv) / SCALE[:2]) > 4 or np.max(abs(di) / SCALE[3]) > 6:
                return 2, site, float((high[:, js].mean()/SCALE[2])**2), 1., was_open
        return None

    def _catalog(self, mask):
        key = mask.tobytes()
        if key not in self.flat_cache:
            signatures = np.ascontiguousarray(self.templates[:, :, mask].reshape(len(self.codes), -1))
            self.flat_cache[key] = signatures, np.einsum("ij,ij->i", signatures, signatures)
        return self.flat_cache[key]

    def evaluate(self, window):
        mask = np.repeat(np.all(window[:, :, 4] > .5, axis=0)[:, None], 4, axis=1)
        mask[-1, 3] = False
        if mask[:, 0].sum() < 3:
            return None
        y = coordinates(window)
        residual = PROJECT @ y[:, mask]
        observed = residual.ravel()
        energy = observed @ observed
        if energy < 125.:
            return None
        signatures, norm = self._catalog(mask)
        cross = np.einsum("ij,j->i", signatures, observed, optimize=False)
        # Profile a positive scale over operating-point variation. The
        # admittance step and line status are fixed; demand size is unknown.
        lo = np.where(self.codes == 4, .40, .62)
        hi = np.where(self.codes == 4, 2.05, 1.48)
        amp = np.clip(cross / np.maximum(norm, 1.e-20), lo, hi)
        gain = 2 * amp * cross - amp**2 * norm
        best = int(np.argmax(gain))
        score = gain[best]
        closing = False
        for key in self.active:
            ix = np.flatnonzero((self.codes == key[0]) & (self.sites == key[1]))
            # Clearing may happen at a different rotor state. Profile its
            # amplitude while keeping its asset and current direction fixed.
            a = np.clip(-cross[ix] / np.maximum(norm[ix], 1.e-20), .20, 3.)
            g = -2 * a * cross[ix] - a**2 * norm[ix]
            j = int(np.argmax(g))
            if g[j] > score:
                best, score, closing = int(ix[j]), g[j], True
            if key[0] == 2:
                # Reclosing an islanded line imposes a branch current with
                # a new phase. Profile the two quadratures of that same
                # edge response. The local V/I polar-coordinate Jacobian
                # converts a 90-degree phasor rotation to the second column.
                amps = np.maximum(15., self.active[key][1])
                for idx in ix:
                    shape = self.templates[idx] * SCALE
                    quad = np.empty_like(shape)
                    quad[:,:,0],quad[:,:,1] = -shape[:,:,1],shape[:,:,0]
                    quad[:,:,2] = -amps*np.deg2rad(shape[:,:,3])
                    quad[:,:,3] = np.rad2deg(shape[:,:,2]/amps)
                    q = np.ascontiguousarray((quad/SCALE)[:,mask]).ravel()
                    h = signatures[idx]
                    gram = np.array([[norm[idx],h@q],[h@q,q@q]])
                    v = np.array([cross[idx],q@observed])
                    c = np.linalg.solve(gram+np.eye(2)*1.e-7,v)
                    gain2 = float(c@v)-2*np.log(len(observed))
                    if c[0]<0 and np.linalg.norm(c)<=4 and gain2>score:
                        best,score,closing = int(idx),gain2,True
        explained = score / max(energy, 1.)
        if score < 115. or explained < .66:
            return None
        return int(self.codes[best]), str(self.sites[best]), float(score), float(explained), closing

    def update(self, raw):
        fresh = []
        for end in range(self.cursor, len(raw) + 1):
            onset = end - POST
            if onset - self.last_transition < POST:
                continue
            segment = raw[end-WINDOW:end]
            # A cheap whitened discontinuity pretest. Local extrapolation
            # removes slope; the full likelihood removes a quadratic.
            left, right = segment[PRE-2:PRE], segment[PRE:PRE+2]
            present = (segment[PRE-2:PRE+2, :, 4] > .5).all(axis=0)
            if present.sum() < 3:
                continue
            d = (right[1, :, :4] - left[1, :, :4]) - 2 * (left[1, :, :4] - left[0, :, :4])
            d[:, 1] = (d[:, 1] + np.pi) % (2 * np.pi) - np.pi
            d[:, 3] = (d[:, 3] + 180) % 360 - 180
            d[-1, 3] = 0.
            if np.max(np.abs(d[present] / SCALE)) < 5.:
                continue
            pick = self._breaker(segment) or self.evaluate(segment)
            if pick is None:
                continue
            code, site, gain, fraction, closing = pick
            key = code, site
            if key in self.active and not closing:
                continue
            self.last_transition = onset
            if closing:
                self.active.pop(key, None)
            else:
                self.active[key] = (onset, np.median(segment[:PRE,:,2],axis=0))
            self.transitions.append((onset, code, site, closing))
            if not closing:
                fresh.append(dict(code=code, source=site, onset_est=onset, detected=end-1,
                                  published=end-1, route="signed_network_step", 
                                  matched_fraction=fraction, profile_gain=gain))
        self.cursor = max(self.cursor, len(raw) + 1)
        return fresh
