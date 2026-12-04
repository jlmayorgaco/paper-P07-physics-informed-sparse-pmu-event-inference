# Seven-class ANDES comparison

The primary question is whether a reader can detect and classify a grid or measurement disturbance and identify all affected assets within 1.5 seconds of its onset. A normal interval calls for silence. Exact diagnosis of a mixed episode requires both the generator bus and the lost PMU. [Prespecified protocol](../reproducibility/andes7_protocol.json)

## Measurements and development data

Each simulated record lasts 24 s and contains 720 reports from PMUs at buses 2, 5, 6, 10, 19, 22, 29 and 39. The five fields are log voltage magnitude, voltage angle in radians, terminal current magnitude in amperes, terminal current angle in degrees, and availability. The last current angle is omitted from the native physical catalogue fits. The input to each online reader contains only reports that have arrived.

The common development source consists of 18 nonreserved ANDES sequence trajectories, 24 fault or load trajectories, and two quiet parents. The two operating conditions within each source are split before creating views of missing or biased instruments. Each half contains 22 parent trajectories. Adding instrument views yields 62 records for fitting and 70 for calibration. Several views share the same underlying grid trajectory. These counts describe a small development set with limited operating-point diversity. [Development parents](../data/andes-development-parents.zip) · [Preparation code](../data/prepare_development.py)

## What the comparison measures

MET_BAYES_GRAFO uses the previously frozen plant-matched observer. The refitted forest estimates event class from ANDES development windows. The spectral CNN adapts Li and Wang's classifier of an event after a trigger. Its end-to-end arm uses a causal trigger, an instrument adapter and source ranking so that it can return the seven outputs required here. The native source catalogue gives both learned readers access to predicted responses at assets whose labels are absent from supervised fitting. The clock includes these adapters. The papers describing CNN-F and the present implementation therefore answer different questions. [Li and Wang](https://sites.ecse.rpi.edu/~wang/pub/TPWRS19_2.pdf) · [Learned readers](../models/andes_controls.py)

The paired shaft-input study compares an ANDES generator with and without an additional mechanical input while the same network recovers. It tests whether the model transmits that input to the instruments. Estimator accuracy is determined from the prospective seven-class cohort. The historical RAW0001 generation replay used an equivalent active/reactive injection, so it does not provide independent shaft-torque ground truth. [Paired study](../reproducibility/torque_validation/README.md)

## Running the study

Use Python 3.13 with the [pinned packages](../reproducibility/requirements.txt). Start with the following commands from the repository root.

```shell
python -m pip install -r reproducibility/requirements.txt
python cli/andes7.py setup
python cli/andes7.py prepare
python cli/andes7.py freeze
python cli/andes7.py generate
python cli/replay_bounded.py
```

`generate` obtains the evaluation seed and produces the test cohort. The bounded replay measures each reader against a live 30 Hz clock and scores after all three prediction sets are sealed. To perform the steps separately, use `generate`, `replay --method physics`, `replay --method trees`, `replay --method cnnf` and `score`. All stages use the same `--run-dir`. To refit the learned models in an independent run directory, execute `prepare` and then `train`. Pass the resulting `refit` directory as `--weights` to `freeze` and the remaining stages. Each worker uses one physical stream at a time on its assigned logical CPU. Replicating measured latency requires comparable hardware and CPU availability.

The input seal records the hashes of the PMU matrix and ground truth. Each prediction ledger identifies the input and the frozen implementation. The scoring code verifies all three ledgers before opening the event labels. Accuracy denominators include misses; unmatched reports enter macro-F1 and the extra-alarm count. A reader meets the target only if all four metrics reach 0.96 and the full panel has at most seven unmatched declarations.

On Windows, if generation stops with a directory rename error after writing a block seal, allow the original process to exit. Run `python reproducibility/resume_checkpoints.py output/andes7_comparison`, followed by `python cli/andes7.py generate` and `python cli/replay_bounded.py`. The recovery command reads the staging arrays into memory, verifies their checksums and the original seed, and resumes the same draw. Completed clocked records can also be resumed from their checksums. [Clean-checkout verification](andes7_replication_check.md)

### Recreate the published draw

Use the published source version for this exact reconstruction. The current
development adapter contains the later CNN source-routing repair and must
not be substituted into the old freeze. Commit `ee10027` was checked against
all 15 entries of `material.project_sha256`; all match. A standalone source
copy can be extracted without creating a branch or changing the working
repository:

```shell
git archive --format=zip --output=output/andes7_source_ee10027.zip ee10027
python -c "import zipfile; zipfile.ZipFile('output/andes7_source_ee10027.zip').extractall('output/reproduce_primary_ee10027')"
```

Run setup and the reconstruction commands below from that extracted
directory. This identifies the historical implementation; a new elapsed
replay is still a new timing measurement, not a claim of identical latency.

Start in a new run directory with the published software versions and weights. The commands below rebuild the development data, freeze the readers, and verify that the freeze is byte-identical to the public commitment. Then they install the recorded draw and generate the same simulated trajectories. A new elapsed-time replay can produce different delivery times on other hardware or under a different system load.

```shell
python cli/andes7.py prepare --run-dir output/replication
python cli/andes7.py freeze --run-dir output/replication
python -c "from pathlib import Path; r=Path('output/replication'); p=Path('reproducibility/andes7'); assert (r/'freeze.json').read_bytes()==(p/'freeze.json').read_bytes(); (r/'draw.json').open('xb').write((p/'draw.json').read_bytes())"
python cli/andes7.py generate --run-dir output/replication
python cli/replay_bounded.py --run-dir output/replication
```

### Worker lifetime in the measured comparison

Windows reported 648,252 KiB of free virtual memory after the first 102 observer trajectories. We stopped its workers, retained every complete prediction by checksum and resumed the same cohort with `python cli/replay_bounded.py --run-dir output/andes7_comparison`. This entry point calls the frozen replay function with the same PMU inputs, reader, logical CPU assignment and 30 Hz clock. It retires a worker after four complete trajectories, outside the measurement clock. ExtraTrees and the CNN-F pipeline used these bounded workers throughout. The [restart receipt](../reproducibility/andes7/replay_restart.json) lists the original 102 row checksums and the next record assigned to each CPU lane. Run `python reproducibility/restart_sensitivity.py` on the released ledgers to verify that the 102 rows were preserved and recount the observer treating every alarm on the four potentially interrupted streams as late.
