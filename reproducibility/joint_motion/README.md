# Identifying a second disturbance during reclosure motion

The [registered experiment](protocol.json), inference code, simulation design and training moment were [published on main before sampling](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/commit/051b71f). The [seed](draw.json) was recorded in [a360080](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/commit/a360080). The [previous draw](../trajectory_shift/README.md) served as development data. Its 1/36 after reclosure motivates this test. Only scores on the same new draws are paired.

## Outcome

We [sealed the PMU archives](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/commit/a31b089) and then [published all four sets of calls](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/commit/b4186c1) before grading. **The composite criterion failed.** On 468 seven-class records the reader matched all 504 events with the correct class, identified every asset in 491 and issued zero extra calls. Relative to the preceding rule on this draw the change in joint F1 was +0.52 percentage points (paired 95% interval +0.10 to +1.11). The peak control scored 492/504 here.

In the separate challenge the joint reader identified generator 39 on 36/36 isolated records, 36/36 with simultaneous instrument loss and 32/36 following reclosure. The preceding rule located 0/36 following reclosure on this draw. The peak control located 29/36 and produced five extras. The joint rule had **one extra** in block 11, with a correct generator at report 324 for a pulse scheduled at 314. The call lies outside the eight-report tolerance. It counts as both an unmatched alarm and a miss. Two other pulses failed the score threshold and a fourth failed time concentration. The 36 switching controls in the main panel produced no spurious pulse.

[Scores](results.json) · [By class](classes.csv) · [Event ledger](events.csv) · [Checks](audit.json) · [Paired diagnostic](separacion.png) · [Independent timing replication](../timing_shift/)

## What is estimated

The [reader](../../models/joint_motion.py) keeps the predecessor's declarations. It can add a torque pulse after a declared line operation when no competing call occupies the interval. It does not require a stable prefix for this decision. Other event types, isolated pulses and instrument calls still rely on the previous reader. This is a retrospective two-event test. Input records have eight IEEE-39 streams ordered 2, 5, 6, 10, 19, 22, 29, 39. Each supplies relative log voltage magnitude, voltage angle in radians, current magnitude in A, current phase in degrees and availability at 30 reports per second. The terminal map includes two remote currents.

For a line call at report $t$, we estimate reclosure by the largest vector change in unwrapped current angles from reports $t+18$ through $t+74$. We start three reports later and hold one six-second interval fixed for all candidate fits. We keep at least five continuously available angles, requiring adequate coverage both to anchor the interval and to evaluate the 180 reports. The reader skips truncated intervals and intervals with other calls from 12 reports before the start through the final sample.

The [training code](../../cli/motion_fit.py) uses only the 84 earlier switch-only histories from the joint plant, prefix and crossed-covariance archives. The stored $K$ averages outer products of 180-report responses starting 2 through 31 reports after known reclosure. Each of the 84 simulations supplies 30 overlapping examples. The model assumes zero mean and uses this uncentered moment as a covariance. $R$ contains a diagonal component and a short correlated discrepancy, with time kernel $G_{ij}=\exp(-(i-j)^2/32)$ and scales $D$ of 0.005 degrees except 0.020 degrees at terminal 39. On the available rows,

$$
R=(I+500G)\otimes(D/4)^2,\qquad C=K+R.
$$

For each of five nominal demand points, integrated responses are obtained from the [discrete system matrices](../transfer_36/equilibria.npz) and [additional phase row](../trajectory_map/phase39.npy). The median startup currents set interpolation weights. A pulse signature $s$ subtracts two delayed steps of 0.1 units at the same machine. Relative to the fixed interval the possible onsets are reports 22 through 95, the durations are 25 through 68 reports and the locations are generators 30 through 39. The algorithm evaluates 32,560 combinations. It reuses the Cholesky factor and Gram products of delayed steps for each mask.

For fixed $s$, $K=BB^\top$, the model is $y=Bb+\alpha s+e$ with a unit Gaussian prior on $b$ and independent Gaussian noise of covariance $R$. Minimizing $\|y-Bb-\alpha s\|_{R^{-1}}^2+\|b\|^2$ over $b$ and nonnegative $\alpha$ gives

$$
u=s^\top C^{-1}y,\quad v=s^\top C^{-1}s,\quad
\hat\alpha=[u]_+/v,\quad \hat r=KC^{-1}(y-\hat\alpha s).
$$

The amplitude in pu is $0.1\hat\alpha$. The inference code eliminates the nuisance analytically so that candidate ranking does not require materializing the recovery vector. The decompose method returns both components for a chosen candidate. The [unit tests](../../tests/test_joint_motion.py) compare the fast evaluation with direct solves for masked and full histories.

