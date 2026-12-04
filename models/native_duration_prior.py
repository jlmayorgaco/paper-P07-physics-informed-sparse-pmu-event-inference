"""Small loader for the TRAIN-fitted fault/line end hazards."""
from __future__ import annotations

from pathlib import Path

from models.native_end_prior import load_native_end_prior


def load_duration_prior(path: str | Path) -> dict[int, float]:
    """Return ``{1: h_fault, 2: h_line}`` after checking artifact hashes.

    ``path`` may name the artifact directory or its ``end_prior.json`` receipt.
    Hazards are soft geometric end probabilities and impose no duration cap.
    """
    path = Path(path)
    folder = path if path.is_dir() else path.parent
    prior = load_native_end_prior(folder)
    result = {1: float(prior.fault_hazard), 2: float(prior.line_hazard)}
    if not all(0. < h < 1. for h in result.values()):
        raise ValueError("duration-prior hazards must be strictly between zero and one")
    return result
