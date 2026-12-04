# Native PMU reporting-boundary audit (2026-12-04)

## Finding

The causal `native_replay` path matches the pinned producer's report boundary for a monitored line opening and reclosure. No correction is indicated for the primary native replay/reporting path. The producer samples bus voltage before the coincident timed switch. For an opening, it replaces the monitored current magnitude with the current center and angle with zero for report indices `[onset, end)`. At `end`, current is evaluated with the closed terminal operator at the still pre-reclose voltage. See `simulators/ieee39/plants.py` around the report interpolation and `opened_current_channels` assignment (around lines 439–457).

The replay sequence is causal and consistent with those records:

- `AutonomousNativeReader._replay_candidate` (`models/autonomous_native_reader.py`, around lines 262–287) starts before the tagged report when the monitored current channel changes. It passes `current_readout=(site, not closing)` on `action_at`, assimilates that report, and only then calls `apply_mode_now`.
- `PhysicalInputTracker.step` (`models/physical_input_tracker.py`, around lines 73–84) computes the report under the readout override and advances the report index after the observation. The override changes measurement reporting/Jacobian selection only; branch electrical equations continue to use effective `Line.ue` status.
- `AugmentedNativeModel._measurement_raw` and `_measurement_y_jacobian` (`models/augmented_native_model.py`, around lines 202–255) encode the producer convention: opening report current is a constant zero-current readout with zero current sensitivity; reclosure reports current using the closed terminal operator at the pre-switch voltage, with current sensitivity enabled. `AugmentedNativeModel.apply_electrical` then changes effective branch status and refreshes connectivity after the report.
- `NativeStateModel.observation_model` uses the sampled algebraic state for the voltage/current observation map; subsequent `advance`/transition is in the changed mode. This agrees with sampling `qV` at the boundary and resolving the post-event algebraic constraints for the following flow.

The archived producer-compatible measurement bank is therefore not implicated by this audit.

## Confirmed mismatch in an optional end policy

`topology_end_policy='instant'` has a reclosure-boundary mismatch in `models/native_topology_end.py::compare_instant_end`. The default `template` path and `native_replay` path do not use this branch. For the instant branch, `compare_instant_end` calls `apply_electrical(..., active=False)` before evaluating the candidate report, then calls `set_state(prior[:tracker.np])` with projection enabled. `NativeStateModel.set_state` projects algebraic variables under the now-closed topology (`_project_constraints`). The candidate's report voltage is consequently a post-close algebraic solution, while the producer's report at `end` uses the pre-close voltage and only the current readout uses the closed terminal operator. This can change both voltage rows and current rows in the instantaneous candidate likelihood.

Minimal patch recommendation (do not apply during the sealed study): evaluate the one-report close candidate on the unchanged open-mode native snapshot, using the existing `current_readout(site, closed=True)` reporting override to change only the mapped two current rows. Retain the old-mode native snapshot through assimilation. If accepted, install the candidate Gaussian posterior and apply the electrical close only after this report has been scored; the post-close projection belongs to the next transition. Do not route this through the present `readout_only=True` return shape without adapting the commit path: `_try_topology_end` currently expects `native_closed_prior_snapshot` and restores that snapshot before applying the posterior. Keep the full `AugmentedNativeModel.snapshot/restore` runtime state so all 319 discrete runtime fields, topology, DAE arrays, and limiter state are restored consistently.

## Numerical test design (not run)

Use an independent ANDES trace for one monitored IEEE-39 line, with a single opening and reclosure and eight consecutive 30 Hz reports spanning pre-event, opening boundary, open interval, reclosure boundary, and post-reclosure flow. At every report retain the producer's interpolated pre-switch `V`, the effective line status immediately before and after the scheduled event, the archived current features, and the branch terminal operator used for current. Compare the native report prediction and its measurement Jacobian against this trace for (a) null mode, (b) replay opening, and (c) replay clearance. At both tagged boundaries assert voltage rows use the pre-switch sample; on opening assert current magnitude/angle equal the producer's zero-current coordinates and current Jacobian rows are zero; on clearance assert current equals the closed operator applied to that same pre-switch voltage and the Jacobian rows are active. Separately exercise the instant end scorer and assert it uses those same pre-switch voltage rows; the current implementation is expected to fail that assertion. Do not provide onset labels to the end-to-end reader: use the known onset only to schedule the independent trace and to select the frame window for this component-level comparison.

## Scope note

No current-source `_q_birth` symbol exists in `models/autonomous_native_reader.py`; birth assimilation is in `StreamingPhysicalDecoder.decide_current` and branch replay is in `_replay_candidate`. I did not inspect report scores or treat the seven-class evaluation as completed. No Python source was edited and no simulation or test was run.

## Applied correction and verification (4 December 2026)

After the interrupted development shell had stopped, the optional instant caller was changed to request readout-only scoring. The candidate retains the full old-mode native snapshot through assimilation; on adoption it installs the replacement Gaussian posterior once, sets its physical state, then closes the electrical mode for the next interval. The unchanged null branch also carries a restore snapshot. The producer-compatible `native_replay` and primary response bank are unchanged.

Regression checks cover masked/correlated Gaussian updates, unchanged voltage rows, branch-current-only changes, snapshot restoration, neutral likelihood, competing input hypotheses, and the order of posterior installation before closure. The targeted suite passed (17 tests), and the complete suite passed (409 tests). The independent producer-trace experiment described above is still unexecuted; these component checks are not an end-to-end accuracy result.
