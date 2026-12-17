# Diagnosing Grid Disturbances and Measurement Failures From Sparse PMUs During Recovery

The [joint endpoint test on line 8–9](reproducibility/edge_shift/README.md) obtained 424/504 complete seven-class diagnoses and zero extras. It timed 11/36 post-reclosure generator 39 pulses at both ends, with two early alarms. In the [independent line 1–2 follow-up](reproducibility/edge_transfer/README.md) the demand-conditioned line signatures located all 108 openings, compared with 12 for a fixed operating point. The revised reader scored 499/504 in seven classes with zero extras. At generator 39 it retained 18/36 complete intervals with one late call, versus 25/36 and three extras for the earlier joint comparator. Both studies failed the combined criterion. [Signed timing errors for 8–9](reproducibility/edge_shift/extremos.png) · [Signed timing errors for 1–2](reproducibility/edge_transfer/extremos.png)

The [joint recovery and torque study](reproducibility/joint_motion/README.md) removes the stable-prefix condition for a second input after reclosure. With eight PMUs the reader matched all 504 times and classes, located 491 completely and issued zero extra calls on the seven-class panel. On separate paired generator 39 pulses after reclosure it improved from 0/36 to 32/36, with one late call. An [independent replication](reproducibility/timing_shift/README.md) gave 33/36 with two late calls. Averaging over durations retained 30/36 with one late call. Both studies failed the zero-extra criterion across panels. [Waveform comparison](reproducibility/joint_motion/separacion.png) · [PMU-only replay](cli/timing_read.py) · [Novelty and scope](docs/transactions_motion_20261217.md)

The [generator 39 study](reproducibility/trajectory_shift/README.md) traced six earlier misses to weak evidence at the two pulse boundaries. Fitting the motion between them raised joint F1 from 95.65% to 97.09% on 504 new simulated events with no unmatched calls. In a separate paired check the reader located 36/36 isolated pulses at generator 39 and both assets in 36/36 simultaneous losses of PMU 39, but only 1/36 pulses following reclosure. The seven-angle control had the same outcomes. [Six earlier cases](reproducibility/trajectory_shift/diagnostico39.png) · [Paired blocks](reproducibility/trajectory_shift/bloques39.png) · [PMU-only inference](cli/trajectory_read.py)

The [crossed comparison](reproducibility/split_shift/README.md) separated the covariance used to detect a torque pulse from the one used to locate its source. With adaptive detection and fixed location, P07 made 480 complete diagnoses in 504 events on new ANDES records with simultaneous plant changes (96.58% joint F1). All four combinations had zero unmatched calls. Fixed location corrected 18 bus 35/36 interchanges under adaptive detection. All six bus 39 pulses were missed. [Interactive comparison in Spanish](reproducibility/split_shift/comparison.html) · [Event-level data](reproducibility/split_shift/events.csv) · [PMU-only replay](cli/split_read.py)

The [prefix recovery experiment](reproducibility/prefix_shift/README.md) predicted motion from the preceding 11 increments before testing a pulse. On a fresh draw with joint plant changes, it retained the previous reader's 288 exact diagnoses, recovered 12 more after reclosure of line 21–22 and reduced unmatched calls from 18 to zero. It met the criterion against all five primary controls. A secondary constant-covariance predictor had higher observed joint F1, 94.22% versus 90.91%. [Single-record inference](cli/prefix_read.py) · [Class counts](reproducibility/prefix_shift/classes.csv) · [Conditional estimation and limits](sections/prefix_shift.tex)

The [paired plant test](reproducibility/plant_shift/README.md) applies seven frozen readers to 936 records from 648 new ANDES trajectories. With simultaneous changes to inertia, controls and the load law, P07's joint F1 fell from 98.05% on the new nominal pair to 89.43%. It passed the paired criterion against both graph networks. Against ExtraTrees it gave 50 more complete diagnoses and 15 additional unmatched calls, failing the alarm criterion. [Seven-class results](reproducibility/plant_shift/by_class.csv) · [Interactive comparison in Spanish, open locally](reproducibility/plant_shift/comparison.html) · [Conditional threshold bound](docs/plant_gate.md) · [Figure](figures/generated/plant_shift.pdf)

The [BUS36 exclusion study](reproducibility/transfer_36/README.md) and [independent replication](reproducibility/transfer_scale/README.md) examine whether a reader trained on pulses at three generators can search all ten. The two studies use different draws. The first exposed a proposal failure after deleting PMU22. The second tests a correction that scales each projection by residual energy. Both require the same known network and machine parameters. [Derivation](docs/transfer_equations.md) · [Single-record inference](cli/transfer_read.py) · [Seven-class grading](cli/student_report.py)

