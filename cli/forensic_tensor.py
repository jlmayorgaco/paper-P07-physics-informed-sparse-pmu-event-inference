"""Project a sealed P07 history bank onto posterior probabilities by bus pair and class."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import forensic_stress as stress
import numpy as np
from scipy.special import logsumexp


def bus_number(label, prefix):
    if not label.startswith(prefix):
        raise ValueError(f"expected {prefix} asset, got {label}")
    number = int(label[len(prefix):])
    if not 1 <= number <= 39:
        raise ValueError(f"invalid IEEE-39 bus {number}")
    return number


def coordinate(event):
    code, source = event["code"], event["source"]
    if code == 2:
        i, j = sorted((event["a"], event["b"]))
        if not 1 <= i < j <= 39:
            raise ValueError("invalid line endpoints")
    else:
        i = j = bus_number(source, "PMU" if code in (5, 7) else "BUS")
    return i-1, j-1, code


def project(bank, start, stop, method="moving"):
    if not 0 <= start < stop <= stress.base.REPORTS:
        raise ValueError("window must be a nonempty half-open report interval")
    histories = bank["histories"]
    logs = np.array([r[method] for r in histories], dtype=float)
    if not logs.size or not np.isfinite(logs).all():
        raise ValueError("expected a finite exhaustive history ledger")
    logs -= logs.max()
    logs -= logsumexp(logs)
    keys, mixed, counts = [], [], []
    for row in histories:
        episodes = stress.compose(row["events"], bank["missing_streams"])
        events = [e for e in episodes if start <= e["onset"] < stop]
        keys.append({coordinate(e) for e in events})
        mixed.append({(bus_number(e["source"], "BUS")-1,
                       stress.base.PMUS.index(bus_number(e["pmu"], "PMU")))
                      for e in events if e["code"] == 6})
        counts.append(len(events))

    def mass(included):
        return min(0., float(logsumexp(logs[np.asarray(included, dtype=bool)])))

    logp = np.full((39, 39, 8), np.nan)
    candidates = set().union(*keys)
    for key in candidates:
        logp[key] = mass([key in events for events in keys])
    for i, j in {key[:2] for key in candidates}:
        logp[i, j, 0] = mass([all(k[:2] != (i, j) for k in events) for events in keys])
    joint = np.full((39, len(stress.base.PMUS)), np.nan)
    for pair in set().union(*mixed):
        joint[pair] = mass([pair in events for events in mixed])
    count_logp = np.array([mass([c == n for c in counts]) for n in range(max(counts)+1)])
    return dict(probability=np.exp(logp), log_probability=logp, mixed_probability=np.exp(joint),
                mixed_log_probability=joint, count_probability=np.exp(count_logp),
                count_log_probability=count_logp, bus_ids=np.arange(1, 40),
                pmu_ids=np.array(stress.base.PMUS), start_report=start, stop_report_exclusive=stop,
                method=method, report_hz=stress.base.RATE, class_labels=np.array([
                    "no local episode onset", "bus fault", "line opening", "torque pulse",
                    "demand change", "missing PMU", "torque with missing PMU", "PMU magnitude bias"]),
                scope="Full-record posterior over the exhaustive screened catalogue. "
                      "Window selects episode onsets. NaN means unrepresented cell/class. "
                      "Class 0 is local absence; count_probability[0] is global absence.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", help="record ID in the frozen forensic_onset campaign")
    parser.add_argument("output", type=Path)
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--stop", type=int, default=stress.base.REPORTS)
    parser.add_argument("--method", choices=("moving", "fixed"), default="moving")
    args = parser.parse_args()
    results = ROOT / "reproducibility/forensic_onset/campaign_20261209/results"
    seal = stress.json_read(results / "seal.json")
    entry = next((r for r in seal["predictions"] if r["record"] == args.record), None)
    if entry is None:
        parser.error("unknown record ID")
    path = results / (args.record+".json")
    if stress.base.sha(path) != entry["sha256"]:
        raise ValueError("prediction digest differs from the campaign seal")
    projected = project(stress.json_read(path), args.start, args.stop, args.method)
    with args.output.open("xb") as output:
        np.savez_compressed(output, **projected, record=args.record,
                            ledger_sha256=entry["sha256"], freeze_sha256=seal["freeze_sha256"])


if __name__ == "__main__":
    main()
