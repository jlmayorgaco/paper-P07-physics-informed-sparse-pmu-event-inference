# Seven-class manuscript review and evidence register

The primary question is whether eight PMUs can detect an event, name its class and locate all affected assets within 1.5 seconds of elapsed time. The seven classes are fault, line opening, mechanical input, change in demand, lost PMU, simultaneous mechanical input and PMU loss, and corrupted measurements. The quiet outcome is silence. Exact localization of a mixed event requires both the generator bus and instrument. The numerical target is 0.96 on detection, macro-F1, family and joint exact recall, with at most seven unmatched declarations in the stated cohort.

## Findings from the earlier work

| Evidence | Finding | Consequence for the revision |
|---|---|---|
| Archived SGSMA trajectory, supplement | The retrospective attribution of 12/12 episodes followed repeated inspection. The original submission located 7/12. | It remains a case study. The benchmark forest in the seven-class study was trained for that study. |
| Historical two-family state ablation | Carrying the physical state gave 108/108 with one extra versus 75/108 with 166 after reset. Short-gap exact diagnoses fell from 144/144 to 67/144 on the alternative plant. | Retain a recovery hypothesis and show the plant dependence. |
| [Seven-class elapsed-time comparison](../tables/generated/paired_delivery_evidence.json) | Recursive observer 508 detected, 505 correct families, 502 exact, macro-F1 0.9823, eight extras. Forest 354 detected, 306 correct families, 289 exact, macro-F1 0.7453, 33 extras. | Preserve the missed alarm-budget criterion. Both readers received the same 555 streams. |
| [Later-event challenge](../tables/generated/recursive_clock_evidence.json) | The observer delivered 19/24 exact later diagnoses. The full-history refit delivered none within the deadline. | Publish by elapsed time, including backlog and computation. |
| [Independent torque trial](../tables/generated/andes_torque_evidence.json) | The observer localized 16/24 later events and gave conflicting declarations for all 36 initial mixed events. The forest identified all initial mixed events and missed all 24 later pulses. | Score the first temporally eligible declaration before examining its label. |

## Prospective seven-class qualification

Three frozen readers processed 18 new 24-second records on each plant. Within a plant, all readers saw the same 17 event slots, including successive events, and five wholly quiet records. Labels were opened after all six prediction filesets were sealed. Each panel comprises a single block, so these results supply counts but no estimate of between-block variation.

| Plant and reader | Detected | Correct class | Exact class and sites | Macro-F1 | Extras |
|---|---:|---:|---:|---:|---:|
| Reduced, original observer | 15 | 15 | 15 | 0.8929 | 2 |
| Reduced, electrical-step arbitration | 15 | 15 | 15 | 0.8452 | 6 |
| Reduced, ExtraTrees | 13 | 13 | 9 | 0.8667 | 0 |
| ANDES, original observer | 11 | 5 | 5 | 0.2428 | 12 |
| ANDES, electrical-step arbitration | 12 | 7 | 7 | 0.5220 | 11 |
| ANDES, ExtraTrees | 11 | 9 | 5 | 0.6833 | 6 |

All three readers were silent on the five all-quiet records of each plant. The revised reader detected all four ANDES faults, misclassified all four, and missed both changes in demand. It correctly classified and localized the one instance of each instrument-related class. Neither plant met the joint numerical target. [Reduced plant scores](../tables/generated/v2_qualification_reduced_scores.json) · [ANDES scores](../tables/generated/v2_qualification_andes_scores.json) · [Reduced declarations](../tables/generated/v2_qualification_reduced_declarations.csv) · [ANDES declarations](../tables/generated/v2_qualification_andes_declarations.csv)

The qualification revision identifies repeat calls by class, site, instrument and publication time. Independently, a previously opened development control identified two repeat calls with identical inferred onset and different publication times. Using the inferred onset in the identity removed those two extras, preserved the eight detections and four exact diagnoses in the line/control subset, and left 52/60 exact and ten extras on the historical ANDES triplets. This successor has a separate seal. The qualification scores above belong to the publication-time version.

## Response to the two reviews and the statistical assessment

