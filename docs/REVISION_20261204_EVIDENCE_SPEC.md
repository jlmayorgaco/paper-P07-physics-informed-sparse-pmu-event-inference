# Evidence specification for the seven-class revision

This document records a reproducible next-step plan from the frozen primary artifacts and the development tools currently present in the repository. It does not report new simulations or evaluation results. Existing `review_campaign_20261203*` data, weights, and outputs remain development evidence; the CAL pool has already been explored and is not a blind test.

## Frozen protocol facts to carry into the paper

The primary source is `reproducibility/andes7/clocked-alarms.zip` (archive SHA-256 `1efdf5638c8452e8ad695f4eed615d21c47e9ae3de6c3e91d77089a1d7b5add8`; closure SHA-256 `e127a42292ab8234058d33bb1f7f0245cf7081e7b1158b4b0ee9af010c29fe26`; panel SHA-256 `e7093a25a9002cb8385348761923f06733e82f0afe48770f55abc2ccabc7aa65`). The sealed design contains 555 rows, 30 operating blocks, 510 scheduled events, 165 quiet records, 720 reports at 30 Hz, and the eight channels `{2,5,6,10,19,22,29,39}`. Counts by event class are 120, 120, 120, 60, 30, 30, 30. The exact reserved test assets, declared event laws, empirical schedule ranges, and terminal behavior are summarized in [`seven_class_protocol.tex`](../tables/generated/seven_class_protocol.tex); computed facts are in [`seven_class_protocol_receipt.json`](../tables/generated/seven_class_protocol_receipt.json), with a reproducible no-simulation renderer at [`render_seven_class_protocol.py`](../scripts/render_seven_class_protocol.py).

The test source candidates are intersections with the held-site list in `output/reproducibility/runtime/src/experiments/graph_intervention/results/freeze.json`: 9 of 39 buses for faults, 8 of 46 active branches, 3 of 10 GENROU generators, and 4 held source buses among 19 active PQ loads. This is a known-network test with held event sources, not a claim of an unknown topology. The ANDES generator in `output/reproducibility/runtime/src/bayes_v2/plants.py` uses the full active network catalogue; its frozen-source SHA-256 is `aa480dbb31b52d304b806e4a5f132a85da97d67134ca8f58dd99a4bc5bfd1f18`. The primary implementation applies the operating-condition `load_scale`, while sampled `tau` and `droop` are not applied in this ANDES runtime. The stochastic model file `output/reproducibility/runtime/data/andes_reference/stochastic_model.json` is frozen at SHA-256 `f873cfcd4267f499f719c9003f5a005fdafb019dfdd5b35ac1d62129e870da29`; its stationary current-noise RMS vectors and full 8×8 cross-PMU correlation matrices appear in the receipt, with PMU order stated explicitly. Current magnitude uses amperes and current angle degrees; the model includes temporal and cross-PMU covariance, not four independent white-noise channels.

## What the current calibration evidence establishes

`models/weights/andes7/manifest.json` is marked `DEVELOPMENT_ONLY`. It records a trees threshold of 0.875, selected on 97 CAL events with 27 hits and zero unmatched event-wise declarations. Its one-extra budget is `ceil(7 * 70 / 555) = 1` for 70 CAL records. This is a specific event-level rule for that control. It does not document a comparable calibration cohort, threshold-selection rule, or whole-reader false-alarm exposure for the physics method. The physical threshold's origin should therefore be reported as unknown unless a source manifest or calibration ledger is located; do not infer that the primary threshold was unfair, or that the comparison used equal calibration budgets, from this gap alone.

The expanded `output/review_campaign_20261203_changepoint/weights/manifest.json` is also `DEVELOPMENT_ONLY`. Its TRAIN/CAL inputs and fitting records are relevant for developing stronger baselines, but its outputs are not independent primary results. `reproducibility/review_campaign_protocol.json` prescribes a later campaign with separate TRAIN/CAL parents, whole-reader CAL ledgers, a stated joint-reader cost frontier, event-level scoring, and elapsed-clock delivery. The CAL has been examined during development; any further choices made from it must be labeled exploratory/development-only.

## Prioritized evidence work

1. **Finish the in-progress CAL120 diagnostic before selecting a locked campaign.** Use the same exact `development_balanced/cal` rows, record ordering, 720 reports, delivery clock, worker allocation, and scored endpoint for `native`, `trees`, `cnnf`, and the new `bank`, `bank-no-parallel`, and `bank-no-projection` methods. Save each in its own empty output directory. Example for one method (repeat with a distinct output path and method):

   ```powershell
   python cli/native_development.py --split cal --rows all --reports 720 --clock elapsed --delivery fifo --workers 4 --cpus 13,18,17,14 --method bank --development-dir output/review_campaign_20261203_changepoint/development_balanced --control-weights output/review_campaign_20261203_changepoint/weights --output output/external_reading_audit_20261204/cal120_bank
   ```

   This is a paired development diagnostic, not blind evidence. Preserve per-row immutable prediction records, source snapshots, failures, full alarm ledgers, threshold/weight hashes, elapsed latency, and all unmatched declarations. If the new CAL120 run does not contain the physical reader under the exact same cohort and clock, it cannot establish a matched operating-point comparison by itself.

