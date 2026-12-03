# Joint finite-covariance predictive estimator

This note describes the earlier candidate-window component in
`models/joint_window.py`. The shared-window successor is specified separately
in [shared_window_estimator.md](shared_window_estimator.md); its timing and
amplitude formulas must not be substituted for the earlier implementation.

This note specifies a local online estimator for a new generator input under
accepted network and input history. Its probabilities are conditional on that
history, the registered response catalogue, fixed training-data estimates, and
the local candidate window. They are not a globally optimal multiple-hypothesis
tracker or a Bayesian stopping guarantee.

## Observation coordinates and trend nuisance

For PMU \(j\), let \(\mathcal I_j\) be the report indices actually received in
the current window. Unwrap voltage and current angles over those available
samples, divide each channel by its registered scale, and remove a
channel-specific deterministic intercept and slope. The channel scales, in
the fixed channel order, are \((1.5\cdot10^{-3},1.5\cdot10^{-3},5,
1.2\cdot10^{-2})\); angles are unwrapped in their native units before scaling.
If \(X_j=[\mathbf 1,t]\)
and \(Q_j\) is an orthonormal basis for its left null space, the retained
coordinates are

\[
z_{j,c}=Q_j^\top (y_{j,c}/s_c)_{\mathcal I_j},\qquad
Q_j^\top Q_j=I,\quad Q_j^\top X_j=0.
\]

Channels with fewer than three available samples contribute no coordinates.
The per-report mask is applied before whitening and covariance restriction.
The projection supports either 31 spatial coordinates (the historical
default) or all 32, including PMU 39 current phase. Orthonormal projection
preserves identity covariance for standardized white noise. The trend is a
deterministic nuisance removed by quotienting; estimating it does not add an
independent forecast-error term.

## Recovery and covariance

Let \(\mathcal H\) contain accepted native inputs, their onset and removal
times, and their amplitude priors learned from the training trajectories. An input response is
the native application response minus its native removal response when a
removal is known. The history mean is

\[
\mu_{\mathcal H}=\sum_{i\in\mathcal H}\bar a_i g_i,
\]

and its finite predictive covariance is

\[
\Sigma_{\mathcal H}=\rho I+B\Lambda B^\top+
\sum_{i\in\mathcal H}\sigma_{a_i}^2g_i g_i^\top .
\]

The first two terms describe free post-clear motion; the last integrates
independent finite amplitude uncertainty for remembered inputs. Every new
window is evaluated against the accepted history available at that time.
It does not inherit a posterior from a previous, overlapping window.

### Parent-cluster physical covariance

For parent (g), with eligible post-clear windows (X_g\in\mathbb R^{n_g\times d}),
form its uncentered second moment (C_g=X_g^\top X_g/n_g). Let

\[
S=G^{-1}\sum_{g=1}^G C_g,\qquad
T=I+P^\top P/m,
\]

where rows of (P\in\mathbb R^{m\times d}) are standardized physical response
increments. The plug-in cluster variation and shrinkage weight are

\[
\beta=\frac{\sum_g\lVert C_g-S\rVert_F^2}{G(G-1)},\qquad
\lambda=\operatorname{clip}_{[0,1]}
  \left(\frac{\beta}{\lVert S-T\rVert_F^2}\right).
\]

If \(S=T\), set \(\lambda=0\). The covariance is

\[
\Sigma_{\rm free}=(1-\lambda)S+\lambda T
=\lambda I+\left[(1-\lambda)S+\lambda P^\top P/m\right].
\]

Diagonalize the bracketed residual matrix and retain at most its 64 largest
nonnegative eigenmodes as \(B\) and \(\Lambda\), with
\(\rho=\max(\lambda,10^{-8})\). This rank-64 truncation is the
Eckart--Young approximation for that residual matrix in Frobenius norm; it is
not a globally optimal covariance estimator. Report the discarded residual
trace and eigenvalues as diagnostics; do not fold them into \(\rho\). The shrinkage ratio is a plug-in Frobenius-risk
choice within this one-parameter convex class under an independent-parent
sampling assumption. It is not a universal covariance estimator.

## Local response evidence and amplitude estimate

For family \(f\), source \(s\), and discrete onset/alignment offset
\(\delta\), let \(g=g_{f,s,\delta}\), \(r=z-\mu_{\mathcal H}\),
\(q=g^\top\Sigma_{\mathcal H}^{-1}r\), and
\(d=g^\top\Sigma_{\mathcal H}^{-1}g\). A positive new-response amplitude
has prior \(a\sim\operatorname{HalfNormal}(\tau_f)\). Its integrated
evidence ratio against the same no-new-response predictive density is

\[
\log B_{f,s,\delta}=
\frac{\tau_f^2q^2}{2(1+\tau_f^2d)}
-\frac12\log(1+\tau_f^2d)+\log 2+
\log\Phi\!\left(\frac{\tau_fq}{\sqrt{1+\tau_f^2d}}\right).
\]

