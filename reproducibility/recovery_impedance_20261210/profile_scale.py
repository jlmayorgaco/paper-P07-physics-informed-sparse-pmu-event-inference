"""Retrospective positive amplitude profiling, with unchanged features, detector and banks."""
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from cli import research_impedance_stress as stress
from models.fault_site_certificate import phase_features
import numpy as np


def signatures():
    sites = stress.base.read(stress.atlas.DEST/"atlas.json")["sites"]
    full = np.stack([np.r_[sites[str(b)]["active"],sites[str(b)]["recovery"]] for b in range(1,40)])
    with np.load(stress.COEFFICIENTS, allow_pickle=False) as data:
        hybrid = data["graph_and_physics"]
    na = len(sites["1"]["active"])
    nr = len(sites["1"]["recovery"])
    weight = np.r_[np.full(na, 1/np.sqrt(na)),np.full(nr, 1/np.sqrt(nr))]
    return {"atlas39": full*weight, "hybrid20": hybrid*weight}, weight


def infer(path, switch, banks, weight):
    calls = []
    with zipfile.ZipFile(path) as archive:
        for rid, report in stress.atlas.observed(archive):
            row = dict(id=rid, detected=False)
            calls.append(row)
            if report is None:
                continue
            boundary = switch.read(report)
            row["detected"] = boundary["detected"]
            if not boundary["detected"]:
                continue
            try:
                active, recovery = phase_features(report, boundary["start"])
            except ValueError as error:
                row["feature_failure"] = str(error)
                continue
            z = np.r_[active,recovery]*weight
            for name, bank in banks.items():
                norms = np.sum(bank**2,axis=1)
                if np.any(norms <= 0):
                    raise ValueError("unidentifiable source amplitude in a frozen template")
                amplitude = np.maximum(0., (bank @ z)/norms)
                for mode, factor in (("fixed",np.ones(len(bank))),("profiled",amplitude)):
                    losses = np.sum((z - factor[:,None]*bank)**2,axis=1)
                    top = np.argsort(losses,kind="stable")[:2]
                    row[f"{name}_{mode}"] = dict(top=(top+1).tolist(),scale=float(factor[top[0]]))
    return calls


def summarize(calls, truth):
    groups = {}
    for row in calls:
        meta = truth[row["id"]]
        bus = meta["bus"]
        if not bus:
            group = groups.setdefault("controls", {"records":0, "alarms":0})
            group["records"] += 1
            group["alarms"] += int(row["detected"])
            continue
        for key in ("all_events", "even_buses" if bus%2==0 else "odd_buses",meta["context"]):
            g = groups.setdefault(key, {"events":0,"detected":0})
            g["events"] += 1
            g["detected"] += int(row["detected"])
            for method in ("atlas39","hybrid20"):
                for mode in ("fixed","profiled"):
                    label = f"{method}_{mode}"
                    ranked = row.get(label,{}).get("top",[])
                    for threshold in (1,2):
                        score = f"{label}_top{threshold}"
                        g[score] = g.get(score, 0) + int(bus in ranked[:threshold])
    return groups


def run():
    stress.checked()
    switch = stress.atlas.blind_switch()
    banks, weight = signatures()
    sources = {"impedance": (stress.DEST/"observations.zip",stress.DEST/"design.json"),
               "nominal": (stress.atlas.DEST/"test.zip",stress.atlas.DEST/"design.json")}
    output = {"status":"exploratory after the impedance challenge was graded",
              "method":"one nonnegative coefficient shared by the weighted active and recovery phases",
              "bank_hashes":stress.bank_hashes(), "cohorts":{}}
    for name,(path,design) in sources.items():
        calls = infer(path,switch,banks,weight)
        truth = {r["id"]:r for r in stress.base.read(design)["records"] if r.get("stage","test")=="test"}
        if sorted(truth) != sorted(r["id"] for r in calls):
            raise ValueError("incomplete calls")
        output["cohorts"][name] = dict(archive=stress.base.digest(path),groups=summarize(calls,truth),
                                      predictions=calls)
    return output


if __name__ == "__main__":
    import json
    print(json.dumps(run(),indent=2,allow_nan=False))
