# Replication after a missed-pulse diagnosis

The [first trial](../transfer_36/README.md) led to a specific hypothesis. Motion unrelated to a candidate can have a large projection onto its signature and force calibration to use a high threshold. Losing a PMU can then suppress every valid pulse. The [second protocol](protocol.json) was frozen at 8847e1d before a [fresh random draw](draw.json). Training and threshold calibration still contain no events at generator 36. The plant includes its known parameters. This is a replication under the same simulated plant and noise model.

## Independent outcome

The [data](test.zip) were published at 88b69b0. The [predictions](calls.json) were published at 3e1f94c before scoring. The [results](results.json) include per-class counts, confusion, block sums, paired intervals and both deletion views. Both archived studies were replayed from their PMUs and fitted weights. All decisions agreed.

| Reader | Time matched | Correct family | Exact / 336 | Extra | Joint F1 | BUS36 / 72 |
|---|---:|---:|---:|---:|---:|---:|
| Residual scaling | 331 | 330 | 324 | 0 | .9715 | 72 |
| Common amplitude | 324 | 309 | 304 | 0 | .9212 | 65 |
| Fixed equilibrium | 324 | 313 | 302 | 0 | .9152 | 67 |
| Graph interpolation | 311 | 306 | 235 | 13 | .7121 | 0 |
| ExtraTrees | 303 | 302 | 300 | 0 | .9390 | 58 |
| GNN | 293 | 293 | 291 | 8 | .9137 | 59 |
| Multiscale GNN | 309 | 309 | 304 | 7 | .9325 | 66 |
| Transformer | 294 | 294 | 292 | 0 | .9270 | 62 |
| Joint graph with shared location | 296 | 296 | 293 | 8 | .9156 | 64 |
| Joint graph with own location | 296 | 296 | 129 | 8 | .4031 | 0 |

The prespecified comparison passed for the full panel. Joint F1 equals twice the number of exact diagnoses divided by the sum of calls and scheduled events. The narrowest lead was 3.25 points over ExtraTrees, with a pointwise 95% interval of 1.14 to 5.55 points. Resampling used the same 24 whole blocks for every reader over 12,000 replicates. Inference is conditional on one fit per architecture.

The reader named BUS36 on 77 occasions. Five of them actually came from BUS35, including four after LINE21–22 reclosed. All four scheduled pulses at BUS39 were missed. Counts were 24/24 for faults, 72/72 for openings, 112/120 for pure torque pulses, 22/24 for loads, 24/24 for losses, 46/48 for mixed events and 24/24 for bias. Zero extra calls means all calls matched a scheduled onset within eight reports. Six were at a wrong asset and one had a wrong class.

Removing PMU22 from the original physical and quiet records left 64/96 exact diagnoses for the BUS35/BUS36 pair versus 0/96 for the earlier common-amplitude reader. There were nine unmatched calls across the physical and quiet records. Removing PMU29 left 92/96 versus 85/96, with zero extras for both. These are secondary paired views. They do not add independent blocks.

## What changed

Given a whitened window x and a unit whitened physical direction u, the signed matched score is z = uᵀx. Divide it by the larger of one and the residual RMS after fitting the direction, using n − 1 residual coordinates. Use this signed score at both ends, require both ends to support one generator, then apply the single threshold selected on the original calibration set. The direction for proposing pulses comes from the nominal equilibrium. Ranking after a proposal uses the estimated operating point and fits a common amplitude to the two physical windows. The learned proposal rules share this last ranking except for the separate direct head. Classifiers and their thresholds were not retrained on either test draw.

The scaling suppresses windows with large unexplained energy. It cannot increase any single projection. Compared with the original common-amplitude method, both the proposal direction and the calibration threshold change. Compared with fixed equilibrium, the location stage also changes. Treat these as comparisons between complete readers. A matched window with unknown variance is well studied. See [Scharf and Friedlander](https://doi.org/10.1109/78.301849). The empirical floor, paired search and calibration here make a reference Student distribution inappropriate.

## Replay

Use the root of a checkout with the [first trial](../transfer_36/) and [original bank](../boundary_20261216/test.zip) present. The first command regrades the decisions and independently recounts every block. The second replays the scaled method from observations, without the simulator, neural networks or serialized forest in its inference path.

    python -m cli.student_report
    python -m cli.student_replay
    python -m pytest -q tests/test_paired_boundaries.py tests/test_transfer_36.py tests/test_transfer_scale.py

To replay all ten rules, run the following only if the archived joblib model comes from a trusted source. The replay verifies it against the original pre-draw hash.

    python -m cli.student_replay --trusted-controls

For one observation in NPY format run the following command.

    python -m cli.transfer_read record.npy

Each record contains 720 reports at 30 Hz and the eight PMUs ordered 2, 5, 6, 10, 19, 22, 29, 39. The five channels are log voltage magnitude ratio, voltage phase deviation in radians, calibrated branch-current magnitude in amperes, branch-current phase deviation in degrees and binary availability. This mapping includes remote current terminals. The first 45 reports are assumed quiet. Predictions use zero-based report indices. A mechanical intervention is finite and positive. A mixed diagnosis must identify both the generator and a missing PMU. A permanently absent PMU provides no outage onset. Neither the local joint graph comparator nor the multiscale GNN is the published PI-MSA.

The [historical replay](raw.json) uses the earlier conversion and scoring interiors. Four of twelve labels were correct and six calls were unmatched. The four correct labels were stream losses. RAW0001 includes sustained changes unlike the short interventions in this test. The original source files are needed to rerun that historical replay with python -m cli.student_raw.
