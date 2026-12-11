"""Conditional mechanical source evidence on a fixed V2 event chronology."""
from copy import copy
from dataclasses import replace

import numpy as np
from scipy.special import logsumexp

from models.forensic_sweep import inputs


# A discrete engineering prior on the multiplier of the 0.10 pu torque mode.
AMPLITUDES = (0.8, 1.0, 1.2)
PRIOR = (0.25, 0.50, 0.25)


class _TorqueGrid:
    """Delegate to the frozen grid, overriding only the mean torque input."""
    def __init__(self, grid, multiplier):
        self.base = grid
        self.modes = {
            key: replace(grid.mode(key), torque=multiplier * grid.mode(key).torque)
            for key in grid.catalogue() if key[0] == 3
        }

    def mode(self, key):
        if key in self.modes:
            return self.modes[key]
        return self.base.mode(key)

    def __getattr__(self, name):
        return getattr(self.base, name)


def source_mixture(full, reports, history):
    """Rescore all generators given one detected torque and the other fixed events.

    History onsets use original report coordinates, as in V2's archived ledger.
    If any component fails, return the failure manifest and withhold the decision.
    """
    positions = [i for i, event in enumerate(history) if event["key"][0] == 3]
    if len(positions) != 1:
        raise ValueError("expected exactly one mechanical input in the history")
    data = inputs(full.reader, reports)
    first, y, mask, sd, scale, _ = data
    skeleton = [(e["onset"] - first, tuple(e["key"])) for e in history]
    if any(t < 0 or t >= len(y) for t, _ in skeleton):
        raise ValueError("event onset outside the available record")
    reader = full.reader
    state = reader.grid.x0.copy(), reader.p0.copy()
    null_score = 0.0
    prefix = [(*state, null_score)]
    for k in range(len(y)):
        state, increment = reader.advance(state, y[k], mask[k], sd, reader.normal, scale[k])
        null_score += increment
        prefix.append((*state, null_score))

    position = positions[0]
    generators = [key for key in reader.templates if key[0] == 3]
    scores = np.full((len(generators), len(AMPLITUDES)), np.nan)
    failures = []
    penalty = len(history) * np.log(len(y) * len(reader.templates))
    for col, amplitude in enumerate(AMPLITUDES):
        replay = copy(full)
        replay.reader = copy(reader)
        replay.reader.grid = _TorqueGrid(reader.grid, amplitude)
        for i, key in enumerate(generators):
            candidate = skeleton.copy()
            candidate[position] = (skeleton[position][0], key)
            try:
                value = replay.replay(candidate, True, data, prefix) - null_score - penalty
                if not np.isfinite(value):
                    raise ArithmeticError("nonfinite predictive evidence")
                scores[i, col] = value
            except (ArithmeticError, ValueError, np.linalg.LinAlgError) as exc:
                failures.append(dict(bus=key[1], amplitude=amplitude, error=str(exc)))
    result = dict(buses=[key[1] for key in generators],
                  scores=[[float(v) if np.isfinite(v) else None for v in row] for row in scores],
                  failures=failures)
    if failures:
        return result
    log_joint = scores + np.log(PRIOR)[None, :] - np.log(len(generators))
    log_mass = logsumexp(log_joint, axis=1)
    return dict(**result, nominal_bus=generators[int(scores[:, 1].argmax())][1],
                marginal_bus=generators[int(log_mass.argmax())][1],
                source_weights=np.exp(log_mass - logsumexp(log_mass)).tolist())
