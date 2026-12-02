# Data for the seven-class study

[andes-development-parents.zip](andes-development-parents.zip) contains 44 simulated IEEE-39 trajectories from the ANDES development campaigns. They include single disturbances, successive events and quiet operation. Preparation assigns 22 physical parents to fitting and 22 to calibration. Overlaying instrument loss or bias produces 62 fitting views and 70 calibration views. Every observation derived from a parent stays in its assigned split.

Run `python cli/andes7.py prepare` after [installing the runtime](../docs/reproducibility_runtime.md). Preparation checks the input archive's SHA-256 and writes the PMU arrays, event schedules, parent IDs and provenance under the run directory's `development/` folder. [Preparation code](prepare_development.py)

The prospective evaluation uses a separate random draw, with 555 records across 30 operating blocks. Each record contains 720 reports from eight PMUs at 30 Hz. Its measurement array, event ledger and cryptographic seal are produced by `python cli/andes7.py generate` after the readers are frozen. The development and test traces are simulated. RAW0001 is a separate competition record. [Study design](../reproducibility/andes7_protocol.json)

The [released blind panel](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/releases/download/andes7-results-v1/andes7-blind-pmu.zip) contains `pmu.npy` (record, report, PMU, channel), `design.json`, `data_seal.json` and `draw.json`. The archive is 50,294,889 bytes with SHA-256 `cf24212bb5157856af7d3a0797cac8a13d9bc91940eb3bcff851243073f91d07`. The [prediction archive](../reproducibility/andes7/clocked-alarms.zip) provides the declarations aligned to those records.
