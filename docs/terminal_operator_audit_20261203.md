# Audit of the IEEE-39 terminal-current operator (2026-12-03)

## Verdict

The checked-in simulation establishes eight **voltage sample locations** and
eight **assumed oriented branch-current channels**. It does not establish that
eight physical PMU devices were installed at those buses, nor that the mapped
current terminals were the producers of measured data. For scope and manuscript
wording, say “eight voltage/current phasor channels” or “eight PMU-like
channels” when describing this synthetic operator. Do not call the channel map
verified PMU placement.

The distinction is material: two mapped current channels are at the opposite
terminal from their paired voltage location, and the mapping file itself labels
the terminal assignments as historical hypotheses rather than producer
identity. The PMU5 entry is an archived, unverified alternative, and PMU39 has
only partial current-phase validation. See
[`tables/generated/measurement_terminals.tex`](../tables/generated/measurement_terminals.tex).

## Evidence inspected

The active runtime map is
`output/reproducibility/runtime/data/andes_reference/terminal_mapping.csv`
(SHA-256 `74c1ba517d22f0c7d8c478c55fff32207d826a816c291187cb86d6c3b91bd9be`).
The corresponding `terminal_operators` in
`output/reproducibility/runtime/src/andes_paired_torque_dec01.py` uses the
IEEE-39 branch parameters, transformer tap/phase and shunts to form a complex
branch-current operator. It multiplies the operator by the CSV polarity, gain,
and phase-bias values. The voltage channels are sampled from the bus voltages
at PMU bus IDs `{2,5,6,10,19,22,29,39}`.

The simulator's `clean_measurements` then reports relative voltage
`V(t)/V(0)` and relative current angle `arg(I(t)/I(0))`; current magnitude is
`|I(t)| + center`. Consequently, a constant current polarity and phase-bias
rotation cancel from the current features, and magnitude discards polarity.
Positive gain remains in current magnitude. Thus the observed normalized
inputs do not validate CT polarity or absolute current phase bias; those are
assumed operator metadata. The voltage channels are also relative to their own
initial phasors, so they do not retain an absolute common phase reference.

For a reciprocal two-port with nonzero mutual admittance, write

\[
I_i=Y_{ii}V_i+Y_{ij}V_j,\qquad
I_j=Y_{ji}V_i+Y_{jj}V_j.
\]

If `Y_ij != 0`, eliminating `V_j` gives

\[
I_j=\left(Y_{ji}-\frac{Y_{jj}Y_{ii}}{Y_{ij}}\right)V_i
    +\frac{Y_{jj}}{Y_{ij}}I_i.
\]

This shows that a remote-terminal current can be derived from a local voltage
and current under a known, calibrated two-port model and a consistent complex
phasor reference. It does not prove that the remote current was measured by the
same physical PMU. The current operator in this simulator computes branch
currents from the complete simulated bus-voltage state; it does not establish
the physical producer or demonstrate a field measurement/reconstruction path.

If the branch is open and the model has `Y_ij = 0`, this elimination is
singular. A remote terminal current then cannot be inferred by this formula
without other information. The simulator additionally centers the mapped
branch-current channel during a scheduled line opening using the known event
schedule. This is a synthetic measurement assumption; a real-time detector
cannot use event identity or breaker status as an oracle. Physical measured
current may naturally fall on an open branch, but the map and producer still
need independent verification.

## Channel map

“Polarity” below is the operator sign, not a verified CT wiring test. “Terminal”
is the end whose current is used by the simulator. The status text is carried
from the source CSV.

| Voltage bus | Branch | Current terminal | Side | Operator sign | Gain | Bias (deg) | Source-map status |
|---:|:---:|---:|:---:|---:|---:|---:|:---|
| 2 | 2–3 | 3 | dst | +1 | 0.9581 | −1.173 | Historical terminal hypothesis; not producer identity |
| 5 | 5–6 | 5 | src | +1 | 1.0361 | +0.312 | Archived alternative producer; CT unverified |
| 6 | 6–7 | 6 | src | +1 | 1.0077 | +1.495 | Historical terminal hypothesis; not producer identity |
| 10 | 10–11 | 11 | dst | −1 | 1.0041 | +2.224 | Historical terminal hypothesis; not producer identity |
| 19 | 16–19 | 19 | dst | +1 | 1.0384 | +0.481 | Historical terminal hypothesis; not producer identity |
| 22 | 21–22 | 22 | dst | +1 | 1.0189 | +0.094 | Historical terminal hypothesis; not producer identity |
| 29 | 28–29 | 29 | dst | −1 | 1.0316 | −6.170 | Historical terminal hypothesis; not producer identity |
| 39 | 1–39 | 39 | dst | −1 | 0.9298 | +30.053 | Partial current-phase validation |

The terminal bus differs from the paired voltage bus for PMU2 (bus 3 versus
voltage bus 2) and PMU10 (bus 11 versus voltage bus 10). The six other table
rows have matching bus numbers, but their CSV status still does not verify
producer identity or physical installation.

## Claim boundary

The operator is suitable as an explicitly described synthetic IEEE-39
voltage/current channel model with fixed terminal assumptions. Claiming “eight
PMUs placed at buses …” would require independent producer/device evidence,
verified terminal wiring and orientation, calibrated gain and phase references,
and a measurement path that does not depend on event or breaker-status labels.
The current evidence supports sparse phasor channels in simulation, not a
verified eight-device PMU deployment.
