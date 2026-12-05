# Fault clearance and line reclosure in sparse PMU streams

## What the reader fits

A temporary fault has an onset and a clearance. A temporary line opening has an opening and a reclosure. The new route asks whether both changes fit the same asset at one amplitude. The reference is the calibrated seven-class profile reader from commit `31bc6b8`. The added route can publish only a fault or a line opening.

For each candidate return, the reader searches onset times 6 to 18 reports earlier. At each transition it subtracts the three preceding measurements from the three following measurements, averaging the differences. It wraps voltage angle differences and uses only terminals available throughout the search window. Training supplies a regularized covariance for the changes in log-voltage magnitude, voltage angle and current magnitude. Let x and y denote the two whitened changes and g and h their predicted changes at the candidate site. The common amplitude is the inner product of (x,y) and (g,h), divided by the squared norm of (g,h) and clipped to [0,2]. This minimizes the stacked squared residual under that constraint.

The comparison cost for background is the smallest of the squared norm of x, the squared norm of y and half the squared distance between x and y. The first two alternatives allow a single unrestricted jump. The third allows one common drift. A pair must beat this background and the closest competing site. The policy merges overlapping electrical calls. A later recovery can still produce an extra. The [protocol](../reproducibility/switch_pair/estimation_protocol.json) gives the search range, thresholds, and selection criterion.

## Calibration and evaluation

- ANDES supplied 34 matched intervention/control pairs at 17 assets, with 8- and 14-report durations. Both attempts to simulate opening line 29–38 failed. At the other 67 assets in the native response bank the reader uses the existing onset response and its negative for the return. This approximation holds the dynamic state fixed.
- The added route estimates noise from 10,368 background windows in 216 distinct historical training trajectories. Two previously available panels supplied the publication threshold of 512. On 73 calibration events the reference and candidate each located 63 and issued six extras. On the previously examined 86 events the reference located 40 and the candidate 64, both with two extras. Those figures describe threshold selection. [Calibration record](../reproducibility/switch_pair/calibration.json)
- The new development panel has four operating blocks. ANDES completed 31 of 32 prescribed physical simulations. The long fault at bus 20 failed to converge in block 2. Twelve more streams are measurement variants of these integrations. Some trajectories have exactly the same PMU history up to the deadline for the first event. The independent recount identifies these prefixes before counting distinct gains.
- Both readers received the same 43 streams in separate passes at 30 reports/s, one causal call per report on four fixed CPU lanes. Timing starts at stream arrival, after model loading, and includes inference and queueing. The scorer paired each alarm with at most one event, using its actual return time. A correct location requires the correct family and every affected site. The receipts record the failed integration and both threshold-calibration panels. The protocol and arm schedule were known. The prediction program scored the labels only after sealing both passes. This panel is for development.

## Paired results at 1.5 seconds elapsed

| Outcome | Previous reader | Paired reader |
|---|---:|---:|
| Detected | 43/67 | 64/67 |
| Correct family | 43/67 | 64/67 |
| Correct family and exact location | 34/67 | 55/67 |
| Seven-class macro-F1 | 0.8432 | 0.9270 |
| Unmatched alarms, all streams | 3 | 3 |
| Alarms on four quiet streams | 0 | 0 |

The additional 11 faults and ten openings were detected at their correct locations. Every previously detected or exactly located event retained that outcome. The 21 gains contain eight distinct PMU prefixes through the deadline. All three unmatched calls were inherited, with identical report times and sources: line 7–8, PMU 39 and line 26–28. Each followed the last event's end. The candidate exceeded the two-extra budget by one. These counts apply to the new development panel. [Per-event recount](../reproducibility/switch_pair/independent_recount.json)

In a retrospective audit of simultaneous decisions, eight views of one bus-20 fault had an eligible pair score of 2,144.7 (threshold 512) and a margin of 11.43 over the next candidate (required 2). At the same report, 237, the inherited route issued bus 33. The merge rule published the inherited decision. This explains eight site errors with one repeated observation history. The published scores retain those errors. [Same-report decisions](../reproducibility/switch_pair/same_report_conflicts.json)

## Reproduce the comparison

Use the source revision accompanying the release, Python 3.13 and the pinned dependencies. Extract the replication ZIP into the checkout with the directory structure preserved. The archive contains the original trajectories, responses, weights, policy, both prediction ledgers and their checksums. For a bundle without the optional runtime, install it once with `python reproducibility/bootstrap.py install`.

```shell
python -m pip install -r reproducibility/requirements.txt
python scripts/verify_switch_pair.py
python cli/switch_pair_replay.py --output output/switch_pair/repeat
```

The recount reconstructs the published scores from the original call times. The replay command writes a separate recording. Actual delivery times in that recording depend on the host. The published configuration requires logical CPU IDs 13, 18, 17 and 14. The complete source, input and model digests are in [freeze.json](../reproducibility/switch_pair/freeze.json).

To rebuild the archive from the completed experiment, run `python scripts/package_switch_pair.py`. Add `--include-runtime` to package the runtime. The bundler verifies every archived file against its SHA-256 index and preserves existing archives.
