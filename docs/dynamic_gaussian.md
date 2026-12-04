# Causal dynamic Gaussian estimator

`models/dynamic_gaussian.py` implements a linear Gaussian state-space filter and a local comparison against one static input amplitude. It is independent of the power-system simulator: callers supply the transition and observation operators.

## Model and causal evidence

For reports (t=0,\ldots,T-1), the model is

\[
x_{t+1}=F_t x_t+c_t+w_t,\qquad w_t\sim\mathcal N(0,Q_t),
\]
\[
y_t=H_t x_t+d_t+v_t,\qquad v_t\sim\mathcal N(0,R_t),
\]
with a finite arrival prior `x_0 ~ N(m_0, P_0)`. The implementation supports fixed or time-varying matrices. `Q_t` and `P_0` may be positive semidefinite, including singular covariances; each observed principal submatrix of `R_t` must be positive definite so the normalized innovation density exists.

At each report, the mask selects live rows of (y_t,H_t,R_t) before the innovation covariance is formed. For live index set (J_t),

\[
e_t=y_{t,J_t}-H_{t,J_t}m_{t|t-1}-d_{t,J_t},\quad
S_t=H_{t,J_t}P_{t|t-1}H_{t,J_t}^{\mathsf T}+R_{t,J_tJ_t}.
\]

The normalized contribution is

\[
\log p(y_{t,J_t}|y_{0:t-1})=-\tfrac12\left(|J_t|\log(2\pi)+\log|S_t|+e_t^{\mathsf T}S_t^{-1}e_t\right).
\]

An empty live set performs prediction only and contributes zero log evidence. The posterior update uses the Kalman gain and Joseph covariance form. The sequence result retains predicted and filtered means/covariances, innovations, innovation covariances, NIS, and observed counts. `StreamingGaussianFilter` exposes the same predict/update operations one report at a time; changing mode or passing through a clearance does not reset its state.

## One input amplitude

`compare_input_window` contrasts a continuation model with a model containing a single static scalar (a\sim\mathcal N(\mu_a,\sigma_a^2)). The amplitude can enter transition equations through (b_t a), observation equations through (g_t a), or both. The alternative augments the state with (a_{t+1}=a_t), zero process noise on (a), and the same arrival state and measurement model as the null. Both hypotheses therefore use identical observations, masks, noise blocks, and state arrival information. Their log evidence difference is the reported log Bayes factor for this specified local model comparison.

For an untruncated Gaussian amplitude, augmented Kalman filtering integrates (a) exactly. If the prior is restricted to (a\ge0), the unrestricted augmented filter yields the scalar posterior (a|y\sim\mathcal N(m_a,v_a)). The normalized evidence is corrected by

\[
\log p(y|a\ge0)=\log p(y)+\log\Phi(m_a/\sqrt{v_a})-\log\Phi(\mu_a/\sigma_a),
\]

where (p(y)) on the right integrates the untruncated prior. The reported amplitude is the exact posterior mean under the truncation, (m_a+\sqrt{v_a}\,\phi(z)/\Phi(z)), (z=m_a/\sqrt{v_a}). The returned state mean and covariance are the exact first two moments of the truncated joint posterior. Truncation makes that state marginal non-Gaussian; propagating only these moments as a Gaussian is a moment-matching approximation, not exact filtering under the truncated law.

The local input comparison assumes one constant amplitude over the supplied window. It does not by itself select a globally optimal event sequence, choose a stopping rule, or account for unknown onset unless the caller explicitly enumerates onset hypotheses and combines their evidences with normalized prior weights.

## Bank of separate candidate inputs

`compare_input_bank` evaluates (K) alternatives in one null-filter pass. Its transition signatures have shape ((T-1,n,K)), and observation signatures have shape ((T,m,K)); either bank may be omitted, in which case the other bank determines (K). Each column is a separate hypothesis with its own scalar amplitude prior. The routine does not add columns together or represent simultaneous candidate inputs.

