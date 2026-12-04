# State-observer validation: development protocol and data audit

**Status:** development planning plus three-parent CAL state recaptures and
one-point torque-response diagnostics. The recaptures are CAL replays, not
independent new parents, and were not supplied to or scored by a state observer.
The corrected `tm.a` torque probe agrees locally at its recorded source hash;
the native source changed after that sweep. No blind data were opened and
state-estimation accuracy is not validated.

## Evidence inspected

The engineering preflight is
`reproducibility/review_development/support_preflight_predictions.json`, SHA-256
`5443f57194ede32989c34ce3501ec2ec4c06306ae9af3905426faa598c8f90d2`. It says
that it used four CAL records at `C=1000`; its scope explicitly excludes an
elapsed-time or blind accuracy claim. The selected record indices match the
corrected official fold at
`output/review_campaign_20261203_changepoint/development_balanced/cal/`.

The corrected fold has 120 views and 81 parents. Its arrays are `float32`
`[120,720,8,5]`, sampled at 30 reports/s. `pmu.npy` is the measurement seen by
the reader. `source_pmu.npy` is the same parent measurement before deterministic
integrity overlays; it still contains the legacy measurement noise and is not a
noise-free state trajectory. CAL labels now total 121: the mixed code-6 view
replaces its matching code-3 label, while `physical_truth` retains the physical
event. The correction receipt is
`output/review_campaign_20261203_changepoint/correction_receipt.json`.

| Artifact | SHA-256 |
|---|---|
| CAL `design.json` | `3f25d022ae5569cb8db2108dea6791c6459946df59862c080b562d62f6cda3a5` |
| CAL `pmu.npy` | `e841607f06e6341150c1f8d47d6483d84208b292f5f43d702722c60b8a51c41b` |
| CAL `source_pmu.npy` | `c8cd41c02980b56fb260abdc3c5e68634a62e6e7877ea15e547a989fed128c84` |
| CAL `manifest.json` | `15548b5194b4dbd1210a2b63c13eaa1478dea30d4583d7326fe102004492c69b` |
| TRAIN `design.json` | `0d8617482514c0ddcf154eab4e16a20f169258506c3ea2a35fa5c358f8a23345` |
| TRAIN `pmu.npy` | `aab5b1af5d4e8d3b0a09f7fbb70870d2bdc8624fd9400064a45c1aa9fe4a38d5` |
| TRAIN `source_pmu.npy` | `da289fb86c35a3ecbcd7d02763025947391619968ea5abc95a6a78f4afdfbc76` |

TRAIN has 359 views/259 parents; CAL has 120 views/81 parents. Per-parent
profiles were reconstructed from `seed`, `noise_seed`, `physical_truth`, and
`condition`. Their parent-ID, seed, noise-seed, and physical-profile sets have
zero intersection. Canonical aggregate hashes are TRAIN parent IDs
`b41669875c1dee2db097f7d55e898dd148cb1a182e39e406c0c416d19ac2a876` and CAL
parent IDs `decb0953dc928eec07f465fd45ddec521da5e7a37983eb1b09591e7f13ec05dd`;
the corresponding full-profile-map hashes are TRAIN
`0268f18edf75e10fe1ef9f6e1a99b65420cff381c8e9ee8d5c90891363af5813` and CAL
`73a0f56f3c1c30634d5831e1f6215881898331d2dd7f41832853419cc1f7f0a3`.

The four support-preflight cases have the following event segments. Indices are
half-open report intervals `[start,end)`; one report is 1/30 s. “Quiet” means no
scheduled physical event in the design, not absence of legacy measurement
noise.

| CAL row | Parent / operating condition | Truth segments and measurement treatment |
|---:|---|---|
| 2 | `o00-7c19b09dfc43::cal-b000-p0002`; seed `248205923`, noise seed `1672985902`, load scale `1.0527361811` | Quiet/pre `[0,221)`; torque BUS31 active `[221,276)` (55 reports, 1.833 s); torque clear/post `[276,720)`. |
| 86 | `o01-189f292bd504::cal-b000-mix0`; seed `1510183396`, noise seed `123537355`, load scale `1.0485771832` | Quiet/pre `[0,369)`; fault BUS15 `[369,399)` (30 reports); fault cleared, before second torque `[399,434)`; torque BUS34 `[434,496)` (62 reports); torque clear/post `[496,720)`. Both event schedules are in `physical_truth`. |
| 3 | Same parent, seeds, and pre-overlay `source_pmu` bytes as row 2 | Physical torque BUS31 `[221,276)`; PMU10 availability loss `[224,276)` (52 reports). The row's code-6 truth onset is the physical torque onset 221; the `overlay.onset` is 224. Before loss `[221,224)` still has PMU10. After 276 it is restored. Use the observed availability field from `pmu.npy`, not the design overlay label, in a causal reader. |
| 13 | `o00-7c19b09dfc43::cal-b000-quiet`; seed `1607626443`, noise seed `1111240982`, load scale `1.043317467974258` | Quiet/bias pre `[0,384)`; PMU39 bias active `[384,417)` (33 reports, 1.1 s); bias ended `[417,720)`. The design truth strength is 1, while the applied `overlay.amplitude` is `0.9106935972581509`; the latter gives log-voltage shift `0.0136604` and current-magnitude shift `22.7673 A`. Availability remains true. |

