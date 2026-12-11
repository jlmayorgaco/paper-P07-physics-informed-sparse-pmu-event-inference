"""Spatial cross-spectra of analytic PMU signals for a two-source torque decision."""
import numpy as np
from scipy.linalg import solve
from scipy.signal import detrend, windows

from models.paired_torque import BUSES, LENGTH

# Positive 30/192 Hz Fourier bins. Multiplying the analytic coefficients by two
# cancels in the normalized spatial products.
BANDS = ((1, 4), (4, 9), (9, 16), (16, 25))
RIDGES = (.01, .1, 1.)
FEATURES = ("relative_power", "spatial_cross", "joint", "cross")


def fingerprint(curve):
    curve = detrend(curve, axis=0) * windows.tukey(LENGTH, .25)[:, None]
    z = np.fft.rfft(curve, axis=0) / np.sqrt(LENGTH)
    parts = []
    for low, high in BANDS:
        block = z[low:high]
        cross = block.T @ block.conj() / len(block)
        cross /= cross.trace().real + 1.  # finite even in a quiet frequency band
        parts.extend((cross.real.ravel(), cross.imag.ravel()))
    return np.concatenate(parts)


def representations(curve):
    raw = fingerprint(curve)
    channels = curve.reshape(LENGTH, 8, 4)
    relative = channels - channels.mean(axis=1, keepdims=True)
    spatial = fingerprint(relative.reshape(LENGTH, 32))
    # Relative spectral power is a log diagonal of the trace-normalized
    # cross-spectrum. The signed complex cross terms remain available separately.
    power = np.log(1e-4 + raw.reshape(4,2,32,32)[:,0].diagonal(axis1=1,axis2=2)).ravel()
    return dict(cross=raw, spatial_cross=spatial, relative_power=power,
                joint=np.r_[power/np.sqrt(len(power)), spatial])


def train(features, buses, prior, ridge):
    buses = np.asarray(buses)
    empirical = np.stack([features[buses == bus].mean(axis=0) for bus in BUSES])
    n = np.array([(buses == bus).sum() for bus in BUSES])[:, None]
    centers = (n*empirical + prior)/(n+1)
    residuals = features - empirical[(buses == 36).astype(int)]
    normalized = residuals / np.sqrt(len(features)-2)
    gram = normalized @ normalized.T
    penalty = max(1e-12, ridge * gram.trace()/len(features))
    # Woodbury for a full-channel, regularized common covariance.
    contrast = centers[0] - centers[1]
    coeff = solve(gram + penalty*np.eye(len(gram)), normalized @ contrast, assume_a="pos")
    weight = (contrast - normalized.T @ coeff)/penalty
    return weight, float(-weight @ centers.mean(axis=0))


def select_ridge(features, buses, blocks, prior):
    features, buses, blocks = np.asarray(features), np.asarray(buses), np.asarray(blocks)
    # Prefer the larger ridge on equal leave-pair-out accuracy. Only development labels enter.
    performance = []
    for ridge in RIDGES:
        correct = 0
        for block in np.unique(blocks):
            use = blocks != block
            w, offset = train(features[use], buses[use], prior, ridge)
            predictions = np.where(features[~use] @ w + offset >= 0, 35, 36)
            correct += int(np.sum(predictions == buses[~use]))
        performance.append(correct)
    chosen = max(range(len(RIDGES)), key=lambda i: (performance[i], RIDGES[i]))
    return RIDGES[chosen], performance
