# Native state and input observer

This development replaces a generic recovery covariance with the state reached
by the actual trajectory. It is not yet the evaluated seven-class reader.
The released event scores and the final blind draw remain unchanged.

## Continuous state and measurement model

`models/native_state_model.py` uses the native ANDES network, machines and
controls. It propagates the nonlinear DAE under explicit accepted electrical
modes and shaft inputs. A correction must satisfy the network and zero-time-
constant equations; a small unconstrained vector in an eigenanalysis state
space need not satisfy those equations.

Write the nonzero-time-constant states as x, the remaining algebraic and
zero-time-constant coordinates as z, and their constraints as r(x,z)=0.
If Jz=∂r/∂z is singular, its left nullspace L implies the feasible tangent
constraint C dx=0, with C=Lᵀ∂r/∂x. Selecting independent coordinates from ker C
is part of the observer, rather than an arbitrary feature reduction.

The audit at the initialized operating multiplier 1.04 found Jz of size
529×529 and rank 509. Its 20 independent state constraints leave a local
150-dimensional tangent among 170 nonzero-time-constant states. The initial
160-state EIG-based construction omitted ten consistency constraints and
failed the first noisy correction. Moreover, the right nullspace affects the
dynamic flow: a pseudoinverse alone is insufficient. The differentiated
constraint C xdot=0 closes that freedom locally. These are numerical findings
at one operating point, not a global rank or observability theorem.

For a fixed local coordinate chart x=(p,d), let z_live contain the nonzero
columns of Jz. The square projection Jacobian

```text
Jp = [∂r/∂d, ∂r/∂z_live]
[∂d/∂p; ∂z_live/∂p] = -Jp⁻¹ ∂r/∂p
```

provides the feasible lift directly when Jp is nonsingular. This follows from
the implicit-function theorem. A fixed choice of free coordinates prevents
silently changing the meaning of filter coordinates between reports. A
factorization can replace repeated pseudoinverses, but must be checked after
changes of mode or active control constraints.

If N spans the remaining algebraic right nullspace and M is the nonzero mass
matrix, its effect on flow is fixed locally by

```text
K = C M⁻¹ f_z N
eta = -K⁻¹ C M⁻¹ f
```

with the appropriate particular algebraic response included in f. In this
probe K has rank 20 and condition number 17.24. This closure is required before
using an electrical sensitivity as a dynamic-state transition. Away from an
equilibrium, derivatives of the constraint tangent can also enter the flow
linearization; equilibrium identities alone do not validate recovery dynamics.

## What the data calibrate

`models/pmu_noise_state.py` keeps the archived reporter's VAR/AR structure and
fits its overall current-noise scales and white voltage variances on 30
independent, wholly quiet TRAIN parents. The resulting 19 latent noise states
retain correlation between consecutive reports. Clipping and quantization
are approximated by a Gaussian realization. This is a calibrated synthetic
measurement model; robustness to a different reporter remains to be tested.

`models/operating_point.py` fits a common initial PQ multiplier from the first
24 current reports. Its GLS covariance includes every temporal lag of the
mean. It does not receive the trajectory's load-scale metadata. The benchmark
guarantees a quiet startup. The reported standard error is conditional on the
known load law and network, and does not cover a corrupt startup or a different
load composition.

## Causal update and input comparison

`models/native_state_tracker.py` carries the physical state, colored noise and
accepted input amplitudes. Per report it:

1. Advances the nonlinear state and propagates covariance with a local tangent.
2. Applies accepted electrical switching at the report boundary, retaining the
   continuous physical state. It does not reset rotors after clearance.
3. Selects available measurement coordinates before forming the innovation
   density; missing PMUs are not replaced by zero observations.
4. Updates the continuous-state moments and projects the physical mean onto
the native consistency constraints.
5. Saves the causal affine model and the pre-observation arrival distribution.

The observation-only path and the full flow tangent have the same measurement
Jacobian. Computing the flow exponential once, retaining a valid projection
tangent and vectorizing the terminal derivatives remove repeated work. They
do not eliminate the measured calculation bottleneck.

New torque and measurement-bias alternatives share that window and arrival
distribution. `models/dynamic_gaussian.py` integrates each scalar amplitude
under its stated Gaussian or positive Gaussian prior. The implementation
shares the innovation factorizations across source/onset alternatives, rather
than running a new full filter for each source.

Accepting an input carries its amplitude and cross-covariance with the network
state. Comparing its possible end times conditions on that same amplitude;
it does not introduce an independent negative pulse. Removing the ended input
retains the physical state and its covariance. Tests compare these likelihoods
and posteriors against separately augmented Gaussian filters.

The Gaussian evidence is exact for supplied fixed affine models. Tangents
evaluated on an EKF trajectory give a local plug-in comparison, not a global
nonlinear Bayes factor. Choosing one accepted branch and discarding others
also does not establish globally optimal multi-hypothesis inference.

`models/native_input_decoder.py` marginalizes all report-aligned onset choices,
using the existing TRAIN-fitted torque/bias amplitude moments. It chooses a
source label against continuation, other source labels and possible input
ends. The action cost remains 1000. Its conditional functional checks and the
remaining false declaration are reported separately in
[the development results](STATE_OBSERVER_RESULTS_20261203.md).

The ANDES export stores the coincident sample before the timed electrical
switching action. Applying a supplied mode to that sample instead produces a
large artificial innovation. The tracker supports explicit sampling before
or after a switch; the diagnostic uses the verified export convention. An
autonomous reader must estimate both the event time and this observation
relationship from its calibrated measurement interface.

## Reproduce the development checks

Restore the existing development bundle and pinned runtime first, as described
in the README. Existing outputs are preserved; use a new destination for a
new fit.

```shell
python cli/native_observer.py fit-noise --train output/review_campaign_20261203_changepoint/development_balanced/train --structure output/reproducibility/runtime/data/andes_reference/stochastic_model.json --output output/my_state_check/noise_fit.npz
python cli/native_observer.py build-op --output output/my_state_check/operating_point_bank.npz
python scripts/recapture_state_reference.py --help
python scripts/audit_native_state_tangent.py --output output/my_state_check/state_tangent.json
python scripts/diagnose_native_observer.py --row 13 --reports 35 --output output/state_input_observer_20261203/new_quiet_check.json
python scripts/diagnose_native_observer.py --row 86 --reports 570 --decode-inputs --output output/state_input_observer_20261203/new_input_check.json
python scripts/verify_native_development.py
```

The diagnostic script supplies electrical modes/onsets to isolate state
propagation. Its optional true operating scale and true torque controls are
explicitly marked. Full-state references are used for scoring only. None of
these assisted diagnostics measures autonomous seven-class detection, false
alarms, or elapsed-time delivery.

Promotion requires an autonomous reader to pass complete development, freeze
its code and parameters, and then meet the common-clock blind protocol. A
passing matrix test or a successful assisted trajectory cannot substitute for
that experiment. [Execution contract](STATE_INPUT_PLAN_20261203.md)
