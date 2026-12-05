# Distinguishing recovery from a second event

## Decision at the publication report

Both readers use the same frozen seven-class model and the same fault-clearance and line-reclosure response bank. A pair must exceed the existing threshold of 512 and lead its closest competing asset by at least two score units. If that pair and the original classifier qualify on the same report for the same electrical episode and family, the new reader takes the site from the pair. It applies the rule at every bus and line and preserves alarms already published.

The second change addresses alarms during recovery. When the inherited classifier proposes a new fault, line opening or PMU magnitude bias, the new reader compares its observed change with the reversal of the most recent eligible onset. Let x be the measured onset, y the new change and n a response from the proposed family and site. All vectors use the same available terminals, the same channel scaling and the inherited noise covariance. The three residual costs are

```text
R = min ||y + a x||²
N = min ||y - b n||²
J = min ||y + a x - b n||²              0 ≤ a,b ≤ 2
```

The last fit allows both a return and a new step. With multiple response templates at the proposed site, N and J each take the lowest eligible cost. A known clearance must agree with the proposed return within eight reports. The new reader withholds the alarm when (N − R)/2 ≥ 4 and (R − J)/2 ≤ 4. The first condition favors a reversal over the proposed step. The second checks whether adding the step explains a material part of the remaining signal. The comparison uses the measurements available at the initial alarm time. Classes with a gradual response and direct PMU-loss declarations retain the previous decision rule.

Calibration used three earlier panels with 73, 86 and 67 events. On the last of these, used to develop the rule, correct locations rose from 55 to 63 and extras fell from three to one. All 64 detections remained. The other two panels retained the same event and extra counts. [Threshold selection](../reproducibility/recovery_return/calibration.json)

## Frozen development comparison

The new panel has 32 completed native trajectories and 12 measurement views in four operating blocks. Its seeds, short-event durations, onset times and load scales differ from those of the preceding development study. All seven classes are represented. The two model passes each completed 44 records and 31,680 causal calls.

| Outcome by 1.5 s | Frozen paired-switch reader | Frozen recovery-return reader |
|---|---:|---:|
| Detected | 67/72 | 67/72 |
| Correct family | 65/72 | 65/72 |
| Correct family and location | 52/72 | 45/72 |
| Macro-F1 | 0.7704 | 0.7857 |
| Unmatched alarms | 22 | 21 |
| Alarms on four quiet streams | 1 | 1 |

The simultaneous paired fit correctly changed one bus-33 decision to bus 20. It also changed eight correct bus-33 decisions to bus 34. Those eight events share one physical fault and span two distinct PMU prefixes through the deadline. Among all 11 true bus-20 faults, exact locations went from one to two. Among 11 true bus-33 faults, exact locations went from nine to one. Both readers reported bus 34 for nine bus-20 faults. The working approximation for the return at all three buses is the negative of the onset response.

The return test removed the false PMU-39 bias declaration following a bus-39 fault. The 21 remaining extras came from the inherited torque route (18 at bus 39, three at bus 37). All were in the 0.92-load block. Nine preceded the first event, one came on a quiet stream, ten came after the final event and one between events. These counts include repeated PMU histories. All 67 detection matches were common to both readers. The prior paired-switch reader remains the reference for development. [Paired event and alarm recount](../reproducibility/recovery_return/independent_recount.json)

## Reproduce the elapsed-time experiment

Use the source revision of this release, Python 3.13 and the dependencies in `reproducibility/requirements.txt`. Extract the two archives into the checkout in the order below and install the pinned runtime. The base archive supplies the previous model and development data. The increment supplies the new trajectories, both prediction ledgers, per-report return times, and receipts. [Base archive](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/releases/download/switch-pair-development-20261205/switch_pair_reproduction.zip) · [Incremental archive](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/releases/download/recovery-return-development-20261205/recovery_return_increment.zip)

```powershell
python -m pip install -r reproducibility/requirements.txt
python -m zipfile -e switch_pair_reproduction.zip .
python -m zipfile -e recovery_return_increment.zip .
python reproducibility/bootstrap.py install
python scripts/recount_recovery_release.py
```

The recount reconstructs outcomes from the archived clocks. For a new recording on a host with logical CPUs 13, 18, 17 and 14 available, use a separate output directory and evidence file. The release used four streams at a time, 720 calls per stream, and two successive model passes. Each call sees only the prefix available when its report arrives. The publication deadline includes computation and queueing, measured after reader construction.

```powershell
python cli/recovery_return_replay.py --output output/recovery_return/repeat --evidence output/recovery_return/repeat/result.json
```

To reconstruct the incremental archive, place the exact base ZIP under `output/switch_pair/bundles/` and run `python scripts/package_recovery_return.py`. Its internal index records SHA-256 digests for all members and the base archive. [Freeze](../reproducibility/recovery_return/freeze.json) · [Generation receipt](../reproducibility/recovery_return/panel_receipt.json)
