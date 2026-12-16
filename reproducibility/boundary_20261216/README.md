# Can the same source explain both ends of a disturbance?

The [paired test](../../models/paired_boundaries.py) searches an archived phasor record for a finite change and its removal. A mechanical pulse needs a positive onset projection and a negative return projection at the same generator. A large response in just one window cannot dominate the decision. We estimate the second moment of recovery from development data and restrict it to surviving current angles before solving for a matched filter. The reader runs without a simulator. Fitting and evaluation used ANDES simulations.

## What was frozen

- [Code and protocol](protocol.json) were published at commit **fa203d5**, including training inputs, weights, family thresholds and the decision rule for comparing methods. Two previously examined 30-block archives became development data. All 30 blocks of andes7_comparison and the first 15 of torque_recovery were used for fitting. The last 15 blocks of torque_recovery supplied calibration. Each development archive groups records by operating point and shared noise. The new draw tests new trajectories at represented sites.
- A [new seed](draw.json) was drawn after freezing. The [data seal](data_seal.json) and [predictions](predictions.json) were committed at **58216fc** before scoring. All 15 blocks completed, for 270 records, 255 events and 75 quiet records. Each 24-second record contains 720 reports. The secondary view suppresses PMU29 from the beginning and retains the 210 physical events and quiet records. It is paired with the first view.
- [Results](results.json) give both views and paired contrasts. The stated criterion was higher joint F1 with at most as many extra calls as **each** learned control. **This criterion failed** against the GNN and Transformer because of the extra calls. Forensic matching uses one-to-one onset assignment within eight reports, followed by the entire class and asset tuple. Macro-F1 or elapsed-time results from other campaigns have different definitions.

| Proposal rule | Detected | Classified | Exact | Extra | Joint F1 | Exact without PMU29 |
|---|---:|---:|---:|---:|---:|---:|
| ExtraTrees | 228 | 228 | 228 | 10 | 0.9249 | 159 |
| GNN | 214 | 212 | 212 | 5 | 0.8945 | 110 |
| Transformer | 228 | 226 | 226 | 1 | 0.9339 | 79 |
| Multiscale GNN | 240 | 240 | 240 | 6 | 0.9581 | 129 |
| Onset only | 205 | 198 | 198 | 5 | 0.8516 | 165 |
| Identity covariance | 193 | 178 | 178 | 0 | 0.7946 | 145 |
| Paired test | 252 | 252 | 252 | 6 | 0.9825 | 183 |

The strongest learned control and the paired method both issued six unmatched calls. The difference in joint F1 was 2.44 percentage points with a paired 95% percentile interval of 0.70 to 4.22 points, resampling the 15 operating blocks 12,000 times. These intervals condition on the fitted models and do not cover initialization variability, repeated designs or model selection. No multiple-comparison correction was applied.

All methods use an identical class-conditioned site ranker except the two ablations. They also share direct identification of a missing stream, the temporal rule for mixed events and peak suppression. The neural networks and forest produce family scores. Consequently the gain is evidence about proposals and their interaction with this ranker. The local multiscale GNN is not an implementation of PI-MSA. The source labels in this evaluation comprise buses 6, 14, 16, 21, 24, 27, 32, 35 and 38 for faults, eight opening sites, generator buses 32, 35 and 38, and load buses 16, 21, 24 and 27. BUS36 was absent.

## How to check the result

The [test archive](test.zip) contains the intact PMU array, the labels for scoring and the fitted response bank. Inference takes one array at a time and never requires labels. Use a 720 by 8 by 5 NumPy array. Rows are at 30 Hz, streams are ordered 2, 5, 6, 10, 19, 22, 29, 39. Coordinates are log voltage magnitude ratio, voltage angle deviation in radians, calibrated current magnitude, current angle deviation in degrees and the binary availability indicator. See the paper for current-terminal assignments.

From the repository root, the first command audits saved results and regenerates the table, macros and plot. It recomputes every paired and onset prediction, with and without PMU29, and verifies the recorded counts for every classifier. The second command reads one record saved as a NumPy file.

    python -m cli.boundary_report
    python -m cli.paired_read record.npy --frozen
    python -m pytest -q tests/test_paired_boundaries.py

The classifier predictions are archived. Rebuilding classifier weights additionally requires the original local ANDES development archives and the environment in the protocol. The study trained 500 trees and one seed each for the GNN, Transformer and multiscale GNN with 26 epochs. Training uses the same windows across learned methods. Windows span 18 previous and 72 current or subsequent reports, with unavailable right padding. Centers range from 45 to 696 every three reports. Each method has its own thresholds selected before comparing methods. Family calibration awards one unit per onset match and subtracts four per extra before arbitration. An unprofitable family is disabled. This happened for torque in the identity-covariance ablation. A separate comparison at a strictly matched alarm rate remains open.

For a **new** campaign use a clean research copy with an empty output directory for the new trial and preserve this archive. The original sequence of commands is below. The draw is random. To repeat the original draw instead, retain the published protocol and draw and verify the identical weight and input hashes first. Saved predictions can be graded with the exact design.json extracted from the test archive under output/boundary_20261216/blind. The full draw also uses the authenticated runtime in output/reproducibility/runtime. The reusable reader and the packaged audit do not need these training archives.

    python -m cli.paired_controls train
    python -m cli.boundary_trial freeze
    python -m cli.boundary_trial draw
    python -m cli.boundary_trial predict
    python -m cli.boundary_trial grade
    python -m cli.boundary_transfer
    python -m cli.boundary_noise
    python -m cli.boundary_report --pack

The transfer commands additionally use the historical 70/30 archive and the external SGSMA CSVs described in the [prior study](../seven_7030/README.md). The --pack option creates a new archive exclusively. The fields covered_assets, exact_covered and exact_other in the standard result schema refer to the older 70/30 label set. They must not be interpreted as coverage of this catalogue.

## Failure analysis and subsequent changes

The three misses are records 128, 133 and 182, numbered from zero. The first and last are openings of line 1–39. The middle case is torque at BUS38 after a fault at BUS16. The six extras are torque proposals on records 45, 97, 98, 114, 117 and 201. Four follow faults and two precede the reclosure of line 21–22. No quiet file generated an alarm. Under PMU29 loss, 38/60 isolated or following pulses were located, down from 59/60. Bias and mixed events are outside that outage comparison.

The [historical check](transfer.json) exposed an input problem. The previous 216 records all have 45 empty reports at startup. A whole-record intersection of available channels excludes every source. The frozen reader recovered only 24/312 labels. At most 166 labels were in its catalogue. The [startup adapter](prefix.json) represents the common prefix by zero centered levels and increments, rejects proposals without 22 reports of history and preserves internal losses. It got 112/312 with 1,966 extras. It leaves both sealed nominal views unchanged.

The [exploratory noise correction](noise.json) estimates pooled angle-increment scale from the first 31 startup reports. Above 0.2 normalized units it adds excess variance over a 0.1 scale, using the correlation of differences of an AR(1) process with coefficient 0.65, taken from the stress generator. Known startup conditions and the noise law are material assumptions. This gave 122/312 with 15 extras. In RAW0001 both variants recovered 4/12, all missing streams, with 11 extras. These are diagnostics designed after inspection, without independent validation. The default single-record reader handles the common prefix. The --noise flag opts into the diagnostic covariance correction. Use --frozen to reproduce the original support rule.
