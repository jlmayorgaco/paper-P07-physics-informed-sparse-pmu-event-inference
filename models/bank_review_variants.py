"""One-factor development ablations of the released response-bank observer.

These are diagnostic variants, not a new Bayesian estimator or an MHT
reproduction. All gates stay fixed. Removing a route deliberately removes the
capabilities supplied by that route; the comparison tests dependence, not
superiority at an equal false-alarm operating point.
"""
from __future__ import annotations

from functools import lru_cache
import hashlib
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
VARIANTS = ("bank", "bank-no-parallel", "bank-no-projection", "bank-cached")


class NoProposals:
    def predict(self, prefix):
        return []


@lru_cache(maxsize=32)
def unprojected_operators(mask_code, after_electrical):
    """Retain the same temporal detrend, scales, sites and onset alternatives.

    Only the free/recovery subspace projection is removed. In particular the
    electrical-transition window veto and all publication gates remain active.
    """
    from bayes_v3 import torque_innovation as base
    mask = np.repeat(np.array([bool(mask_code & (1 << i)) for i in range(8)])[:, None], 4, axis=1)
    mask[-1, 3] = False
    with np.load(base.HERE / "torque_history.npz", allow_pickle=False) as archive:
        response = archive["response"][:, :, mask] / np.broadcast_to(base.SD, (8, 4))[mask]
        sites = archive["sites"].copy()

    def signatures(offset):
        step = np.zeros((len(sites), base.L, mask.sum()))
        start = base.LEFT + offset
        step[:, start:] = response[:, :base.L-start]
        return np.einsum("ij,njc->nic", base.P, step).reshape(len(sites), -1)

    h = signatures(0)
    off = np.vstack([signatures(shift) for shift in range(-8, 17, 2) if shift])
    u = np.empty((0, h.shape[1]))
    return mask, sites, u, h, np.sum(h*h, axis=1), off, np.sum(off*off, axis=1)


def build(variant="bank"):
    if variant not in VARIANTS:
        raise ValueError(f"unknown response-bank review variant: {variant}")
    from reproducibility import bootstrap
    runtime = bootstrap.activate()
    pinned = json.loads((ROOT / "reproducibility/physics_sources.json").read_text(encoding="utf-8"))
    for record in pinned.values():
        path = runtime / record["runtime_path"]
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != record["sha256"]:
            raise ValueError(f"released physics source changed: {path}")
    from bayes_v3 import model as base, torque_innovation as torque
    # A worker runs only one method. Restore explicitly for callers that use
    # several variants in one process (e.g. specification checks).
    if not hasattr(torque, "_review_original_operators"):
        torque._review_original_operators = torque.operators
    operator = unprojected_operators if variant == "bank-no-projection" else torque._review_original_operators
    torque.operators = operator
    base.torque_operators = operator
    if variant == "bank-cached":
        from models.exact_load_cache import install_initialize_cache

        class CachedObserver(base.NetworkObserver):
            def __init__(self):
                super().__init__()
                self.exact_load_cache = install_initialize_cache(
                    self.previous.incumbent.postfault.load_replay)

        observer = CachedObserver()
    else:
        observer = base.build()
    if variant == "bank-no-parallel":
        observer.previous = NoProposals()
    observer.review_variant = variant
    return observer
