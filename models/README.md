# Event readers

| Reader | Entry point | Parameters |
|---|---|---|
| MET_BAYES_GRAFO_ACTUAL | [Native ANDES observer](physics/model.py) | The [authenticated runtime](../docs/reproducibility_runtime.md) contains the frozen network response banks and calibration. The [source index](../reproducibility/physics_sources.json) maps the public physics modules to the files executed by the CLI. |
| MET_BAYES_GRAFO_RECUPERACION | [Conditional torque reader](conditional_torque.py) | [Recovery covariance and threshold](weights/conditional_torque.npz). Past PMU reports predict continued motion before a new generator or electrical input is considered. [Derivation and paired protocol](../docs/conditional_torque.md). |
| ExtraTrees | [Training and causal reader](andes_controls.py) | [Tree ensemble](weights/andes7/trees.joblib) and [training manifest](weights/andes7/manifest.json). |
| Adapted Li–Wang CNN-F | [Spectral classifier and trigger adapter](andes_controls.py) | [CNN weights](weights/andes7/cnnf.pt). The causal trigger, integrity decisions and physical source catalogue are shared with the tree comparator. |

Both learned readers use the same [ANDES development parents](../data/README.md). To retrain them without changing the published weights, run `python cli/andes7.py prepare` and `python cli/andes7.py train` in a new run directory using `--run-dir`. The fit writes to that directory's `refit/` folder. [Protocol and commands](../docs/andes7_study.md)
