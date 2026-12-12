"""Conditional source decision on a retained seven-class history."""
from math import exp, isclose

import numpy as np

from models.paired_torque import BUSES, LENGTH, START


def eligible(calls):
    if len(calls) != 2:
        return False
    line, torque = sorted(calls, key=lambda c: c["onset"])
    return ((line["code"], line["i"], line["j"]) == (2, 16, 17)
            and 120 <= line["onset"] <= 254 and line["end"] - line["onset"] == 24
            and torque["code"] == 3 and torque["i"] == torque["j"] in BUSES
            and START <= torque["onset"] <= 405)


def project(record, v2, forecaster, thresholds, arm="forecast_blend"):
    """Use PMU data once to refine eligible histories. Keep V2 weights and counts."""
    ledger = v2["histories"]
    candidate = any(eligible(h["calls"]) for h in ledger)
    available = record[119:START+LENGTH]
    expert = None
    if (candidate and available.shape == (START+LENGTH-119, 8, 5)
            and np.all(available[:, :, 4] == 1) and np.isfinite(available).all()):
        expert = forecaster.read(record, thresholds)

    rows = []
    lower, upper = {}, {}
    for h in ledger:
        calls = [{k: c[k] for k in ("onset", "code", "i", "j", "pmu", "end", "location_set")
                  if k in c} for c in h["calls"]]
        active = (expert is not None and eligible(calls)
                  and abs(min(calls, key=lambda c: c["onset"])["end"] - expert["release"]) <= 8)
        if active:
            torque = next(c for c in calls if c["code"] == 3)
            torque["i"] = torque["j"] = 35 if expert["scores"][arm] >= 0 else 36
            torque["source_set"] = expert["sites"][arm]
        # Bounds encode only uncertainty of the new pair decision. The rest of
        # the entries keep V2's point declarations, including shunt rankings.
        certain, possible = set(), set()
        for c in calls:
            sites = c.get("source_set")
            keys = {(i, i, c["code"]) for i in sites} if sites else {(c["i"], c["j"], c["code"])}
            possible.update(keys)
            if len(keys) == 1:
                certain.update(keys)
        weight = exp(h["conditional_log_probability"])
        for cells, total in ((certain, lower), (possible, upper)):
            for key in cells:
                name = ",".join(map(str, key))
                total[name] = total.get(name, 0.) + weight
        rows.append(dict(calls=calls, used=active, weight=weight))
    if not isclose(sum(r["weight"] for r in rows), 1., abs_tol=1e-8):
        raise ArithmeticError("retained-history weights do not sum to one")
    winner = rows[v2["winner"]]
    return dict(calls=winner["calls"], used=winner["used"], lower=lower, upper=upper,
                count_probability=v2["count_probability"], mixed_tensor=v2["mixed_tensor"],
                eligible_weight=sum(r["weight"] for r in rows if r["used"]),
                score=expert["scores"][arm] if expert is not None else None)
