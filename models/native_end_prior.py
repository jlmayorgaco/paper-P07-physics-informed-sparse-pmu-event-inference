"""Load a TRAIN-fitted geometric prior for native fault/line end times.

The geometric distribution is memoryless and has no maximum-duration cutoff.
It supplies a soft per-report end hazard; it does not force an event to end.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

import numpy as np


def geometric_mle_hazard(durations) -> float:
    """MLE for a positive-integer geometric duration: ``h = 1 / mean(D)``."""
    values = np.asarray(durations, dtype=float)
    if values.ndim != 1 or values.size == 0 or not np.isfinite(values).all():
        raise ValueError("durations must be a nonempty finite vector")
    if np.any(values < 1) or np.any(values != np.floor(values)):
        raise ValueError("durations must be positive integers")
    return float(1.0 / values.mean())


@dataclass(frozen=True)
class NativeEndPrior:
    fault_hazard: float
    line_hazard: float
    fault_events: int
    line_events: int
    source_design_sha256: str
    source_manifest_sha256: str

    def hazard(self, family: str | int) -> float:
        if family in ("fault", "1", 1):
            return self.fault_hazard
        if family in ("line", "2", 2):
            return self.line_hazard
        raise ValueError("family must be fault/1 or line/2")

    def log_duration_probability(self, family: str | int, duration: int) -> float:
        """Log PMF for a positive integer duration, with no finite upper bound."""
        d = int(duration)
        if d < 1 or d != duration:
            raise ValueError("duration must be a positive integer number of reports")
        h = self.hazard(family)
        return float(np.log(h) + (d - 1) * np.log1p(-h))

    def log_survival(self, family: str | int, elapsed: int) -> float:
        """Log probability of surviving ``elapsed`` report intervals."""
        n = int(elapsed)
        if n < 0 or n != elapsed:
            raise ValueError("elapsed must be a nonnegative integer")
        return float(n * np.log1p(-self.hazard(family)))


def load_native_end_prior(directory: str | Path) -> NativeEndPrior:
    """Load and integrity-check ``end_prior.npz`` and ``end_prior.json``."""
    folder = Path(directory)
    npz_path, json_path = folder / "end_prior.npz", folder / "end_prior.json"
    metadata = json.loads(json_path.read_text(encoding="utf-8"))
    digest = hashlib.sha256(npz_path.read_bytes()).hexdigest()
    if digest != metadata.get("npz_sha256"):
        raise ValueError("end-prior NPZ hash does not match its JSON receipt")
    with np.load(npz_path, allow_pickle=False) as data:
        hazards = np.asarray(data["hazards"], dtype=float)
        counts = np.asarray(data["event_counts"], dtype=int)
    if hazards.shape != (2,) or counts.shape != (2,):
        raise ValueError("end-prior NPZ must contain two family hazards and counts")
    if not np.isfinite(hazards).all() or np.any(hazards <= 0) or np.any(hazards > 1):
        raise ValueError("end-prior hazards must be finite and in (0, 1]")
    if not np.array_equal(counts, [metadata["families"][k]["event_count"]
                                  for k in ("fault", "line")]):
        raise ValueError("NPZ event counts disagree with JSON receipt")
    return NativeEndPrior(float(hazards[0]), float(hazards[1]), int(counts[0]),
                          int(counts[1]), metadata["source"]["design_sha256"],
                          metadata["source"]["manifest_sha256"])
