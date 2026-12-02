"""Resume the frozen study while collecting completed ANDES system objects."""
import gc
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cli import torque_recovery as trial
from reproducibility import bootstrap
from simulators import blind_panel

ORIGINAL_WORKER = blind_panel._task_worker


def collected_solver(task):
    try:
        return ORIGINAL_WORKER(task)
    finally:
        gc.collect()


if __name__ == "__main__":
    runtime = bootstrap.activate()
    run = trial.RUN
    blind_panel._task_worker = collected_solver
    trial.generate(runtime, run)
    for method in trial.METHODS:
        trial.replay(runtime, run, method)
    import json
    print(json.dumps(trial.score(runtime, run), indent=2), flush=True)
