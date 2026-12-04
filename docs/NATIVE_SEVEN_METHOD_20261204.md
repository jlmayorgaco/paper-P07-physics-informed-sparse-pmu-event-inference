# Native seven-class observer: derivation and execution scope

This is the development successor of **MET_BAYES_GRAFO**, implemented through
`models/autonomous_native_reader.py`. It does not replace the frozen response-bank
reader or its primary scores. Helper modules are numerical components of this
observer, not separate competing methods. A successful algebra test or a selected
development example does not establish seven-class accuracy.

## One estimation problem

At each received report, infer a physical source and intervention, an instrument
condition, and the network state conditional on the accepted history. The seven
labels are fault, line opening, finite shaft-input change, PQ-load change, missing
PMU, a physical event with PMU loss, and the specified magnitude corruption. The
current development distribution uses a torque event for its mixed label.
Generator disconnection, arbitrary cyberattacks and multiple simultaneous PMU
failures have not been established by this contract.

Physics supplies the source operators. The native ANDES DAE includes the network,
GENROU machines, governors, exciters and stabilizers. Its algebraic constraints,
including zero-time-constant controller states, leave 150 free differential
coordinates in the local chart. The torque and PQ-load columns are derivatives
of the **global** native residual, not a fitted source classifier. A common
constraint factorization gives the state, input and PMU tangents. Fault and line
alternatives change the actual native mode, including effective branch status.
The graph enters through these network equations and oriented terminal operators;
the implementation contains no learned graph neural network.

In the local chart, folded zero-time-constant equations join the network
algebraics. A constraint solve lifts a free perturbation \(\delta\xi\) into
\((\delta x,\delta z)\), and the differentiated global residual supplies torque
and PQ-load columns. A null algebraic gauge is fixed by requiring the native
flow to remain tangent to those constraints. At nonequilibrium the implemented
flow tangent freezes that constraint geometry; it does not include a general
\(D C[\delta x] f\) curvature correction. Its transition covariance and
validation must therefore cover approximation error rather than treating the
nonlinear DAE prediction as certain.

The local transition and observation equations are

\[
 \xi_{k+1}=F_{q,k}\xi_k+G_{s,k}a+c_{q,k}+w_k,\qquad
 y_k=M_k h_q(\xi_k,a,e_k)+M_k v_k .
\]

The nonlinear native trajectory anchors the affine model. `SampledNativeModel`
discretizes all ten torque and nineteen PQ-load columns together by the same
five trapezoidal substeps used by a native report advance. This matches the
frozen local linear operators; it is not an exact nonlinear discretization or
the same integration grid as the independent record producer.

`M_k` selects received coordinates. Missing frames do not become physical zeros.
Opening a monitored branch does not remove its recorded current coordinates from
one hypothesis while retaining them in a competitor. The archived producer's
tagged zero-current convention is represented separately from its timed DAE
switch. This reporting detail is part of the simulation contract, not a PMU
certification claim.

## Data calibrate uncertainty

The model carries the 19-state colored sensor-noise process. The initial common
load multiplier is estimated from 24 nominal startup reports and the seven-point
operating bank. That multiplier remains a plug-in estimate in the current reader;
its full joint uncertainty has not been propagated through switched transients.

Additional model discrepancy is fitted only on TRAIN parents, using saved native
states and source-independent covariance parameters. Conditional-state diagnostics
must align the initial reference frame. Injecting an absolute state from one
operating point into another creates a baseline error that is not transient model
noise. The training audit preserves the original failed fits and the corrected
state-increment and readout comparisons.

The original native preflights used zero physical process covariance. That is a
deterministic-model assumption, even though the plant and observer have different
substep grids and local charts. A separate transition-error fit compares the
saved TRAIN free state at \(k+1\) with a native one-step prediction from the known
TRAIN state and intervention at \(k\). An equal-parent uncentered second moment
\(Q_x=P^{-1}\sum_p N_p^{-1}\sum_k r_{p,k}r_{p,k}^{\top}\) defines an optional
physical process covariance without a hand-selected inflation factor. The
current recipe conditions that covariance on the accepted electrical history:
normal operation, an active fault, an active opening, and recovery after either.
These contexts follow known interventions; they are not selected from a new input's
candidate source. Normal uses all torque/load training transitions plus pre-event
fault/line transitions (16 parents, 2,548 transitions). Active fault/opening use
four parents and 42/70 transitions; their recovery contexts use four parents and
584/623 transitions. The small number of parents limits this calibration.
Within a continuous-input comparison the process law is shared by all alternatives.
An electrical-mode replay changes its process law and recomputes the complete
Gaussian density, including its covariance determinant.

