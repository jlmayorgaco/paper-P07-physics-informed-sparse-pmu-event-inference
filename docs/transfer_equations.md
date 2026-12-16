# From the constrained network to portable pulse signatures

This note expands Section VI of the article. The [equilibrium file](../reproducibility/transfer_36/equilibria.npz) stores the matrices needed for inference. [Export checks](../reproducibility/transfer_36/export.json) identify the case, terminal map, stochastic model and source code by hash. The [native state module](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/blob/6d56121/models/native_state_model.py) implements the constraint chart used at export.

## 1. Differentiate the equations at a quiet operating point

The nonlinear plant has differential states, network algebraic variables, controls and generator inputs. Give each active constant-power setpoint the same factor $\lambda$ as its reactive setpoint. Solve the AC operating point and initialize the machine and control equations at zero elapsed time. Do this independently for five load factors. Fold zero-mass states into the algebraic variables. Denote all remaining state increments by $x$, folded algebraic increments by $z$ and mechanical inputs by $u$. The local equations are

$$
T\dot x = M_x x+M_z z,\qquad 0=G_x x+G_z z+E u.
$$

Column $j$ of $E$ selects the global algebraic equation for the mechanical torque of generator $j$. The sign follows the plant convention in which a positive input is added to that residual. The ten columns correspond to generator buses 30 through 39. No event record is needed to form the columns.

## 2. Retain the consistency constraints

The folded $G_z$ here is singular. An ordinary inverse would produce an invalid reduction. Let $L$ and $N$ span its left and right nullspaces. Then $C=L^\top G_x$ and $Cx+L^\top E u=0$. Torque forcing is compatible with the algebraic constraints in this case. Split the differential coordinates into free and dependent parts. Solve the algebraic equations with the free entries fixed to each basis vector and then with a unit input. This gives particular maps

$$
 x=R\xi+X_u u,\qquad z=Z_x\xi+Z_u u+N\eta
$$

with the free rows of $R$ equal to the identity and those of $X_u$ equal to zero. They satisfy

$$
 G_xR+G_z Z_x=0,\qquad G_xX_u+G_z Z_u+E=0.
$$

The free components of $z$ must also produce a consistent state derivative. For $V=T^{-1}M_z N$ define $K=CV$. The export checks require the 20 by 20 matrix $K$ to have full rank. For each $b\in\{x,u\}$ form

$$
 D_x=T^{-1}(M_xR+M_z Z_x),\qquad
 D_u=T^{-1}(M_x X_u+M_z Z_u),\qquad
 K\eta_b=-C D_b.
$$

These are solves with several right-hand sides. If $P$ selects free differential rows, the state matrices are $A=P(D_x+V\eta_x)$ and $B=P(D_u+V\eta_u)$. The output uses the **corrected** sensitivities $Z_x+N\eta_x$ and $Z_u+N\eta_u$. There are 150 free states at each of the five points. The selected current-angle outputs have zero direct input feedthrough to the export tolerance. A different case can change the rank, constraint structure or direct term.

## 3. Observe current at the correct terminal

A branch from $p$ to $q$ with series admittance $y$, terminal shunt $y_p$ and complex tap $m$ contributes a sending-end current

$$
 I_p=(y+y_p)V_p/|m|^2-yV_q/\overline m.
$$

Here $y_p$ includes the sending half of the line charging. Use the receiving row when the recorded terminal is the other end. Apply the specified orientation, instrument gain and base conversion. Collect the eight rows in $T_I$. The current angle derivative in radians is

$$
 \delta\arg I=\operatorname{Im}\left[
 \operatorname{diag}(T_I V_0)^{-1} T_I
 \operatorname{diag}(V_0)\big(\delta\log |V|+{\rm i}\,\delta\theta\big)
 \right].
$$

The terminal map binds current to the measured branch end, which can differ from the voltage bus. The reader omits the bus-39 angle. Convert radians to degrees and divide by $0.021$ degrees to obtain the stored angle rows $H$. All eight current magnitudes can contribute to the estimate of loading.

## 4. Predict two transitions from one direction

The upper blocks of the augmented matrix exponential at $h=1/30$ s give $F,\Gamma$. The increment in the step response to 0.1 units at generator $j$ equals $g_j(k)=0.1HF^{k-1}\Gamma e_j$ for $k\ge1$ and zero before then. This follows by subtracting successive geometric sums. In the second window, the pulse that began $d$ reports earlier is still moving the machine. Subtracting an equally large step at removal gives $g_j(d+k)-g_j(k)$. Merely reversing the onset signature drops the first term. [An automated test](../tests/test_transfer_36.py) compares both expressions with explicit state evolution.

Whiten only the observed rows with the corresponding submatrix of the development recovery covariance. The exact least-squares optimum in the article conditions on a candidate source, timing, mask, covariance and equilibrium. The time search, the proposal thresholds, the linearization of the plant and the approximation of two separate covariance blocks limit any optimality claim.

## 5. Interpret residual scaling

With a fixed unit signature $u$ and whitened data $x$, fit one signed coefficient. The projection is $z=u^\top x$ and the residual sum of squares is $\|x\|^2-z^2$. Under an ideal independent spherical Gaussian model these are orthogonal components. Dividing by an estimated residual standard deviation gives the familiar normalized projection. Our reader bounds that divisor below by one, then applies a two-transition search. Thresholds are empirical. This modification can only reduce the magnitude of the score in a given window. Its value depends on reducing the scores of competing windows more than those of valid interventions. Calibration and independent replay test that proposition.

The pilot and the replication share the equilibrium case, channel mapping and training archives. The reader never sees the true load, generator, start or duration. New operating points and noise are independent draws from that model. No results here establish transfer to an unknown terminal map, machine family or plant.
