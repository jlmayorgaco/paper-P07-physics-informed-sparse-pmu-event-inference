# Attributing a second intervention during recovery

The reader receives eight streams of voltage, branch current and availability at 30 reports per second. It estimates a new physical input, a lost or biased instrument, or a simultaneous torque pulse and instrument loss. Its reference hypothesis continues the preceding trajectory. The training and timing commands below reproduce a development comparison on the IEEE-39 ANDES case.

## What each candidate predicts

At decision report $k$, the reader averages groups of four reports. Four past groups establish the local phasor reference and seven subsequent groups supply the comparison window, all ending by $k$. The last past group is the reference. The vector $p$ contains the other three past increments, and $y$ contains the seven subsequent increments. The same mask applies to every physical rival. Unavailable streams and current phase at PMU 39 contribute no phasor evidence. The availability edge remains an observation in its own right.

Quiet intervals and intervals following clearance in TRAIN give joint working moments for $(p,y)$. The fit uses one copy of each physical parent and shrinks its covariance towards its diagonal. With these moments restricted to available channels, the Gaussian continuation forecast and its uncertainty are

$$
  \mu_0=\mu_y+\Sigma_{yp}\Sigma_{pp}^{-1}(p-\mu_p),\qquad
  S=\Sigma_{yy}-\Sigma_{yp}\Sigma_{pp}^{-1}\Sigma_{py}.
$$

For a candidate family, asset, onset and response shape, let $g$ be the predicted change in those same observations. The native ANDES catalogue supplies responses to a fault, a line opening, a shaft torque and a load change. It uses the grid equations and oriented measurement terminals. A second shape is available at sites with paired TRAIN simulations. For that shape, subtract the continuation-only arm from the intervention arm at the same operating point and noise draw, normalize the strength, average within each history, then average across histories. This uses the control arm only when fitting. At inference the reader sees one stream and estimates its continuation from the past.

Writing $r=y-\mu_0$, the profiled gain for a positive intervention multiplier constrained to $[0,2]$ is

$$
  \hat a=\operatorname{clip}_{[0,2]}
       \frac{g^\top S^{-1}r}{g^\top S^{-1}g},\qquad
  G=\hat a g^\top S^{-1}r-\tfrac12\hat a^2 g^\top S^{-1}g .
$$

A zero-norm signature contributes zero gain. The reader evaluates seven possible onsets in four-report increments. The physical profile score uses the largest gain adjusted by the log number of sites and the log number of available shapes/onsets at that site. The subtraction corresponds to using the largest term of a discrete uniform mixture. Amplitude profiling and retaining its largest discrete term give an approximate score. Optimality applies to the fixed-signature conditional amplitude fit under its specified covariance.

A biased instrument predicts a joint increase in its voltage and current magnitudes. A PMU loss supplies a flag-edge score estimated from TRAIN. For a mixed diagnosis the same loss must accompany a supported torque onset within ten reports. It carries two sites. For supervised calibration, one-vs-rest logistic regressions learn how each family's scores, margins to rival sites and strength estimates relate to its labelled onset windows. All regressions receive features from all competing families. They do not receive bus IDs or simulator state at inference. Their scores are discriminative estimates.

The reader evaluates the candidates every three reports and emits the winner after five consecutive wins above its calibrated operating point. It suppresses another label whose inferred onset is within ten reports of an already published one. An active class rearms after fifteen below-threshold decisions using a log-score drop of $\log 2$. These publication rules and the finite windows are engineering choices. The calibrated-profile reader and its physical-profile comparator share them. The historical bank retains its original gates. The refitted ExtraTrees control retains its own publication policy and shared physical source rankers.

## Experimental units and interpretation

All descendants of a matched physical history stay in a single partition. Only training blocks supply the conditional moments, response corrections and classifier coefficients. A separate internal group of historical TRAIN blocks sets the operating points. The new development panel contains repeated initial events across rival arms. Counts therefore describe streams processed under the written design. Repeated views of one physical trajectory do not provide independent estimates of population accuracy. The source catalogue contains the two torque assets used to challenge the classifier.

The channel analysis uses the scheduled time to construct diagnostic windows. The end-to-end replay accesses measurements only, charges queue and processing time, and scores all declarations. The diagnostic and replay answer different questions.

The first generator assigned both histories to line openings and coupled site to amplitude. Its [superseded design](../reproducibility/rival_study/v1_superseded.json) is excluded. A subsequent bus-34 fault at the held load scale 1.02 failed to integrate beyond 7.1043 s. The accepted development design used a bus-32 fault at that scale. The [failed condition](../reproducibility/rival_study/v2/failed_conditions.json) remains part of the simulation record. Before fitting, the exported source labels were reconciled to the simulated bus or branch endpoints and the unchanged measurement arrays were checked by SHA-256. [Label mapping](../reproducibility/rival_study/v2/metadata_normalization.json) · [Physical validation](../reproducibility/rival_study/v2/validation.json)

