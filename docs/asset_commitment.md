# When to commit to a PMU event location

A bus estimate can change during the interval in which the event family stays above threshold. The previously frozen reader counted five successive wins of the family. Only the final report determined the source, and an active line-opening alarm could inhibit an opening on a different branch. The new reader compares possible sources using a common past and makes the timing and location requirements explicit.

## Source evidence

Consider a candidate onset $\tau$ and an asset $s$. The terminal map fixes the signs and locations of the voltage and branch-current observations. For each torque signature the reader measures disjoint four-report bins after $\tau$, referenced to a pre-onset bin. At report $k$ it uses up to seven completed bins. Given the pre-onset measurements, the frozen continuation model gives the mean and covariance of these observations if the preceding dynamics continue. Denote their residual by $r_m$, the conditional covariance by $S_m$, and the sampled intervention response by $g_{s,\tau,m}$, where $m$ is the number of completed bins.

For a fixed shape and onset the increase in maximized Gaussian log likelihood is

$$
G_{s,\tau,m}=\hat a\,g^\top S_m^{-1} r_m-\tfrac12\hat a^2 g^\top S_m^{-1} g,
\qquad
\hat a=\operatorname{clip}_{[0,2]}\frac{g^\top S_m^{-1}r_m}{g^\top S_m^{-1}g}.
$$

As time advances, a fixed onset acquires new bins. Recomputing the joint score at its current horizon uses each bin once. The corresponding covariance submatrix retains correlations across bins and terminals. Searching over proposed onsets and response shapes gives each generator a score and a gap to its closest rival. The mixed diagnosis also requires an observed loss edge and reports the instrument and generator together.

## Publication

At each decision time the frozen logistic readout supplies a working log score $b_c$ for each eligible family $c$. We assign the quiet reference score zero. The family contrast is $d_c=b_c-\log\sum_{j\ne c}\exp b_j$, including quiet in the competing sum. A short trailing average of bounded contrasts measures sustained support. The average avoids interpreting overlapping PMU windows as independent likelihood factors. Publication requires a supported current candidate, sufficient family contrast, and, for a mechanical or mixed event, sufficient elapsed observation and source margin. The publication time charged by the scorer is the actual return time of the decision. The estimated onset is recorded separately.

The fitted rule evaluates every three PMU reports. It clips the family contrasts to the interval from −12 to 12 and requires a mean of at least 4 over five decisions, with positive contrast at the current decision. For pure torque and torque with PMU loss, the inferred onset must already be at least 9 reports (0.30 s) old and the best source must lead by at least 2 score units. Each generator's score is the maximum over its eligible shapes and onsets minus the logarithm of its template count and a common catalogue term. These scores have no direct interpretation as posterior probabilities.

A declaration carries its family, physical source and, for a mixed case, the affected instrument. A different branch with a sufficiently separated inferred onset can generate a second opening while the earlier branch is still marked active. The duplicate window spans 28 reports for two onsets of the same class and 10 across classes. An emitted identity rearms after 15 consecutive decisions below the release threshold (the family cut minus log 2). These choices define a calibrated stopping policy. Exact likelihood maximization applies to the conditional amplitude calculation with a fixed signature and covariance.