The [December 16 comparison](reproducibility/boundary_20261216/README.md) tests whether the same source explains a finite intervention and its removal. On 15 new ANDES blocks at represented sites the paired test obtained 252/255 complete diagnoses and six unmatched calls. A retrained multiscale GNN with shared localization obtained 240/255 with six. Two other comparators issued fewer extras. Performance deteriorated under a different measurement law and catalogue. This full-record analysis and the primary 1.5-second delivery experiment answer separate questions.

[Forensic supplement](forensic_appendix.tex) · [Method review and 2026 comparison](docs/review_20261216.md) · [Single-record reader](cli/paired_read.py) · [Predictions and test data](reproducibility/boundary_20261216/)

The article studies four physical disturbances (fault, line opening, shaft-input pulse and load change), PMU loss, PMU magnitude corruption, and a simultaneous shaft-input pulse plus PMU loss on the IEEE 39-bus network. Its input is eight paired voltage/current streams with an explicit [terminal map](docs/terminal_operator_audit_20261203.md). Two current channels use remote terminals: this is not a validated wiring description for eight colocated devices.

[Main article](main.tex) · [Earlier PDF, December 6](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/releases/download/pmu-methods-revision-20261206/main.pdf) · [Mathematical supplement](technical_derivation.tex) · [Earlier supplementary validation](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/blob/32a9e1f3dbda656bd3afa18ccc21eb69caeec7cf/validation_details.tex) · [Review closure](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/blob/32a9e1f3dbda656bd3afa18ccc21eb69caeec7cf/reproducibility/review_closure.json) · [Earlier evidence](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/blob/32a9e1f3dbda656bd3afa18ccc21eb69caeec7cf/docs/RESULTS_HISTORY_20261203.md)

[Network observer diagram](figures/generated/observer.pdf) · [GNN, ExtraTrees, network observer and CNN-F](figures/generated/method_comparison.pdf) · [Guion de las figuras en español](docs/guion_metodos_pmu.md)

[Registro de ideas y métodos de P07](docs/REGISTRO_DE_IDEAS_P07.md) tracks the Bayesian estimators, the different meanings of a tensor cell, the experiments that supported or challenged each approach, and the proposals that remain open.

The December 10 research study tests how a rotating load tangent changes post-fault evidence and how a graph-based correction transfers PMU signatures to buses without labelled examples. It reports the 39-bus search and a separate blind seven-class transfer check. [Research report, equations and sealed experiments](reproducibility/recovery_research_20261210/README.md)

The retrospective reader in `cli/forensic_onset.py` estimates event times at individual PMU reports and considers all 19 active PQ buses for demand changes. Its six new ANDES schedules compare moving and fixed states under paired noise and inertia changes. [Mathematical derivation, results and reproduction](docs/forensic_onset.md)

On four new ANDES operating blocks (72 events), giving the clearance fit precedence preserved all 67 detections but reduced exact locations from 52 to 45 within 1.5 seconds. The return test removed one false bias alarm. Both estimators still issued 21 false torque alarms. The previous paired-switch reader remains the reference. [Method and per-class outcomes](docs/recovery_return.md) · [Sealed replay](reproducibility/recovery_return/comparison.json)

Pairing fault onset with clearance and line opening with reclosure recovered 21 additional events at the correct site within 1.5 seconds elapsed. On 67 events in four new development blocks the calibrated profile reader detected 43 and located 34. The paired reader detected 64 and located 55. Both issued the same three extras, exceeding the budget of two. The 21 gains span eight distinct PMU histories through the deadline. [Method and reproduction](docs/switch_pair.md) · [Independent recount](reproducibility/switch_pair/independent_recount.json) · [Data and alarm ledgers](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/releases/download/switch-pair-development-20261205/switch_pair_reproduction.zip)

The [source-commitment study](docs/asset_commitment.md) asks when the PMUs distinguish a generator from its closest rival. In a fresh development replay of 86 events, the prior profile reader delivered 40 exact diagnoses within 1.5 s with two unmatched calls. Requiring sustained family support and a separate generator margin yielded 30 exact and zero extras. Refitted ExtraTrees delivered 44 exact with zero extras. At fixed prior decisions, swapping the source score gained one pure-torque diagnosis and lost one mixed diagnosis. These results retain the prior profile reader as the reference for further development. [Independent recount](reproducibility/asset_decision/held_comparison.json) · [Fixed-time source swap](reproducibility/asset_decision/diagnostic_held.json) · [Replay and data](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/releases/download/sequential-asset-decisions-20261204/asset-decisions.zip)

