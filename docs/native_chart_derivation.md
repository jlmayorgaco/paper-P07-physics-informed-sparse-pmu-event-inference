# Local chart and flow-closure derivation

This note specifies what the native algebraic chart establishes and what the current frozen-tangent flow does not establish away from equilibrium.

## Algebraic compatibility and gauge closure

After folding zero-time-constant coordinates, write the consistency equations as `r(x,z)=0`, where `x` contains the 170 nonzero-`Tf` differential coordinates and `z` contains the algebraic and folded coordinates. At the audited operating point, the Jacobian

```text
Jz = d[g; f_zero] / d[y; x_zero]
```

has size 529 by 529 and rank 509. Its 20-dimensional left nullspace imposes state compatibility. If `L` is an orthonormal basis for that left nullspace, then

```text
C = L.T @ [gx[:, x_nonzero]; fx[x_zero, x_nonzero]]
```

has rank 20. Therefore `C dx = 0` leaves a local tangent of dimension 150 in the 170 differential coordinates. The 20-dimensional right nullspace of `Jz` is also relevant to dynamics; a pseudoinverse of `Jz` does not choose a unique flow.

The current implementation selects a local coordinate chart by choosing 20 dependent differential coordinates. Its square projection Jacobian is nonsingular at the checked point, so the implicit-function theorem gives a local algebraic lift of the remaining 150 free coordinates. This is a local chart statement; the chart must be rechecked after mode changes and can fail if the selected minor loses rank.

Let `M=diag(Tf)` on the nonzero differential states, and let `N` span the algebraic right-null directions. For a fixed local tangent chart, define the particular flow contribution `v0` from the differential and algebraic responses, and

```text
G = M^-1 Mz N
v = v0 + G eta
K = C G
eta = -K^-1 C v0
```

At the audited point, `K` has rank 20 and condition number 17.24. Invertibility of the chart minor and of `K` gives a unique local algebraic lift and a unique gauge coefficient for the stated closure. This is not a global existence result for a switched nonlinear trajectory.

## What freezing the constraint omits

Away from equilibrium, `C`, `G`, and generally `N` depend on the state. The closure is the state-dependent identity

```text
C(x) v(x) = 0.
```

For a state perturbation `delta_x`, differentiating this identity gives

```text
0 = (D C[delta_x]) v
    + C (D v0[delta_x] + D G[delta_x] eta + G D eta[delta_x]).
```

Thus the exact derivative of the closed vector field must include the curvature term `(D C[delta_x]) v`, and the variation of the gauge-flow map `(D G[delta_x]) eta` (including changes in the nullspace basis and mass factors when those vary). The current frozen-chart calculation instead uses

```text
D eta_frozen = -K^-1 C D v0
D v_frozen = D v0 + G D eta_frozen.
```

It differentiates the particular flow in the selected chart while holding the compatibility/gauge operators fixed. The omitted terms vanish at an equilibrium when `v=0` and `eta=0`; they need not vanish on a transient trajectory. Therefore the resulting `A` is a frozen-constraint local tangent, not the exact Jacobian of the nonlinear closed flow away from equilibrium. The same qualification applies to input sensitivities if their algebraic gauge map varies along the trajectory.

## Efficient curvature-vector option

Do not treat `L.T @ r_x` from the raw left-null SVD as a constant constraint Jacobian: at the quiet point, `L.T @ r_z` is small but nonzero (relative residual `5.7e-9`), and the reported closure residual `C v` reaches `2.4e-6`. A better-defined local chart uses the implicit lift `x_dep = psi(p)` and its normalized constraint

```text
phi(x) = x_dep - psi(p) = 0
C_norm = D phi = [-D psi(p), I_dep].
```

If this chart is nonsingular and `C_norm` is computed from the same projected manifold, its rows are gradients of scalar constraints. Hessian symmetry then gives `(D C_norm[delta_x]) v = (D C_norm[v]) delta_x`. When `M`, `N`, and hence `G` can be treated as constant over the local perturbation, estimate `Cdot = D C_norm[v]` by two projected chart-Jacobian evaluations at perturbations along `+/-epsilon v`. The curvature contribution to the free-coordinate Jacobian is then

```text
A_curved = A_frozen - (G K^-1 Cdot E)[free, :]
```

where `E` lifts a free-coordinate perturbation into the full differential coordinates. This avoids constructing every constraint Hessian. It is an optional local correction only: it requires a stable projection chart and checks on the constancy of `M/N/G`; neither its numerical stability nor its usefulness for the present trajectory is asserted here.

## Numerical check against native ITM

To quantify this approximation, use a saved non-equilibrium native state and the same accepted electrical mode and torque for every run:

1. Reconstruct the 150-dimensional free-coordinate chart, project the reference state onto native consistency, and evaluate the tracker matrix `A` there.
2. For each free coordinate `j`, initialize two independent native systems from projected states with free coordinates `p ± epsilon e_j`, keeping the other modes and inputs fixed. Advance each system with ANDES ITM by one report interval `h`; retain only the free differential coordinates.
3. Form the central-difference one-step tangent `J_h[:,j] = (p_plus(h)-p_minus(h))/(2 epsilon)`. Compare it with `exp(A h)[:,j]`, reporting relative Frobenius error and the maximum post-step algebraic/zero-`Tf` residual.
4. Repeat over decreasing `epsilon` and at least three decreasing `h`. A convergent finite-difference plateau separates chart/curvature error from ITM time-discretization and projection tolerances. Repeat at equilibrium and at a transient state; agreement only at equilibrium is consistent with the omitted terms above.

The corresponding torque check perturbs one torque coordinate by `±epsilon` on the same fixed interval and compares the central-difference state response with the matching column of `Gamma`. Evaluate it using the tangent at the outgoing, post-observation state used for that transition. These are numerical validation checks of a local derivative, not event-classification trials or evidence of global observability.

## Scope of optimality

For supplied fixed affine matrices and a finite Gaussian arrival prior, the Kalman likelihood and scalar Gaussian-amplitude integration are exact for that linear Gaussian model. With positive-amplitude truncation, the marginal evidence and amplitude moments are exact for the static scalar truncation; propagating only the resulting state moments as Gaussian is an approximation. In the native observer, the affine matrices are evaluated on an EKF trajectory and can depend on prior reports. Consequently any onset/source score is conditional on the saved local models. The rank facts, local chart, and conditional Gaussian calculation imply no global Bayes factor, global MAP event sequence, or optimal nonlinear event detector.
