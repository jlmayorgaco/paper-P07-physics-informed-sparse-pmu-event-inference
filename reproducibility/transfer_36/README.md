# Can the eight PMUs identify a generator with no labeled pulses in the fit?

The [protocol](protocol.json) and equilibrium matrices were committed at c28e24f before drawing the [seed](draw.json). The [records](test.zip) and [fitted controls](controls.zip) were archived at c6799a6. The eleven [prediction ledgers](calls.json) for both masks were committed at a3acf52 before grading. [Full results](results.json) include each block and paired intervals. The [independent follow-up](../transfer_scale/) was developed after this test. Keep the draws separate.

## Scope and comparison

The 825 fitting records and 285 calibration records come from the same 45 and 15 archived operating blocks as the [paired study](../boundary_20261216/). The audit checked every source label and both endpoints of every line. Generator examples occurred at 32, 35 and 38. There was no event at 36 in either split. The entire electrical and mechanical model, including generator 36, is available. Earlier P07 work studied that machine. This is a source exclusion within a known plant.

A block comprises nine new 24 s trajectories. The same noise and demand act on a quiet case, a line opening and reclosure, a load change, a fault, two matched isolated pulses, two matched pulses after reclosure and one pulse rotating across six other held generators. The pair shares onset, duration and strength. Loss and bias views use the quiet trajectory. Mixed episodes remove a channel at pulse onset from each of the two isolated inputs. Each generator pair sees the same deleted PMU. No matched control or operating-point metadata enters the reader. Resample the 24 blocks, never individual events or derived masks.

The total is 216 simulations, 312 scored records, 336 events and 24 quiet records. Removing PMU29 from the start in the physical and quiet subset leaves 240 scheduled events. The registered rule required the lower endpoints of the three pointwise 95% paired intervals for the BUS36 gain to exceed zero and at most as many extra calls as every primary comparator. **It failed.** The supervised controls except the direct graph head use the same class-conditioned location step as the common-amplitude method. Their differences include how well each proposal aligns the two windows.

| Method | BUS36 exact / 72 | Exact / 336 | Unmatched calls | Joint F1 |
|---|---:|---:|---:|---:|
| Original three generators | 0 | 234 | 20 | .702 |
| Harmonic interpolation | 1 | 234 | 24 | .698 |
| Fixed equilibrium | 66 | 302 | 2 | .918 |
| Estimated load | 62 | 295 | 2 | .901 |
| Common amplitude, primary | 61 | 297 | 2 | .907 |
| ExtraTrees + shared location | 56 | 295 | 1 | .929 |
| GNN + shared location | 58 | 281 | 9 | .886 |
| Transformer + shared location | 61 | 292 | 0 | .923 |
| Multiscale GNN + shared location | 66 | 303 | 7 | .934 |
| Local joint graph + shared location | 63 | 291 | 13 | .902 |
| Local joint graph with its own site head | 0 | 120 | 13 | .372 |

For BUS36 the primary method scored 23/24 isolated, 22/24 after reclosure and 16/24 with simultaneous loss. On the six rotating machines it scored 12/24, including zero at 34 and 39. With PMU29 removed the primary rule scored 44/48 at BUS36 and made one unmatched call overall. ExtraTrees scored 23/48 and GNN 1/48 with zero extras each. The local graph model uses ideas in the abstract of [Sima et al.](https://doi.org/10.1109/TII.2026.3682628). It shares a temporal encoder across terminals, blends four graph maps and uses a class loss plus 0.35 times a conditional site loss. This is an independent model. These scores cannot be attributed to PI-MSA.

## What failed without PMU22?

An [exploratory diagnostic](diagnostics.json) was specified at 707555d before grading. On the same 96 isolated and post-line pulses at 35 and 36, removing PMU29 changed exact counts from 90 to 84. Removing PMU22 reduced the count to zero. [Post-score inspection](failure.json) found 93 nearby peaks and none passed the threshold. Giving the locator the onset and torque class produced 78 correct sites. This is a diagnostic with privileged information. A subsequent trial tests a proposal based on residual energy.

On previously inspected [RAW0001](raw.json), the primary method got the four losses and issued four unmatched calls. Five of twelve labels require assets missing from the output catalogue. The largest attainable exact count under that map is seven, even with correct times. The historical labels are a simulation and do not support a field validation claim.

## Verification

Run from the repository root using the versions pinned in the [parent protocol](../boundary_20261216/protocol.json). The first command replays all five physical arms on both views using the archived observations, without reading classifier weights. The report command checks the SHA-256 seals and the paired trajectory construction, regrades all methods and regenerates the paper exhibits.

    python -m cli.transfer_replay
    python -m cli.transfer_masks check
    python -m cli.transfer_failure
    python -m cli.transfer_report
    python -m pytest -q tests/test_paired_boundaries.py tests/test_transfer_36.py tests/test_transfer_scale.py

The optional command below also replays the classifiers. Only run it with a trusted repository and trusted model archive. The forest is a Python joblib object. Its SHA-256 is checked against the earlier protocol before loading.

    python -m cli.transfer_replay --trusted-controls

The static reader uses the released [equilibria](equilibria.npz). It makes no ANDES calls. For each demand factor the file contains the transition matrix F, one-report input matrix Gamma, seven current-angle rows H in scaled units and all eight equilibrium current magnitudes. An optional re-export uses the P07 [native state module at 6d56121](https://github.com/jlmayorgaco/paper-P07-physics-informed-sparse-pmu-event-inference/blob/6d56121/models/native_state_model.py) and the original runtime. Its source hash matches [export.json](export.json). The exporter solves the operating point and differentiates constraints at time zero. It never applies a disturbance. The twenty algebraic consistency constraints are retained through the coordinate reduction. The tests check the signs, the samples at input removal and the surviving covariance submatrix.

Recreating training or drawing another campaign needs the original development archives and the packaged simulator. Replaying the historical competition file separately needs the SGSMA source files. The frozen commands reject attempts to overwrite a draw. Reproduction from the published measurements does not require either source.
