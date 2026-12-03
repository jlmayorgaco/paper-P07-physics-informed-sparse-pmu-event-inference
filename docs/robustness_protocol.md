# Frozen robustness cohorts for M2/M3

The robustness CLI creates paired sensitivity cohorts from an already frozen campaign. It does not refit, tune, or otherwise adapt frozen readers. Measurement cohorts reuse the exact saved blind/source_pmu.npy records, including the same physical trajectories and parent grouping. Parameter cohorts use nominal blind/design_full.json, preserve event and noise seeds, event timing, source, condition, parent, and overlay, and change one physical stress factor at a time.

## Measurement variants

Run measurement --run-dir <campaign> --variants noise_0p1 noise_1p0 filter_only after the freeze includes this CLI source hash. The presets add complex voltage/current observer error with the specified additional TVE RMS (0.1% or 1.0%) and a first-order causal filter (alpha=1 means no filtering; alpha=0.65 is filtering only). The RMS is an additional pre-filter error level; output RMS may differ after filtering. Angular error is zero in these presets. Seeds derive from freeze hash, draw-file hash, and variant name, not observed outcomes. Existing source arrays are never rewritten.

These are sensitivity transforms, not a claim of IEEE C37.118 or P/MU measurement compliance. The filter is a declared one-pole causal filter; it does not implement a standard PMU estimator or its reporting, synchronization, or compliance tests.

Each output is stored under robustness/measurement/<name>/ and can be passed as a dataset path to the replay CLI. It retains event truth and parent IDs; observer audit fields are additive. Evidence JSON is written before rendering and seals source files, freeze/draw identity, variant configuration, and deterministic seed.

## Physical parameter variants

Run parameter --run-dir <campaign> --runtime <runtime> --variant <name>. Available single-factor variants are:

| Variant | Changed factor |
| --- | --- |
| inertia_080, inertia_120 | Generator inertia multiplier, 0.80 or 1.20 |
| control_times_080, control_times_120 | Supported governor/exciter time constants, 0.80 or 1.20 |
| control_gains_080, control_gains_120 | Supported governor/exciter gains, 0.80 or 1.20 |
| load_z030 | Constant-impedance fraction in native ANDES PQ ZIP weights, 0.30 |

The nominal native PQ model is constant power (p2p=1, p2i=p2z=0); load_z030 changes its ZIP weights. It should not be described as a switched shunt. Parameter changes fail closed when underlying ANDES parameters are absent or no longer modifiable. A successful trajectory audit records the actual parameters changed.

The normative run uses all 30 blind blocks. --blocks 6 explicitly selects an exploratory prefix. There is no implicit partial cohort: any failed physical parent preserves its failure receipt and prevents publishing a dataset or scoreable manifest. Per-parent caches are keyed by the sealed design and evidence identity so interrupted runs can resume without changing seeds or redrawing events. Output resides under robustness/parameters/<name>/blocks_<N>/.

Every manifest declares planned/succeeded/failed denominators and sets primary_score_claimed to false. Cohorts require separate replay and reporting; their results must not be represented as primary performance or standards compliance.
