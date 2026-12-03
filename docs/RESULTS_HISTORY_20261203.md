# Evidence history preserved on 3 December 2026

This is the earlier project guide and results catalogue. It preserves distinct cohorts and their limitations. The current entry point is [the repository README](../README.md).

# Sparse-PMU event diagnosis on the IEEE 39-bus network

Eight sparse PMUs observe four grid disturbances, a lost PMU, a biased PMU, and a torque pulse coincident with a lost PMU. A diagnosis identifies the event and affected bus, line or instrument within 1.5 s of elapsed time. The article and supplementary documents compile with pdfLaTeX on Overleaf. [Article](../main.tex) · [Validation details](../validation_details.tex) · [Earlier supplement](../supplement.tex)

The focused article uses one principal native-response observer and one common-cohort primary comparison. [Supplementary validation](../validation_details.tex) preserves the earlier reader variants, cohorts and clocks. The [review-closure register](../reproducibility/review_closure.json) distinguishes completed corrections from missing experiments. Run `python scripts/check_submission_readiness.py`; a nonzero exit code means the requested scientific and review gates remain unmet.

The [atlas core and moving-horizon reference](../docs/atlas_core_verification.md) have 13 algebraic/numerical tests. They do **not** establish a new seven-class streaming result. Run `python -m pytest tests/test_atlas_core.py tests/test_linear_mhe.py -q`. The [recovery-exposure audit](../docs/recovery_exposure.md) reconstructs unmatched declarations per hour from published ledgers without simulation or retraining.

The [technical and statistical review](../docs/IEEE_REVIEW_20261203.md) distinguishes the evaluated readers, comparison limits and remaining experiments. Figure 5 in the main article shows the primary native-ANDES comparison. Supplementary validation retains the earlier reduced-plant and ANDES-transfer comparison, including its 55 and 254 extra declarations. Recount those historical block metrics with `python scripts/audit_primary_statistics.py`; validate their figure with `python scripts/render_primary_confusion.py --check`. These commands audit existing evidence without simulation or training. The [writing revision](../docs/WRITING_REVISION_20261203.md) records how the article presents the supported contributions and results.

## Project guide

| Directory | Contents |
|---|---|
| [data/](../data/) | Original simulated development parents and the code that separates training and calibration before applying instrument masks |
| [simulators/](../simulators/) | [IEEE-39 event generator](../simulators/ieee39/plants.py), paired shaft-input and recovery validation, panel generation and restart handling |
| [models/](../models/) | [MET_BAYES_GRAFO](../models/physics/model.py), [trained ExtraTrees and CNN-F controls](../models/andes_controls.py) and their [weights](../models/weights/andes7/) |
| [cli/](../cli/) | Command-line entry point for setup, fitting, generation, elapsed-time replay and scoring |
| [reproducibility/](../reproducibility/) | Runtime installer, pinned dependencies, prespecified scoring protocol and physical validation evidence |
| [sections/](../sections/), [figures/](../figures/), [tables/](../tables/) | Manuscript sources, artwork and numerical evidence |

From the repository root, install the dependencies in a Python 3.13 environment and prepare the common development set:

```shell
python -m pip install -r reproducibility/requirements.txt
python cli/andes7.py setup
python cli/andes7.py prepare
```

The fitted controls ship with the repository. To fit a separate copy, use `python cli/andes7.py train`. A prospective run uses `freeze` before the seed draw, then `generate`. Run `python cli/replay_bounded.py` to measure and score all three readers with bounded worker memory. With `--weights PATH`, specify the same fitted directory at every stage. Runtime files, simulated panels and timing checkpoints stay under the ignored `output/` directory. [Study guide](../docs/andes7_study.md) · [Installation](../docs/reproducibility_runtime.md) · [Scoring protocol](../reproducibility/andes7_protocol.json)

## New development-parent assembly

`data/merge_development.py` combines completed campaign folders from one split at a time. It preserves the original `pmu.npy`, `source_pmu.npy` and `design.json` rows, namespaces parent IDs by origin, rejects repeated physical simulations, and records planned/succeeded/failed-parent counts in a new manifest. It refuses blind or mixed-split inputs and never changes its sources. For example, call `merge([campaign_a / "train", campaign_b / "train"], merged / "train")` and repeat with the two CAL folders. Then use `verify_train_cal_disjoint` on the two manifests. `data/complete_integrity.py` can extend each merged split to missing integrity-class/PMU pairs in another new folder using saved parents only. These assembled folders are development training/calibration inputs, not a validation cohort or new result.

## Joint observer factory

`models/joint_observer.build(weights)` is the canonical standalone seven-family reader used by the current review CLI. The `build` functions in `models/joint_window.py` and `models/joint_load.py` are aliases to that same factory; their `JointTorque` and `JointLoad` classes provide components, not independent readers. `models/joint_recovery.calibrate` is a CAL-only threshold selection step and writes a separate weights file; it does not change the canonical reader code or use blind inputs.

