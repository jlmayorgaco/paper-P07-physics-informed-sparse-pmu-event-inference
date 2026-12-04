# Internal research note: topology-aware PMU sensor operator

**Status:** mechanism hypothesis and proposed model correction. This note is not a measured method, a causal explanation of the current errors, or manuscript text. No literature review has been completed, so no novelty claim is made.

## Observed result to explain

The sealed `filter_only` closeout at `output/review_revision_20261204/measurement_clock/filter_only/scores.json` reports 112/121 detections, 104 family matches, 92 exact-source matches, and 27 extras. Fault/opening cases were detected as the correct class in 39/39 cases, with 31/39 exact-source matches. These aggregate results motivate a follow-up about channel/operator mismatch; by themselves they do not identify its cause. In particular, the eight fault/opening source mismatches cannot be attributed to the mechanism below without per-case evidence and a controlled comparison.

## Hypothesized mechanism

Let `V_t` be the full network voltage phasor at the producer's voltage sampling instant, and let `B_{q_t^I}` be the branch-current operator for the current-readout topology used at that report. An instantaneous reporting model is

\[
I_t = B_{q_t^I}V_t.
\]

If the voltage and current channels each have the same first-order sensor memory, with `\alpha` the weight on the current sample and `\beta=1-\alpha`, the filtered channels satisfy

\[
\bar V_t=\alpha V_t+\beta\bar V_{t-1},\qquad
\bar I_t=\alpha B_{q_t^I}V_t+\beta\bar I_{t-1}.
\]

Writing `B_t=B_{q_t^I}`, their instantaneous-model residual is

\[
\begin{aligned}
r_t &= \bar I_t-B_t\bar V_t\\
    &= \beta\left[\bar I_{t-1}-B_t\bar V_{t-1}\right]\\
    &= \beta\left[r_{t-1}+(B_{t-1}-B_t)\bar V_{t-1}\right].
\end{aligned}
\]

Thus a topology transition can leave a current-filter transient even when the prior filtered channels were consistent (`r_{t-1}=0`). Filtering and applying a changing topology operator do not commute. An estimator that treats every received report as an instantaneous `B_t V_t` relation may assign that transient to the wrong event or source. This is a plausible mechanism, not evidence that it caused any particular error.

For a scalar toy check, take `\alpha=.65`, `\beta=.35`, `B_{t-1}=2`, `B_t=1`, `\bar V_{t-1}=2.5`, `r_{t-1}=0`, and `V_t=4`. Then `\bar I_t=4.35`, `\bar V_t=3.475`, and `r_t=0.875`; the recurrence gives `.35*(2-1)*2.5=.875`. This is only an algebraic illustration, not a PMU or network simulation.

## Observability and limitations

The published observations retain sparse voltage and current channels, represented schematically by `S_V\bar V_t` and `S_I\bar I_t`. Without the unobserved bus-voltage state, one generally cannot form `B_t\bar V_t` directly from those sparse channels: the current operator depends on endpoint voltages that may not be measured. A topology-aware correction therefore needs the latent network state or a constrained physical model that maps it to all required voltages and currents. It also needs the producer's exact sample-boundary convention: `q_t^I` denotes the operator used for the current readout at report `t`, and must not be implemented as a blanket one-sample shift of the whole PMU record.

The simple recurrence assumes synchronized voltage/current channels, a common scalar filter coefficient, and a known current operator for each mode. Real sensor chains may have different voltage/current filters, channel delays, transfer functions, gain/phase error, or post-filter noise. Any of these can mimic or distort the predicted transient. Filter memory, topology mismatch, PMU timing, and noise must be distinguished in data or calibrated experiments before linking this hypothesis to classification errors.

## Proposed correction within the same Bayesian problem

Keep the event, source, and topology variables in the existing joint inference problem. Augment its latent state with sensor-memory states for the full modeled voltage/current quantities, and evaluate the sparse reports through the current topology-dependent observation operator:

\[
\begin{aligned}
\bar V_t &= \alpha_V V_t + (1-\alpha_V)\bar V_{t-1} + w^V_t,\\
\bar I_t &= \alpha_I B_{q_t^I}V_t + (1-\alpha_I)\bar I_{t-1} + w^I_t,\\
y_t &= \begin{bmatrix}S_V\bar V_t\\S_I\bar I_t\end{bmatrix}+\epsilon_t.
\end{aligned}
\]

The shared-`\alpha` equations above are a first diagnostic model; separate `\alpha_V,\alpha_I` should be considered only if calibration supports them. Model the sensor-memory disturbances `w_t` and report noise `\epsilon_t` with a calibrated covariance structure. Infer or marginalize the sensor coefficient jointly with event/source hypotheses, using an informative calibration prior such as a Beta prior for `0<\alpha<1`; constrain covariance scales with calibration data or regularized priors to prevent noise and filter memory from trading off freely. Offline sensor calibration may set the prior. It must not use event truth, onset labels, or the hidden test record to select `\alpha`.

The value `\alpha=.65` is an **oracle diagnostic setting** for mechanism testing only. It is not an autonomous estimate and must not be described as a learned or available deployment parameter. Autonomous inference would need to estimate or marginalize `\alpha` from training/calibration evidence available to the reader, jointly with the latent state, topology, noise, and event hypotheses. Identifiability and calibration-transfer checks are required.

## Evidence needed before any method or claim

1. Establish the producer's voltage/current channel timing and filtering independently, including whether filter memory is present and whether both channel types share a coefficient.
2. On controlled traces with a known topology transition, compare the instantaneous observation model against the augmented sensor-state model while preserving the sample-boundary operator convention. Include topology-stable controls so extra memory cannot simply absorb ordinary model error.
3. Freeze priors, noise assumptions, and inference settings using training/calibration data. Compare oracle-`\alpha` diagnostics separately from fully autonomous estimation.
4. Evaluate the unchanged sealed panel protocol, report per-case changes in class, source, detection, and extras, and retain all protected artifacts. Do not describe the proposal as a measured method until it has been implemented, frozen, and evaluated.
