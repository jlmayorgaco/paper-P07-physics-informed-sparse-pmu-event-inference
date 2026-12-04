# Reproducible seven-class runtime

The frozen runtime is distributed as the immutable GitHub asset
`andes7-runtime.zip`, pinned by SHA-256 in `reproducibility/bootstrap.py`.
It contains the frozen v3 candidate, the two historical readers required by
its dependencies, the response banks, the ANDES B01 terminal mapping and
stochastic model, and the held-site manifest used by `draw_andes_block`.
The prospective comparison loads its refitted ExtraTrees and adapted CNN-F
from the separate [model directory](../models/README.md). Measurement arrays
for the evaluation are generated after the freeze.

## Install and activate

```powershell
python -m pip install -r reproducibility/requirements.txt
python reproducibility/bootstrap.py verify
python reproducibility/bootstrap.py install
```

The verified files are materialized beneath the ignored local directory
`output/reproducibility/runtime/`. The installer refuses to overwrite a
different existing runtime file. An offline copy can be installed with
`python reproducibility/bootstrap.py install --archive PATH_TO_ANDES7_RUNTIME_ZIP`.

For a Python launcher, activate the package before importing project modules:

```python
from reproducibility.bootstrap import activate
runtime = activate()  # optionally pass a custom runtime path

from bayes_v3.model import build as build_v3
from bayes_v2 import plants
```

Activation adds the runtime's `src/` to `sys.path` and exports
`P07_RUNTIME_ROOT` and `P07_CALIBRATION_DIR`. The runtime's copy of
`andes_paired_torque_dec01.py` uses this calibration directory by default;
the adaptation changes only the old absolute NAS path. Child processes inherit
the environment, so the same launcher setup works with multiprocessing.

`draw_andes_block` obtains its held-site set from the included sealed
`src/experiments/graph_intervention/results/freeze.json`; the matching seal is
included beside it. The ANDES IEEE-39 case is supplied by the pinned ANDES
2.0.0 package. The article's score tables remain reported evidence; rerunning
the frozen reader is distinct from regenerating the sealed blind cohort.

## Package provenance

The 391 MiB runtime archive was curated from the frozen release ZIP with SHA-256
`4026a0596cf80f7fd03d09b737712c1e817cece68353887617de8d40794cc15e`. Its
internal manifest hashes every extracted file. The reader model files include
the 29.5 MB ExtraTrees bundle and 11.1 MB physical-reader bundle, the native
Bayes banks, and the frozen predecessor posterior bank required to instantiate
the v3 reader. That predecessor bank occupies about 363 MiB uncompressed.
Small IEEE-39 operating and topology files, along with B01 measurement
calibration files, support its historical simulator imports. The legacy NAS
defaults are replaced by paths inside the runtime bundle. No blind PMU input
arrays or competition RAW0001 records are included.

## Clean extraction smoke replay

The package was extracted into a new, empty runtime directory and activated
without a NAS path. All three frozen builders (`bayes_v3.model`,
`fast7_model`, `seven_trees`) instantiated. `draw_andes_block` read the sealed
17-site held manifest and produced a block with 4 faults, 4 line events, 4
generator events, and 2 load events. The generator used ANDES 2.0.0 and the
pinned IEEE-39 case SHA-256
`9c2048dc94201ee48ffe816de65d53831fa1f4b0e7fdf32f24c50f1017edcfe5`.

A BUS35 generator pulse was simulated at report 80 for 54 reports. The
deterministic 720×8×5 float32 output has SHA-256
`746e639836cbd82fbb285b07a508c6f91cfcee384ca481fedcec3a08a5bc07ea`. On its
first 140 reports, the v3 reader returned BUS35/class 3 (onset 80, published
139); v1 returned BUS36/class 3 (onset 81, published 99); and the ExtraTrees
reader returned BUS36/class 3 (published 117). On a constant synthetic quiet
trace v3 and v1 were silent; ExtraTrees made one PMU6 integrity declaration,
so that synthetic quiet check is only an import/execute smoke check, not a
reported performance result.

## Exact source of the primary learned controls

The released weight manifest pins `models/andes_controls.py` to SHA-256
`57a71396bba3a3e69cb8874504815922fa91caa052d8e860af872a332268b3c4`.
The current development adapter includes subsequent return-type and CNN torque-source routing repairs;
it is a different source version. The exact earlier bytes are retained in
`reproducibility/andes7/andes_controls_frozen.py.txt`, recovered from commit
`ee10027`, with a separate `frozen_control_source.json` receipt. The `.txt`
extension keeps this archival copy outside normal module discovery. Python
can load it explicitly with `importlib.machinery.SourceFileLoader` when a
new replay of that version is intended. It is not the expanded control used
by `cli/native_development.py`.

Recounting `clocked-alarms.zip` uses its original predictions and does not
need either adapter to be rerun. A new prediction run must record the exact
adapter, weights and scheduler; it cannot inherit an old result because the
method has the same name. None of the recovery or new calibration runs
changes the released primary ledgers.

For the full primary reconstruction, all 15 project-source hashes in the
published freeze match commit `ee10027`. The standalone `git archive`
instructions in [the study guide](andes7_study.md#recreate-the-published-draw)
preserve that source without reverting the current `main` or creating a branch.