Two earlier applications clarify the design choice. In gravitational-wave astronomy, BayesWave fits a disturbance coherent across a detector network alongside instrument-specific transients. Here a family and a physical asset predict a joint response across the available terminals, while an instrument bias acts at one site. In time-series intervention analysis, the forecast of an untreated trajectory supplies a reference for the observed change. Here the simulator provides matched intervention and continuation arms during development. At deployment, the conditional forecast must reconstruct that reference from the preceding PMU reports. The implementation uses a finite response catalogue and a conditional Gaussian fit. [Cornish and Littenberg](https://arxiv.org/abs/1410.3835) · [Brodersen et al.](https://arxiv.org/abs/1506.00356)

## Which measurements resolve buses 35 and 36?

Each row below fits its own logistic discriminant on TRAIN and evaluates the same twelve held windows. Four contain a bus-35 pulse, four a bus-36 pulse, and four either quiet operation or continued recovery. All three classes have equal weight. The two columns share a detrending operator. The second also projects out a fitted recovery subspace rebuilt for that channel set.

| PMU inputs | Correct before recovery projection | Correct after projection |
|---|---:|---:|
| Voltage magnitude and phase | 4/12 | 6/12 |
| Current phase at PMU 22 | 12/12 | 7/12 |
| Current phases across the retained terminals | 12/12 | 12/12 |
| Current magnitude and phase | 12/12 | 11/12 |
| Voltage and current | 11/12 | 12/12 |

The profiled physical test after projection names the correct bus for all eight torque pulses and assigns a torque to all four controls. Moving its supplied window half a second earlier reduces its balanced accuracy from 8/12 to 1/12; moving it half a second later gives 4/12. These window tests establish that the sampled currents can distinguish the two simulated inputs under the paired design. Their timing sensitivity and control errors matter for continuous monitoring. [Conditional confusion matrices, input hashes and window shifts](../reproducibility/rival_study/channel_diagnostic_corrected.json)

## What the autonomous reader delivered

All readers processed 30 streams at 30 Hz in sequential passes on the same four CPU lanes. Each pass finished without failed records. Inputs comprised 50 scheduled events, including 8 torque pulses and 8 torque-plus-loss episodes, and two wholly quiet 24-second records. The held conditions had load scales 1.02 and 1.06. Fitting used 316 streams and the separate internal calibration used 73. The primary 510-event comparison remains the evidence for the original observer.

| Reader | Detected / 50 | Family / 50 | Exact / 50 | Macro-F1 | Extra |
|---|---:|---:|---:|---:|---:|
| Previous response bank | 37 | 25 | 24 | 0.3842 | 61 |
| Refitted ExtraTrees | 28 | 28 | 16 | 0.4176 | 0 |
| Physical profiles | 27 | 27 | 27 | 0.2332 | 14 |
| Calibrated profiles | 45 | 45 | 41 | 0.9522 | 0 |

The calibrated reader correctly identified every family it reported. It located 14/14 faults, 13/14 line openings, 3/8 torque pulses, 2/2 load changes, 2/2 isolated losses, both sites in 5/8 mixed episodes, and 2/2 biases. Nine scheduled events lacked an exact diagnosis. For each of the nine, the correct source and family won above the threshold at least once within the eligible observation window. The true onset selects that window only for this retrospective diagnostic. [Sealed comparison](../reproducibility/rival_study/observer/comparison.json) · [Candidate trace](../reproducibility/rival_study/observer/delivery_trace.json)

Reconstructing every emitted alarm gives three reasons for the nine losses. Three pure torque episodes and one mixed episode reached only two to four consecutive above-threshold wins for the correct family. Publication requires five. Two pure and two mixed episodes did publish the correct family, but the generator label switched between buses 35 and 36 and the wrong site won at publication. Both affected PMUs were correctly identified in those two mixed calls. The remaining miss was the second opening of a different line. The correct family won ten times in succession, but the earlier line alarm was still active. Six decisions met the persistence rule while waiting for that family to rearm. These counts motivate prospective tests of evidence accumulated over source and onset, and rearming by event identity. The current development data cannot estimate the accuracy of either change. [Publication audit](../reproducibility/rival_study/observer/publication_audit.json)

## Commands

To verify the published elapsed-time results, install the repository dependencies, run `python cli/andes7.py setup` and extract the [development archive](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/releases/download/paired-rival-development-20261204/paired-rival-development.zip) at the repository root. The archive supplies the native and instrumented records, base fitting input, fitted weights, code snapshots, chronological predictions, time measurements and labels for each replay. Use an unused destination for the recount.

```powershell
python scripts/report_rival_study.py --output output/rival_study/recount --tables output/rival_study/recount/tables
python scripts/audit_rival_publication.py --output output/rival_study/recount/publication_audit.json
```

For a new local run, use a scratch checkout with the pinned runtime and only the original expanded input at `output/review_campaign_20261203_changepoint/development_balanced/train`. Extract that directory from the archive. Start with an empty `output/rival_study` for the new physical runs and fits. The generators emit their receipts in the scratch checkout. Elapsed times depend on hardware and competing load.

```powershell
python simulators/rival_development_v2.py
python scripts/rival_separation.py
python simulators/rival_integrity_views.py
python cli/rival_study.py prepare
python cli/rival_study.py fit-trees
python cli/rival_study.py fit-rival
python cli/rival_study.py freeze
python cli/rival_study.py replay
python scripts/report_rival_study.py --output output/rival_study/recount --tables output/rival_study/recount/tables
python scripts/audit_rival_publication.py --output output/rival_study/recount/publication_audit.json
```

The four elapsed passes use the same dedicated logical CPU numbers for the experiment's workers. Host telemetry samples other Python processes during the passes. Threshold selection uses the same ceiling of seven internal calibration extras for the two proposed scores and the refitted forest. This shared calibration target places no bound on the extras observed in a subsequent panel.
