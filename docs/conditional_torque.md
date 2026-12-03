# Conditional recovery and torque evidence

The prospective test reduced unmatched declarations from 63 to 34, while exact diagnoses fell from 434/510 to 414/510. The conditional reader did not meet the requested accuracy or alarm budget. [Scores and paired intervals](../reproducibility/torque_recovery/results.json)

| Frozen reader | Detection | Macro-F1 | Correct family | Joint exact | Extras |
|---|---:|---:|---:|---:|---:|
| Current | 91.96% | 0.8858 | 88.63% | 85.10% | 63 |
| Conditional recovery | 88.43% | 0.8792 | 84.90% | 81.18% | 34 |

Of 90 second torque pulses, the current reader located 46 and the conditional reader 41. Their fault/opening breakdown was 26/60 and 20/30 for the current reader, compared with 24/60 and 17/30 for the conditional reader. Exact isolated-torque diagnoses fell from 19/30 to 11/30, and mixed-event exact diagnoses from 25/30 to 18/30. The other five classes had identical exact counts. All wholly quiet streams were silent for both readers.

The reduction was concentrated in unmatched torque declarations, from 45 to 17. Of these, 18 and three, respectively, arrived after the final event ended. The paired 95% block interval for the change in total extras was −41 to −17. Exact diagnosis fell by 3.92 percentage points, with interval −6.27 to −1.37. The macro-F1 difference was −0.0067, with interval −0.0163 to 0.0031.

A posthoc recount using the model's publication-report timestamp instead of measured elapsed publication recovered one conditional diagnosis, giving 415/510. The current reader stayed at 434/510. Most of the deficit therefore persisted when computation delay was removed from that recount. This analysis uses the recorded predictions and does not retrain or change either reader. [Diagnostic results](../reproducibility/torque_recovery/posthoc.json)

The candidate replaces the torque reader inside MET_BAYES_GRAFO. It observes the same PMU voltages, branch currents and availability flags as the current reader. An observation window has 24 reports before a candidate onset and 24 after it. Both the onset and the source are inferred from the received data.

## Recovery conditioned on the past

After unwrapping angles and scaling channels, subtract a linear trend fitted to the 24 past reports. Let the resulting past and future be $p$ and $y$. The recovery model is

$$p=B_p z+\epsilon_p,\qquad y=B_f z+a h_s+\epsilon_f,$$

with $z\sim\mathcal N(0,I)$ and unit Gaussian measurement errors. The columns of $B$ include 20 modes of the native machine/network impulse responses and 32 modes of empirical discrepancy. Their variances are fitted to 1,620 recovery windows from 22 physical training parents. The covariance is restricted to the terminals available throughout the window.

Conditioning on the past gives

$$P_z=(I+B_p^TB_p)^{-1},\qquad \hat z=P_z B_p^T p,$$
$$r=y-B_f\hat z,\qquad S=I+B_fP_zB_f^T.$$

The observation law therefore predicts continued motion before considering a fresh input. Woodbury inversion reduces the matrix solves to the 52 latent coefficients. All required matrices are prepared before the first report. The online evaluation uses matrix products.

## A physical input and competing electrical changes

The generator signature $h_s$ comes from a native ANDES shaft-input simulation at source $s$. Put $q=h_s^TS^{-1}r$ and $v=h_s^TS^{-1}h_s$. With a unit half-normal prior on positive input amplitude, its conditional log evidence relative to recovery is

$$\ell_s^+=\frac{q^2}{2(1+v)}-\frac12\log(1+v)+\log2+\log\Phi\left(\frac{q}{\sqrt{1+v}}\right).$$

The negative-input expression reverses the argument of $\Phi$. A negative winner updates the internal decision history and emits no new generation event. Native load-change responses supply a signed Gaussian alternative, averaged over load sites. Positive torque evidence is compared with a mixture of this alternative and continued recovery. This competition helps reject a load removal interpreted as generator input.

The implementation also profiles a common residual variance, floored at one, and compares onset offsets from −8 to +12 reports at a two-report spacing. These approximations produce an empirical likelihood score. They provide no global optimality or guaranteed sequential false-alarm bound. A declaration requires a local evidence peak over three evaluated onsets and uses the existing sparse-PMU integrity arbitration.

## Development and selection

The development split retains all augmented views with their physical parent. Fitting uses 22 parents and calibration uses 22 different parents. The covariance uses training windows whose support contains no scheduled transition. The threshold scan uses the physical, unaugmented records. It considers 11 fixed evidence thresholds and retains at least the current reader's two detected calibration pulses. Among feasible thresholds it minimizes calibration extras, then maximizes exact source counts and selects the smaller threshold. The selected threshold is 160.

| Torque-only development result | Current train | Candidate train | Current calibration | Candidate calibration |
|---|---:|---:|---:|---:|
| Scheduled pulses | 3 | 3 | 4 | 4 |
| Detected | 2 | 2 | 2 | 2 |
| Exact source | 1 | 1 | 1 | 2 |
| Extra declarations | 1 | 0 | 1 | 0 |

The development search also tested unconditional recovery covariance, channel subsets and polynomial detrending. Their results informed selection. These development counts have PMU-time matching, exclude augmented integrity records and precede the prospective seven-class elapsed-time comparison. Four calibration pulses cannot establish population-level sensitivity.

To reconstruct the final fit, run the following commands after runtime setup and common development preparation.

```shell
python models/fit_conditional_torque.py
python reproducibility/calibrate_torque.py --rescan --output output/torque_fit --select
```

The paired prospective test freezes source files, fitted arrays and development inputs before the random evaluation draw. It uses the same 555 streams for both readers, including 165 wholly quiet records, 510 events and 30 operating blocks. Each reader uses four CPU lanes and a 30 Hz elapsed clock, with worker retirement between every two complete records. Source estimation, waiting and processing count toward the 1.5-second deadline. Every unmatched declaration counts toward the seven-extra budget. [Protocol](../reproducibility/torque_recovery_protocol.json)

Generation exhausted memory after 11 complete blocks. It resumed from those checkpoints with cyclic-object collection after each ANDES solver task. A later process-pool stall required a fresh child for each solve and one outstanding task per lane. Generation then used two simultaneous solvers, while evaluation retained its four CPU lanes. These orchestration changes preserve the draw and invoke the frozen simulation and reader functions. Both prediction series are sealed before scoring. [Restart receipt](../reproducibility/torque_recovery/generation_restart.json)

The user requested that timing wait for the simultaneous `e4_census.py` calculation to finish. The orchestration checks for that process after sealing the simulated panel and starts the timed passes when it exits.

```shell
python cli/torque_recovery.py prepare
python cli/torque_recovery.py freeze
python reproducibility/resume_torque_run.py
```
