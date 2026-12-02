# ANDES physical torque and recovery validation

Reproduce with `python simulators/torque_validation.py`. The design pairs each cleared fault or line outage with a control trajectory that has no second input, then repeats the identical event with a 0.10 pu torque increment applied to GENROU at buses 32, 35, 36, or 38 during reports 240–269. Simulations use one CPU core and one BLAS thread. No estimator is fitted or tuned, and no blind/validation stream is read.

The initiating fault is a finite ANDES shunt at bus 32 (reports 180–209); the line event opens and recloses the 16–17 branch over the same reports. The second input occurs after the initiating event has cleared. The simulator record includes actual GENROU speed and shaft input, alongside TGOV1N output and calibrated eight-PMU measurements.

## Recovery in no-second-input controls

For each initiating event, the no-second-input control is compared with its own pre-event mean (reports 0–179) during post-clearance reports 210–239. Voltage angles are relative to each PMU's initial phasor; the report includes both that measured departure and its value after removing the per-report common phase. Neither is an absolute network phase reference.

| Initiating event | Control speed RMS departure (pu) | Control max speed departure (pu) | PMU angle RMS departure (rad) | PMU angle RMS, common phase removed (rad) |
|---|---:|---:|---:|---:|
| fault | 0.0010507 | 0.00256026 | 0.641945 | 0.0465168 |
| line | 0.000624922 | 0.00153766 | 0.0659916 | 0.0245469 |

## Paired results

| Initiating event | Torque site | Shaft input mean Δ (pu) | Target speed RMS Δ (pu) | All-machine speed RMS Δ (pu) | PMU voltage-angle RMS Δ (rad) | RMS / 0.001 rad floor | Effective-input max before pulse (pu) | Effective-input mean during pulse (pu) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| fault | 32 | 0.0942 | 8.53752e-05 | 4.04052e-05 | 0.0154535 | 15.45 | 0 | 0.1000 |
| fault | 35 | 0.0932 | 7.3412e-05 | 3.7073e-05 | 0.013505 | 13.51 | 0 | 0.1000 |
| fault | 36 | 0.0924 | 8.40091e-05 | 4.21734e-05 | 0.0153814 | 15.38 | 0 | 0.1000 |
| fault | 38 | 0.0896 | 7.10971e-05 | 3.70712e-05 | 0.0136425 | 13.64 | 0 | 0.1000 |
| line | 32 | 0.0938 | 9.16822e-05 | 4.33853e-05 | 0.0165322 | 16.53 | 0 | 0.1000 |
| line | 35 | 0.0930 | 7.48678e-05 | 3.78425e-05 | 0.0137609 | 13.76 | 0 | 0.1000 |
| line | 36 | 0.0922 | 8.64062e-05 | 4.32943e-05 | 0.0157527 | 15.75 | 0 | 0.1000 |
| line | 38 | 0.0895 | 7.21143e-05 | 3.74884e-05 | 0.0136886 | 13.69 | 0 | 0.1000 |

The channel RMS values and maximum PMU excursion are in `results.json`; the full paired PMU/state differences are in `paired_deltas.npz`. The angle noise-floor ratio is descriptive signal scale, not a fitted decision threshold. With one operating point, this study does not establish population-level detectability or source localization. The available RAW0001 digital-twin replay represents its generation episode as an equivalent active/reactive-power pulse; it therefore does not supply independently measured GENROU shaft torque for a direct torque-truth comparison.
