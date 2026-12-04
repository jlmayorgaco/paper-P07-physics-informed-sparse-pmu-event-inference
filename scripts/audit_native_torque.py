"""Source-locked torque/Jacobian audit at one native operating point.

No campaign data, event labels or random seeds are used. Finite differences
test the implementation against native ITM; they are not classification scores.
"""
from __future__ import annotations

import os
for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[key] = "1"

import argparse
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from models.native_state_model import NativeStateModel


def sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def errors(reference, observed):
    delta = observed-reference
    return dict(max_abs=float(np.max(np.abs(delta))),
                relative_frobenius=float(np.linalg.norm(delta)/np.linalg.norm(reference)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--load-scale", type=float, default=1.04)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError("preserving previous audit")
    source = ROOT/"models/native_state_model.py"
    source_sha = sha(source)
    started = perf_counter()
    model = NativeStateModel(load_scale=args.load_scale)
    lin = model.linearize()
    snap = model.snapshot()
    xindices = model._nonzero_x[model._free]
    dae = model.system.dae
    # State-fixed differentiation identifies the actual global residual map.
    model._torque[:] = 0.
    model._update_fg()
    g0 = dae.g.copy()
    support = []
    for j in range(10):
        model._torque[:] = 0.; model._torque[j] = .1
        model._update_fg()
        derivative = (dae.g-g0)/.1
        rows = np.flatnonzero(np.abs(derivative) > 1e-7)
        support.append(dict(generator=j+1, bus=int(model.system.GENROU.bus.v[j]),
                            global_row=int(model.system.GENROU.tm.a[j]),
                            internal_equation_index=int(model.system.GENROU.tm.ae[j]),
                            measured_rows=rows.tolist(), values=derivative[rows].tolist()))
    model.restore(snap)
    runs = []
    for epsilon in (1e-2, 1e-3, 1e-4):
        state_fd = np.empty_like(lin["Gamma"])
        output_fd = np.empty((32, 10))
        for j in range(10):
            states, observations = [], []
            for sign in (-1., 1.):
                model.restore(snap)
                torque = np.zeros(10); torque[j] = sign*epsilon
                model.set_torque(torque)
                model.advance(model.dt)
                states.append(dae.x[xindices].copy())
                observations.append(model.measurement())
            state_fd[:, j] = (states[1]-states[0])/(2*epsilon)
            output_fd[:, j] = (observations[1]-observations[0])/(2*epsilon)
        predicted_output = lin["H"]@lin["Gamma"]+lin["measurement_input_sensitivity"]
        runs.append(dict(epsilon=epsilon, state=errors(lin["Gamma"], state_fd),
                         pmu=errors(predicted_output, output_fd),
                         state_fd=state_fd.tolist(), pmu_fd=output_fd.tolist()))
    model.restore(snap)
    result = dict(status="complete", local_numeric_audit_only=True,
                  load_scale=args.load_scale, report_interval_seconds=model.dt,
                  native_source_sha256=source_sha, script_sha256=sha(__file__),
                  native_source_unchanged=(source_sha == sha(source)),
                  geometry=dict(state=len(xindices), measurement=32, inputs=10),
                  condition=lin["constraint_audit"], residual_input_support=support,
                  observation_direct_input_norm=float(np.linalg.norm(lin["measurement_input_sensitivity"])),
                  runs=runs, elapsed_seconds=perf_counter()-started,
                  caveat="Equilibrium tangent at one OP; not transient/plant-transfer or event validation.")
    model.close()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False)+"\n")
    print(json.dumps({k: v for k, v in result.items() if k != "runs"}))
    print(json.dumps([dict(epsilon=r["epsilon"], state=r["state"], pmu=r["pmu"]) for r in runs]))
    if not result["native_source_unchanged"]:
        raise RuntimeError("source changed during audit")


if __name__ == "__main__":
    main()
