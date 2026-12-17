# A second excluded line with demand-conditioned signatures

The [first endpoint study](../edge_shift/README.md) failed. Its 8–9 results now count as development evidence for one follow-up. We selected line **1–2** on the other corridor toward generator 39. Its opening is absent from the archived fitting, calibration and development designs. The electrical branch is part of the known network and bus 2 has a PMU. In particular, this line is not equivalent to the uninstrumented 8–9 pair. Changes across the two studies confound the branch and the rule. Use the same-record controls below for comparisons.

The [protocol](protocol.json), [secondary controls](secondary.json), [reader](../../models/conditioned_endpoints.py) and [generator](../../simulators/edge_transfer.py) were published in [1f8fd00](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/commit/1f8fd00) before the [independent draw](draw.json), recorded in [30687e7](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/commit/30687e7). The secondary file uses the earlier helper's standard description of registration during generation. In this trial the secondary file was already part of the protocol commit. The new files retain the [original trial](../edge_shift/) and use separate records, hashes, labels and scores.

## Outcome

**The generator 39 requirement failed.** The [records](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/commit/af96736) and the [predictions](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/commit/6926977) were published before scoring. All four readers sharing the load-conditioned line catalogue matched 501/504 times and classes, correctly located every asset in 499 and produced zero extras (99.30% joint F1). The endpoint reader identified all 72 post-reclosure pulses at generators 35 and 36 with both times correct. It missed three load changes at bus 24. An isolated and a mixed pulse at machine 36 were assigned to 35.

| Same 1–2 records | Main exact | Main extras | Openings exact | BUS39 onset and site | BUS39 with end | Challenge extras |
|---|---:|---:|---:|---:|---:|---:|
| Earlier two-endpoint rule with fixed signatures | 398/504 | 0 | 12/108 | 17/36 | 16/36 | 0 |
| Stable prefix with interpolated signatures | 499/504 | 0 | 108/108 | 0/36 | — | 0 |
| Earlier joint fit with interpolated signatures | 499/504 | 0 | 108/108 | 26/36 | 25/36 | 3 |
| Duration averaging with interpolated signatures | 499/504 | 0 | 108/108 | 24/36 | 23/36 | 3 |
| Revised joint endpoint decision | 499/504 | 0 | 108/108 | 19/36 | 18/36 | 1 |

The earlier joint and averaging controls use the preregistered secondary end fit given their respective times and sites. The comparison between the two endpoint versions includes both catalogue and pulse-rule changes. The pulse rule acts after a line declaration and never changes that line. For the comparison of the opening counts, only the line signatures changed. The 108 openings arise from 36 independent blocks with three shared pre-pulse trajectories per block.

![Paired decisions and signed time errors](extremos.png)

The revised rule produced no spurious torque in the 36 switch-only records. In challenge block 23 it reported generator 39 at report 406 instead of 391. The fitted end was 440 rather than 443. This is a 0.50 s delay at onset and a 0.10 s early end. The timing mass was 0.901, illustrating that concentration of profile weights does not guarantee correct timing. In block 21 a matched onset and correct source had a removal 13 reports late, which costs interval credit only. The other 16 pulses were rejected by score (13), disagreement between scales (2) or low support (1). Relative to the previous joint reader with an interpolated catalogue, 17 complete intervals were shared, eight lost and one gained. Seven of the losses occurred at the score gate. The stricter decision is therefore unsuitable as a general replacement if high interval recall is required.

## How the reader changed

1. Solve the nominal AC power flow at 0.94, 0.97, 1.00, 1.03 and 1.06 times nominal active and reactive demand. At each equilibrium remove each unrepresented branch stamp and evaluate the two curvature rows as in the first test. Estimate the operating point by projecting median startup current magnitudes onto the piecewise linear curve through the five reference vectors. Use those same interpolation weights for the 38 analytical signatures. The eight empirical signatures remain unchanged. Each record supplies its own startup measurements.
2. For a single previously detected post-line torque, retain its generator. Search both times using the same joint weight as in the first trial, subject to at most four reports of onset change. A square with less than 0.05 machine-specific weight leaves the original call without an end estimate.
3. For an unclaimed pulse the two recovery scales must individually agree on the machine and within eight reports on both times. In addition to the previous amplitude range and full-scale score cutoff of 10.5, the full score must reach 14 or the reduced-recovery score must reach 20. At least 55% of the combined weight over machines must fall in the selected timing square. These are empirical thresholds set after inspecting 8–9. The two profiles use the same measurements. Their agreement does not provide independent confirmation.

All four primary comparisons use the interpolated catalogue. A separate paired control uses the original two-endpoint reader, including its fixed signatures and earlier timing rules. This control measures the combined change. The stable-prefix and preceding joint readers provide comparisons when the line catalogue is the same. The former eight-line catalogue cannot name line 1–2. It is retained as the original restricted-catalogue control in the audit.

## Matched design and reproduction

The [main panel](joint.zip) comprises 36 independent operating blocks, 468 records and 504 events. Each block has nine physical trajectories and four views for PMU loss, magnitude bias or simultaneous physical and measurement disturbances. The [challenge](challenge.zip) combines 36 new generator 39 pulses after reclosure with the main panel's 36 switch-only controls. Each control has the same plant, schedule and measurement noise as its paired intervention. The count is 360 numerical simulations. The panels overlap and have separate denominators. Both use the same eight terminals at 30 reports per second.

One-to-one onset matching uses ±8 reports. An exact result requires the correct class and every affected asset. The stricter endpoint score also requires the reported end within ±8 reports. Missing starts and missing end estimates earn no interval credit. An unmatched call counts as an extra even if the location is correct. The method passes only if it has zero extras on each panel, at least 30/36 exact generator 39 pulses with both times, and at least the stable-prefix reader's complete count on the main panel. This is a finite-sample criterion with no guarantee of zero errors in service.

The [entry point](../../cli/edge_transfer.py) reuses the first trial's frozen scorer in a temporary module context. Replay uses PMU arrays with simulator imports blocked. The record-level model updates its signature bank on each call. Instantiate a separate reader for each concurrent worker. The original generator used 14 workers. The archived draws and prediction records cannot be silently replaced.

    python -m cli.edge_transfer replay
    python -m cli.edge_transfer predict
    python -m cli.edge_transfer grade
    python -m cli.edge_transfer audit
    python -m cli.edge_transfer_report
    python -m pytest -q tests/test_conditioned_endpoints.py tests/test_edge_transfer_evidence.py

[Data hashes](seal.json) · [Calls](calls.json) · [Secondary calls](secondary_calls.json) · [Original endpoints](fixed_calls.json) · [Scores](results.json) · [Audit](audit.json) · [Matched comparison](paired.json) · [Event ledger](events.csv) · [Seven classes](classes.csv)
