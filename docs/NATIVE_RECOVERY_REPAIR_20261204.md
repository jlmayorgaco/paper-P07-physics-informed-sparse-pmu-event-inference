# Repairing native recovery inference

This work concerns the autonomous state/input implementation of
`MET_BAYES_GRAFO`. It does not replace the response-bank results in the article.
The scientific release gates remain open until the complete development,
independent test, elapsed-time comparisons and robustness studies pass.

## Correctness before threshold changes

Two native execution differences were established by regression tests.

1. Updating `Line.u` must propagate its effective equation status `ue`, and a
   topology change must refresh ANDES connectivity. Manual `itm_step` does not
   perform the producer's `do_switch` connectivity refresh. For example, opening
   2–30 changes the isolated-bus residual convention. This is also a simulator
   convention: zeroing an island's equations is not an unrestricted physical
   Kirchhoff model of an energized island.
2. A reversible hypothesis needs the limiter memory and TDS iteration context,
   in addition to differential/algebraic vectors and inputs. A stale antiwindup
   latch could clamp a restored state before the next Newton step. The augmented
   checkpoint restores the discrete arrays in place before the residual update.

The causal regression evaluates a fault, restores the checkpoint, evaluates a
line opening, restores again and repeats the fault. Differential states,
algebraic states, measurements and discrete runtime state agree with the first
fault replay. Capturing the required runtime fields is preplanned after setup;
it does not copy the whole ANDES system.

The frozen base adapter remains unchanged. Repairs live in the augmented adapter
and retain the earlier failed development records.

## A physical alternative for electrical clearance

The experimental `--topology-end-policy instant` path compares continued fault/open-line
operation with instantaneous clearance at the current report. It evaluates the
same available observations, covariance and Gaussian arrival distribution under
both alternatives. Adoption replaces the open report likelihood with the closed
one and preserves the number of assimilated reports, physical state uncertainty,
input cross-covariances and native limiter memory. It publishes no new alarm.

For positive integer TRAIN durations \(D_i\), the geometric maximum-likelihood
hazard is

\[
 h=\frac{n}{\sum_iD_i}.
\]

Each physical parent contributes once across measurement-integrity views. The fit
contains 67 faults and 62 openings; the per-report hazards are approximately
0.03099 and 0.02438. They impose neither a maximum duration nor forced clearance.
At most one mode end is represented per report. With active-mode hazard odds
\(o_j=h_j/(1-h_j)\), persistence receives weight
\(1/(1+\sum_j o_j)\), and ending mode \(j\) receives
\(o_j/(1+\sum_j o_j)\). New torque, load and corruption hypotheses remain rivals.

This is an explicitly local approximation. It does not integrate all possible
clearance times or simultaneous changes. The current arrival state has been
predicted under the open mode. For a monitored line, the archived producer can
restore its tagged current readout one report before the post-switch voltage
trajectory. The physical branch may therefore decide on the following report;
the helper's readout-only alternative is available but not adopted by this path.
This variant failed the selected elapsed-time development comparison (17/33
exact, 193 extras, four failed records) and is not promoted. Three failures
exposed an observation-only API incorrectly requiring a flow operator; that code
error was repaired separately. The unfavorable recorded result is retained.

## Clearance within the common replay history

The subsequent `native_replay` policy proposes ends only for accepted active
electrical modes. It uses the existing causal discontinuity/availability screen,
but does not require clearance to resemble a sign-reversed opening template or
pass that template's explained-energy gate. Each proposed end is replayed from
the same pre-end posterior as continuation, with both supported report
alignments. Its predictive density is compared with new physical inputs and
continuation over the common data prefix. Thus a four-report end explanation
does not compete using only the last report's density.

If the accepted mode began after report \(a\), a geometric end prior assigns an
end after \(\tau\) probability \(h(1-h)^{\tau-a-1}\). Dividing by survival through
report \(k\) gives the relative weight

\[
 \frac{\Pr(\kappa=\tau)}{\Pr(\kappa>k)}
 =h(1-h)^{-(k-\tau+1)}.
\]

These weights are not renormalized over the proposals selected for computation.
Unproposed onsets are still a limitation of the screening approximation.
Changing a hypothesis prior does not establish a false-alarm guarantee.
The graph certificate is enabled only with this policy, a matching pinned case
hash, a complete controller audit, and no available monitored open branch whose
tagged boundary readout could violate the simple observation graph.

## Structural indistinguishability

The graph certificate gives BF=1 only when a fault cannot influence any
available voltage/current channel under the current topology and audited control
signal paths. Unknown controller links disable
certification. A change in an assigned noise covariance is not physical evidence
for a fault in a disconnected, unobserved component. See
[the certificate assumptions](graph_observability_certificate.md).

## Evaluation sequence

The first paired diagnostic replay holds the inspected CAL records, FIFO clock,
CPU lanes, amplitude priors and noise fits fixed, and corrects native checkpoints.
The second enables the rejected instantaneous path. The third uses common-history
replay and structural screening, with a mathematically equivalent observation
factorization optimization. These are selected
engineering cases, not independent population estimates. Complete CAL and a new
sealed test follow only if development satisfies the declared accuracy/alarm
contract. A failed variant remains recorded and is not promoted to the article.

## Measured outcome

All rows use the same 24 inspected CAL records and 33 scheduled events, four
fixed CPU lanes, FIFO delivery and a 1.5-s elapsed deadline. These deliberately
difficult engineering cases are not a balanced population evaluation.

| Development execution | Detection | Family | Exact | Macro-F1 | Extras | Failed records |
|---|---:|---:|---:|---:|---:|---:|
| Corrected native checkpoints; template clearance | 22/33 | 21/33 | 21/33 | 0.611 | 88 | 0 |
| Instantaneous clearance experiment | 18/33 | 17/33 | 17/33 | 0.594 | 193 | 4 |
| Common-history clearance and structural screen | 13/33 | 12/33 | 12/33 | 0.470 | 72 | 0 |

The third execution reduces extras but loses timely diagnoses. It fails the
joint acceptance criterion and is not selected. Both new clearance policies
require an explicit experimental option; a prior file alone cannot enable one.

A counterfactual rescore of the *same sealed alarms*, using the decision report
instead of actual return time, gives 32/33 exact and 77 extras for the first
execution, and 31/33 exact and 52 extras for the third. These are timing
diagnostics, not faster reruns or operational results. Computation delay and
false declarations remain separate unresolved problems. Speed alone cannot
reach macro-F1 0.96. A threshold change has not been shown to preserve second
input detection while satisfying the alarm budget.

The complete record with a false fault while a generator line is open,
ambiguous recovery inputs and source-specific clearance timing need a common
calibrated predictive model. Component algebra and passing software tests
cannot substitute for that calibration and independent validation.

The [archive](../reproducibility/native_seven_development/recovery_comparison/receipt.json)
contains every prediction row and exact source/parameter ZIP. The
[delivery diagnostic](../reproducibility/native_seven_development/delivery_diagnostic.json)
retains both clocks without altering the originals. The distinct complete-CAL
experiment remains [105/121 exact with 102 extras](NATIVE_SEVEN_RESULTS_20261204.md).

To reconstruct the timing diagnostic from public artifacts:

```powershell
python scripts/diagnose_native_delivery.py `
  --runs reproducibility/native_seven_development/recovery_comparison/clock_preflight_discrete08 `
         reproducibility/native_seven_development/recovery_comparison/clock_preflight_replayed_end10 `
  --design reproducibility/native_seven_development/calibration_context06/design.json `
  --output output/reconstructed_delivery_diagnostic.json
```
