# Streaming scalar input bank

`StreamingScalarInputBank` updates evidence for each source/onset alternative from the null filter's causal innovations. It is intended to replace repeatedly filtering a fixed report window for every candidate. It does not update or branch the physical plant; the caller owns the null filter and decides which candidate, if any, to accept.

## Input and timing contract

The constructor receives ordered `source_labels`, finite per-source amplitude prior means/variances, a report-count `window`, and whether each amplitude is restricted to be nonnegative. A tuple source label `(code, site)` yields candidate labels `(code, site, onset_index)`. The number of sources is data-driven; no class count is built into the class.

At report `k`, `step` receives the null filter's already-selected `H_k`, innovation `e_k`, innovation covariance `S_k`, and gain `K_k`, all on precisely the same available measurement coordinates. The passed base mean/covariance are the null posterior after report `k`. `F` is the transition entering report `k`, from `k-1` to `k`; `B_templates[:,j]` is that same incoming transition's per-source input response. `D_templates[:,j]` is the current report's direct measurement response for candidates already born. A first report in an epoch has `F=None` and zero incoming `B`.

When a candidate is born at report `k`, it has no incoming response: its predicted sensitivity is zero. A direct measurement effect may act at `k` through `D_templates`; a delayed measurement effect (for example an input applied after the coincident PMU sample) is supplied separately as `new_observation_templates`, while old candidates continue using `D_templates`. At `k+1`, the candidate is no longer new and receives the incoming `F_k` and `B_templates` response. This distinction expresses sample/action timing without changing a response bank. Reset the bank after committing a branch, because that branch changes the state model and starts a new scoring epoch.

## Recursive evidence

For one candidate with static scalar amplitude `a`, let `U_{k|k-1}` be the derivative of the predicted state with respect to unit amplitude, and `G_k` the current direct measurement template. For existing candidates,

```text
U_pred = F_in @ U_previous_post + B_in
g      = H_selected @ U_pred + D_selected
```

For a new onset, `U_pred=0` and `D_selected` is chosen from `new_observation_templates` when provided. Whiten the response and null innovation with the same Cholesky factor of `S_k` and accumulate

```text
q <- q + g.T @ inv(S_k) @ e_k
d <- d + g.T @ inv(S_k) @ g
U_post <- U_pred - K_k @ g
```

These are sufficient statistics for the exact finite-Gaussian scalar-amplitude integration under the supplied affine model. With prior `N(mu,var)`,

```text
v = 1 / (1/var + d)
m = v * (mu/var + q)
logBF = -0.5*log(1 + var*d)
        +0.5*((q + mu/var)^2*v - mu^2/var)
```

For a nonnegative amplitude, the implementation applies the normalized prior/posterior `log Phi` correction and reports the exact truncated-normal MMSE and variance. The state posterior for this candidate is `base_mean + U_post*m` with covariance `base_cov + U_post*v*U_post.T`; its state/amplitude cross-covariance is `U_post*v`. `.posterior_state(i)` materializes one candidate covariance on demand, keeping storage linear in the candidate count rather than storing one dense covariance per candidate. The returned result exposes `labels`, Bayes factors, amplitude moments, state means and final sensitivities and can be passed to the tracker's `commit_birth(label, result, i)` interface.

Each source/onset column remains an independent alternative; columns are not combined into a simultaneous-input hypothesis. A candidate is retained while `current_index - onset < window`. The null filter continues across pruning and clearances. The exactness claim is conditional on the supplied fixed affine matrices and shared null-filter innovations; if those matrices were fitted from reports in the same window, scores remain conditional plug-in evidence rather than a global nonlinear marginal likelihood.

## Streaming end-time alternatives

`StreamingScalarRemovalBank` handles one already-accepted static amplitude in its own epoch. Initialize it with the active amplitude's arrival mean/variance and the state/amplitude arrival sensitivity `K=P_wa/P_aa`. The caller runs one conditional base filter for `w|a`, starting from mean `m_w-K*m_a` and covariance `P_ww-P_wa*P_aw/P_aa`, and passes that filter's masked innovation, gain, and post-report moments to the bank. This conditional base filter must be updated once per report and must not use a truth-selected mask or transition.

The bank maintains a continuation's `(q,d,U)` and, at each report `tau`, clones those sufficient statistics before processing the current sample. That clone becomes the end-at-`tau` hypothesis. The transition entering `tau` remains active; after it, the candidate has zero `B` and `D`. With `end_observation_delay=0`, the direct input template is absent on report `tau`; with delay `1`, it remains on `tau` and is absent from `tau+1` onward. The delay encodes sample/action ordering and is caller-specified; the class does not infer it from the source label. Every candidate and the continuation use the same conditional base innovation density, so the reported score is `logBF_end - logBF_continuation`. The augmented posterior returned on demand restores the amplitude's posterior mean, variance, and cross-covariance with `w`.

For multiple accepted active inputs, use one removal bank and corresponding `w|a` conditional base filter per amplitude being considered for closure; the other accepted input amplitudes remain coordinates in `w`. Reset the bank when a branch is committed, as its arrival distribution has changed. This remains a conditional Gaussian end-time comparison over fixed affine coefficients.

## Cost and verification

For `K` retained candidates, state dimension `n`, and `m` live channels, each report performs one `m x m` Cholesky factorization shared by all candidates and sensitivity matrix products with costs approximately `O(m^2 K + mnK)` in addition to the caller's one null-state update. It does not run K Kalman filters. The direct tests compare final sufficient statistics, Bayes factors, amplitude moments and state posteriors against `compare_input_bank` for the identical complete affine window, including variable transitions, masks, offsets and delayed new-birth measurement signatures. Removal tests compare streaming end hypotheses and correlated posteriors with separate full-state Gaussian filters, including both endpoint sample/action conventions.
