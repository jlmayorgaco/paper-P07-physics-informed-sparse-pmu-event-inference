# Estimating recovery from a short PMU prefix

This test uses **new, simulated** 24 s records on the IEEE 39-bus case. It preserves the eight streams at 2, 5, 6, 10, 19, 22, 29 and 39, the original current-terminal map, the ten candidate generators, the class definitions and the measurement law. The mechanical model uses seven current angles. The eighth stream participates in other steps. The input has shape (720, 8, 5). Each row carries voltage magnitude, voltage angle, current magnitude, current angle and availability. The location fit still selects an operating point from the startup currents. No simulator or event label enters the estimator.

The [protocol](protocol.json), previous weights, extra forest, recovery moments, sampling law, decision rules and primary comparisons were frozen in [a91cf54](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/commit/a91cf54) before the [draw](draw.json). The prior [plant study](../plant_shift/) was inspected during development. Its result of 15 unmatched calls is historical. All paired differences here compare readers on this same new draw.

The [data seal](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/commit/5b1c139) and [prediction seal](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/commit/c92593a) preceded scoring. [Decisions](calls.json) for all twelve rules replayed identically. Another pass reproduced all 312 prefix outputs without loading the archive's labels, classifiers or ANDES. The first audit indexed the last PMU instead of the availability flag. After correcting that check, all 216 physical trajectories passed. The prediction and scoring code stayed frozen.

## Primary comparisons

| Reader | Onset matches | Correct class | Complete / 336 | Extra | Joint F1 | Prefix gain in points, adjusted interval |
|---|---:|---:|---:|---:|---:|---:|
| Prefix P07 | 324 | 323 | 300 | 0 | 90.91% | — |
| Previous P07 | 311 | 310 | 288 | 18 | 86.62% | 4.29 [1.53, 7.65] |
| ExtraTrees | 253 | 252 | 230 | 0 | 78.10% | 12.81 [7.93, 18.30] |
| ExtraTrees+ | 297 | 297 | 275 | 1 | 86.75% | 4.16 [1.55, 6.84] |
| GNN | 263 | 221 | 203 | 81 | 59.71% | 31.20 [22.79, 39.64] |
| Multiscale GNN | 266 | 236 | 215 | 30 | 68.04% | 22.87 [15.61, 30.57] |

The [full scores](results.json) use joint F1 of twice the complete count divided by the sum of scheduled events and calls. All five primary comparisons passed. Each required a positive lower endpoint and no additional unmatched calls. Intervals use 50,000 paired resamples of whole operating blocks with fixed training, 99% for each primary contrast under a Bonferroni correction. The observed zero is specific to this draw.

The [class breakdown](classes.csv) includes every reader. The new estimator retained all 288 prior successes. The twelve additional successes all occurred after line 21–22 reclosed, where the count rose from 3/24 to 15/24. The old 18 unmatched calls occurred in ten fault records, seven records involving line 21–22 and one other pulse record. Twelve events still went unmatched in the new method. One time match had the wrong class. Of 23 location errors after a correct class, 22 interchanged BUS35 and BUS36. All four events at BUS39 went undetected.

### What the ablations establish

Raising the old cutoff alone left eight extras and reduced complete diagnoses to 285. The prefix reader with the former cutoff achieved 301 with no extras. With the new proposals but the previous location fit, 297 were exact. Under the always-active covariance, the predictor still used only the preceding measurements for recovery. It gave 310 exact diagnoses and zero unmatched calls, with six BUS35/BUS36 interchanges. It classified 43/48 mixed events correctly versus 47/48 for the primary method. The descriptive interval for its joint-F1 advantage over the primary method spans zero (−0.30 to 7.39 points). This secondary result warrants replication before selecting a model.

Median Euclidean forecast error over the next 14 reports decreased from 48.43 to 23.83 scaled units for line 21–22, and increased from 2.18 to 2.31 for line 7–8. Both lines contributed twelve distinct prefixes. The diagnostic uses a matched switch-only continuation after grading. A better forecast on one line cannot establish a general location advantage.

