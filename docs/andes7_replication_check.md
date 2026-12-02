# Clean-checkout replication audit

Audit performed on 2026-12-02 from the public commit
`ee10027c2eab4013dbf2044741414fa75dc87847`, unpacked with `git archive` into
an empty ignored `output/audit-ee10027/` directory. The checkout contained no
`src/` directory. Runtime setup used the local archive
`output/andes7-runtime.zip`, SHA-256
`0289828d713fe31491fd522da469150ea183613edea2223a12b8ee85316db0bf`; no NAS
path or remote asset download was used.

## Preparation and freeze

`python cli/andes7.py prepare` rebuilt 62 training views from 22 parents and
70 calibration views from 22 parents. `python cli/andes7.py freeze` then
produced the same complete `material` object and the same closure as the
committed `reproducibility/andes7/freeze.json`:

```text
e127a42292ab8234058d33bb1b7f0245cf7081e7b1158b4b0ee9af010c29fe26
```

The generated `freeze.json` itself also matched byte for byte: SHA-256
`119271ef3bf51e90bf6b987cdc404a73de282b2b85c103beff5767e4cd3acf2e`.
No `draw.json` or blind panel directory was created.

## Reader imports and opened assets

Built all three readers from the clean checkout's CLI and fitted weights:
physics, trees, and CNN-F. Python module origins were:

| Module | Origin |
|---|---|
| `bayes_v3.model` | Installed runtime `src/bayes_v3/model.py` |
| `fast7_model` | Installed runtime `src/fast7_model.py` |
| `seven_trees` | Installed runtime `src/seven_trees.py` |
| `models.andes_controls` | Clean checkout `models/andes_controls.py` |

An audit hook recorded file opens during reader construction. It found zero
opens under the clean checkout's `src/` path (which was absent). Runtime reader
code and model assets resolved through the installed runtime directory; the
ExtraTrees and CNN-F weights resolved under `models/weights/andes7/`. This
checks reader construction only and does not run the blind replay or scoring.
