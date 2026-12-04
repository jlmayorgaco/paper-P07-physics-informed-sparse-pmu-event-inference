# Joint state and input observer: execution contract

The task remains detection, family classification and exact physical/instrument
localization for the seven registered classes from the same sparse phasor
streams. The registered 1.5-second elapsed deadline and alarm accounting stay
fixed.

## Scientific contract

1. **Problem:** recovery after a cleared fault is currently misread as a new
   mechanical input, and an instrument bias can be announced repeatedly.
2. **Gap:** a typical-motion covariance does not provide the observation-
   conditioned state reached by the actual network trajectory.
3. **Mechanism:** propagate a native electrical/machine state posterior through
   accepted switching and clearance; compare continuation, new input and
   instrument alternatives using normalized innovations on identical data.
4. **Falsifying test:** on paired development trajectories, the observer must
   remain silent after a clearance without a new input, and identify an added
   input at the right source under the same initial condition and noise.
5. **Consequence:** only an integrated reader that passes development and then
   a frozen common-clock held-out experiment can support improved diagnosis.

## Execution order

- Extract the native ANDES DAE Jacobians, mass matrix, dynamic-state ordering,
  algebraic constraints, terminal observation Jacobian and input operators.
  Check the response against the nonlinear plant, including zero-time-constant
  states and calibrated current terminals. Do not substitute a classical
  fixed-emf model for the native controls without identifying that approximation.
- Implement and independently verify causal Gaussian filtering and shared-
  innovation input evidence. A window's arrival prior uses observations before
  that window. State/covariance survive clearance. Missing channels are selected
  before likelihood evaluation. Positive-amplitude truncation and nonlinear
  propagation approximations are identified explicitly.
- Recover full-state references for the three already-examined development
  parents behind the four diagnostic profiles. These replays reuse the exact
  schedules and seeds and add no independent replicates. Hidden states serve
  validation only; the causal reader receives PMU prefixes.
- Validate state prediction with supplied modes/onsets first, then remove that
  diagnostic assistance and integrate causal physical/instrument decisions.
  Fit noise/model discrepancy and decision settings on TRAIN/CAL only.
- Evaluate the complete corrected CAL population and expanded learned controls.
  Preserve all unsuccessful variants and failed simulations. Do not infer
  population accuracy from the four selected functional profiles.
- Freeze code, inputs, learned parameters, thresholds, hardware lanes and
  scoring before issuing a fresh blind seed. Use the existing 30-block
  seven-stream/nine-event-per-block design and paired block-level uncertainty.
- Complete paired measurement-noise/filter and plant-parameter mismatch panels
  on frozen readers. Report all failures, unmatched declarations and measured
  calculation/queueing time. Update the article from sealed outputs only.

## Boundaries

The linear Gaussian filter and amplitude integrals are standard conditional
estimation results. They do not establish general novelty, global optimal
stopping, nonlinear-model correctness, field validation or the requested 0.96
performance. The candidate contribution must be its physical event/instrument
formulation and demonstrated capability under the registered contract.

Current study workspace: `output/state_input_observer_20261203/`. Earlier
published and development results remain distinct and retain their hashes.
