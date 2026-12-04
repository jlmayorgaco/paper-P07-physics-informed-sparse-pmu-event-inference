# Native ANDES state-model adapter

`models/native_state_model.py` exposes the installed ANDES IEEE-39 DAE to a
causal state observer. It is a plant adapter, not an event classifier and not
a reduced-network approximation.

## API

```python
model = NativeStateModel(load_scale=1.0, runtime=None, dt=1 / 30)
x = model.state_vector()                  # absolute reduced native state
z = model.measurement()                   # 32 normalized PMU features
mask = model.measurement_mask()           # false for unavailable current channels
lin = model.linearize(dt=1 / 30)           # A, F, B_torque, Gamma, H, mean, mask
obs = model.observation_model()            # same H, without a flow exponential
model.set_state(x, project=True)           # native DAE consistency projection
model.set_torque(torque10)                 # persistent additive GENROU torque
model.advance(dt, torque10=None)           # None keeps current torque; steps <= 1/128 s
model.clear_torque()
model.apply_electrical(code, source, active, amplitude=0.0)
saved = model.snapshot()
model.restore(saved)
model.close()
```

The state is the absolute value of 150 free nonzero-`Tf` coordinates after
folding zero-`Tf` equations and applying the full algebraic left-nullspace
constraints. `set_state` embeds that vector into the native state, then
Newton-solves live algebraic variables, participating zero-`Tf` states, and
20 dependent differential coordinates. It also chooses the 20-dimensional
right-null algebraic gauge so the differential flow stays tangent to the
constraint manifold. A singular or nonconvergent projection raises an
exception.

`linearize` returns local `A`, `B_torque`, and normalized measurement Jacobian
`H`. `F = expm(A*dt)` and `Gamma` are the zero-order-hold transition and torque
input matrices. `physical_mean` is the current measurement from the nonlinear
ANDES state. Currents use the P07 runtime terminal operator and baseline
phasors from the solved operating point; an open monitored branch masks its
current magnitude and angle, and a near-zero current masks its angle.

Electrical code 1 selects a native finite-impedance fault at a bus, code 2
opens/recloses a native line, and code 4 applies/restores a selected PQ demand
step. Torque is additive at the ten native `GENROU.tm` equations and persists
until changed or cleared; snapshots include the current torque vector. Fault
activation is applied through the native fault-admittance service. These are
explicit inputs; the adapter does not read labels, future samples, held-out
metadata, or event schedules.

The global torque residual uses `GENROU.tm.a`, not the internal equation
indices in `tm.ae`. Direct state-fixed differences verify the ten input
columns. The [current local audit](native_observer_audit.md) also compares the
implemented one-report response with native ITM.

`advance` applies a changed torque through a consistency projection at the
current time before its first ITM substep, then holds the input constant for
the requested interval.

## Scope and limits

Construction solves PFlow at the requested load scale and initializes TDS.
Tests check the native linearization shapes, projection at equilibrium and a
small native state update, one finite-difference check of `H`, torque/fault
input behavior, input validation, and 0.1 s of quiet integration. They do not
evaluate event detection, classification, source
localization, PMU noise, or robustness. The measurement terminal map is the
existing runtime calibration and retains its documented unverified producer
identity status. Re-linearization is local to the current state and topology;
an observer must supply only prefix-causal state estimates and decide when to
refresh the local model.