## Primary seven-class comparison

The principal native-response observer and both learned controls received the same 555 streams in 30 nominal-ANDES operating blocks. The deadline is 1.5 s of elapsed delivery time. All accuracy counts use the same 510 events; every unmatched declaration is scored separately. Both learned controls use the small development set documented in the article.

| Reader | Detected / 510 | Correct family / 510 | Exact / 510 | Macro-F1 | Extras |
|---|---:|---:|---:|---:|---:|
| MET_BAYES_GRAFO | 441 | 424 | 413 | 0.794 | 100 |
| ExtraTrees | 98 | 98 | 98 | 0.135 | 11 |
| Adapted CNN-F | 99 | 97 | 97 | 0.138 | 10 |

The observer locates 236/240 faults and line openings. Its paired exact-diagnosis gain over the fitted ExtraTrees control is 61.8 percentage points (95% block-bootstrap interval 57.6–65.7). All three readers remain silent on the 165 wholly quiet streams. The observer's unmatched declarations and successive torque errors remain part of its reported operating point. [Scores and paired intervals](../reproducibility/andes7/results.json) · [Clocked declarations](../reproducibility/andes7/clocked-alarms.zip)

## Paired test of conditional recovery

The current and conditional-recovery versions were frozen before a new 30-block draw. Both received the same 555 streams, with 510 events, at 30 Hz and a 1.5 s onset-to-delivery deadline. The comparison missed the four 0.96 targets and the seven-extra budget.

| Reader | Detected / 510 | Correct family / 510 | Exact / 510 | Macro-F1 | Extras |
|---|---:|---:|---:|---:|---:|
| MET_BAYES_GRAFO_ACTUAL | 469 | 452 | 434 | 0.886 | 63 |
| MET_BAYES_GRAFO_RECUPERACION | 451 | 433 | 414 | 0.879 | 34 |

Exact second torque pulses fell from 46/90 to 41/90. Unmatched torque declarations fell from 45 to 17, including a reduction from 18 to three after the final event ended. The conditional model traded sensitivity and source accuracy for fewer alarms. The calibration had four physical torque pulses. [Method and analysis](../docs/conditional_torque.md) · [Scores and paired intervals](../reproducibility/torque_recovery/results.json) · [Clocked declarations](../reproducibility/torque_recovery/clocked-alarms.zip) · [Dataset and PDF](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/releases/tag/torque-recovery-v1)

Recount with `python reproducibility/verify_results.py --archive reproducibility/torque_recovery/clocked-alarms.zip --results reproducibility/torque_recovery/results.json`. Simulation restarts preserved the same draw and completed block checksums. Both timed passes ran after the concurrent census finished, as requested.

## Earlier prospective seven-class comparison

The frozen readers received 555 streams at 30 Hz across 30 independent operating blocks, with 510 scheduled events and 165 wholly quiet streams. The deadline was 1.5 s from physical onset to measured publication. Exact diagnosis requires the correct class and every affected site. All three readers fell short of the four 0.96 targets and the limit of seven extra declarations.

| Reader | Detected / 510 | Correct family / 510 | Exact / 510 | Macro-F1 | Extras |
|---|---:|---:|---:|---:|---:|
| MET_BAYES_GRAFO | 441 | 424 | 413 | 0.794 | 100 |
| ExtraTrees refitted on ANDES | 98 | 98 | 98 | 0.135 | 11 |
| Adapted Li–Wang CNN-F with the tree trigger | 99 | 97 | 97 | 0.138 | 10 |

The observer located 236/240 faults and line openings, and 40/90 second torque pulses. All 100 unmatched observer declarations occurred on streams containing events; 56 declared torque. Both learned readers missed every line opening and every torque-only event. Their shared trigger and the small physical training set limit what this comparison establishes about spectral classifiers. [Scores, confusion matrices and paired intervals](../reproducibility/andes7/results.json) · [Clocked predictions](../reproducibility/andes7/clocked-alarms.zip) · [PMU recordings and article PDF](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/releases/tag/andes7-results-v1)

Run `python reproducibility/verify_results.py` to recount the four accuracy metrics and unmatched declarations without installing the simulation or ML libraries. The [physical validation](../reproducibility/torque_validation/README.md) gives the eight paired shaft-input contrasts. The [study guide](../docs/andes7_study.md) documents a memory-related worker restart and its sensitivity analysis.

## Earlier seven-class cohort on the nominal ANDES plant

The plant-matched version of MET_BAYES_GRAFO, the earlier recursive observer and a frozen seven-class ExtraTrees reader processed the same 555 records in 30 new operating blocks. Each reader received eight PMUs at 30 reports/s. The 1.5 s deadline includes processing and queueing. Exact diagnosis requires the family and every affected site. The 75 unmatched declarations from the plant-matched observer all occurred on streams containing an event. [Protocol](../tables/generated/v3_andes_protocol.json) · [Scores and paired intervals](../tables/generated/v3_andes_results.json) · [Event ledger](../tables/generated/v3_andes_events.csv)

