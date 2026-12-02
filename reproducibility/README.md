# Reproducing the seven-class comparison

| Question | Evidence or command |
|---|---|
| What counted as a successful diagnosis? | The [prospective protocol](andes7_protocol.json) fixes the reader inputs, delivery deadline, source catalogue, four accuracy targets and extra-alarm budget. |
| What were the observed results? | [Scores and paired intervals](andes7/results.json). Run `python reproducibility/verify_results.py` to recount the released declarations, or `python reproducibility/render_table.py` to regenerate the article's comparison table. |
| Which code, weights and draw produced the comparison? | The [freeze](andes7/freeze.json) identifies the runtime, models and development data. The [draw](andes7/draw.json) records the evaluation seed issued after that freeze. |
| Did the physical intervention reach the instruments? | The [paired torque study](torque_validation/README.md) reports each generator and its matched recovery control. Recompute the eight contrasts with `python reproducibility/replay_torque.py` following runtime installation. |
| Can a clean checkout rebuild the readers? | The [installation guide](../docs/reproducibility_runtime.md), [dependency versions](requirements.txt) and [clean-checkout audit](../docs/andes7_replication_check.md) document the process. |
| How do I regenerate the observations or rerun delivery timing? | The [experiment guide](../docs/andes7_study.md) gives the commands for both a new random draw and the published draw. |

The archived prediction rows contain each alarm's delivery time. Recounting those rows measures the original run. Replaying PMU streams measures delivery timing on the machine that executes the replay.
