# Detecting a weak generator pulse from its full trajectory

The [registered experiment](protocol.json) and [reader](../../models/trajectory_rescue.py) were [published before sampling](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/commit/44d0f77). The [seed](draw.json) was committed in [9333a43](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/commit/9333a43). The previous AF and prefix panels were examined during development. They are excluded from the new test.

## Independent results

The [observation seal](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/commit/3fc51c2) and [predictions](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/commit/8ec4aab) preceded grading. The PMU-only replay reproduced the three arms and standalone decisions across 468 main and 108 challenge records.

| Rule | Time matched | Right class | Complete | Joint F1 | Extras |
|---|---:|---:|---:|---:|---:|
| AF | 485 | 481 | 473 | 95.65% | 0 |
| AF plus full trajectory | 491 | 491 | 483 | 97.09% | 0 |
| AF plus trajectory with seven angles | 491 | 491 | 483 | 97.09% | 0 |

On the seven-class panel the gain was 1.43 percentage points (paired 95% interval 0.61 to 2.42, computed before rounding). The trajectory test retained all 473 complete diagnoses, recovered six missed generator 39 pulses and identified generator 35 in four previously incomplete PMU 22 losses. The remaining errors were ten missed pulses after reclosure at buses 35 and 36, three missed load changes and eight incorrect generator locations. Zero extra calls in 36 blocks cannot establish a zero field alarm rate. With independent comparable blocks the one-sided 95% upper bound for at least one unmatched call per block is 7.98%.

![Paired outcomes at bus 39 by block](bloques39.png)

In the separate challenge both trajectory rules diagnosed 36/36 isolated pulses and 36/36 pulses coincident with PMU 39 loss. They diagnosed 1/36 pulses after reclosure. AF diagnosed zero in each group. The **additional phase had no observed benefit for exact diagnosis** in these draws. Other signals from PMU 39 remain available to both variants when that device reports.

The [post-grading comparison against matched controls](mechanism.csv) checks the seven current-angle innovations at the scheduled start. All 72 paired prefixes agreed exactly. Relative change in the pulse-minus-control signal from subtracting the common prefix forecast was below 2e-15. This checks the mean subtraction alone. After reclosure only one of 36 blocks offered a stable candidate within the eight-report tolerance. Relaxing stability without modeling the remaining motion could admit oscillations. These companions and supplied times are unavailable to the reader.

[Per-class totals](classes.csv) · [Scheduled events and outcomes](events.csv) · [Independent checks and extras](audit.json) · [Full scores](results.json)

## Why did AF miss the six earlier pulses?

PMU 39 reports the current at the bus 39 end of branch 1–39. The AF reader used the other seven current angles to look for torque. A terminal PMU does not measure mechanical torque directly. In the six earlier cases the effective swing coefficient at bus 39 was 15.6 to 28.5 times the median of the other nine machines. The measured phase moved slowly even though its eventual displacement was large.

The [six-row diagnostic](historical39.csv) uses known times and quiet companions from the **previous** draw. All six prefixes matched their quiet counterparts exactly, including the availability flags. Their regime was nominal. Both boundaries passed the switching veto. Subtracting a common forecast leaves the pulse-minus-quiet difference unchanged at the scheduled onset. Whitening and residual scaling still affect individual scores.

| Quantity in the old reader | Range at the six known events |
|---|---:|
| Onset, unconditioned covariance | 2.53–3.57 |
| Onset, conditional covariance with forecast set to zero | 2.99–4.70 |
| Onset, conditional covariance and predicted mean | 2.70–4.78 |
| Removal, negative onset template | −1.27 to 0.04 |
| Removal, retaining state at the scheduled duration | 2.84–4.05 |
| Best time-matched pair score before the 5.5 cut | 1.21–1.65 |

The last row maximizes over all ten sites and admissible delays within eight reports of the onset. The state-aware removal calculation in the preceding row is diagnostic. AF used that response for location only after admission. A stronger end score alone still fell below 5.5.

![Current phase and removal scores at bus 39](diagnostico39.png)

## What the new reader uses