## What counts as a prefix

At candidate onset t the input to the forecast ends at report t−1. The [predictor](../../models/prefix_recovery.py) uses eleven wrapped current-angle increments from twelve reports. A channel interrupted within those twelve reports drops out of the predictor. The RMS threshold of 0.6 switches between two regularized second moments. Forecasting the next 14 increments is a linear least-squares prediction within the selected regime. There is no online weight update or correction from the withheld continuation. [Tests](../../tests/test_prefix_recovery.py) replace the suffix, including the mask and the candidate report, and check invariance of the forecast.

The detector scores the difference from the forecast using the conditional covariance. The same regime at onset is used to test the subsequent removal with a full signed window. Forensic support selection, vetoes, timing, the removal check and the common-amplitude location fit use later measurements. Only the recovery forecast is strictly one-sided. The complete detector cannot claim a 1.5 s response time.

## Prior information and controls

- [Fit](fit.json) uses 6,824 overlapping active windows from the first 16 blocks of the historical combined panel, 48 records containing switching alone, a fault or a load step. These windows estimate moments, with 0.1 times the old covariance plus a diagonal ridge of 0.0002. They are correlated observations. No torque at BUS36 enters this fit or threshold selection. This site was previously examined.
- The archived ExtraTrees and GNNs use their original training and fitted thresholds. ExtraTrees+ is a new 500-tree forest with the same 48 records appended to its original training set. It retains the former features, training procedure and cutoffs. All controls are local implementations. The extra forest accounts for additional exposure to perturbed trajectories. It does not retune its thresholds to this new distribution.
- The original P07 uses the historical 4.584827 mechanical threshold. The prefix method uses 5.5. The ablations replace only the cutoff in the old method, keep the old cutoff in the new method, always use the active covariance or retain the old location calculation. Another control applies the new location rule to frozen ExtraTrees proposals. The Transformer and these ablations are descriptive.
- The earlier [paired design](../plant_shift/README.md) specifies the machines, controllers, load law, noise, event strength and schedule. This test generates only the **combined** condition. It varies inertia, governor, exciter and stabilizer parameters per machine by signed 10–20% amounts, and changes the voltage dependence of loads. Every operating block has its own draw. The topology and controller structures stay fixed.
- There are 24 independent blocks with 216 physical or quiet trajectories and 96 measurement variants. The 312 records contain 336 scheduled events. There are 24 quiet records. A mixed event requires both locations. Matching first checks onset within eight reports, then class and all assets. An extra is a call left unmatched in time. An incorrect location can lose an exact match without adding an extra.

## Replay and audit

Use the single-record reader with a path to an NPY file, or omit the path to check every archived decision from the arrays alone. The reader verifies the frozen inputs and blocks simulator imports. Neither command requires the new forest or its training set.

    python -m cli.prefix_read path/to/record.npy
    python -m cli.prefix_read

The next commands assume the original project environment and the trusted model archives. The full replay deserializes the previous forest and ExtraTrees+ after verifying hashes. Grading and auditing read existing decisions. The [audit](audit.json) checks the applied parameter ratios, load restoration, variants, calls, and block and class totals. It also compares the recovery prediction at scheduled pulse times with a matched line-only continuation, after scoring. This diagnostic has one prefix per block. It is excluded from fitting and inference.

    python -m cli.prefix_shift replay
    python -m cli.prefix_shift grade
    python -m cli.prefix_audit
    python -m cli.prefix_report

The saved [moments](recovery.npz) and [additional forest](trees_plus.joblib) support replay without training. [Training](../../cli/prefix_fit.py) requires the historical development archives. The generator and freeze commands refuse to replace an existing study. Only a separate clean experiment directory may be used for regeneration. Use the archived [observations](joint.zip) as the reference for replay.
