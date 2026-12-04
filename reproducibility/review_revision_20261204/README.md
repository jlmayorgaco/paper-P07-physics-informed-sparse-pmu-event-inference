# Reading-audit development evidence, 4 December 2026

These are complete CAL replays, not another blind test. `nominal_summary.json`
was reconstructed from all 120 sealed prediction rows for each listed run;
the six operating blocks contain 81 physical parents and 121 events.
Measurement-clock eligibility uses report timestamps and excludes computation
and queueing. `elapsed_summary.json` separately recounts the complete FIFO
elapsed-delivery passes of the observer, expanded ExtraTrees and corrected
CNN-F, with the same four pinned CPU lanes and all 120 records per method.
Their exact counts/macro-F1/extras are 99/0.814/21, 94/0.903/1 and 91/0.826/7,
respectively, among 121 scheduled events. This is explored development data;
neither the accuracy nor the alarm target is met by the observer.

`measurement_summary.json` also contains the complete 1% added-error run:
58/121 exact, macro-F1 0.334 and 525 extras (59 on ten wholly quiet records),
with no failed records. Its 90 completed uncached reference alarm histories
agree exactly with the cached run; `noise_cache_equivalence.json` retains
every row hash. This comparison does not score the interrupted original
attempt as a complete cohort. `portable_recount_noise_high.json` recounts
the full cached ledger from the public archive layout.

Each complete run has input/source manifests, prediction and label seals,
scores, local hash-checked `design.json`, and losslessly compressed original
prediction rows. `cnnf` retains the defective source-routing adapter result;
`cnnf_sourcefix` is the corrected comparison. Class decisions, detection and
publication times are identical between those CNN runs. Source and some
onset estimates change; see the independent audit in `docs/`.

Source snapshots containing large fitted-control bundles are external
release assets described by `source_snapshot.location.json`. Restore each
asset under the filename `source_snapshot.zip` before using the audit tool.
These large archives stay out of Git/Overleaf. Model fitting inputs and
weights are also in the earlier `review-method-audit-20261203` release.
The scientific runtime is separately pinned by `cli/andes7.py setup`.

Example, after installing the runtime and restoring the source archives:

```shell
python scripts/summarize_review_validation.py --runs reproducibility/review_revision_20261204/measurement_clock/bank reproducibility/review_revision_20261204/measurement_clock/trees reproducibility/review_revision_20261204/measurement_clock/cnnf_sourcefix reproducibility/review_revision_20261204/measurement_clock/bank-no-parallel --output output/recount_reading_audit
```

The output directory must be new. The tool verifies hashes and reconstructs
scores before producing tables. Original workstation input paths in a
manifest are provenance; the verifier can use the supplied local design.

`portable_recount_cache_elapsed.json` records the successful reconstruction
of the cached nominal run and all three elapsed passes from this compact
archive layout. `clock_effect_audit.json` separates unchanged categorical
declarations from their delivered timing; one small profile-gain difference
is retained. `elapsed_host_monitor.jsonl` and its receipt contain 13 dated
process/memory samples, rather than continuous host-isolation evidence.

To replay rather than recount, restore the earlier development-data/weight
bundle and use the exact selected source snapshot. For the observer's
elapsed pass, the command was:

```shell
python cli/native_development.py --method bank-cached --split cal --rows all --reports 720 --clock elapsed --delivery fifo --workers 4 --cpus 13,18,17,14 --output output/replicate_elapsed_bank
```

The recorded CPU IDs refer to the original host. Adapt affinity to another
host and retain the resulting manifest; elapsed scores depend on hardware
and load. Recounting the released predictions does not require rerunning
that hardware-dependent schedule.

Protocol amendments retain interrupted attempts and resource constraints.
An incomplete attempt has no score and is never represented by its
successful subset. The final independent test seed remains undrawn.
