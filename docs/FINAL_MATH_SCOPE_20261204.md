# Final mathematical scope audit (2026-12-04)

Author follow-up: after this snapshot, the local-marginal paragraph explicitly
identifies $r$ as the residual about continuation and $\alpha$ as the local
new-input coordinate in $\eta_h$, independent of the augmented arrival state
in the zero-cross-covariance case. The hashes below remain the original
review snapshot; they have not been replaced to imply a later audit.

## Scope and outcome

Read the current versions of `sections/atlas_method.tex`, `sections/executed_observer.tex`, and `tables/generated/reference_implementation_map.tex`. This was a symbolic and dimensional review only: no models, numerical solves, or source edits were made.

**PASS under the stated assumptions.** The checked dimensions, source-space argument, history/new-input covariance split, and distinction between the reference posterior and the evaluated proposal pipeline are mutually consistent. No contradiction or double counting is implied by the equations when the new-input coordinate is interpreted as stated below. This review does not establish a new implemented algorithm or a novelty claim.

The review was against these file contents (SHA-256):

- `sections/atlas_method.tex`: `876c961168ba73f0228c612a8ebce7edbb2de3a861dd56440e732feda680faf4`
- `sections/executed_observer.tex`: `b4f744c97a0c89c98bf52213df4dd65a55b4157cd31560d7f8a65cae4577fb5e`
- `tables/generated/reference_implementation_map.tex`: `96070eb81664fbb09e75dcaafb65170a819ded987cdfdb351c063d34932b201af`

## Verified mathematical points

### Network and parity dimensions

In the classical fixed-admittance derivation, $J\in\mathbb R^{39\times10}$, $D_G\in\mathbb C^{10\times10}$, and the bus operator $Y_q\in\mathbb C^{39\times39}$. Thus $D_GJ^\top Y_q^{-1}JD_G$ is $10\times10$, matching the stated $\mathcal K_q\in\mathbb C^{10\times10}$ Schur complement (atlas method, around lines 89–99). For the measurement map, $C_q\in\mathbb C^{16\times39}$, so $A_q=C_qY_q^{-1}J$ is $16\times10$. Its realification is correctly $32\times20$ (lines 153–202).

The exact complex projection $\Pi_k^{\rm c}$ is defined on selected, whitened complex voltage/current phasors under the stated classical linear network mode. The magnitude/angle readout is nonlinear; the $32\times20$ realified source map therefore supports only a local parity construction through the readout Jacobian at a reference point. The text does not extend the exact complex annihilation claim to finite changes in polar coordinates. The zero-current phase convention and the one omitted unverified current-phase coordinate are also stated (lines 196–207). **PASS under the fixed-network, invertibility, calibration, and differentiability assumptions stated in the text.**

### Generator-bus shunts and source continuity

The Woodbury identity gives equality of the aggregate source ranges for $Y^{\rm net}$ and $Y^{\rm net}+JD_GJ^\top$, provided both are invertible. Replacing $D_G$ by a generator-bus shunt increment $\Delta D$ has the same form: it preserves the aggregate source space but does not assert that individual columns or finite-horizon source trajectories are identical. The manuscript explicitly says spatial parity alone is blind to this shunt case and points to source continuity and the fault response for discrimination (atlas method, Eq. `eq:atlas-parity-invariance`, around lines 163–193). That qualification is necessary and consistent; it prevents parity from being presented as a stand-alone discriminator.

### Historical input, new input, and marginal covariance

The reference candidate carries $\eta=(\eta_{\rm hist},\eta_h)$: retained active-input amplitudes remain uncertain under the null continuation and each competing onset, while $\eta_h$ holds only the nuisance parameters for the candidate new event. The no-new-event hypothesis continues the accepted state/history rather than resetting it. Reports before the window enter the arrival/history distribution; reports in the scored window enter the likelihood once (lines 213–253 and Eq. `eq:atlas-mhe`). This assigns historical and candidate inputs distinct roles.

The local marginal uses $s_a=(x_a,\eta_{\rm hist})$ with its joint covariance $P_a^s$. $\Sigma_0=R+OP_a^sO^\top$ is the shared continuation baseline. The alternative adds the new-input covariance term $G_h\Lambda_hG_h^\top$, and when the new input $\alpha$ is correlated with arrival/history, it adds both cross terms involving $C_a=\operatorname{Cov}(\Delta s_a,\alpha)$ (Eq. `eq:atlas-marginal`, around lines 389–412). Thus history uncertainty is not dropped under the null, and the candidate input is not included in the shared baseline.

**Interpretive condition:** the text should be read with local $\alpha$ parameterizing the new forcing already represented by $\eta_h$, not as a second independent copy of that nuisance. That reading matches “additional forcing,” the class-specific $\eta_h$ definitions, and the alternative-only $G_h\alpha$ term; under it there is no double count. The relationship is inferable from context but is not named as an explicit parameter map in the local-marginal paragraph. This is a clarity point, not a demonstrated mathematical contradiction. The covariance expression with $C_a$ is correct for the stated joint Gaussian case. Positive, bounded, or uniform amplitude laws require integrating over their support; the text correctly does not label those cases as this Gaussian closed form.

The measurement dimensions also align: $M_t$ maps the full $n_y$-coordinate vector to the $n_{o,t}$ available rows; $C_{m,t}=M_tC_m^{\rm full}$ has the selected-observation dimensions; changing the mask changes observation dimensions, not $P_a$ or $Q_t$. The stated likelihood assumes conditionally independent Gaussian innovations and explicitly notes that colored measurement noise needs whitening or augmentation. It distinguishes this reference likelihood from the channel-scaled executed profiles (atlas method, around lines 253–340).

## What optimum is established

The reference formulation is a finite-window MAP problem for fixed discrete $(h,m)$, followed by marginal evidence over its continuous variables and summation into onset labels. The Gaussian linear specialization reduces to smoothing and has a unique normal-equation solution under positive-definite priors/noise; this does not make the nonlinear reference globally optimized. Bounded or uniform amplitude priors are handled on their support. The text states these limits (atlas method, Eqs. `eq:atlas-mhe` and `eq:atlas-joint-posterior`, around lines 341–412).

The evaluated scalar profile is an exact constrained least-squares fit of the response scale for a fixed window, selected observation map, and candidate bank, assuming $\|s_h\|_2>0$. If projection makes $s_h=0$, that candidate is unidentifiable on that window. The normalized gain is an intermediate statistic, not an exact chi-square pivot after asset/onset selection and amplitude bounds (executed observer, around lines 1–56). The route gates and arbitration then determine publication. The reference-to-implementation map accurately says the linear solver checks reference algebra, the routes are an evaluated approximation, and neither the solver check nor the profile routes constitute a seven-class MHE evaluation or global MHE optimum (implementation map, rows “Inference and decision” and “Recovery and source”).

## Final disposition

No correction is required by this review for the requested mathematical dimensions or stated assumptions. If the prose is revised later, explicitly identifying local $\alpha$ as the new-input coordinates represented by $\eta_h$ would remove the one remaining interpretive ambiguity. No claim of a newly implemented marginal estimator, globally optimized MHE, or new algorithm follows from these equations or from this review.