## A useful distinction about recovery subtraction

Suppose the entire window is used to fit recovery alone. A subsequent uncorrected amplitude fit to $y-KC^{-1}y$ using $R^{-1}$ returns exactly $\eta_s\hat\alpha$ with

$$
\eta_s = \frac{s^\top C^{-1}s}{s^\top R^{-1}s}.
$$

This follows from $I-KC^{-1}=RC^{-1}$, and $0<\eta_s\le1$ for $s\ne0$. The identity is specific to that two-stage estimator. A correctly normalized sequential calculation can reproduce the joint solution. A prefix-only forecast obeys a different identity. The fraction measures relative information for one signature. It does not establish separation from a competing site or calibrated event probabilities.

## From a fit to a call

With $m$ retained coordinates, use $z=(u/\sqrt v)/\sqrt{\max(1,(y^\top C^{-1}y-u^2/v)/(m-1))}$. A peak below 10.5 leaves all existing calls unchanged. Otherwise compute weights $\exp[(\max_d z_{\tau d j}/z_{\max}-1)/0.02]$ for each time and generator. Select the largest 17-report sum at one generator, and take its midpoint. The width matches the scoring tolerance of eight reports on either side. Summed over all sites, the selected interval must contain at least 70% of the total weight. At the midpoint use the best duration and require amplitude between 0.055 and 0.15 pu. Calls require more than 36 reports of separation. These are development choices. The weights do not have a probability calibration.

| Rule | Role |
|---|---|
| joint | Primary method, empirical recovery and smooth discrepancy, time pooling |
| path | Frozen previous reader, unchanged on the new data |
| peak | Joint fit with only the peak time, removing pooling and the time concentration rule |
| smooth | Same pooled decision with $R$ alone, dropping the empirical recovery moment |

Only the comparison with path is confirmatory. The two ablations retain the cutoff without recalibration. They do not compare readers at the same false-alarm rate.

## Experiment and reproduction

The [main sample](joint.zip) repeats seven simulated event classes under changes to machine inertias, regulator and governor coefficients, stabilizers, equilibrium load and the ZIP load law. It uses 36 independent blocks, 324 ANDES runs, 468 records and 504 events. The [paired panel](challenge.zip) tests generator 39 alone, with PMU 39 loss and after reclosure, in 36 blocks per condition. Six standalone records repeat main-panel cases. The other 30 standalone cases and 36 line-plus-torque histories require 66 further ANDES runs. The 36 mixed cases mask the isolated pulses. Noise and plant parameters are shared within each block. Both lines, 7–8 and 21–22, were represented in development.

A match requires one-to-one onset agreement within eight reports. Complete diagnoses require the correct class and every affected asset. A time-unmatched call counts as an extra, including when its location is correct. Joint F1 is twice the complete count divided by scheduled events plus calls. The prespecified criterion requires zero extra calls from the primary method in **both** panels, a positive lower endpoint of the 95% paired whole-block bootstrap interval for the main-panel F1 gain over path (50,000 draws, fixed fits), and more exact generator 39 diagnoses after reclosure. Never add the two panels' denominators.

The [standalone reader](../../cli/motion_read.py) accepts a single NPY array of shape (720, 8, 5). Without a filename it verifies all calls directly from PMU arrays. It blocks simulator imports. Run these commands from the repository root.

    python -m cli.motion_read path/to/record.npy --controls
    python -m cli.motion_read

The full replay checks packaged runtime hashes. The original generator used `python -m simulators.motion_shift 8`. Generation and fitting refuse to overwrite a sealed experiment. Scores, diagnostics and figures use the sealed test artifacts.

    python -m cli.motion_shift replay
    python -m cli.motion_shift grade
    python -m cli.motion_audit
    python -m cli.motion_diagnostics
    python -m cli.motion_figure
    python -m cli.motion_report
    python -m pytest -q tests/test_joint_motion.py tests/test_motion_evidence.py

The [diagnostic ledger](diagnostics.csv) is post hoc. For an evaluated case it records the maximizing interval, gates and time error. The information ratio uses the scheduled source, start and duration. The normalized errors compare estimated motion with the matched switch-only record, divided by the norm of the observed paired difference. Neither the scheduled event nor the companion enters inference. The paired difference includes nonlinear interaction with the switch. The [editorial assessment](../../docs/transactions_motion_20261217.md) distinguishes established statistical ideas from the contribution under test.