At each report, it reuses the null innovation Cholesky factor and Kalman gain. For candidate (k), let (u_{t,k}) be the predicted state sensitivity to a unit amplitude and (g_{t,k}=H_tu_{t,k}+D_{t,k}) its output sensitivity. Whiten both the null innovation (e_t) and (g_{t,k}) by the same innovation Cholesky factor. Accumulate

\[
q_k=\sum_t g_{t,k}^{\mathsf T}S_t^{-1}e_t,\qquad
d_k=\sum_t g_{t,k}^{\mathsf T}S_t^{-1}g_{t,k}.
\]

Then propagate (u_{t,k}\leftarrow u_{t,k}-K_tg_{t,k}), followed by (u_{t+1,k}=F_tu_{t,k}+B_{t,k}). The Gaussian amplitude posterior has variance (v_k=(\sigma_k^{-2}+d_k)^{-1}) and mean (m_k=v_k(\mu_k/\sigma_k^2+q_k)). Its log evidence ratio is

\[
\log \mathrm{BF}_k=-\tfrac12\log(1+\sigma_k^2d_k)
+\tfrac12\left[(q_k+\mu_k/\sigma_k^2)^2v_k-\mu_k^2/\sigma_k^2\right],
\]

with the same prior/posterior \,\(\log\Phi\) correction as above for a nonnegative amplitude. The returned final state mean and covariance are computed per candidate from the null posterior and the propagated sensitivity; dense (n\times n) covariance matrices are created only on request through `posterior_state(k)`, avoiding storage proportional to (K n^2). Runtime is one dense state filter plus sensitivity propagation (O(Tn^2K+TmnK)), rather than (K) separate state filters. This sharing is exact because all alternatives have the same linearized dynamics, arrival covariance, observation masks, and measurement noise.

## Removal times for a correlated static input

`compare_removal_bank` handles a full arrival state `[w, a]` whose last coordinate `a` is a static active input: its transition row is identity, its process-noise row and column are zero, and its arrival covariance may correlate `w` and `a`. Partition the arrival moments and define

```text
K       = P_wa / P_aa
m_w|a   = m_w - K m_a
P_w|a   = P_ww - P_wa P_aw / P_aa
```

Then `w = m_w|a + K a + epsilon`, where `epsilon` is independent of `a` and has covariance `P_w|a`. One base filter runs on `w` with this conditional arrival prior. Every candidate starts with sensitivity `K`, retaining the initial state/amplitude correlation. While the input remains active, transition and observation signatures are the original `F_wa,t` and `H_a,t`; after endpoint `tau`, both are zero. The amplitude prior remains its original untruncated Gaussian marginal `N(m_a, P_aa)`. The internal candidate `tau=T` therefore reproduces the full continuation likelihood, and returned end-time Bayes factors are relative to it. Posterior moments for `[w,a]` are assembled on request and include their cross-covariance.

This factorization compares multiple removal times without filtering a separate augmented state for each. Equivalence requires the stated static-coordinate structure and shared linear Gaussian noise model; a time-varying or stochastic amplitude requires a different state model.

## Arrival information and overlapping windows

The arrival prior for a candidate window must contain only information available before its first report. Reusing a posterior that already incorporated observations from an overlapping candidate window double-counts those reports. For continuous operation, carry the filter posterior forward once, in report order, including through clearances. For retrospective candidate comparison, initialize every candidate from the same causal pre-window posterior. A finite covariance is required; an improper diffuse arrival prior has no normalized marginal likelihood.

## Complexity and interface

`filter_sequence(F,H,Q,R,Y,observed_mask, arrival_mean=..., arrival_covariance=...)` accepts (Y\in\mathbb R^{T\times m}), state dimension (n), and per-report masks. Dense state covariance propagation costs (O(Tn^3)) in the general case; each update additionally factors the live measurement covariance, costing (O(|J_t|^3)). Static-amplitude comparison increases the state dimension by one. There is no hard-coded state or sequence-length limit. This implementation uses direct Cholesky solves and is intended for moderate state dimensions; callers with structured sparse operators may need a structured solver without changing the model equations.
