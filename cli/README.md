# Command line

Run `python cli/andes7.py --help` from the repository root. Use the same `--run-dir` and fitted weights for all stages of one study.

| Stage | Output |
|---|---|
| `setup` | Authenticated simulation dependencies and native response banks |
| `prepare` | ANDES development arrays and parent-disjoint fitting and calibration schedules |
| `train` | Refitted ExtraTrees and CNN-F models in the run directory's `refit/`; optional when using the published weights |
| `freeze` | Checksums of the models, runtime, protocol and development data |
| `generate` | A saved draw, simulated PMU measurements, event schedules and their checksums |
| `replay --method physics`, `trees` or `cnnf` | One prediction file per input stream and a seal for that reader |
| `score` | Event-level assignments, confusion matrices, point estimates and paired block intervals |
| `run` | Generation, all three timed replays, then scoring |

For a custom fit, pass `--weights PATH_TO_REFIT` from the freeze onward. The [study guide](../docs/andes7_study.md) contains full command sequences and hardware details.

`python cli/native_development.py --help` runs the native state/input successor on
TRAIN or CAL only. Its [guide](../docs/NATIVE_SEVEN_REPRODUCTION.md) specifies FIFO
delivery, the public parameter recipe and source/label seals. It cannot issue a
blind seed. Development scores remain separate from the released comparison.

`python cli/forensic_andes.py --help` runs the retrospective IEEE-39 reader
with eight PMU streams. The [method and pilot](../docs/forensic_andes.md)
describe the nonlinear simulation, the amplitude recursion and the
posterior pruning bound within the proposed history catalogue.

`python cli/forensic_topology.py --help` runs the frozen moving-state
campaign. The [state transport and campaign guide](../docs/forensic_topology.md)
describes line switching, fault clearance, and the comparison with fixed
native trajectories.

`python cli/forensic_stress.py --help` runs the frozen seven-class
retrospective check. The [campaign guide](../docs/forensic_stress.md)
records the paired noise and inertia arms and the manuscript table.

`python cli/forensic_onset.py --help` runs the successor at one-report timing
resolution. The [derivation and trial](../docs/forensic_onset.md) cover
affine-background proposals, the moving information state and the paired
fault and demand tests across the active PQ buses.