The [paired intervention study](docs/rival_observer.md) tests whether the
current and voltage streams distinguish a second shaft input from continued
recovery at buses 35 and 36. Both buses receive both pulse amplitudes.
The [channel diagnostic](reproducibility/rival_study/channel_diagnostic_corrected.json)
uses the scheduled windows. The separate [seven-class comparison](reproducibility/rival_study/observer/comparison.json)
scores the published alarms at 1.5 seconds elapsed, including the two-site
diagnosis required for torque with PMU loss.
On 50 events in two held development conditions, the fitted profile reader
delivers 45 correct families and 41 exact diagnoses with macro-F1 0.9522
and zero extras. Refitted ExtraTrees delivers 28 correct families and 16
exact diagnoses with zero extras. The calibrated reader misses the development
target, so the independent test remains unused.

The [4 December reading-audit response](docs/REVISION_20261204_RESPONSE.md)
records the revised derivation, explicit executed algorithm, citation checks
and paired development diagnostics. The [sealed nominal development summary](reproducibility/review_revision_20261204/nominal_summary.json)
contains 120 records and 121 events, evaluated on PMU report timestamps.
It is separate from the primary elapsed-delivery comparison below.
Expanded ExtraTrees obtains macro-F1 0.903 with one extra; the response bank
obtains 0.820 with 20, and the corrected CNN-F obtains 0.832 with six.
The complete [common-input FIFO elapsed comparison](reproducibility/review_revision_20261204/elapsed_summary.json)
uses the same four CPU lanes in sequential passes: the response bank has
99/121 exact diagnoses, macro-F1 0.814 and 21 extras; expanded ExtraTrees
94/121, 0.903 and one; CNN-F 91/121, 0.826 and seven. These are explored CAL
records, not a new blind or an equal-false-alarm-budget comparison.
The complete paired software measurement checks also fail the robustness
target: 0.1% added voltage RMS error gives macro-F1 0.623, 80/121 exact
and 126 extras; 1% gives 0.334, 58/121 and 525. The
[measurement summary](reproducibility/review_revision_20261204/measurement_summary.json)
retains all 120 records per run, without failures. These report-clock
perturbations are not total-TVE measurements or PMU certification.
The [CNN correction audit](docs/CNN_SOURCEFIX_VALIDATION_20261204.md)
preserves the earlier outputs and documents its source/onset-estimate changes.
The optional initialization cache reproduces all 132 alarm dictionaries and
publication reports on all 120 nominal CAL records; the
[equivalence receipt](reproducibility/review_revision_20261204/cached_nominal_equivalence.json)
records the comparison. This is a computational implementation of the same
observer, not another statistical estimator or a new accuracy result.

## Which method and which result?

| Implementation | Role | Evidence |
|---|---|---|
| `MET_BAYES_GRAFO`, pinned native-response observer | Evaluated method in the main article; physical signatures, recovery history and instrument decisions. The opt-in initialization cache reuses identical computations | Frozen 30-block ANDES comparison: 413/510 exact, macro-F1 0.794, 100 extras at 1.5 s elapsed delivery. The cache reproduces the complete nominal CAL alarm history |
| ExtraTrees and adapted CNN-F | Learned comparison pipelines | Small-data controls in the primary panel; expanded CAL elapsed macro-F1 0.903/one extra and 0.826/seven, respectively |
| `models/atlas_core.py`, `models/linear_mhe.py` | Finite-horizon Bayesian reference, secant and parity identities | Algebraic/numerical verification; the full nonlinear formulation is not the evaluated seven-class streaming algorithm |

<details>
<summary>Development successors and unsuccessful attempts</summary>

| Implementation | Role | Evidence |
|---|---|---|
| `models/autonomous_native_reader.py` | Native state/input development successor of `MET_BAYES_GRAFO`; physical modes, PQ and shaft inputs, measurement availability and magnitude bias | Complete CAL: 105/121 exact, macro-F1 0.760, 102 extras and three failed records. Development target unmet; no replacement of the primary result |
| `models/joint_observer.py` | Development successor; finite recovery covariance and joint physical/instrument decisions | New TRAIN/CAL work; not the source of the published primary metrics |
| `models/native_state_tracker.py`, `models/native_input_decoder.py` | Development of a native DAE state/input posterior and conditional torque/bias decisions | Four selected input checks: four correct inputs and ends, one extra declaration. Electrical modes supplied; not an autonomous seven-class blind result |

</details>

There is no new confirmed 0.96 result. The response-bank score solves a constrained local least-squares problem; the finite-covariance successor integrates specified amplitude and timing priors. Neither statement establishes global optimality under model mismatch. [Executed-score derivation](docs/EXECUTED_ESTIMATOR_DERIVATION_20261203.md)

