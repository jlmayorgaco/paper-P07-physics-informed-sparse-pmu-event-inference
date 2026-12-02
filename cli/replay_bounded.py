"""Run the frozen clock in short-lived workers on the original four CPU lanes."""
import argparse
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from itertools import batched
import json
import multiprocessing
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import andes7
from reproducibility import bootstrap


def lane(runtime, run, method, weights, cpu, records, identity):
    # All timing and model calls remain inside the original frozen replay.
    # Recycling happens only after a complete group has returned.
    ctx = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(max_workers=1, mp_context=ctx, max_tasks_per_child=1) as executor:
        for group in batched(records, 4):
            task = (runtime, run, method, cpu, group, identity, weights)
            executor.submit(andes7.replay_shard, task).result()


def replay(runtime, run, method, weights):
    common = andes7.panel_identity(run, andes7.closure(runtime, run, weights))
    identity = {**common, "method": method}
    folder = run / "predictions" / method
    cpus = andes7.load(andes7.PROTOCOL)["reader_logical_cpus"]
    missing = [[] for _ in cpus]
    for i in range(andes7.N_RECORDS):
        row = folder / f"{i:04}.json"
        if row.exists():
            andes7.check_row(andes7.load(row), identity, i)
        else:
            missing[i % len(cpus)].append(i)
    if any(missing):
        print(f"{method}: {sum(map(len, missing))} remaining records", flush=True)
        with ThreadPoolExecutor(max_workers=len(cpus)) as streams:
            jobs = [streams.submit(lane, runtime, run, method, weights, cpu, records, identity)
                    for cpu, records in zip(cpus, missing, strict=True) if records]
            for job in jobs:
                job.result()
    files = andes7.ledger_hashes(run, method, identity)
    andes7.save(folder / "seal.json", {"identity": identity, "files": files})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, default=bootstrap.DEFAULT_RUNTIME)
    parser.add_argument("--run-dir", type=Path, default=ROOT / "output/andes7_comparison")
    parser.add_argument("--weights", type=Path, default=andes7.WEIGHTS)
    args = parser.parse_args()
    runtime = bootstrap.activate(args.runtime)
    run, weights = args.run_dir.resolve(), args.weights.resolve()
    for reader in andes7.METHODS:
        replay(runtime, run, reader, weights)
    print(json.dumps(andes7.score(runtime, run, weights), indent=2), flush=True)
