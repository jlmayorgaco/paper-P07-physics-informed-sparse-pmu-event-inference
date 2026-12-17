# One independent test of the time assigned to the pulse

The [initial joint study](../joint_motion/) failed the zero-extra criterion with a correctly located late call. We kept that result and froze [one follow-up](protocol.json) in [2732f2b](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/commit/2732f2b) before drawing its new seed. [ec62745](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/commit/ec62745) records the seed and initial results.

## Result

![Peak scores and time errors in each paired block](tiempos.png)

The [records](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/commit/0f8c0e6) and [predictions](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/commit/ddbad31) were published before grading. **The replication failed the zero-extra criterion.** All three methods matched 168/168 times and classes, located 163/168 completely (97.02% joint F1) and issued no extra calls in the main panel. Four errors located generator 36 at 35, one located generator 30 at 37. The seven classes had 12/12 fault, 36/36 opening, 56/60 torque, 12/12 load, 12/12 PMU loss, 23/24 mixed and 12/12 bias complete diagnoses.

| Reader on the separate challenge | Line operations | Post-reclosure pulse at 39 | Unmatched | Pulses on switch alone |
|---|---:|---:|---:|---:|
| Stable prefix | 72/72 | 0/36 | 0 | 0/36 |
| Original joint fit | 72/72 | 33/36 | 2 | 0/36 |
| Duration averaging | 72/72 | 30/36 | 1 | 0/36 |

On lines 7–8 and 21–22, respectively, the original joint rule scored 18/18 and 15/18. Averaging scored 16/18 and 14/18. The [post-score diagnostics](diagnostics.csv) show that the new support check suppressed four calls. One was 19 reports late and three would have been correct. In block 19, both rules selected generator 39. The true onset was report 495 and the original call was at 505. The estimated duration of 32 reports instead of 41 put the return just one report late. Averaging shifted the call to 504, still nine reports late. Block 15 failed the original score threshold. The reclosure anchor was within one report on every pulse record. The correct machine led the fit on all 36 pulse records, including the misses. It also led four times on controls without a pulse. All 36 switch-only scores were below 10.5. These exploratory results cannot justify lowering that cutoff or widening the tolerance on this draw.

## Estimator and criterion

For each added pulse the [time correction](../../models/duration_average.py) holds the generator fixed. It weights every onset and duration at this generator by exp((score / maximum at this generator − 1) / 0.04). It sums over durations and rounds the weighted mean onset. A call survives if at least 65% of the weight is within eight reports of the estimate and it moves by at most eight reports from the initial joint time. A surviving call must remain over 36 reports from the other calls. The model adds no further alarms or sites and preserves every declaration of the stable-prefix reader. It uses the same eight streams, switching moment and physical responses as the [initial joint study](../joint_motion/README.md). This correction is a decision rule without a posterior calibration guarantee.

The [main panel](joint.zip) has 12 new blocks with 156 records and 168 events covering all seven classes. The [challenge](challenge.zip) has 36 pairs of a switch alone and a switch followed by a generator 39 pulse under the same operating conditions and measurement noise. Both lines have appeared before. Twelve switch-only controls are shared with the main panel. The two panels use 168 new simulations in total. Counts are separate. One-to-one matching still uses eight reports, or 0.267 s. An exact decision also requires the class and every asset. A late alarm beyond tolerance is an extra call and a miss.

To pass, duration averaging had to yield zero extras on both panels, at least 30/36 exact post-reclosure pulses, more such successes than the stable-prefix reader, and at least as many complete main-panel diagnoses as that reader. The evaluation also reports the unmodified joint reader on these same records. No further draw or threshold search was allowed.

## Replay

The [standalone reader](../../cli/timing_read.py) accepts a (720, 8, 5) NumPy array, blocks ANDES imports and uses only the PMU measurements. Without a filename it replays both archives and verifies the unmodified joint comparator separately. The experiment commands also check the frozen source list. The initial generation used `python -m simulators.timing_shift 8` and the archived run cannot be overwritten.

    python -m cli.timing_read path/to/record.npy --controls
    python -m cli.timing_read
    python -m cli.timing_shift replay
    python -m cli.timing_shift grade
    python -m cli.timing_audit
    python -m cli.timing_diagnostics
    python -m cli.timing_figure
    python -m pytest -q tests/test_duration_average.py

[Sealed data hashes](seal.json) · [Decisions](calls.json) · [Scores](results.json) · [Audit](audit.json) · [Event ledger](events.csv)