Approximating deterministic, potentially correlated discrepancies by zero-mean
white process noise is itself a model assumption. It is tested on development before
any independent comparison. When this covariance is used, observation discrepancy
is fitted from **same-state** residuals, so that the one-step dynamic error is not
counted again in the observation covariance.

Current discrepancy belongs in complex coordinates. A small complex-current
error produces an angular error proportional to inverse current magnitude. A
constant inflated phase covariance would therefore blur healthy, high-current
measurements. The development observation map adds learned Cartesian current
discrepancy before converting back to magnitude and phase; the calibrated sensor
noise remains in its original coordinates. Both the predicted mean and the
observation Jacobian follow this map. Its nonlinear Gaussian approximation must
still be tested on complete independent streams.

## Input evidence and retained state

For one fixed source/onset and fixed local affine models, the null-filter
innovation, covariance and gain are shared across alternatives. With input
sensitivity `U`, the recursion is

\[
 U_k^-=F_kU_{k-1}+G_{s,k},\quad r_k=H_kU_k^-+D_{s,k},\quad
 q_k=q_{k-1}+r_k^\top S_k^{-1}\nu_k,\quad
 d_k=d_{k-1}+r_k^\top S_k^{-1}r_k,\quad U_k=U_k^--K_kr_k .
\]

Integrating a Gaussian amplitude prior gives

\[
 \log B=-\tfrac12\log(1+\sigma_a^2d)
 +\tfrac12\left[\frac{(q+\mu_a/\sigma_a^2)^2}{d+1/\sigma_a^2}
 -\frac{\mu_a^2}{\sigma_a^2}\right].
\]

The positive-amplitude model also includes the ratio of posterior and prior
positive-normal probabilities. Neither the covariance determinant nor the prior
normalizer can be replaced by a minimum residual score. Source probabilities
integrate onset alternatives. The state passed to the next epoch retains their
posterior mean, within-onset covariance and between-onset covariance. Collapsing
that mixture to a Gaussian is an explicit moment projection.

An optional subreport timing coefficient is a nuisance parameter, not a second
independent physical force. For torque, let \(\phi\sim\mathcal U[-r,r]\) and write the
local response as \(a(U_a+\phi U_b)\). The second basis begins as the continuous
torque vector field after the onset observation and then propagates freely.
For a fixed \(\phi\), the scalar formula above uses

\[
 q(\phi)=q_a+\phi q_b,\qquad
 d(\phi)=d_{aa}+2\phi d_{ab}+\phi^2d_{bb}.
\]

The source evidence is
\(B=(2r)^{-1}\int_{-r}^{r}B(\phi)\,d\phi\), evaluated by bounded one-dimensional
quadrature. The present generator schedules onsets on the reporting grid; the
reader therefore defaults to \(r=0\), which reduces exactly to the scalar
amplitude integral. Numerical producer substeps may still cause a small response
delay. A previous exploratory preflight used \(r=h/2\); its outcomes remain
separate. Voltage/corruption and PQ-load proposals have fixed fractional phase.
When enabled, the optional timing bank retains the
joint moments of \(c=[a,a\phi]^\top\):

\[
 \bar x=\bar x_0+[U_a\ U_b]E[c],\quad
 P_x=P_0+[U_a\ U_b]\operatorname{Cov}(c)[U_a\ U_b]^\top,\quad
 \operatorname{Cov}(x,a)=[U_a\ U_b]\operatorname{Cov}(c,a).
\]