The conditional amplitude posterior is a normal distribution truncated at
zero. With

\[
m=\frac{\tau_f^2q}{1+\tau_f^2d},\qquad
v=\frac{\tau_f^2}{1+\tau_f^2d},
\]

its conditional MMSE estimate is

\[
\widehat a_{f,s,\delta}=m+\sqrt v\,
  \frac{\phi(m/\sqrt v)}{\Phi(m/\sqrt v)}.
\]

This minimizes squared amplitude error conditional on that response
hypothesis being correct. It is not an unconditional amplitude estimate
after source-selection error.

Offsets are marginalized for the electrical integrity rival, which evaluates
its registered alignments at offsets 0 and 1. Torque birth follows a different
online rule: candidate onsets are scanned every two reports, and a birth is
scored in the PRE window at that candidate time. There is no torque offset
mixture in this implementation. The torque family uses a uniform prior over
registered generator sites; its amplitude is relative to the native 0.10 pu
bank dose. Load amplitude is relative to its native 0.10 load-fraction step.
The estimator first compares prior-weighted family evidence. Conditional on a
torque birth, it selects the maximum-evidence source; that conditional source
MAP is not a joint MAP over all families and sites. Electrical family and site
are selected jointly after marginalizing the registered offsets. Conditional
amplitude MMSE is defined only for the response hypothesis under consideration.

## Competing explanations and registered priors

The local mixture compares a new torque input against continuation of
accepted inputs, ending an active input, a current load change, instrument
bias, and a pending recent electrical intervention. Current configured
family masses are

| Family | Active input | No active input |
|---|---:|---:|
| Continue accepted history | 0.75 | 0.80 |
| End active input | 0.05 | 0 |
| Current load or pending electrical event | 0.10 | 0.10 |
| New torque birth | 0.05 | 0.05 |
| Instrument bias | 0.05 | 0.05 |

When no input is active, the unavailable end mass is assigned to
continuation. The load-family mass is split equally between the current
native-load bank and the pending-electrical bank when the latter is enabled.
New positive current-load amplitudes use the training-data half-normal scale;
remembered load amplitudes use the training-data mean and variance as part of the
accepted-history state.
Within the pending bank, fault, line, and load families receive equal mass;
each family divides its mass uniformly over sites and its registered
one-to-three-report support, alignment, and sign variants. Its responses
represent transitions in the newest reports, before the four-report
electrical decision is available. This rival reduces attribution of a
recent fault, line change, or load step to an earlier torque hypothesis.

For each alternative \(h\), let \(Z_h\) be its evidence relative to the same
continuation reference. The local birth-versus-rival factor and posterior
odds are

\[
BF_{b:r}=\frac{Z_b}{\sum_{h\ne b}\pi_h Z_h/(1-\pi_b)},\qquad
\frac{\Pr(b\mid z,\mathcal H)}{\Pr(r\mid z,\mathcal H)}
=\frac{\pi_b}{1-\pi_b}BF_{b:r}.
\]

The model is conditional on accepted history and plug-in training-data parameters.
The half-normal integrals are exact only within each stated local Gaussian
response model. Sequential windows overlap, and the publication threshold
and peak rule are separate calibrated decisions. Electrical family and site
are selected jointly only under the local model after offset marginalization;
the torque-source MAP is conditional on a birth-family decision. Neither this
local Bayes factor nor the family/source decisions and publication gates are
globally Bayes-optimal for stopping.

## Instrument association and timing

A 38-report association horizon may combine a physical torque source and
a concurrently lost PMU into a mixed physical/instrument label. This
association is distinct from detection and publication: those timestamps
remain the observed online times, and the event ledger is immutable after
publication. The association does not extend the physical response model
or make the loss itself a torque measurement.

## Online procedure

1. Read the current prefix and per-report PMU mask; unwrap available angles.
2. Apply channel scales and project out each channel's deterministic linear trend.
3. Form the finite free-motion covariance and add accepted-history amplitude covariance.
4. Integrate response amplitude; marginalize electrical alignments 0/1. Scan torque births at the configured two-report cadence in the PRE window.
5. Compare prior-weighted family evidence; conditional on torque birth, choose its source by MAP. Select electrical family/site jointly after offset marginalization; compute conditional amplitude MMSE if needed.
6. Update accepted input history and the separate 38-report PMU-loss association.
7. Apply the calibrated local-peak publication rule; retain observed detection/publication times.

## Relation to multiple-hypothesis tracking

This is a specialized finite-window predictive comparison inside a
multiple-hypothesis tracker. Its practical structure keeps native network
responses, free-recovery covariance, accepted-input continuation/removal,
recent physical interventions, and observation-map uncertainty in one
local likelihood. A multiple-hypothesis tracker with the same correct
response models and priors can represent the same histories; this
formulation does not establish a general novelty or superiority claim. It
specifies a physically constrained way to compare them.
