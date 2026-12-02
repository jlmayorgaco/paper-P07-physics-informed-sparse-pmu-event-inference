"""Verify and promote sealed simulation stages after an interrupted Windows rename."""
import argparse
import json
from pathlib import Path
import sys
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from reproducibility import bootstrap
from simulators import blind_panel


def recover(run, runtime):
    bootstrap.activate(runtime)
    from bayes_v2 import plants

    draw = json.loads((run / "draw.json").read_bytes())
    frozen = json.loads((run / "freeze.json").read_bytes())
    if draw["closure_sha256"] != frozen["closure_sha256"]:
        raise ValueError("Draw does not belong to this freeze")
    read_array = np.load

    def load_in_memory(*args, **kwargs):
        kwargs["mmap_mode"] = None
        return read_array(*args, **kwargs)

    # Windows cannot move a directory containing an open mapped file.
    # Preserve the frozen verifier and its checks, changing only how it reads
    # its two temporary arrays. This process does not construct any reader.
    with patch.object(np, "load", load_in_memory):
        blind_panel._recover_interrupted_staging(
            plants, run / "blind", draw["seed"], frozen["closure_sha256"], blocks=30
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--runtime", type=Path, default=bootstrap.DEFAULT_RUNTIME)
    args = parser.parse_args()
    recover(args.run.resolve(), args.runtime.resolve())
