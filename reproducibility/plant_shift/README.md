# Do the frozen readers still work under plant mismatch?

The estimators, calibration and classifiers are the ones that preceded this study at dd4b96a. The [protocol](protocol.json) and execution code were committed at 0b323e3 before the new [draw](draw.json). The [earlier replication](../transfer_scale/) served as the starting point. No examples, templates or thresholds from this new panel enter the reader. The same eight PMUs at 2, 5, 6, 10, 19, 22, 29 and 39 supply the same channels as before. The method is retrospective.

The [observations and hashes](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/commit/40e7368) and [all predictions](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/commit/5be3f7d) were committed before scoring. The independent PMU-only reader reproduced all 936 decisions. Replaying all seven implementations also reproduced every archived output.

## Which comparisons held up?

The joint test **passed against both graph networks and failed against ExtraTrees**. Its full three-way requirement failed. Open [the Spanish interactive comparison](comparison.html) locally to switch conditions. [Class counts](by_class.csv) give the denominators for every reader.

| Method | Nominal joint F1 | Combined joint F1 | Complete / 336 | Unmatched | P07 minus method in points, adjusted interval |
|---|---:|---:|---:|---:|---:|
| P07 | 98.05% | 89.43% | 296 | 15 | — |
| ExtraTrees | 94.52% | 82.69% | 246 | 0 | 6.74 [4.47, 9.34] |
| GNN | 92.62% | 60.12% | 199 | 57 | 29.31 [22.00, 36.93] |
| Multiscale GNN | 93.50% | 68.22% | 219 | 37 | 21.20 [14.30, 28.39] |

The nominal reference here is the new matched draw. The earlier 97.15% used different schedules. The paired loss was 8.62 points (descriptive 95% interval 5.39 to 12.14). Of 326 nominal successes, 296 survived and 30 were lost, with no compensating gains. ExtraTrees missed all 24 faults and 15 of 72 openings under the combined change. Both methods used the same location rule. Neither the trained classifiers nor the selected examples represent all published implementations.

The scaled method matched 311 events in time and classified all 311 correctly. Fifteen locations were wrong. Fourteen assigned BUS36 to BUS35. At BUS36 the exact counts were 18/24 isolated, 11/24 after reclosure and 19/24 mixed. The 25 misses comprised 21 after line 21–22 reclosed and all four pulses at BUS39. All 15 unmatched calls reported a mechanical event, nine on records with line 21–22 and six on fault records. No quiet record had an alarm. These short quiet periods do not establish a field false-alarm rate.

### Why inspect recovery separately?

The [post-score substitution](attribution.json) uses the true pulse times and site. For each pulse in a switched record let $y_0,y_1$ be the whitened transition windows for the nominal and combined cases, with $l_0,l_1$ their paired line-only counterparts. Set $a=l_1-l_0$ and $d=(y_1-l_1)-(y_0-l_0)$. This gives $y_1=y_0+a+d$. The increment $d$ includes interactions. There is no orthogonality assumption or partition into independent fractions of energy.

| Line | Nominal | Change only recovery | Change only pulse increment | Combined |
|---|---:|---:|---:|---:|
| 21–22 | 20/24 | 2/24 | 20/24 | 3/24 |
| 7–8 | 24/24 | 24/24 | 24/24 | 24/24 |

Each row uses two pulses per block on 12 blocks. Values count paired threshold passes before scanning and site ranking. On 21–22 the median norm of the recovery shift was 2.81 times the nominal incremental pulse norm. The corresponding ratio on 7–8 was 0.05. This exploratory contrast uses an unavailable reference and does not improve the sealed predictions. The line-specific sensitivity suggests testing a recovery estimate based solely on the prefix of a new record. Isolated BUS36 errors require a separate test of source ranking.

## What is paired

| File | Change relative to the same nominal schedule | Blocks | ANDES trajectories | Scored records | Events |
|---|---|---:|---:|---:|---:|
| [Nominal](nominal.zip) | Known parameters and constant power | 24 | 216 | 312 | 336 |
| [Combined](joint.zip) | All three factors together | 24 | 216 | 312 | 336 |
| [Inertia](inertia.zip) | Inertia alone | 8 | 72 | 104 | 112 |
| [Control](control.zip) | Governor, excitation and stabilizer parameters together | 8 | 72 | 104 | 112 |
| [Load](load.zip) | Voltage-dependent load law alone | 8 | 72 | 104 | 112 |