| Review item | Implementation and evidence | Remaining limitation |
|---|---|---|
| R1, forest comparison | Section on delivery and [paired declarations](../tables/generated/paired_delivery_declarations.csv) retain complete counts and timestamps. | The competition submission has another label space and another scoring rule. |
| R2, data generator | The main text specifies admittance changes, durations, torque amplitudes, noise and calibrated initial equilibrium. The independent implementation solves the ANDES differential-algebraic equations. | Reduced generation and inference share network structure and calibration. Held assets are defined relative to the supervised partition. |
| R3, search space | The physical bank spans 39 fault buses, 35 admissible openings, 10 generators and 18 load buses. Both sites are scored for a mixed event. | Neither catalogue size nor a new noise seed implies every asset was independently tested. |
| R4, instrumentation | [Paired stress sweep](../tables/generated/v2_instrument_stress.csv) covers four phasor-error levels, clock wander and causal averaging on 60 development source queries. | This isolates source ranking. A standard-compliant waveform estimator and labeled field events would test a broader claim. |
| R5–R6, estimators and cohorts | The primary recursive observer, history refit, restoration ablations, independent transfer and source-only diagnostics have distinct outputs and denominators in the text. | Two-family ablations support the recovery mechanism only. |
| R7, comparison methods | A linearized Kalman innovation GLR, three-mode IMM, and temporal convolutional comparator have separate research implementations. GLR and IMM provide instrument modes. | All baseline labels and clocks must accompany their results. A development comparison cannot establish superiority on a blind cohort. |
| R8, novelty | The related work compares multiple-model filters, uncertainty in mechanical source location, sparse-PMU graph state estimation and response subtraction. The local decision is derived under explicit losses and likelihood models. | Global optimality of the implemented search, or priority over every previous method, is unproved. |
| R9, phasor provenance | Table 1 and the problem definition identify the measured terminal and sign, distinguish the simulated wiring from the original instrument, and document the omitted bus-39 angle. | Producer CT wiring at bus 5 and absolute current phase at bus 39 lack independent confirmation. Constant phase biases cancel in a same-channel relative angle. |
| R10, editorial and reproducibility | Common biography frames, a placeholder for Yessica, code/data statement, and an AI-use acknowledgment are in the main source. The two protected figures remain required PDF checks. | Obtain the final portrait and author approval for any public scientific archive or personal disclosures. |
| Clustered uncertainty | The [timing and block audit](../tables/generated/v2_historical_clock_audit.json) reports 15-block sign tests, leave-one-block-out macro-F1, build time, actual call times, backlog and measured observer memory. [Per-block counts](../tables/generated/v2_historical_block_audit.csv) support independent recalculation. | Zero alarms in 1.10 quiet hours permits 2.72/h under a homogeneous Poisson model at the one-sided 95% limit. Unmatched alarms during disturbances are counted separately. |
| Feasibility and optimality | Section III distinguishes a necessary residual bound from existence of a physically reachable rotor state. Immediate risks and one-step continuation use a specified loss. | Final outputs are irrevocable. A mistaken early source may bias later recovery predictions. |
| Literature and interests | The official program lists six authors on Noori et al. The publisher identifies Xing et al. by DOI 10.3390/s26196203. The competition record appears only as an illustration or identified historical case study. | Authors must confirm personal competition roles before making a declaration in their names. [SGSMA program](https://sgsma2026.cl/paper-sessions), [Xing et al.](https://doi.org/10.3390/s26196203), [competition call](https://sgsma2026.cl/call-for-applications) |

## Evidence for the proposed extensions

| Experiment | Outcome and decision |
|---|---|
| X1, arbitration | On the 36 previously inspected ANDES streams, a signed electrical-step likelihood resolves all 36 conflicts. Exact diagnoses rise from 16/60 to 52/60 and extras fall from 46 to ten. The 16/24 count for later sources stays the same. [Clock regression](../tables/generated/v2_andes_arbitration_regression.json) |
| X2, transfer discrepancy | Whitening and projecting out initial-state sensitivities gives a local source likelihood. A common discrepancy covariance orthogonal to all source templates cancels exactly from the site odds. It cannot improve site discrimination under that model. |
| X3, sequential testing | A standalone likelihood-ratio monitor stayed silent in two 50-hour parametric quiet tests. On the development streams, it found 65/120 electrical steps and made 254 unmatched declarations. Keep it out of the seven-class decision. [Counts and null assumptions](../tables/generated/v2_sequential_switch.json) |
| X4, uncertainty sets | Calibration by worst true rank across 30 archived blocks required nine out of ten sources. On ANDES, nominal 95% posterior sets covered only 12/60. Report measured coverage and set size together. [Per-event ranks](../tables/generated/v2_source_validation.csv) |
| X5, site geometry | The source map covers 45 pairs, nine availability patterns and four horizons, including loss of PMU 5. The theoretical equal-prior pair error uses fixed means, covariance and onset. Across 36 populated reduced-plant pairs, Spearman correlation with empirical balanced pair error was −0.38, below the proposed 0.5 magnitude. The ANDES transfer cohort has two second-pulse sources at a single operating condition. [Pair counts](../tables/generated/v2_pair_confusions.csv) [Pairwise distances](../tables/generated/v2_generator_geometry.csv) |
| X6, learned graph proposal | In development the correct site appeared in the first ten choices for 16/24 load changes, 42/48 faults and 46/48 openings. Generator recall at ten is automatic with ten candidates. The full physical search remains active. [Per-event proposal ranks](../tables/generated/v2_graph_proposal_development.csv) |
| X7, robustness | On 60 torque/mixed development queries with supplied onset, the point estimate was correct for 48, 26, 12 and seven at 0, 0.1%, 0.5% and 1% added RMS error. At 10 microseconds RMS of 0.7-Hz clock wander it was correct for 16. [Stress records](../tables/generated/v2_instrument_stress.csv) |
| X8, comparators | Use the same eight PMUs, onset matching, catalog, delivery deadline and quiet exposure. Preserve the original comparator whenever a new learned baseline is introduced. A TCN with linear detrending is an ablation, not an exact reimplementation of Li and Wang. |
