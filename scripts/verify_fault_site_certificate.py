"""Independently recount the published site sets and check all test posterior bounds."""
import hashlib
import json
from pathlib import Path
import sys
import zipfile

import numpy as np
from scipy.special import softmax

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli.fault_site_read import tensor_intervals
from cli.iekf_trial import digest, read
from models.fault_site_certificate import BUSES, calibrate, site_set


def check(condition, message):
    if not condition:
        raise ValueError(message)


def main():
    folder = ROOT/"reproducibility/fault_site_certificate"
    freeze = read(folder/"freeze.json")
    lock = read(folder/"calibration.json")
    dev = read(folder/"development_scores.json")
    test = read(folder/"test_scores.json")
    grade = read(folder/"test_results.json")
    cx = read(folder/"context_results.json")
    context = read(folder/"context_scores.json")
    check(grade["calibration"] == digest(folder/"calibration.json"), "unbound test")
    check(grade["freeze"] == lock["freeze"] == digest(folder/"freeze.json"), "unbound calibration")
    check(grade["predictions"] == digest(folder/"test_scores.json"), "modified test scores")
    check(lock["predictions"] == digest(folder/"development_scores.json"), "modified calibration scores")
    check(cx["freeze"] == digest(folder/"context_freeze.json") and
          cx["predictions"] == digest(folder/"context_scores.json"), "unbound context control")
    ids = {r["id"]: r for r in freeze["records"]}
    check(calibrate([(r["bus"],dev[i]) for i,r in ids.items() if r["split"]=="calibration"]) ==
          lock["cutoff"], "cutoff discrepancy")
    for stage, receipt in (("development",lock["data"]),("test",grade["observations"]),("context",cx["observations"])):
        path = folder/(stage+"_pmu.zip")
        check(digest(path) == receipt, "modified archive")
        with zipfile.ZipFile(path) as z:
            manifest = json.loads(z.read("manifest.json"))
            rows = manifest["records"]
            expected = {i for i,r in ids.items() if (r["split"]=="test") == (stage != "development")}
            check({r["id"] for r in rows} == expected and len(rows) == len(expected), "missing records")
            for row in rows:
                data = z.read(row["id"]+".npy")
                check(hashlib.sha256(data).hexdigest() == row["sha"], "modified PMU data")
    for row in grade["rows"]:
        s = test[row["id"]]
        truth = ids[row["id"]]["bus"]
        probs = softmax([s["exhaustive"][str(b)] for b in BUSES])
        omitted = sum(probs[int(b)-1] for b in s["stopped"])
        check(omitted <= s["upper_mass"]+1.e-12 and s["upper_mass"] <= freeze["epsilon"], "invalid bound")
        lo, hi = tensor_intervals(s)
        b = np.arange(39)
        check(np.all(lo[b,b,1] <= probs + 1.e-12) and np.all(hi[b,b,1] >= probs-1.e-12),
              "posterior outside tensor interval")
        check(sum(probs[b-1] for b in s["credible"]) >= 1-freeze["alpha"]-1.e-12, "invalid credible set")
        check(site_set(s, lock["cutoff"]) == s["set"] == row["site_set"], "set mismatch")
        check((truth in s["set"]) == row["covered"], "incorrect coverage")
        sign = 1 if truth==35 else -1
        check(np.isclose(row["after"],sign*(s["pair_full"]-s["pair_active"])), "phase mismatch")
    for row in cx["rows"]:
        s = context[row["id"]]
        sign = 1 if row["bus"] == 35 else -1
        for method in ("fixed","uncertain"):
            out = row[method]
            check(np.isclose(out["active"] + out["after"], out["full"]) and
                  np.isclose(out["full"], sign*s[method]["full"]), "invalid phase sums")
    print(f"Verified {len(dev)} development, {len(test)} test, {len(context)} context records and all 39 site intervals per test.")


if __name__ == "__main__":
    main()