The [revision record](docs/REVISION_IMPLEMENTATION_20261203.md) documents the expanded development data and controls, corrected labels, and the failed shared-window preflight. That successor was not promoted and the final blind draw was preserved.
The [native-state development](docs/state_input_observer.md) addresses the missing trajectory-specific recovery state, correlated PMU noise and the posterior dependence between an input and its possible end. Its [execution contract](docs/STATE_INPUT_PLAN_20261203.md) keeps assisted state diagnostics separate from autonomous event evaluation.
The [development results](docs/STATE_OBSERVER_RESULTS_20261203.md) preserve the failed attempts, the corrected torque-input map and the remaining extra declaration. Recount the sealed checks with `python scripts/verify_native_development.py`.
The [autonomous-reader derivation](docs/NATIVE_SEVEN_METHOD_20261204.md) describes the current implementation and its approximations. The [runtime audit](docs/NATIVE_RUNTIME_AUDIT_20261204.md) explains the hybrid-core placement problem. New development runs archive their code and parameters before prediction; their source hashes, actual delivery protocol and every failed record remain in the prediction seal.
The [complete native CAL report](docs/NATIVE_SEVEN_RESULTS_20261204.md) shows why the selected eight-case preflight cannot support a general accuracy claim. [Reproduction instructions](docs/NATIVE_SEVEN_REPRODUCTION.md) and the [fixed development recipe](reproducibility/native_seven_development/contextual/observer_recipe.json) identify the exact parameters and clock.
The [recovery repair audit](docs/NATIVE_RECOVERY_REPAIR_20261204.md) records native checkpoint corrections and the rejected clearance variants. Its [sealed delivery diagnostic](reproducibility/native_seven_development/delivery_diagnostic.json) separates report-clock decisions from actual delivery. None of those selected engineering trials replaces the primary evidence or passes the submission target.
The [revision release](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/releases/tag/review-method-audit-20261203) supplies the compiled article and development replication bundle, including unsuccessful attempts. It is not a new blind result.

## Reproduce the released comparison

Use Python 3.13 and the pinned dependencies:

```shell
python -m pip install -r reproducibility/requirements.txt
python cli/andes7.py setup
python reproducibility/verify_results.py
python scripts/audit_primary_statistics.py
```

The verifier recounts the released ledgers without simulation or training. Setup retrieves and checks the pinned scientific runtime. [Installation](docs/reproducibility_runtime.md) · [Study guide](docs/andes7_study.md) · [Primary results](reproducibility/andes7/results.json)

The same 555 streams and 510 events were given to all three original readers. ExtraTrees achieved 98 exact diagnoses and 11 extras; the CNN-F adaptation achieved 97 and 10. Their small physical training budget limits any claim about general learned-method performance. Cohorts from other draws and clocks are listed separately in the evidence history.

## Development and prospective evaluation

[Campaign protocol](reproducibility/review_campaign_protocol.json) · [Generator](docs/review_campaign_generator.md) · [Expanded controls](docs/review_controls.md) · [Robustness protocol](docs/robustness_protocol.md)

```shell
python cli/review_campaign.py --help
python cli/calibrate_policy.py --help
python cli/review_robustness.py --help
python cli/native_development.py --help
```

TRAIN and CAL contain disjoint simulated parents. Instrument overlays do not create independent physical simulations. Development failures retain their schedules and seeds. Whole-reader calibration seals all prediction ledgers before scoring, checks source/data hashes, and preserves unsuccessful variants. A test seed is drawn only after all readers, parameters, scoring and software are frozen. Blind elapsed replay includes calculation and queueing; measurement-clock diagnostics are labelled separately.

Runtime, generated arrays, weights fitted during development, and intermediate logs live in the ignored `output/` directory. The published replication package and supplied learned weights remain accessible through the release links in the evidence history. No development result silently replaces a released test result.

## Repository guide

| Directory | Contents |
|---|---|
| `sections/`, `figures/`, `tables/` | Article sources, protected artwork and evidence tables |
| `models/` | Executed physical reader, learned controls and development estimators |
| `simulators/`, `data/` | ANDES event generator, split-safe parent assembly and integrity overlays |
| `cli/` | Setup, fitting, freeze, generation, replay and scoring commands |
| `reproducibility/` | Pinned runtime, protocols, released scores and review gates |
| `tests/`, `scripts/` | Numerical/contract checks and article verification |
| `docs/` | Derivations, study guides, limitations and review records |

## Build and verify the article

```shell
pdflatex -interaction=nonstopmode -halt-on-error main.tex
bibtex main
pdflatex -interaction=nonstopmode -halt-on-error main.tex
pdflatex -interaction=nonstopmode -halt-on-error main.tex
python scripts/verify_protected_figures.py --pdf main.pdf
python scripts/check_submission_readiness.py
```

Inspect the rendered figures at their final sizes after building. The event image and IEEE-39 single-line diagram are protected; see [their preservation rules](docs/PROTECTED_FIGURES.md). Work and publication stay on `main` under [AGENTS.md](AGENTS.md).

The submission gate remains negative until the missing experiments and the requested accuracy/alarm contract are met. Editing prose, passing unit tests or improving calibration does not close an unexecuted blind experiment.
