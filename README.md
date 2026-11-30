# P07 manuscript

This repository contains the IEEE Access article, its supplement, the bibliography, and the assets needed to compile them. The default branch is `main`.

The main comparison tests seven event classes using eight PMUs on the simulated IEEE 39-bus network. For simultaneous generator torque and PMU loss, one declaration must identify both the generator bus and the missing instrument within 1.5 seconds. The [blind results and confusion matrices](tables/generated/seven_class_evidence.json) and [paired block counts](tables/generated/seven_class_blocks.csv) accompany the tables in the article. [Figure 1](figures/generated/seven_diagnosis.pdf) includes a measured trace from a development simulation. Its [editable diagram](figures/seven_diagnosis/diagram.tex) and [source trace](figures/seven_diagnosis/trace.csv) are included. Run pdfLaTeX on `diagram.tex` from its own directory to rebuild the vector artwork.

In the first cohort's `seven_class` files, `candidate` designates MET_BAYES_GRAFO and `baseline` designates the refitted ExtraTrees reference. The [declaration ledger](tables/generated/seven_class_declarations.csv) gives the class, bus or PMU, detection and publication report for every match, miss and unmatched alarm. A report is 1/30 s.

The [follow-up comparison](tables/generated/recovery7_evidence.json) uses a fresh simulation seed and replays all three readers on the same streams. In the `recovery7` files, `candidate` denotes the revised physics estimator, `baseline` the previous physics estimator and `trees_refit` the frozen ExtraTrees reference. The [alarm ledger](tables/generated/recovery7_declarations.csv) and [paired block counts](tables/generated/recovery7_blocks.csv) support an independent recount. Both cohorts use the same reserved asset catalog. The second panel of Figure 1 plots an earlier development record and the fitted terminal response from the declared fault and torque pulse. The [observations and fit](figures/seven_diagnosis/recovery_trace.csv) are in degrees at PMU 22.

The [four-family replication counts](tables/generated/restoration_block_counts.csv) give the confusion matrix, exact family-and-asset count, before-clearance count and unmatched alarm count for each streaming method in each of the 15 scenario blocks.
The [window-level counts](tables/generated/restoration_window_counts.csv) report the shared-trigger family decisions and the 24- and 30-second comparisons with the archived forest.
The [torque-amplitude quadrature check](tables/generated/torque_quadrature_development.csv) gives paired counts and delays on the six development blocks.
The [post-fault comparison](tables/generated/postfault_trial_evidence.json) records the frozen model and prediction hashes, paired decisions for changed trajectories, and block-bootstrap intervals. The [per-block counts](tables/generated/postfault_trial_blocks.csv) give the detection, classification, and exact-location scores and unmatched alarms on the same streams.
In that earlier comparison, `switch` denotes the preceding topology filter and `postfault` the version of MET_BAYES_GRAFO that refits the initial fault before attributing a second torque or load change. Both are four-family estimators for the reduced plant. The two-family history filter in the recovery analysis has a separate implementation. The tree control identified by `trees_refit` was retrained on simulations.

The phasor-noise experiment reports [isolated-window decisions](tables/generated/pmu_contrast_window_counts.csv) and [continuous replay decisions](tables/generated/pmu_contrast_stream_counts.csv) by parent record. The latter also gives exact source counts with a supplied onset for the same nonlinear trajectories.
The [load-size comparison](tables/generated/pmu_contrast_nonlinear_counts.csv) reports the same two decision tasks on newly simulated pairs of interventions.
The [history-bank noise pilot](tables/generated/pmu_history_noise_counts.csv) gives startup admission, timely diagnoses, unmatched alarms and monitored normal exposure by plant, recording and covariance rule.

In Overleaf, set the compiler to pdfLaTeX and the main document to `main.tex`. Select `supplement.tex` as the main document to compile the supplement. For a local build, run pdfLaTeX, BibTeX, and two more pdfLaTeX passes for each document.

The fixed figures and their verification files follow the [protected figure instructions](docs/PROTECTED_FIGURES.md). Earlier repository contents remain available in Git history.

Use `src/` for local research code. Git ignores this directory, so its contents stay off Overleaf. Build the manuscript from the tracked LaTeX sources.
