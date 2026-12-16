# Separating covariance choice for detection and location

The [registered protocol](protocol.json) and [reader](../../models/split_recovery.py) were published in [f4bcfb0](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/commit/f4bcfb0) before the fresh [random draw](draw.json). The previous [prefix study](../prefix_shift/) motivated the choice of AF. Its 94.22% and 90.91% are historical figures. The current comparisons evaluate all four combinations on the same new observations.

[Open the interactive comparison locally in Spanish](comparison.html) · [Seven classes by reader](classes.csv) · [Event ledger](events.csv) · [Full results](results.json) · [Independent audit](audit.json)

## Results on the new draw

We published the [observations and hashes](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/commit/b873498) and then [all predictions](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/commit/2c6f9bc) before grading. Both the independent PMU-only reader and the full replay reproduced the archived calls across all 468 records.

| Detection | Location | Matched | Class correct | Complete | Extra | Joint F1 |
|---|---|---:|---:|---:|---:|---:|
| Adaptive | Fixed | 490 | 488 | 480 | 0 | 96.58% |
| Fixed | Fixed | 488 | 480 | 473 | 0 | 95.36% |
| Adaptive | Adaptive | 490 | 488 | 462 | 0 | 92.96% |
| Fixed | Adaptive | 488 | 480 | 455 | 0 | 91.73% |

The prespecified adaptive detector with fixed location (AF) diagnosed 480/504 events completely (95.24%). Both primary contrasts passed. With the same adaptive detector, fixed location corrected 18 interchanges between buses 35 and 36 in ten blocks, reducing the count from 25 to seven. Joint F1 rose by 3.62 points (adjusted interval 1.41 to 6.23). With the same fixed location rule, adaptive detection recovered five mixed events and two torque pulses at bus 34 in six blocks. Joint F1 rose by 1.22 points (0.21 to 2.53). Neither change lost a previously complete diagnosis.

AF missed 14 events, including all six pulses at bus 39. Two time matches had the wrong class and eight more had the wrong site. All four rules issued zero unmatched calls. Assuming independent blocks, the one-sided 95% upper bound on the mean probability of at least one unmatched call per comparable 13-record block is 7.98%. These short simulations do not establish an hourly field rate.

## What changes at each stage

The first letter controls pulse detection and the search for an opposite transition at the same generator. The second letter controls generator ranking after a torque or mixed event is accepted.

| Rule | Covariance for detection | Covariance for location | Role |
|---|---|---|---|
| AF | Selected from the prefix | Fixed recovery | Proposed before sampling |
| AA | Selected from the prefix | Selected from the prefix | Previous adaptive method |
| FF | Fixed recovery | Fixed recovery | Previous always-active method |
| FA | Fixed recovery | Selected from the prefix | Reverse combination |

Every rule predicts recovery using the preceding 11 current-angle increments and tests the next 14 reports. A uses the nominal covariance for a scaled prefix RMS below 0.6 and the previously learned recovery covariance otherwise. F always uses the latter. A fixed covariance still produces a different predicted waveform for each prefix. The detection threshold is 5.5 for all four cells. Neither thresholds nor weights were trained on the new draw.

The network model supplies signatures for the ten candidate generators. Location evaluates a common positive amplitude for onset and removal using the selected covariance restricted to available channels. It cannot delete or add calls, move an onset, change a class, or replace a PMU in a mixed call. Thus AF and AA have identical unmatched calls, as do FF and FA. Only the estimated generator can change within each pair. The code and independent tally both check this restriction.

For fixed detector D, replacing A with F for location changes joint F1 by exactly $2(g_D-l_D)/(N+B_D)$, where $g_D$ and $l_D$ are newly correct and newly incorrect diagnoses, $B_D$ counts the calls and $N$ is the event count. The ratio credits each event once. A change in detection can also move a proposed time and therefore the windows available to the localizer.

## Sample, outcomes and uncertainty

The [ANDES draw](joint.zip) contains 36 independent operating blocks with 324 time-domain simulations. Within each block, nine trajectories and four derived measurement records share event schedules and noise where applicable. This gives 468 records with 504 events and 36 quiet records. The block design repeats the [combined plant changes](../plant_shift/README.md) under a new seed. Signed parameter changes of 10–20% affect inertia and controls. The ZIP fractions and operating demand also change. The IEEE 39-bus network, controller structures, eight PMU streams and terminal map stay fixed. The mechanical projection uses seven current angles. Two currents are remote terminal measurements. The study tests forensic diagnosis from 24 s simulated records.

The seven classes are bus fault, line opening, finite torque pulse, load change, missing PMU, concurrent torque and PMU loss, and magnitude bias. Time matching is one-to-one within eight reports. An unmatched call is an extra. A call with the wrong class or location can be matched in time and still count as an error. Joint F1 is twice the number of complete diagnoses divided by the sum of scheduled events and calls.

Both primary comparisons use 50,000 paired whole-block bootstrap draws with fixed fits and two-sided 97.5% percentile intervals (Bonferroni). Each requires zero unmatched AF calls and a strictly positive lower endpoint for AF minus the corresponding control. A win against both is required for an overall win. Other contrasts are descriptive. The GNN, multiscale GNN, Transformer, ExtraTrees and ExtraTrees+ reuse their frozen weights. Outputs with the suffix F reuse each classifier's proposals and change only the location weight. ExtraTrees+ had access to the 48 additional historical records used to estimate the recovery covariance. The older P07 comparator predates these additional data.

## Reproduction

The first command reads a single anonymous array of shape (720, 8, 5) using the same units as the previous study. Add the optional flag to include all four rules. Running without a file reproduces the archived outputs using only the PMU member of the test archive. This path needs neither the simulator nor the learned classifiers.

    python -m cli.split_read path/to/record.npy --all
    python -m cli.split_read

Full replay requires the historical environment and the trusted local classifier archives. The replay verifies hashes before deserializing the forests. Grading reads the archived calls. The audit verifies applied coefficients, restoration, masks, class counts and changes between rules. The event ledger contains scheduled labels, matched calls and misses for the four cells. Unmatched calls are listed separately in the audit.

    python -m cli.split_shift replay
    python -m cli.split_shift grade
    python -m cli.split_audit
    python -m cli.split_report
    python -m cli.split_explorer
    python -m pytest -q tests/test_split_recovery.py tests/test_split_evidence.py

The experiment code rejects a second draw over a sealed panel. The original generator command was python -m simulators.split_shift 12. The archive is the exact replay reference.