Classical multihypothesis sequential tests motivate continuing while alternatives are hard to separate. Joint changepoint detection and identification also distinguishes the cost of a false alarm from that of naming the wrong source. The PMU reader uses empirical family scores, overlapping observations and a deadline. Its tradeoff is measured on complete streams. [Baum and Veeravalli](https://vvv.ece.illinois.edu/papers/journal/mhyp.pdf) · [Tartakovsky](https://arxiv.org/abs/2102.01306)

## Validation design

Only the historical 73-record internal calibration set selects the operating point. Four operating blocks are also held out in turn within this set to measure sensitivity to threshold selection. The 50-event panel that exposed the original publication errors is retrospective. The new development experiment compares frozen readers in separate passes with four fixed CPU lanes, 30 reports per second and a 1.5-second FIFO delivery deadline. Every scheduled event in each successfully integrated trajectory counts in detection, family and exact-location rates. The mixed class requires both locations. The seven-class macro-F1 includes misses, wrong labels and unmatched alarms. A failed integration is reported at the generation stage since it supplies no PMU trajectory for any reader. [Decision protocol](../reproducibility/asset_decision/decision_protocol.json) · [Design amendment](../reproducibility/asset_decision/design_addendum.json)

All 144 preset operating points exceeded the calibration limit of seven extras. The prespecified fallback selected one with nine extras, 52/73 exact diagnoses and macro-F1 0.731. Reselecting thresholds with each operating block excluded yielded 54/73 exact, macro-F1 0.762 and ten extras across its four held portions. Both are internal, report-clock calibration results.

The predecessor had six calibration extras and the forest had two. The top-level `budget_rule` text in the sealed timing manifest describes the target imprecisely. The numeric entries in `calibration_selections` give the actual operating points and flag the proposed point as over budget. The three methods therefore share an exposure and a delivery deadline, with different achieved false-alarm rates.

The new panel has 53 streams of 24 s, representing 37 physical integrations and 16 additional measurement views. Five operating histories were scheduled. Eight of the 45 attempted integrations failed in one fault history, which supplied only a quiet physical trajectory. All 18 attempts in the separately specified post-clearance stratum succeeded. Paired differences before the second intervention were zero in all 28 comparisons. The completed event counts for fault, opening, shaft input, load, loss, mixed and corruption are 25, 25, 16, 4, 3, 10 and 3. The archived combined receipt records both the failed integrations and the exact bytes used by the readers. [Generation receipt](../reproducibility/asset_decision/combined_receipt.json)

## What happened at publication

| Frozen reader | Detected / 86 | Family / 86 | All sites / 86 | Seven-class macro-F1 | Extras |
|---|---:|---:|---:|---:|---:|
| Prior calibrated profiles | 47 | 47 | 40 | 0.777 | 2 |
| Accumulated source score and separate stopping margin | 45 | 43 | 30 | 0.604 | 0 |
| Refitted ExtraTrees | 56 | 56 | 44 | 0.636 | 0 |

All 159 replays completed. Each of the 28 pairs with identical observations before the second intervention produced identical pre-intervention declarations for each of the three methods. Both extras from the prior reader occurred after the last scheduled event ended. The proposed rule gained zero and lost ten previously exact events. It kept exactly the same numbers of correct sites in the five other classes. All ten losses were mechanical: the prior reader located 4/16 pure shaft inputs and both sites of 6/10 mixed events, and the new rule located zero in both groups. The 37 trajectories and their overlays share only a few operating histories; comparisons here describe these streams. [Independent event-level recount](../reproducibility/asset_decision/held_comparison.json)

We held the prior family and publication report fixed and changed only the source calculation. The accumulated score gave 5/16 instead of 4/16 on pure torque, and 5/10 instead of 6/10 on mixed events. Total exact stayed at 40/86. Keeping the new stopping times yielded 30/86 with either source score. On the previously examined 50-event panel the four combinations (old stop/old source, old/new, new/old, new/new) gave 41, 39, 34 and 34 exact. On the broader, previously examined 121-event development panel the numbers were 104, 101, 86 and 86; extras rose from eight at the old stops to eleven at the new stops. These fixed-stop swaps use report time and retain all family declarations. [86-event source swap](../reproducibility/asset_decision/diagnostic_held.json) · [50-event diagnostic](../reproducibility/asset_decision/diagnostic_historical.json) · [121-event diagnostic](../reproducibility/asset_decision/diagnostic_expanded.json)

We also queried the causal rankings at seven predetermined offsets from the scheduled second onset. The end-to-end readers never receive that onset. At 0.50 s the prior ranking gives both mixed sites correctly in 9/10 cases, compared with 5/10 for the accumulated ranking. At 0.90 s the accumulated ranking is right in 8/16 pure and 6/10 mixed events, but none of those correct leaders clears the fitted margin of two. At 1.30 s its mixed candidate is unavailable in all ten cases. An intermediate correct rank measures information in the signal; it earns no credit as a delivered alarm. The accompanying figure reports the fraction correct at each query time, rather than cumulative detection probability. [Source evidence over time](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/releases/download/sequential-asset-decisions-20261204/source_evidence_timing.pdf)

For both profile readers the independent elapsed-time counts match the corresponding report-time counts in this panel. Dropping computation and queueing from the scoring clock recovers none of the ten lost diagnoses.

In a retrospective control we retained the falling availability edge for 45 reports and centered the mixed-event onset search on that observation. At the eight previously delivered mixed alarms, the reader kept the same family, publication report and PMU. Changing the generator fixed one diagnosis and spoiled two, reducing exact mixed diagnoses from six to five across all ten scheduled episodes. At 1.30 s, querying the most recent loss across all observed terminals kept the correct generator among the candidates in 10/10 episodes, up from 0/10. It ranked the correct generator and instrument first in only 3/10. Five of six bus-35 pulses ranked at bus 36, and one ranked at bus 38. This identifies two distinct failures: losing the instrument history and confusing the generator even when that history is available. [Loss-edge experiment](../reproducibility/asset_decision/latched_source_audit.json)

The remaining question is whether a source-specific contrast trained across operating histories can distinguish bus 35 from its rivals during recovery. For fixed conditional means $g_i,g_j$ and common covariance $S$, the log likelihood ratio is $(g_i-g_j)^\top S^{-1}[r-(g_i+g_j)/2]$. It identifies the voltage and current directions that distinguish two sources at the same elapsed time. Testing this contrast would require learning the responses under different durations and PMU availability on training trajectories, then retaining the prior family decisions during the source comparison.

## Reproduction

Start at the Git revision indicated in the release. Install the pinned runtime using the repository instructions and unpack the evidence archive at the repository root. Its internal `bundle/HASHES.json` authenticates the PMU arrays, model weights, decisions, generator receipts and fit records. To verify a previously collected replay on any host, run the following commands. They recount events directly from the sealed alarms, and write to a fresh output path.

```sh
python -c "from pathlib import Path; from cli.asset_replay import verify_bundle; print(verify_bundle(Path('asset-decisions.zip')))"
python scripts/recount_asset_decisions.py --output output/asset_decision/recount-local.json
```

For a timed repeat on the specified CPU lanes, run `python cli/asset_replay.py --output output/asset_decision/replay-local`. Each method processes the full 720 reports of every stream. The FIFO simulation uses real arrivals and charges queueing and computation through the return of each call. Model construction precedes the first arrival. Timing can vary with the machine. To repeat the timing-independent source swap at the same decisions, run `python scripts/asset_policy_diagnostics.py new --output output/asset_decision/source-swap-local.json`. The estimates receive only the observed prefix. The scheduled onset enters only the retrospective scoring of query times. The scripts preserve existing output files.
