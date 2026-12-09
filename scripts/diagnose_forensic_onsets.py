"""Replay known failures of the previous freeze as development data only."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import forensic_onset as reader
from cli.forensic_onset import base, stress
import numpy as np


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    plant = base.Plant(ROOT / "output/reproducibility/runtime")
    previous = ROOT / "reproducibility/forensic_stress"
    freeze = previous / "freeze_20261209.json"
    manifest = stress.json_read(args.inputs / "inputs.json")
    if manifest["freeze_sha256"] != base.sha(freeze):
        raise ValueError("expected the preceding frozen campaign")
    rows = []
    with ProcessPoolExecutor(args.workers, initializer=stress.init_worker, initargs=(plant.runtime,)) as pool:
        bank = stress.NativeBank(pool, args.cache)
        quiet, noise, shapes = reader.training_bank(plant, bank)
        for name in ("nominal_electrical", "nominal_mechanical_demand", "inertia_quiet"):
            print(name, flush=True)
            path = args.inputs / (name+".npy")
            row = next(r for r in manifest["records"] if r["record"] == name)
            if base.sha(path) != row["sha256"]:
                raise ValueError("historical input digest differs")
            measured = np.load(path, allow_pickle=False)
            hs, anchors = reader.propose(plant, bank, measured, quiet, noise, shapes)
            new = reader.evaluate(plant, bank, measured, noise, hs, anchors)
            old = stress.json_read(previous / "campaign_20261209/results" / (name+".json"))
            entry = dict(record=name, previous_failure=old.get("failure"), previous_anchors=old.get("anchors"),
                         previous_predictions={m:old[m] for m in stress.METHODS}, new=new)
            if name == "nominal_electrical":
                # Only fault time changes within each matched comparison.
                h1 = base.Event(150, 1, "BUS32")
                h2 = base.Event(151, 1, "BUS32")
                line = base.Event(389, 2, "LINE16-17")
                ablation = [(), (h1,), (h2,), (line,), (h1, line), (h2, line)]
                entry["one_report_counterfactual"] = reader.evaluate(
                    plant, bank, measured, noise, ablation, [])["histories"]
            if name == "nominal_mechanical_demand":
                audit = row["native"]["load_alter_actions"]
                entry["native_load_actions"] = audit
            rows.append(entry)
    stress.json_write(args.output, dict(historical_freeze=base.sha(freeze), development=rows))


if __name__ == "__main__":
    main()
