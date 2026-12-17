# Timing the start and removal of a mechanical input after an untrained line operation

The [protocol](protocol.json) and reader were published at [ea56304](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/commit/ea56304) before generating the [seed](draw.json). The [secondary comparisons](secondary.json) and seed were published at [53de1b7](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/commit/53de1b7) while generation was running, before reading any predictions or scores. The main method is **endpoints**. No selection among readers or change to the time tolerance is allowed.

## Outcome

**The registered criterion failed.** The [archives](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/commit/1275031) and [calls](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/commit/838eae4) were published before scoring. The endpoint reader matched 444/504 times and classes and identified all assets in 424 (joint F1 89.45%) with zero extras. The previous joint rule, with identical branch candidates, gave 431 complete diagnoses and zero extras. The new fit moved seven correct line-then-36 calls to incorrect sites. The previous reader with no catalogue expansion had 386/504 complete diagnoses.

In the separate challenge the endpoint reader identified 11/36 generator 39 pulses with both times. Two calls named 39 but began 19 and 11 reports too early. Their ends were eight reports early and exact, respectively. Both count as misses and extras. No pulse was declared in the 36 switch-only controls. The earlier joint reader gave 13/36 with both times and four extras under the secondary end fit. Duration averaging gave 10/36 and four extras.

The [post-score diagnostic](attribution.csv) supplies just the true opening time to bypass line admission. This privileged comparison increases the count with both times from 11 to 22 of 36 and introduces a spurious pulse on one switch-only control. On ordinary PMU input the best opening/reclosure pair fell below the 0.80635 cutoff in 18/36 operating blocks, including all three main-panel records with this line in each block. Another three blocks favored 13–14. Thus only 45/108 openings were located correctly. Even a perfect opening trigger would leave unresolved timing and source errors. No diagnostic is included in the blind score.

[Seven classes](classes.csv) · [Decision gates](diagnostics.csv) · [Timing graphic in Spanish](extremos.png)

## What was withheld

We selected line 8–9 because it connects to the corridor toward generator 39, has no terminal among the eight PMUs and is absent from the fitted catalogue. The known network still contains its electrical parameters. The exclusion manifest in the protocol lists the lines observed in each fit, calibration and development archive. We checked the archived training and calibration designs, the empirical bank and the past recovery and timing panels. The 84 switch-only histories used for the recovery second moment cover lines 7–8 and 21–22. No pulse timing, companion trace, operating condition, line label or generator is supplied during prediction.

All four registered readers have the identical extension of the line catalogue. The [grid equations](../../models/iekf_grid.py) give the AC operating point, the line admittance stamps and the map to PMU terminals. For each branch without an empirical signature we remove its stamp, solve the algebraic network tangent at fixed machine state and form the scaled change $v$ in the PMU output. The two adjacent curvature samples of an ideal step are $(-v/2,v)$. This supplies 38 missing signatures. We retain the eight earlier empirical signatures and the original angular convention and cutoffs. The resulting 46 branches compete in the same detector. Knowing all branch parameters differs from knowing which branch opened. The secondary catalogue control retains just the eight earlier signatures.

## A joint decision about two times

The [reader](../../models/torque_endpoints.py) gets one 720 by 8 by 5 array at 30 Hz. The terminals are 2, 5, 6, 10, 19, 22, 29 and 39. The five fields are relative log voltage magnitude, voltage angle (rad), current magnitude (A), current phase (degrees) and availability. The switch reader uses the full phasors. The second-input scan uses available current phases on a common six-second window anchored to a jump after a detected line opening. It needs at least five continuous phases and no stable prefix. ANDES is used to generate test signals. The standalone reader blocks simulator imports.

For start $s$, removal $e$ and machine $j$, the nominal signature at report $k$ is the difference of two delayed 0.1 pu step responses,

$$
h_{sej}(k)=g_j(k-s)-g_j(k-e),\qquad
g_j(n)=0.1\,H\sum_{i=0}^{n-1}F^i\Gamma_j
$$

with $g_j(n)=0$ for $n\leq0$. We interpolate adjacent equilibrium responses using startup currents. The search keeps the [previous](../joint_motion/README.md) 74 starts, 44 durations and ten generators. Earlier timing rules profiled duration out or averaged over durations after fixing a machine. Here one action chooses both times and the machine together.

Let $K$ denote the learned second moment of switching recovery and $R$ the previously specified correlated error. We use two plausible scales $\lambda\in\{1,0.1\}$ for the recovery, without fitting new parameters on the held-out line. Eliminating the background from the penalized quadratic loss gives