These moments preserve timing uncertainty without allowing a nonzero birth kick
when the physical amplitude is zero. A Gaussian prior on an independent kick
would define a different, less constrained intervention model. This bounded
phase construction is a post-observation first-order approximation: it omits the
coincident observation effect of a switch before that timestamp. It does not
give an exact likelihood for arbitrary continuous-time onsets on both sides of
the timestamp.

An accepted amplitude is a correlated state coordinate. Removal alternatives use
the same amplitude posterior and preserve its covariance with network motion.
Ending an input removes its force; it does not reinitialize rotor states. A
fixed-prior refinement replays a candidate from its pre-onset arrival state.
Every pass uses the same TRAIN amplitude prior and bounded onset integral.
The expansion amplitude changes only the native reference trajectory. Affine
offsets recenter that trajectory so that the null Gaussian still represents zero
new input; the candidate integral therefore adds the unknown input only once.
The absolute candidate evidence replaces its earlier component before the
posterior action is checked again. This is an iterated local approximation, not
an exact nonlinear marginal likelihood. Reusing a fitted amplitude as a new prior
would count the observations twice.

Fault/line proposals are replayed from a causal checkpoint and compared with
input and continuation alternatives on common observations. The short-window
proposal screens remain computational approximations. A Gaussian density upper
bound can stop an already proposed branch early:

\[
 \log p(y_k\mid h)\leq
 -\tfrac12\{ |O_k|\log(2\pi)+\log\det R_{O_k}\}.
\]

Remaining-report bounds limit omitted mass within the proposed bank. Their upper
masses remain in the decision denominator. This bound does not cover a source
that the earlier proposal screen never included.

## What is optimal, and what is not

For supplied linear Gaussian models and specified priors, the amplitude integral
and conditional filtering recursions are exact. Model-averaged state moments give
the minimum-square-error mean under those models. A specified posterior loss
determines whether to announce a label or continue. These are conditional
properties, not a new proof of Bayesian inference or a global optimum of the
nonlinear switched DAE.

For a new declaration, the implementation requires source posterior odds above
\(C\), after including continuation and rival declarations. This is a one-step
selective decision: correct declaration has loss zero, a wrong declaration has
loss \(C+1\), and deferral has loss one. It gives
\(p_{\max}>C/(C+1)\). The cost is a specified design preference, not an empirically
proved false-alarm guarantee. This rule does not solve optimal sequential stopping
under the delivery deadline; future information and delay costs would require a
separate decision problem. Internal input removal uses an equal-loss model choice
and does not itself publish a new alarm.

Native linearization, candidate screening, onset quadrature and Gaussian moment
projection are approximations. This remains a multiple-hypothesis estimator. Its
intended contribution is the physical construction of those hypotheses and their
state/input uncertainty through recovery and instrument loss. Superiority over
other estimators requires the matched experiments, not the Bayesian label.

## Evidence and the clock

The CPU audit identified slow hybrid cores in the earlier lane allocation. All
readers in a new comparison must use the same declared physical CPU lanes.
Generic model loading is recorded separately; data-dependent startup work remains
inside the delivery clock. The FIFO driver timestamps each returned alarm, while
the older coalesced driver waits for its entire prefix call. Their results must
not be pooled or silently substituted for one another.

Development runs preserve source/parameter archives, complete prediction files,
failures, masks, delivery mode and hashes before scoring. Full-cohort calibration,
an untouched source-held-out test, matched learned controls and robustness studies
remain the required evidence. None of the component identities above demonstrates
the requested 0.96 accuracy or seven-alarm budget by itself.

The six amplitude moments actually consumed by the reader, the TRAIN complex
discrepancy and their original receipts are preserved in
`reproducibility/native_seven_development/`. Their parameter manifest labels them
as development candidates. They were extracted/copied without a new fit or access
to CAL labels. The pinned noise and operating-point banks remain in
`reproducibility/state_observer_development/`.

The contextual development recipe is fixed in
`reproducibility/native_seven_development/contextual/observer_recipe.json`.
It specifies the exact amplitude, observation and transition artifacts, all
algorithm settings, physical CPU lanes and the FIFO clock. Its selected eight-case
engineering preflight completed with eight timely exact diagnoses and zero extras;
that is a reused development subset, not an independent performance estimate.
The complete 120-record CAL replay is a separate experiment.