2. **Report alarm exposure on a common unit and a predeclared sensitivity budget.** For each method, publish complete CAL and test event-ledger frontiers: scheduled events, hits, missed events, unmatched declarations on event-bearing records, unmatched declarations on quiet records, total quiet stream-hours, and wall-clock publication latency/deadline misses. Retain the current protocol's native selection rules as the primary comparison. Add a separate matched-budget sensitivity: set a predeclared allowance using the same development record fraction for every reader (e.g. `ceil(7*N_CAL/555)` unmatched declarations over the full CAL exposure), calibrate each alarm threshold on complete-reader event ledgers rather than isolated null windows, and report both the feasible frontier and selected point. Never tune a method on test labels. If one method cannot reach the target budget, report infeasibility instead of silently relaxing it. This addresses unequal alarm operating points without treating the trees rule as evidence that the physical reader used the same rule.

3. **Run a locked, common-cohort comparison only after all methods and policies are frozen.** The feasible repository path is `cli/review_campaign.py`, which already enforces separate train/CAL preparation, reader fitting, hash freeze, fresh evaluation generation, replay, and scoring. Start with a new run directory so prior explored artifacts are not overwritten. The stage sequence is:

   ```powershell
   $run = 'output/revision_20261204_locked'
   python cli/review_campaign.py prepare --run-dir $run --split train --blocks 20 --parents 10
   python cli/review_campaign.py prepare --run-dir $run --split cal --blocks 6 --parents 10
   python cli/review_campaign.py prepare --run-dir $run --split development_check --blocks 3 --parents 10
   python cli/review_campaign.py prepare-pairs --run-dir $run --split train
   python cli/review_campaign.py prepare-pairs --run-dir $run --split cal
   python cli/review_campaign.py balance --run-dir $run
   python cli/review_campaign.py fit --run-dir $run --part controls
   python cli/review_campaign.py calibrate --run-dir $run --variant joint-final --workers 4
   python cli/review_campaign.py replay --run-dir $run --dataset development_balanced/cal --method published --clock measurement --workers 4
   python cli/review_campaign.py replay --run-dir $run --dataset development_balanced/cal --method joint-final --clock measurement --workers 4
   python cli/review_campaign.py replay --run-dir $run --dataset development_balanced/cal --method trees --clock measurement --workers 4
   python cli/review_campaign.py replay --run-dir $run --dataset development_balanced/cal --method cnnf --clock measurement --workers 4
   python cli/review_campaign.py score --run-dir $run --dataset development_balanced/cal --methods published joint-final trees cnnf --clock measurement
   python cli/review_campaign.py select --run-dir $run
   python cli/review_campaign.py freeze --run-dir $run
   python cli/review_campaign.py generate --run-dir $run --blocks 30
   python cli/review_campaign.py replay --run-dir $run --dataset blind --method published --clock elapsed --workers 4
   python cli/review_campaign.py replay --run-dir $run --dataset blind --method joint --clock elapsed --workers 4
   python cli/review_campaign.py replay --run-dir $run --dataset blind --method trees --clock elapsed --workers 4
   python cli/review_campaign.py replay --run-dir $run --dataset blind --method cnnf --clock elapsed --workers 4
   python cli/review_campaign.py score --run-dir $run --dataset blind --methods published joint trees cnnf --clock elapsed
   ```

   This route creates new simulated records; it is not a new instrument experiment. Retain failed physical parents and schedules, and do not score a successful subset as a complete cohort. The test primary unit is the operating block; use paired block bootstrap as the frozen protocol specifies, and report confidence intervals alongside point estimates. Do not promote a specific 0.96 target to a universal IEEE acceptance rule; use the experiment's predeclared engineering target only as a project criterion.

4. **Same-cohort ablation.** The campaign's `joint` variant and the published `physics` reader are already replayable on the exact same frozen blind inputs and elapsed-arrival clock. The `score` stage verifies matching input/clock identities and computes paired block-bootstrap differences when `joint` is included. For a targeted ablation, freeze the complete variant set before evaluation, then compare the same block IDs, streams, source pools, timestamps, delivery policy, and metrics. Change one component at a time (e.g., topology prior, parallel-bank search, projection) while holding all other parameters and candidate sets fixed. Existing CAL performance, prior released panels, or per-window accuracy cannot substitute for this common-cohort replay. The added `bank-no-parallel` and `bank-no-projection` development methods are diagnostic variants only; if they are not exposed as frozen methods in `review_campaign.py`, a separate sealed candidate/replay adapter is required before they can enter a blind comparison.

## Robustness and instrumentation boundary

The archived PMU arrays include source traces suitable for paired software perturbations such as additional current noise and causal filtering, so these can be performed as simulated perturbation panels if the added noise/filter coefficients are fixed using TRAIN and held fixed through CAL/test. This remains simulation evidence. Do not call synthetic overlays a C37.118 P/M compliance test. Independent PMU hardware or validated field capture is needed only for claims about field noise, timing, missing-data behavior, or filtering. Likewise, measured torque ground truth would strengthen a real-shaft claim, but it is not a prerequisite for a simulation study; the existing record has no independently measured shaft input. A new topology or parameter-mismatch simulation does not require new instrumentation, but must be a separately frozen simulation panel with no threshold reselection on its results.

## Scope of this specification

No experiment is claimed as run here. The new CAL120 analysis, if completed, is development evidence because CAL and the method variants have already been explored. A new locked simulation panel would support a prospective simulation comparison but would not establish field validity. The primary threshold provenance remains unresolved in the available calibration records; that is a reproducibility/documentation gap, not evidence of misconduct or proof that the operating points were inequitable.
