# IEEE-39 simulation

[plants.py](ieee39/plants.py) defines the grid disturbances and measurement conditions. [andes_solver.py](ieee39/andes_solver.py) integrates the electrical plant. [blind_panel.py](blind_panel.py) generates the reserved trajectories, checkpoints completed operating blocks and preserves the event schedule when numerical integration requires a finer step.

From the repository root, use `python cli/andes7.py generate` following setup, development preparation and freeze. For each physical measurement the first two channels are voltage magnitude in log scale and voltage angle in radians. The next two are branch current magnitude and angle, followed by the availability indicator. The estimator receives only the measurement prefix available at each clock tick. [Experiment guide](../docs/andes7_study.md)

[torque_validation.py](torque_validation.py) compares recovery with and without a mechanical pulse for the same fault or line opening. The [paired trajectories, settings and numerical results](../reproducibility/torque_validation/README.md) are available independently of the classification test.
