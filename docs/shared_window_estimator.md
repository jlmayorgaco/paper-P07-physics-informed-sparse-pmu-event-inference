# Shared-window development estimator

Implementation: `models/joint_changepoint.py`, selected by the fitted bundle's
`changepoint_decoder` flag through `models/joint_observer.py`. This is a
development successor, separate from the reader behind the article's primary
results. Its current evidence is recorded in
`reproducibility/review_development/audit.json`.

## Why change the temporal model?

Comparing maxima calculated on different windows confounds onset choice with
the observations being explained. An isolated high score also commits a pulse
whose later recovery must be modelled. The replacement compares every candidate
on the same latest 48 reports. Onset, amplitude, source and instrument identity
are nuisance variables or labels of that one local inverse problem.

This does not introduce new sensors, a neural source classifier, or a new
general-purpose Bayesian filtering identity. Its purpose is to retain the
physical response and accepted input history while making the local decision
internally consistent and inspectable.

## Observation and accepted history

Apply `AvailableProjection` to the actual report-availability pattern, unwrap
angles only over available samples, scale the four physical coordinates and
remove each channel's intercept/slope in orthonormal coordinates. The same
projector and observed vector are used for all hypotheses in that call.

For accepted torque, bias and load inputs, construct application-minus-removal
responses from their native catalogues. Use fixed TRAIN prior locations and
variances to form

\[
r=z-\sum_i\mu_i g_i,\qquad
\Sigma=\rho I+B\Lambda B^\top+\sum_i v_i g_i g_i^\top.
\]

The locations and variances are plug-in estimates: torque location is the
TRAIN median and its variance is the sample variance; load and bias use their
recorded TRAIN moments. The history covariance is a Gaussian predictive
approximation. Remembered posterior amplitude point estimates from overlapping
windows are not repeatedly inserted as new independent information. This is
conditional inference given accepted event labels/times, not exact filtering
over every possible event history. Load endings are supplied by `JointLoad`;
the longer decoder does not create a second load-ending rule.

The free-motion covariance uses equal-parent post-fault/opening second moments
with shrinkage toward a fixed physical covariance target. Only 64 residual
eigenmodes are retained; discarded energy and the identity floor are recorded
in the fit receipt. This approximation must be validated under model mismatch.

## Amplitude evidence

For candidate response \(h\), define
\(q=h^\top\Sigma^{-1}r\), \(d=h^\top\Sigma^{-1}h\).
For a nonnegative amplitude with a Gaussian prior of location \(\mu\) and
variance \(s^2\), let

\[
v=(s^{-2}+d)^{-1},\qquad m=v(q+\mu/s^2).
\]

Completing the square gives the evidence relative to continuation:

\[
\log B=-\tfrac12\log(1+s^2d)
+\tfrac12[(q+\mu/s^2)^2v-\mu^2/s^2]
+\log\Phi(m/\sqrt v)-\log\Phi(\mu/s).
\]

The conditional MMSE amplitude is
\(m+\sqrt v\,\phi(m/\sqrt v)/\Phi(m/\sqrt v)\).
`models/positive_gaussian.py` implements numerically stable equivalents,
including the zero-variance limit and negative-tail correction. Tests compare
the formula with independent quadrature and the half-normal special case.

## Labels, timing and decisions

Candidate onsets occupy the last 24 integer report positions. Torque source,
bias PMU and load source are separate joint labels. Onset is integrated before
choosing the label; bias duration is also integrated using the registered
20–60-report prior. A load response has both signs. An active torque source or
biased PMU cannot simultaneously receive another identical birth in this pulse
model. Endpoint hypotheses integrate admissible end times using the same data
and appropriate covariance/log-determinant; accepting one changes history and
does not publish an event.
For bias, endpoint support is the same registered 20–60-report duration
support used at birth; the short integrity head cannot override it with an
impossible early ending. The positive-amplitude model matches the generated
positive magnitude corruptions. Negative bias, arbitrary corrupt packets and
clock attacks require separate observation models and validation.

Registered family masses are continuation 0.75, load rival 0.10, endpoint 0.05,
torque birth 0.05 and bias birth 0.05. When no endpoint is possible, its mass
returns to continuation. Site and onset priors are uniform within each family.
An active bias younger than 20 reports has no admissible endpoint.
For label \(\ell\), the decoder uses

\[
L_\ell=\log\pi_\ell+
\log\sum_\tau p(\tau\mid\ell)B_{\ell,\tau}.
\]

It selects the maximum joint-label mass and declares a torque/bias birth only
when \(L_\ell-\log\sum_{j\ne\ell}\exp L_j\ge\log C\).
CAL selects \(C\in\{1,10,100,1000,10000\}\) by whole-reader event micro-F1,
then fewer extras and larger cost. Local state-only endpoint acceptance uses
posterior odds at least one. These are registered loss/operating assumptions,
not a universal optimal stopping theorem or a false-alarm guarantee.

## Composition and computational boundary

The short electrical/integrity route proposes fault, line and load changes.
The longer decoder assesses torque/bias births and remembers load history.
Availability supplies lost-instrument identity; the existing bounded
association rule combines a concurrent physical input with PMU loss.
Announcements remain immutable. The longer decoder currently abstains if an
accepted electrical transition falls in its candidate-onset aperture. Therefore
arbitrarily overlapping physical events are outside this local model and
require a separate experiment or richer history hypothesis set.
A pure torque announcement waits until its estimated onset plus ten reports,
so the concurrent-PMU-loss aperture can close. This delay follows from the
mixed-event definition: an earlier immutable pure-torque label cannot rule
out a loss that has not yet arrived.

Static response matrices and base inverse products are cached for at most four
availability patterns. Finite history updates use Woodbury algebra and retain
the log determinant. All newly received electrical/availability reports are
processed; the common-window decoder evaluates the latest window once per
call, rather than repeatedly scoring old windows during queue catch-up.
Actual elapsed-time delivery still needs measurement on the full frozen panel.

## What optimality does and does not mean

The evidence integral is exact for the specified local model; amplitude MMSE
minimizes its conditional squared error. Joint-label MAP minimizes local
zero-one label loss before the registered reject decision. Neither result
establishes optimal physical modelling, global multiple-hypothesis tracking,
universal novelty, generalization, or attainment of the accuracy/alarm targets.
Those claims require frozen experiments, not additional algebra alone.