Rows 2 and 3 have byte-identical `source_pmu` trajectories (row SHA-256
`4e33ab7580c4074ad0bb8d4d9dbb05635ad65113639b386e5b5fa98e3ba25acc`); their
observed `pmu` arrays differ only by the deterministic PMU10 loss overlay. The
row 86 record has 16 code-3 alarms in the four-record preflight; only one has
the true BUS34 source and onset within two reports, so this record also exposes
15 extra torque calls in that preflight. The fault call is BUS15 at report 372,
three reports after onset. Row 13 has three PMU39 code-7 alarms: one at true
onset 384 and two later calls, including one after the scheduled bias ends.
These are engineering smoke findings from four selected records, not a
population estimate. Their recorded processing times sum to 120.54 s; the
largest single-record time is 58.04 s (row 86).

## What can serve as state-reference data

The campaign stores eight PMU channels, each with four measurement features
and an availability field. Its original dataset files do **not** store the full
39-bus ANDES DAE state trajectory. `simulators/ieee39/plants.py` samples ANDES bus
voltage magnitude/angle and mapped terminal current, adds legacy noise, and
returns the PMU array plus an audit. `_simulate_one` saves that measurement
record and its audit; it does not persist `s.dae.ts.y` or the full system state.
Thus `source_pmu.npy` alone cannot provide rotor angle, speed, internal emf, or
governor states. A separately authorized replay has now saved matched DAE state
references for the three unique CAL parents in rows 2/3, 86, and 13. It used
the same seeds, noise seeds, conditions, and campaign/runtime inputs; no new
seed/condition was drawn, and the observer received neither states nor truth.
The replayed pre-overlay `source_pmu` matches all corresponding rows exactly.
These are retrospective CAL references for three selected parents only, not
independent population, blind evidence, or an observer accuracy result.

| Recaptured CAL parent | Rows | State export | Replay check |
|---|---:|---|---|
| `o00-7c19b09dfc43::cal-b000-p0002` | 2, 3 | `parent_f74eb111fd1a22107024.npz` | exact `source_pmu` on both rows; guarded signed-shaft error `5.13e-16 pu` |
| `o01-189f292bd504::cal-b000-mix0` | 86 | `parent_02d4a6f5ce9e385f964f.npz` | exact `source_pmu`; guarded signed-shaft error `5.41e-16 pu` |
| `o00-7c19b09dfc43::cal-b000-quiet` | 13 | `parent_aae342a4c248393bd7a3.npz` | exact `source_pmu`; guarded signed-shaft error `0 pu` |

Each NPZ contains `x128` `[T,220]`, `y128` `[T,479]`, report-grid `x30`/`y30`,
10 generator rotor-angle/speed paths, signed shaft forcing, scheduled torque,
and replayed PMU. Receipt `output/state_input_observer_20261203/recapture_manifest.json`
identifies the inputs and code by SHA-256 and records three unique profiles
from four row references, 21.754 s total saved-profile runtime, and one
discarded same-input export attempt. That attempt saved no states and changed
neither inputs nor randomness; all saved profiles used exact parent inputs.
The replay implementation has been promoted to the reproducible CLI
`scripts/recapture_state_reference.py`. Promotion did not rerun simulations or
rewrite states; `output/state_input_observer_20261203/recapture_promotion_receipt.json`
binds its hash to the original capture script hash `25d0a123a75ec5b3c2ef0b984cfa6b8d3ddc9211b826e783201d40b82d6244d6` and the unchanged state archives.

The local runtime does contain separate PMU response banks:

| File | Contents and SHA-256 |
|---|---|
| `output/reproducibility/runtime/src/bayes_v3/torque_history.npz` | 10 torque sites, 211 reports, eight PMUs × four signal channels; `39d422b8e6469fa9175fde1a808efd292a1f97c500f6894298e5a8de82ee3f61` |
| `output/reproducibility/runtime/src/bayes_v3/native_bank.npz` | 113 native response records, 31 reports, eight PMUs × four signal channels; `e3893b7822ed2c8e09274afa95009a79eb4f7fff59563447a18e0729a438213a` |

