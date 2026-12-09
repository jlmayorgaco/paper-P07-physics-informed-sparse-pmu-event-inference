"""Gaussian evidence and certified posterior pruning for a finite PMU catalogue."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.linalg import solve_triangular
from scipy.special import logsumexp


def phasor_difference(left: np.ndarray, right: np.ndarray) -> np.ndarray:
    """Subtract native V/I coordinates with their respective angular periods."""
    difference = np.asarray(left, dtype=float)[..., :4] - np.asarray(right)[..., :4]
    difference[..., 1] = (difference[..., 1] + np.pi) % (2 * np.pi) - np.pi
    difference[..., 3] = (difference[..., 3] + 180) % 360 - 180
    return difference.reshape(*difference.shape[:-2], 32)


@dataclass(frozen=True)
class NoiseModel:
    ar: np.ndarray
    covariance: np.ndarray

    @classmethod
    def fit(cls, quiet_residuals: np.ndarray) -> NoiseModel:
        previous = quiet_residuals[:, :-1]
        current = quiet_residuals[:, 1:]
        ar = np.clip(np.sum(previous * current, axis=(0, 1))
                     / np.maximum(np.sum(previous**2, axis=(0, 1)), 1e-12), -.95, .95)
        innovation = (current - ar * previous).reshape(-1, 32)
        covariance = innovation.T @ innovation / len(innovation)
        covariance = .9 * covariance + .1 * np.diag(np.diag(covariance))
        return cls(ar, covariance)

    def innovations(self, values: np.ndarray, mask: np.ndarray) -> np.ndarray:
        out = values.copy()
        out[1:] -= (self.ar * mask[:-1]) * values[:-1]
        return out

    def whiten(self, values: np.ndarray, mask: np.ndarray) -> np.ndarray:
        """Keep only observed coordinates, in a common masked likelihood."""
        innovations = self.innovations(values, mask)
        whitened = np.zeros_like(innovations)
        patterns, groups = np.unique(mask, axis=0, return_inverse=True)
        for group, observed in enumerate(patterns):
            rows = np.flatnonzero(groups == group)
            cols = np.flatnonzero(observed)
            if len(cols):
                covariance = self.covariance[np.ix_(cols, cols)]
                triangle = np.linalg.cholesky(covariance)
                whitened[np.ix_(rows, cols)] = solve_triangular(
                    triangle, innovations[np.ix_(rows, cols)].T, lower=True).T
        return whitened


@dataclass(frozen=True)
class Information:
    """Sufficient statistics for constant amplitudes in one candidate history."""
    energy: float
    score: np.ndarray
    gram: np.ndarray

    @classmethod
    def from_reports(cls, residual: np.ndarray, signatures: np.ndarray) -> Information:
        matrix = signatures.reshape(residual.size, signatures.shape[-1])
        vector = residual.ravel()
        return cls(float(vector @ vector), matrix.T @ vector, matrix.T @ matrix)

    def __add__(self, other: Information) -> Information:
        return Information(self.energy + other.energy, self.score + other.score,
                           self.gram + other.gram)

    def posterior(self, prior_sd: float) -> tuple[np.ndarray, np.ndarray, float]:
        if not self.score.size:
            return self.score, self.gram, -.5 * self.energy
        precision = self.gram + np.eye(self.score.size) / prior_sd**2
        chol = np.linalg.cholesky(precision)
        mean = np.linalg.solve(precision, self.score)
        covariance = np.linalg.solve(precision, np.eye(len(mean)))
        logdet = 2 * np.log(np.diag(chol) * prior_sd).sum()
        evidence = -.5 * (self.energy - self.score @ mean + logdet)
        return mean, covariance, float(evidence)

    def maximum_log_likelihood(self) -> float:
        """Conservative suffix likelihood bound, allowing any amplitude."""
        if not self.score.size:
            return -.5 * self.energy
        eigenvalues, eigenvectors = np.linalg.eigh(self.gram)
        # Tiny nonzero eigenvalues make a pseudoinverse bound unsafe. Use the
        # universal likelihood bound instead of dropping uncertain directions.
        if eigenvalues[0] <= 1e-10 * max(1., eigenvalues[-1]):
            return 0.
        reduction = np.sum((eigenvectors.T @ self.score)**2 / eigenvalues)
        # Give floating-point cancellation a conservative numerical margin.
        return -.5 * max(0., self.energy - reduction - 1e-9 * (1 + self.energy + reduction))


def backward_evidence(prefix: Information, blocks: list[Information], prior_sd: float):
    """Recover full-record amplitude evidence at every prefix/suffix boundary."""
    forward = [prefix]
    for block in blocks:
        forward.append(forward[-1] + block)
    suffix = Information(0., np.zeros_like(prefix.score), np.zeros_like(prefix.gram))
    output = [forward[-1].posterior(prior_sd)]
    for left, block in zip(reversed(forward[:-1]), reversed(blocks), strict=True):
        suffix = block + suffix
        output.append((left + suffix).posterior(prior_sd))
    return list(reversed(output))


def evaluate_until_bounded(log_upper: list[float], evaluate, tolerance: float):
    """Expand highest-bound histories until omitted posterior mass is bounded."""
    if not 0 < tolerance < 1 or not log_upper:
        raise ValueError("need a nonempty catalogue and 0 < tolerance < 1")
    order = sorted(range(len(log_upper)), key=log_upper.__getitem__, reverse=True)
    retained: dict[int, float] = {}
    for rank, index in enumerate(order):
        value = float(evaluate(index))
        if value > log_upper[index] + 1e-8:
            raise ArithmeticError("exact history evidence exceeds its upper bound")
        retained[index] = value
        missing = float(logsumexp([log_upper[i] for i in order[rank + 1:]]))
        present = float(logsumexp(list(retained.values())))
        log_bound = float(missing - np.logaddexp(present, missing))
        bound = (0. if missing == -np.inf
                 else max(float(np.exp(log_bound)), float(np.nextafter(0., 1.))))
        best_remaining = max((log_upper[i] for i in order[rank + 1:]), default=-np.inf)
        if bound <= tolerance and max(retained.values()) > best_remaining:
            return retained, bound, log_bound
    raise AssertionError("expanding every history must leave zero omitted weight")
