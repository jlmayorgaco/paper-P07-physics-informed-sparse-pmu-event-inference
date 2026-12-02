"""Resume the frozen study while collecting completed ANDES system objects."""
import gc
import concurrent.futures
import multiprocessing
import time
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import torque_recovery as trial
from reproducibility import bootstrap
from simulators import blind_panel

ORIGINAL_WORKER = blind_panel._task_worker
ORIGINAL_POOL = concurrent.futures.ProcessPoolExecutor


class BoundedSolverPool:
    """Keep one queued solve per worker, with a fresh child for every solve."""

    def __init__(self, max_workers):
        self.workers = min(max_workers, 2)

    def map(self, function, tasks, chunksize=1):
        tasks = list(tasks)
        results = [None] * len(tasks)

        def lane(number):
            with ORIGINAL_POOL(max_workers=1, max_tasks_per_child=1,
                               mp_context=multiprocessing.get_context("spawn")) as pool:
                for index in range(number, len(tasks), self.workers):
                    results[index] = pool.submit(function, tasks[index]).result()

        with concurrent.futures.ThreadPoolExecutor(max_workers=self.workers) as lanes:
            list(lanes.map(lane, range(self.workers)))
        return iter(results)

    def shutdown(self, wait=True):
        # map has already joined every short-lived process pool.
        pass


def collected_solver(task):
    try:
        return ORIGINAL_WORKER(task)
    finally:
        gc.collect()


def wait_for_census():
    import psutil

    quiet_since = None
    while True:
        active = []
        for process in psutil.process_iter(["pid", "name", "cmdline"]):
            try:
                if "python" not in (process.info["name"] or "").lower():
                    continue
                if any(Path(arg).name == "e4_census.py" for arg in process.info["cmdline"] or []):
                    active.append(process.pid)
            except (psutil.AccessDenied, psutil.NoSuchProcess):
                continue
        if not active:
            if quiet_since is None:
                quiet_since = time.monotonic()
            if time.monotonic() - quiet_since >= 60:
                return
        else:
            quiet_since = None
        print(f"Waiting for the other calculation before timing readers: {active}", flush=True)
        time.sleep(30)


if __name__ == "__main__":
    runtime = bootstrap.activate()
    run = trial.RUN
    blind_panel._task_worker = collected_solver
    concurrent.futures.ProcessPoolExecutor = BoundedSolverPool
    trial.generate(runtime, run)
    concurrent.futures.ProcessPoolExecutor = ORIGINAL_POOL
    wait_for_census()
    for method in trial.METHODS:
        trial.replay(runtime, run, method)
    import json
    print(json.dumps(trial.score(runtime, run), indent=2), flush=True)