These are measurement-space response templates, not archived case-specific
states. The available operating and measurement metadata include ANDES 2.0.0,
IEEE-39 case SHA `9c2048dc94201ee48ffe816de65d53831fa1f4b0e7fdf32f24c50f1017edcfe5`, split seeds/noise seeds,
load scale, fixed terminal mapping
(`terminal_mapping.csv`, SHA `74c1ba517d22f0c7d8c478c55fff32207d826a816c291187cb86d6c3b91bd9be`),
and legacy stochastic model (`stochastic_model.json`, SHA
`f873cfcd4267f499f719c9003f5a005fdafb019dfdd5b35ac1d62129e870da29`). The
four profiles have nominal stress parameters: inertia, controller time/gain
scales are 1, ZIP impedance fraction is 0, and the audit says no parameters
were modified. Loads use the stored randomized `load_scale`.

For claims beyond these three CAL parents, check the project/NAS archive for
trajectories indexed by parent, seed, case hash, and runtime receipt. No such
archive appeared in the corrected CAL folder or inspected runtime template
directory; this audit did not recursively search NAS. These selected replays
cannot stand in for a held-out state-accuracy evaluation.

## Validation sequence without decision oracles

### 1. Conditional identifiability diagnostic

Use CAL labels only to partition retrospective windows and to construct the
oracle analysis. Supply the true family and physical onset only to a separate
diagnostic call; never feed them into the deployed state update or event
decision. Freeze all state/measurement parameters from TRAIN. For every
prespecified physical parent, compare:

1. quiet/pre-event residuals and state covariance;
2. the true event's innovation over the known active interval;
3. the event-clear transition and return to the quiet-state prediction;
4. for mixed code 6, paired full-measurement row 2 versus observed-mask row 3;
5. for code 7, birth, active bias, and bias-end residuals against the paired
   clean `source_pmu` parent.

Record rank/conditioning of the measurement sensitivity after applying the
actual report-wise PMU mask, posterior covariance, innovation norm, and
reconstruction of the available PMU measurements. The oracle diagnostic asks
whether the state/model could explain the event when its mode and timing are
known. It must not choose model parameters, thresholds, priors, sites, or
future decision state using CAL labels. Without full DAE state truth, these
remain identifiability and measurement-fit diagnostics.

### 2. Causal observer replay

Run the frozen observer once through each complete corrected-CAL record in
chronological 30-Hz prefixes. At report `k`, provide only samples `0..k`, the
availability bits actually carried in the PMU input, fixed network/terminal
metadata, and the observer's prior internal state. Do not provide `truth`,
`physical_truth`, `overlay`, `onset`, `end`, selected family, or source. Do not
use future data to unwrap phase, select a baseline, confirm an event, or revise
an already published state/decision. Preserve state across quiet, active, clear,
PMU-return, bias-birth, and bias-end segments; reset only at the documented
record boundary.

Seal all output rows before opening CAL labels for scoring. Score after replay
with the campaign protocol's one-to-one time matching, 1.5-s delivery limit,
correct class and all required sites for exact diagnosis, and every unmatched
declaration counted. Report CAL results as calibration/development evidence,
not blind accuracy. Compare against the four-record preflight only as a smoke
reference; it is not a threshold-selection set.

### 3. Development gates before the 30-block blind draw

The existing `reproducibility/review_campaign_protocol.json` defines 30
compact7 blocks, seven streams and nine event slots per block; it requires a
freeze before drawing blind seeds, complete failure accounting, one-to-one
matching, a 1.5-s deadline, and block-level uncertainty. Before any blind draw:

1. Restrict state-error diagnostics to the three recaptured parents unless
   additional state references are recovered under a predeclared protocol.
   Seal state estimates before comparing with the separate recaptures; do not
   use them to tune the observer or thresholds.
2. Verify the corrected CAL hash/receipt and TRAIN/CAL parent, seed,
   noise-seed, and physical-profile disjointness; keep the original source
   design and manifest hashes in the audit trail.
3. Pass at least the three predeclared `development_check` blocks with all
   seven classes represented and no dropped/nonconverged records. Report the
   planned, converged, and failed denominators; do not redraw a failed seed.
4. Run the entire causal CAL replay, not selected event windows. Publish
   detections, family accuracy, exact source/PMU accuracy, macro-F1, extras,
   onset/delay, state/innovation diagnostics, and every record-level alarm.
   The four selected smoke records alone are insufficient.
5. Demonstrate prefix invariance (changing the future suffix leaves prior
   estimates byte-identical), no label access in the causal call path, finite
   bounded state/covariance, and the frozen implementation/weights hashes.
6. Freeze reader, operating costs/thresholds, state initialization, handling of
   missing PMUs and clear/end, score code, and resource allocation before
   blind seeds are drawn. A failed CAL gate is resolved on development only;
   blind outcomes must not select or modify the reader.

Until these gates and reference-state scope are resolved, the four-record
preflight and local response banks do not substantiate state-observer accuracy
or readiness for a blind state-recovery claim.