$$
C_\lambda=R+\lambda K,\quad
u=h^\top C_\lambda^{-1}y,\quad v=h^\top C_\lambda^{-1}h,\quad
\widehat a_\lambda=0.1[u]_+/v,\quad
\widehat r_\lambda=\lambda K C_\lambda^{-1}(y-10\widehat a_\lambda h).
$$

For each scale compute the same signed, residual-scaled score as in the previous joint reader, with $m$ measurements,

$$
z_\lambda=\frac{u/\sqrt v}{\sqrt{\max(1,(y^\top C_\lambda^{-1}y-u^2/v)/(m-1))}}.
$$

Within each scale normalize the weights over all candidates and average the two normalized arrays. This avoids multiplying two scores computed from the same observations.

$$
w_\lambda(s,e,j)\propto
\exp\left[\frac{z_\lambda/\max z_\lambda-1}{0.04}
-\frac{1}{2}\left(\frac{\widehat a_\lambda-0.10}{0.025}\right)^2\right],
\qquad w=\tfrac12(w_1+w_{0.1}).
$$

For each admissible action $(a,b,j)$ the credit under these weights is

$$
Q(a,b,j)=\sum_{|s-a|\le8,\ |e-b|\le8}w(s,e,j).
$$

The decision maximizes $Q$ with the original constraints $22\le a\le95$ and $25\le b-a\le68$. The code scatters the duration index into an end-time index and computes a zero-padded 17 by 17 moving sum per machine. For numerical ties within $10^{-10}$ it prefers the larger point weight. This minimizes expected unit loss for the stated weights. It need not maximize the point score and the weights have no empirical posterior calibration guarantee.

The full-scale peak must reach 10.5. Both scales must have a positive peak. At the chosen pair, at least 65% of total weight across machines must support both times and the fitted full-scale amplitude must lie in 0.055 to 0.15 pu. The parameters were chosen on prior studies, including a comparison of kernel scales, temporal concentration and uncertainty in recovery. These are model choices, not identities implied by the network. A preceding isolated declaration inside the post-line window can be refined only for a single torque within eight reports of its original time. An unrefined torque can still match the original metric but receives no end-time credit. All calls remain separated from competing calls by more than 36 reports in the added scan.

## Evaluation design

The [seven-class archive](joint.zip) contains 36 independent operating blocks. Each block contributes nine numerical trajectories and four mask or bias views. The resulting 468 records contain 504 events. All 108 openings are on the withheld line. There are 36 pulses each at 35 and 36 following reclosure. The [BUS39 challenge](challenge.zip) adds 36 new trajectories and repeats the 36 switch-only controls, giving 36 pairs. It tests a pulse with the same scheduled start, duration and amplitude as the other generators in that operating block. The simulation count is 360. The two panels share controls and must be reported separately.

The shift design varies machine inertia, governor, regulator and stabilizer parameters, equilibrium demand and ZIP load fractions. The [independent audit](../../cli/edge_audit.py) checks the realized parameters, noise pairing, status changes, PMU masks, overlapping rows, classifications and timing counts. Exact diagnosis requires one-to-one matching within eight reports of onset plus the class and every affected asset. The additional endpoint metric requires the same match and a reported end within eight reports. Misses remain in its denominator. The tolerance is 0.267 s at 30 Hz. A late call outside tolerance is a miss and an extra. End-time error alone does not create an extra.

To pass the registered criterion the endpoint reader needs zero unmatched calls in **each** panel, at least 30/36 complete BUS39 diagnoses with both times and at least as many complete seven-class diagnoses as the stable-prefix reader. This is a finite experimental criterion. A real-world zero alarm rate cannot be inferred from a pass. No guarantee of transfer to all branches, PMU configurations or network models follows from one withheld line.

## Replay

The original draw used the frozen generator with twelve workers. Its sealed archives are immutable. For inference on a new anonymous record supply its NPY path. Without a path the standalone command checks every decision with and without comparator computation. The full evaluation commands additionally require the archived P07 runtime and development designs.

    python -m cli.edge_read path/to/record.npy --controls
    python -m cli.edge_read
    python -m cli.edge_shift replay
    python -m cli.edge_controls predict
    python -m cli.edge_shift grade
    python -m cli.edge_audit
    python -m cli.edge_report
    python -m cli.edge_attribution
    python -m cli.edge_figure
    python -m pytest -q tests/test_torque_endpoints.py tests/test_edge_evidence.py

[Data seal](seal.json) · [Predictions](calls.json) · [Secondary calls](secondary_calls.json) · [Scores](results.json) · [Events](events.csv) · [Audit](audit.json)
