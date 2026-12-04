# Reproducing the native state/input development reader

`MET_BAYES_GRAFO` names the estimator. The files in `models/` implement its
network model, Gaussian state update, candidate evidence, integrity decisions and
causal driver; they are not separate competing methods.

The response-bank observer in the main article and the native state/input
successor have different execution records. The released primary result remains
413/510 exact diagnoses, macro-F1 0.794 and 100 extras. It does not change when a
new development run is added.

## Inputs and configuration

Install the pinned runtime and Python dependencies using
[the runtime guide](reproducibility_runtime.md). The development driver expects
the preserved TRAIN/CAL records under
`output/review_campaign_20261203_changepoint/development_balanced/`.
It refuses to generate a test seed or treat those records as a blind test.

The connectivity-corrected parameter recipe is
`reproducibility/native_seven_development/connectivity/observer_recipe.json`.
Its public parameters are the six amplitude moments, complex-current observation
discrepancy and context-conditioned physical transition covariance. The other
required noise and operating-point banks are in
`reproducibility/state_observer_development/`.

The observation fit uses same-state TRAIN residuals. The transition fit uses
3,867 known-input steps from 16 saved TRAIN trajectories. Their receipts retain
the parent identities, source hashes, calibration assumptions and failed earlier
fits. The first transition-fit run did not apply its requested CPU affinity;
a second, explicitly pinned run produced bitwise-identical Q. A five-transition
line probe found no numerical effect of compacted model-clock metadata; that
check does not establish time invariance for all model equations.

## Execute a complete development replay

From the repository root:

```powershell
python cli/native_development.py --split cal --rows all --reports 720 `
  --output output/my_native_calibration --clock elapsed --delivery fifo `
  --batch-size 12 --cost 1000 --workers 4 --cpus 13,18,17,14 `
  --transition-error reproducibility/native_seven_development/connectivity/native_context_error.npz `
  --discrepancy reproducibility/native_seven_development/connectivity/complex_current_discrepancy.npz
```

Use CPU IDs available on the execution host. The four IDs above are distinct
physical cores on the development machine, not portable performance settings.
Every compared reader must receive the same declared CPU allocation. Generic
model loading is measured separately; data-dependent initialization at report 23
is included in delivery timing. FIFO submits each report at 30 Hz without dropping
intermediate reports. Worker failures remain in the score denominator.

For learned controls, keep the same complete cohort, delivery settings and CPU
allocation, and add `--method trees` or `--method cnnf` with the expanded fitted
control directory supplied through `--control-weights`. Those controls were
calibrated on CAL, so this replay is not a held-out comparison. Refit training,
calibration and final evaluation are separate stages.

A run writes an immutable source/parameter ZIP, manifest, one row per requested
record, prediction and label seals, and scores. An existing output directory is
never reused. Source or parameter drift stops scoring. All predictions are sealed
before the driver opens the CAL design labels.

This command starts a new development replay with the current implementation.
It does not reconstruct an earlier code version merely by reusing parameters.
The archived complete-CAL run has its exact source/parameter ZIP in
`reproducibility/native_seven_development/calibration_context06/source_snapshot.zip`.
The later engineering comparisons retain their own ZIPs and prediction rows in
`reproducibility/native_seven_development/recovery_comparison/`. Use an unpacked
archive and its pinned runtime/data for a historical reconstruction; do not
overwrite the current working sources or the protected figure archive.

The instantaneous and replay-based new clearance policies failed their selected
development comparisons. They are disabled by default. Reproducing those trials
requires explicit `--topology-end-policy instant` or `native_replay`, together
with the corresponding TRAIN `--topology-end-prior`. Supplying the prior alone
raises an error. See the [recovery repair audit](NATIVE_RECOVERY_REPAIR_20261204.md)
for measured results and the independent issues of delay and false declarations.

## Verification and interpretation

```powershell
python -m pytest -q
python scripts/verify_native_development.py
python scripts/check_submission_readiness.py
python scripts/archive_native_preflights.py
```

The first verifier recounts the older assisted input checks, not this autonomous
reader. Submission readiness uses the canonical primary evidence and unresolved
review requirements. It must remain false until the required independent
experiments and scientific targets actually pass. The preflight collector
preserves attempts with failures, source drift or missing scores; it does not
select a favorable run.

Eight selected engineering cases reached eight timely exact diagnoses and zero
extras in one contextual preflight. The complete CAL cohort is a separate test
of that implementation, and an untouched final cohort is another. No subset,
clock or implementation should silently replace either one.
