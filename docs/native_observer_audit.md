# Native state-observer numerical audit

This audit checks a native ANDES implementation. It is not a seven-class or population experiment. The current source is identified in [torque_tangent_current.json](../reproducibility/state_observer_development/torque_tangent_current.json).

## State consistency

At the initialized constant-power multiplier 1.04, the native DAE has 220 differential-state coordinates and 479 algebraic coordinates. Fifty states have zero time constants. The Jacobian of `[g; f_zero]` with respect to `[y; x_zero]` is 529 by 529, of rank 509, with 20 left- and right-null directions. Its 20 zero columns are the zero-time-constant `F1_x` and `F2_x1` stabilizer coordinates. Ten rows of this **Jacobian** are zero; their dependence on the nonzero-time-constant states still imposes consistency constraints.

The constraint on the 170 nonzero-time-constant states has rank 20. A fixed chart therefore uses 150 free coordinates and 20 dependent stabilizer coordinates, retaining generator angles and speeds among the free variables. The right-null coordinates affect the state flow and must also satisfy the differentiated consistency condition. A pseudoinverse of the algebraic Jacobian alone does not determine that flow.

The original 160-state EIG-based chart passed an equilibrium comparison but failed the first noisy state correction. The current chart projects that correction and derives its tangent from the current native equations. This is why agreement with an eigenanalysis matrix was insufficient validation.

The auxiliary gauge matrix has condition number 17.24 in the orthonormal left-null representation used by the exploratory probe. Normalizing the constraint rows in the implemented chart changes that number. Neither value establishes source observability or robustness of the complete observer.

## Torque input and local response

The first input construction used `GENROU.tm.ae` (internal equation indices 130-139). Finite differences of the **global DAE residual** identify `GENROU.tm.a` (rows 119-128) as the correct locations. At fixed state, a unit shaft perturbation changes only its corresponding residual row with slope +1; the audit checks all ten inputs.

`python scripts/audit_native_torque.py --output output/new_torque_audit.json` compares the current implementation's one-report input and PMU response with native ITM central differences. At multiplier 1.04, the three perturbation sizes give:

| Perturbation, p.u. | Relative state-response error | Relative PMU-response error |
|---:|---:|---:|
| 0.01 | 0.003629 | 0.001186 |
| 0.001 | 0.003646 | 0.001375 |
| 0.0001 | 0.004155 | 0.006526 |

The finite-difference plateau is consistent with a local continuous tangent compared with finite-step native integration. Perturbations of 1e-6 produced zero responses in some channels at default solver tolerance, so those differences were below useful numerical resolution. The earlier reports using `.ae` remain preserved and do not validate the corrected input map.

## Remaining checks

The [extended equilibrium audit](../reproducibility/state_observer_development/extended_audit/manifest.json)
also completed H differences in all 150 free directions and F differences in
the 20 generator angle/speed directions. Relative errors were 3.19e-7 for H
and 0.00124 for those F columns. This derivative check used native Newton
tolerance 1e-6 and state perturbations of order 1e-4; an earlier attempt at
tolerance 1e-10 failed native integration and is preserved. These settings do
not change the functional event trials or establish accuracy at an arbitrary
solver tolerance.

The full F/H finite-difference sweep on non-equilibrium trajectories remains unexecuted. The current flow tangent holds the local compatibility/gauge operators fixed; it omits curvature terms during recovery. See the [derivation](native_chart_derivation.md) before interpreting it as a nonlinear Jacobian. Equilibrium torque agreement does not validate long-horizon recovery, plant transfer or event inference.

The separate [functional checks](STATE_OBSERVER_RESULTS_20261203.md) retain their supplied-mode assistance, one extra declaration, three-parent dependence and calculation-time limitations. No blind seed was opened.
