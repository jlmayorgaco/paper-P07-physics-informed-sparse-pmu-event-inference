"""Transfer the frozen localizer to the historical 9/12 panel at V2's estimated clocks."""
from pathlib import Path
import sys
import zipfile

DEST = Path(__file__).resolve().parent
ROOT = DEST.parents[1]
sys.path.insert(0, str(ROOT))
from cli import paired_torque_reader as study
from cli import seven_successor_trial as v2
from models import paired_torque as pair
import numpy as np


def historical():
    lock = study.check_fit()
    study.forbid_plant()
    with np.load(study.MODEL, allow_pickle=False) as f:
        reader = pair.PairReader(dict(f))
    prior = study.read(v2.DEST/"predictions.json")
    archive = v2.DEST/"observations.zip"
    if prior["observations"] != study.digest(archive):
        raise ValueError("historical observation seal")
    with zipfile.ZipFile(archive) as f:
        reports = dict(v2.atlas.observed(f))
    rows = []
    for record in prior["records"]:
        old = record["arms"]["successor"]
        if "failure" in old:
            continue
        history = old["histories"][old["winner"]]["history"]
        torque = [e for e in history if e["key"][0] == 3]
        if len(torque) != 1:
            continue
        event = torque[0]
        bus = event["key"][1]
        out = dict(id=record["id"], onset=event["onset"], v2=bus, top1=bus, sites=[bus],
                   status="outside pair")
        if bus in pair.BUSES:
            # Translate coordinates so the V2-estimated onset falls at the middle of
            # the registered onset range. No test labels or reference clocks enter.
            estimated = event["onset"]
            center = int(round((pair.CLOCKS[0]+pair.CLOCKS[-1])/2))
            start = estimated + pair.START-center
            source = reports[record["id"]]
            segment = source[start-18:start+pair.LENGTH] if start >= 18 else np.empty(0)
            if segment.shape == (18+pair.LENGTH,8,5) and np.all(segment[:,:,4] == 1):
                translated = np.zeros((pair.START+pair.LENGTH,8,5),dtype=source.dtype)
                translated[pair.START-18:] = segment
                result = reader.predict(translated)["hybrid"]
                odds = result["log_odds_35"][-1]
                out.update(top1=result["bus"], sites=study.location_set(odds,lock["thresholds"]["hybrid"]),
                           log_odds_35=odds, status="localized")
            else:
                out.update(status="incomplete PMU window", sites=list(pair.BUSES))
        rows.append(out)
    old_results = study.read(v2.DEST/"results.json")
    if old_results["predictions"] != study.digest(v2.DEST/"predictions.json"):
        raise ValueError("historical scoring receipt")
    labels = {r["id"]: [e["i"] for e in r["events"] if e["code"] in (3,6)]
              for r in old_results["records"] if r["arm"] == "successor"}
    for row in rows:
        row["true_bus"], = labels[row["id"]]
    return dict(fit=study.digest(study.FIT), archive=prior["observations"],
                original_predictions=old_results["predictions"], rows=rows)


if __name__ == "__main__":
    study.write(DEST/"historical.json", historical())