For each of five equilibria, the [export](../../cli/trajectory_export.py) verifies that the original discrete matrices and seven current-angle rows still match and saves one additional [output row](../trajectory_map/phase39.npy). It requires the nominal ANDES case during preparation. Inference consumes the fixed matrices and the current record. The standalone reader rejects simulator imports.

The trajectory rule retains AF's physical and bias declarations. It checks unclaimed windows for a pulse at any of the ten machines. Its weights, losses and gates were selected with the benefit of earlier observations. The amplitude solution is exact for a fixed linearized response and the specified weighted least squares model. The scan has no guarantee of globally optimal detection.

1. Estimate demand from the startup currents. Sum the step increments predicted by $H F^{k-1}\Gamma$ in degrees for a 0.1-unit step. For a pulse of $d$ reports use the difference between the cumulative step and its delayed copy. This retains motion at removal.
2. Scan candidate starts from report 45 to 630 (zero-based). Center unwrapped angles on 18 previous reports. Require at least five live angles over the prefix and the next 90 reports. Use the same mask for predictions. Eight scales bound prefix ranges and at least one angle must move by eight scales in the first 25 reports. Keep the switching veto. The scales are 0.005 degrees, except 0.020 at terminal 39.
3. Scale samples by the inverse angle scales and by $\exp(-k/48)$. For each generator and integer duration from 25 through 68, fit the scaled response $h$ to the scaled record $y$. The coefficient is $\alpha=\max(0,y^\top h)/(h^\top h)$. Use the smallest relative residual $\|y-\alpha h\|/\|y\|$ per start. Require at most 0.125 and an amplitude $0.1\alpha$ in [0.04, 0.20] pu.
4. In order of increasing error, accept only pulses at least 90 reports from a physical or bias call. A nearby loss within 12 reports becomes a mixed call with the observed instrument ID. The first-stage AF score cutoff is still 5.5.

The seven-angle control removes only the eighth phase from the additional scan. It retains PMU 39 magnitudes for the operating point and the original AF reader. A measurement loss also changes availability, and is evaluated separately. The study is retrospective. Even the earlier paired detector needs future data to check removal.

## Design and reproduction

We used the same combined perturbations to inertia, controller coefficients, equilibrium demand and ZIP load response as in the [crossed study](../split_shift/README.md). The [main panel](joint.zip) includes 324 new ANDES histories and 144 derived views. It has 36 independent operating blocks, 468 records, 504 scheduled events and 36 quiet records. The [challenge](challenge.zip) reuses six isolated bus 39 cases and adds 30 more, 36 reclosure histories and 36 loss views derived from the isolated cases. The 108 challenge records share blocks with the main panel. The panels must be scored separately.

A time match pairs an onset and a call one-to-one within eight reports. Complete diagnosis requires the correct class and all assets. An extra is an unmatched call. Joint F1 is twice the number of complete diagnoses divided by the number of truth events plus the number of calls. The 95% percentile interval uses 50,000 paired whole-block resamples with fixed fits. The protocol requires a positive lower endpoint against AF, more isolated bus 39 diagnoses than AF in the challenge and zero unmatched calls in both panels.

The single-record input is a (720, 8, 5) NPY array at 30 Hz. The last dimension holds relative log voltage magnitude, voltage-angle deviation in radians, current magnitude in amperes, current phase in degrees and availability. The PMU order is 2, 5, 6, 10, 19, 22, 29, 39. Use the terminal map in the paper. Two current channels are remote. Run the following from the repository root.

    python -m cli.trajectory_read path/to/record.npy --controls
    python -m cli.trajectory_read

The second command verifies all archived calls using only the PMU arrays. The full replay verifies archived dependencies including the packaged simulation runtime. The scoring and diagnostic commands use the truth after prediction. The two companion checks cannot supply data to the estimator.

    python -m cli.trajectory_shift replay
    python -m cli.trajectory_shift grade
    python -m cli.trajectory_audit
    python -m cli.trajectory_mechanism
    python -m cli.trajectory_summary
    python -m cli.trajectory_diagnose
    python -m cli.trajectory_figure
    python -m cli.trajectory_report
    python -m pytest -q tests/test_trajectory_rescue.py tests/test_trajectory_evidence.py

The original generator command was `python -m simulators.trajectory_shift 11`. The archive is the replay reference. The generator rejects a second draw after sealing.