| Frozen reader | Detected / 510 | Correct family / 510 | Exact / 510 | Macro-F1 | Extras |
|---|---:|---:|---:|---:|---:|
| Plant-matched MET_BAYES_GRAFO | 470 | 455 | 447 | 0.882 | 75 |
| Earlier recursive observer | 380 | 238 | 183 | 0.512 | 242 |
| Seven-class ExtraTrees | 369 | 318 | 183 | 0.683 | 181 |

### Data, calibration and trained models

| Asset | What was verified | Where to find it |
|---|---|---|
| RAW0001 competition simulation | Eight original CSVs with 161,379 reports each. All eight match the recorded SHA-256 digests. This record has already informed calibration and retrospective analyses. | `data/raw0001/` in the scientific project `sgsma_pmu_feature_detector`. [CSV digests](../generated/event_taxonomy_grid_20261113/PROVENANCE.json) |
| Historical RAW0001 replay | SIM0001-R5C.2 was checked against five local event windows. The recovered replay uses an equivalent active/reactive-power pulse for its generation episode. Current angles and fault ROCOF have documented discrepancies. | `experiments/raw0001_digital_twin_replay/outputs/08_reports/FINAL_SCIENTIFIC_REPORT.md` in the same scientific project |
| Seven-class generator and test set | ANDES 2.0.0 integrates the IEEE-39 dynamics. The generator schedules physical interventions and applies instrument loss or corruption at the observation layer. It uses the B01 terminal mapping and stochastic model. The sealed input array has shape 555 × 720 × 8 × 5 with 510 scheduled events and 165 quiet records. | Scientific replication package, `src/bayes_v2/plants.py` and `src/bayes_v3/study.py`. [Conditions, freeze and scoring rule](../tables/generated/v3_andes_protocol.json) |
| Seven-class ExtraTrees | The integrity classifier used 24 fitting blocks (9,811 windows) and six calibration blocks (2,465 windows). The blind 30-block panel was drawn separately. The forest also uses a previously fitted four-family physical reader and a source ranker. | `output/seven_trees_dev/fit_manifest.json` and `trees.joblib` in the scientific workspace. [Training and scoring description](../sections/seven_comparison.tex) |
| Original competition submission | Its archived `models/final_metrics.json` reports simulated classification macro-F1 0.95978 and exact localization 0.85245. Those scores use the submission's own evaluation. The seven-class forest above is a separate baseline. | `competition_original.zip`, SHA-256 `e0bfc17e4c5ee9b595fa51fd94d736145c2f48755696c8d2eadcff00cb23a243` |

### Which comparisons share a test set?

- The three readers in the table above share the final ANDES panel. The candidate uses nominal ANDES equations and the nominal fault impedance. The forest retains its earlier training. A forest trained with the same ANDES development data would isolate the effect of access to this plant.
- Kalman–GLR, IMM–GLR and a temporal CNN ran alongside the earlier observers and ExtraTrees on a different seven-class panel. [Six-reader table for both plants](../tables/generated/v2_primary_table.tex)
- Adaptations of Li and Wang's CNN-F and MultiRocket-Hydra classified the family of a second event after a shared trigger in a four-family experiment. The recovery bank classified 106/120, CNN-F 28/120 and MultiRocket-Hydra 50/120. This endpoint excludes the task of generating the trigger and differs from the seven-class end-to-end diagnosis. [Task and counts](../tables/generated/restoration_comparison.tex)

### Replication files

The article repository distributes protocols, declarations and scores. The corresponding author holds two research archives under `experiments/BAYES_GRAFO_V3_20261202/` on the scientific NAS. `bayes_v3_primary_release.zip` contains code, weights, declarations and scoring files (SHA-256 `4026a0596cf80f7fd03d09b737712c1e817cece68353887617de8d40794cc15e`). `release_inputs_and_timing.zip` contains simulated inputs, design and timing records (SHA-256 `7a4cb2529f01fb2d560222e0a8b3da3084487437930746d7d7672940c21f9d2f`). Regenerating streams also uses the external IEEE-39 case, terminal mapping and stochastic-model files named in the freeze.

As a generator check, the first archived trajectory (bus-32 fault, block 0) was integrated again from its recorded conditions and seeds. All 720 eight-PMU reports matched the stored float32 array byte for byte (row SHA-256 `109c4d023b4afce95fb2751fe541951537e6a679be66a0e8e5a91da33074d40e`). This checks deterministic reproduction of that simulation. Physical agreement with RAW0001 is assessed separately in the five-window replay.

## Earlier experiments

Earlier cohorts used different plants, source catalogues, alarm clocks or comparison readers. The evidence register describes each experiment. [Earlier results and assets](../docs/earlier_experiments.md) · [Seven-class review register](../docs/seven_class_review.md)
