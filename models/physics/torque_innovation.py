"""Torque innovation orthogonal to the observable free-swing response."""
from functools import lru_cache
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
LEFT, RIGHT = 12, 24
L = LEFT + RIGHT
T = np.arange(L, dtype=float) - LEFT
QT = np.linalg.qr(np.stack([T**i for i in range(2)], axis=1))[0]
P = np.eye(L) - QT @ QT.T
SD = np.array([.0015, .0015, 5., .012])


@lru_cache(maxsize=16)
def operators(mask_code, after_electrical):
    mask = np.repeat(np.array([bool(mask_code & (1 << i)) for i in range(8)])[:, None], 4, axis=1)
    mask[-1, 3] = False
    with np.load(HERE / "torque_history.npz") as f:
        response = f["response"][:, :, mask] / np.broadcast_to(SD, (8, 4))[mask]
        sites = f["sites"]
    # Once the torque impulse has ended, each shifted impulse response is a
    # sampled free trajectory of the linearized machine/network model.
    impulse = np.diff(response, axis=1)
    samples = np.concatenate([impulse[:, s:s+L] for s in range(5, 170, 8)], axis=0)
    x = np.einsum("ij,njc->nic", P, samples)
    if after_electrical:
        with np.load(HERE/"recovery_training.npz") as f:
            tails = f["window"][:,:,mask] / np.broadcast_to(SD,(8,4))[mask]
        d = np.einsum("ij,njc->nic",P,tails).reshape(len(tails),-1)
        _, vals, basis = np.linalg.svd(d,full_matrices=False)
        # Retain the dominant, reproducible post-clearance trajectories. Give
        # the fitted modes equal standing with free electromechanical modes.
        physical = x.reshape(len(x),-1)
        _, sv, vr = np.linalg.svd(physical,full_matrices=False)
        nphys = min(20,np.count_nonzero(sv>.002*sv[0]))
        ndev = min(20,np.count_nonzero(vals>.025*vals[0]))
        x = np.vstack((vr[:nphys],basis[:ndev]))
    _, s, v = np.linalg.svd(x.reshape(len(x), -1), full_matrices=False)
    u = v[:min(40 if after_electrical else 20, np.count_nonzero(s > .002 * s[0]))]
    def signatures(offset):
        step = np.zeros((len(sites), L, mask.sum()))
        start = LEFT + offset
        step[:, start:] = response[:, :L-start]
        h = np.einsum("ij,njc->nic", P, step).reshape(len(sites), -1)
        return h - (h @ u.T) @ u
    h = signatures(0)
    off = np.vstack([signatures(shift) for shift in range(-8,17,2) if shift != 0])
    return mask, sites, np.ascontiguousarray(u), h, np.sum(h*h, axis=1), off, np.sum(off*off,axis=1)


class TorqueInnovation:
    def __init__(self):
        self.cursor = L
        self.buffer = []
        self.last = -L
        self.pulses = []

    def reset_scores(self):
        self.buffer.clear()

    def evaluate(self, w, start=0, after_electrical=False):
        available = (w[:, :, 4] > .5).all(axis=0)
        if available.sum() < 4:
            return None
        bits = sum(1 << j for j in np.flatnonzero(available))
        mask, sites, u, h, norm, off, offnorm = operators(bits,after_electrical)
        y = w[:, :, :4].astype(float)
        y[:, :, 1] = np.unwrap(y[:, :, 1], axis=0)
        y[:, :, 3] = np.rad2deg(np.unwrap(np.deg2rad(y[:, :, 3]), axis=0))
        obs = (P @ ((y/SD)[:, mask])).ravel()
        coeff = np.einsum("ij,j->i", u, obs)
        energy = max(0., obs@obs - coeff@coeff)
        dot = np.einsum("ij,j->i", h, obs)
        a = np.clip(np.abs(dot)/np.maximum(norm, 1.e-12), .45, 1.65)
        gains = 2*a*np.abs(dot)-a*a*norm
        j = int(np.argmax(gains))
        gain = gains[j]
        residual_variance = max(.30, (energy-gain)/max(1., (L-2)*mask.sum()-len(u)-1))
        score = gain/residual_variance
        if score > 45.:
            noisy = np.einsum("ij,j->i",off,obs)
            oa = np.clip(np.abs(noisy)/np.maximum(offnorm,1.e-12),.45,1.65)
            if np.max(2*oa*np.abs(noisy)-oa**2*offnorm) > 1.03*gain:
                score = 0.
        return str(sites[j]), float(score), float(gain/max(energy, 1.)), float(np.sign(dot[j])*a[j])

    def update(self, raw, transitions=()):
        fresh = []
        for end in range(self.cursor, len(raw) + 1):
            k = end-RIGHT
            if k % 2:
                continue
            # The step model assumes no unresolved electrical discontinuity
            # inside its observation window. A later forcing can still win as
            # soon as the support clears the switching transient.
            if any(k-LEFT <= t[0] <= end-1 for t in transitions):
                self.reset_scores()
                continue
            score = self.evaluate(raw[end-L:end],end-L,any(t[0]<k for t in transitions))
            if score is None:
                self.reset_scores()
                continue
            self.buffer.append((k, *score))
            if len(self.buffer) < 3:
                continue
            left, peak, right = self.buffer[-3:]
            self.buffer = self.buffer[-2:]
            onset, site, gain, frac, amplitude = peak
            # The largest post-electrical null peak on the development
            # shunt/control trajectories was 271.34. Round upward to 280.
            threshold = 280. if any(t[0]<onset for t in transitions) else 75.
            if (gain >= max(left[2], right[2], threshold) and frac >= .06
                    and onset - self.last >= 7):
                if amplitude < 0:
                    active = next((p for p in reversed(self.pulses) if p["site"]==site and p["end"] is None),None)
                    if active is not None:
                        active["end"] = onset
                        self.last = onset
                        self.reset_scores()
                    continue
                self.pulses.append(dict(site=site,onset=onset,end=None,scale=amplitude))
                fresh.append(dict(code=3, source=site, onset_est=onset, detected=end-1,
                                  published=end-1, route="forced_swing_innovation",
                                  profile_gain=gain, matched_fraction=frac, amplitude_scale=amplitude))
                self.last = onset
                self.reset_scores()
        self.cursor = max(self.cursor, len(raw)+1)
        return fresh