A block contains a quiet trajectory, a fault, a line opening and reclosure, a load change, matched isolated pulses at 35 and 36, the corresponding pulses after reclosure, and a pulse at one of the six other generators excluded from fitting. Four derived records add a PMU loss, a magnitude bias and two mixed episodes. Every arm reuses that block's demand, schedule, noise seeds, PMU mask, locations, durations and amplitudes. The three isolated interventions use the *first eight* blocks of the main pair. There are only 24 independent operating blocks. The records are randomly reordered separately in each archive.

## Parameters the estimators cannot see

For each machine and each group multiply the nominal coefficients by 1 plus or minus an independent uniform magnitude in [0.10, 0.20]. Signs are equiprobable. The six groups are GENROU M, TGOV1N R, TGOV1N T1 and T3 together, IEEEX1 TA and TE together, IEEEX1 KA, and IEEEST KS. Impedance and current fractions of active and reactive demand are common across buses within a block. Draw Z in [0.20, 0.40] and I in [0.10, 0.20] independently. The remaining fraction is constant power. Initial P and Q are scaled together by the previous [0.94, 1.06] law in all arms.

The [ANDES 2.0 PQ equations](https://github.com/CURENT/andes/blob/v2.0.0/andes/models/static/pq.py) use separate coefficients for power, current and impedance. The generator changes and restores all six coefficients in the ZIP arms. A Ppf/Qpf-only change would have attenuated the imposed demand intervention at fixed voltage. The [generator](../../simulators/plant_shift.py) checks all scheduled values and restoration. The [independent audit](../../cli/plant_audit.py) compares each realized coefficient after per-unit conversion with its paired nominal value. The archived labels include the applied values and the integration step for each trajectory.

All readers use the original bank, thresholds and weights. The initial quiet-window estimate of the operating point still runs inside the original rule. It is calculated from each record alone. No plant metadata enters inference. The GNN, multiscale GNN, Transformer and ExtraTrees classifiers use the same physical location stage as the scaled reader. Their comparisons are conditional on this stage, the training seeds and this grid.

## Scoring and checks

The evaluator pairs each call with at most one scheduled onset within eight reports before looking at the class and all asset fields. Extra counts calls without an onset match. With E exact matches, N scheduled events and A calls, joint F1 is 2E/(N+A). Macro class F1 averages across the seven labels and ignores localization. The combined condition has three primary comparators. Each requires a strictly positive lower endpoint for the difference in joint F1 and no more unmatched calls. The percentile intervals use 50,000 paired resamples of the 24 whole blocks, with Bonferroni adjustment over those three comparisons. Other differences, including changes against nominal, are descriptive.

- [Scores and intervals](results.json) include class and asset errors, quiet alarms, per-class totals, generator counts and integer block tallies.
- [Verification](audit.json) counts correct diagnoses that were lost, retained or gained in each matched comparison.
- [Threshold geometry](../../docs/plant_gate.md) explains the separate [fixed-window diagnostic](gate.json). It uses labels after grading.
- [Recovery analysis](recovery.json) compares each pulse after a line operation with its line-only partner. It is an explanatory decomposition of the observations. No paired trajectory is provided to inference.

## Replay from a checkout

To reproduce P07 from just the arrays and locked coefficients run the first command. It does not load a classifier, the simulator, or the label member of a test archive. The second command rebuilds the table, scalar results and figure from the graded ledger. The third regenerates the interactive comparison. The reports also import the project analysis libraries.

    python -m cli.check_plant_replay
    python -m cli.plant_report
    python -m cli.plant_explorer

The full audit additionally checks the historical generator source files. In a fresh checkout the first command fetches the authenticated ANDES runtime if it is absent. Grading, counting and replay use no new trajectories. The last command loads a joblib forest and should only be run from trusted sources. It verifies the hashes against the earlier sealed controls.

    python -m reproducibility.bootstrap install
    python -m cli.plant_shift grade
    python -m cli.plant_audit audit
    python -m cli.plant_recovery
    python -m cli.plant_attribution
    python -m cli.plant_audit replay --trusted-controls

The archived [seal](seal.json) identifies the recorded arrays and labels, and [calls](calls.json) records every method's output before scoring. To regenerate simulations rather than regrade them requires a separate output location and the original runtime. Identical seeds are used for integration retries at 128, 256 or 512 Hz. The driver verifies completed checkpoints before reuse and refuses to replace a sealed campaign. Archived observations are the reference for exact replay.
