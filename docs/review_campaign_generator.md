# ANDES review campaign generator

`simulators/review_campaign.py` is a development utility for generating new
ANDES IEEE-39 parents and controlled robustness overlays. It does not alter the
frozen blind panel, `RAW0001`, models, or manuscript. The default destination is
`output/review_campaign_20261203`; this directory is created only when campaign
generation is requested.

## API and files

```python
from pathlib import Path
from simulators.review_campaign import build_design, generate_campaign

result = generate_campaign(
    Path("output/reproducibility/runtime"), seed=20261203,
    split="train", blocks=1, parents_per_block=20,
    workers=1, stress=False,
)
```

For a cheaper seven-stream physical/integrity check, pass `layout="compact7"`.
Each block contains fault+torque, line+torque and load+torque; one torque
record with a class-6 dropout; a quiet dropout (class 5); a quiet bias (class 7);
and a quiet control. This is a development check layout, not the full
train/calibration design.

Supported splits are `train`, `cal`, `development_check`, and `blind`. The first
three draw from the non-reserved ANDES catalog; `blind` draws from the
reserved catalog. Separate seeds and split tags produce disjoint parent IDs and
independent stochastic realizations. The default `parents` layout creates one
native physical event per event parent (classes 1–4); a quiet row and sensor overlays are also represented. Overlay
rows reuse their parent simulation by design, retain `physical_truth`, and carry
their own `truth`, onset/end, sensor, and amplitude. Arrays use `[N,720,8,5]`:
log relative voltage magnitude, relative voltage angle in radians, current
magnitude, current angle in degrees, and availability. `design.json` aligns with
successful rows in `pmu.npy`. A nonconverged parent makes generation raise after
the current block checkpoint is sealed. Failed parents are retained in that
seal, including complete design rows, exception text, and elapsed time; they
are not redrawn or silently substituted. Per-block `block_NNN/` directories and
checksums support restart after an interruption. Existing conflicting files
are preserved and cause a hard error.

`workers` accepts 1 or 2. The current first implementation executes one parent
at a time to keep peak memory bounded; two-worker scheduling is not active yet.
Campaign sizes should therefore be planned from measured wall time. The
parameter stress option samples inertia, governor/exciter time and gain scales
independently from 0.8 to 1.2, plus a constant-impedance ZIP fraction from 0 to
1. This is a stress cohort, not a paired nominal-vs-stress evaluation yet.

## Observer

`apply_observer` converts the voltage and current fields to complex phasors,
adds temporally correlated complex errors, applies an explicitly causal
first-order filter, then converts back to the stored representation. The
additional complex voltage error uses a stationary AR(1) real/imaginary stream
with fixed component standard deviation `tve_rms / sqrt(2)`. This defines its
expected relative voltage error RMS before filtering; the generator never
rescales a completed record. It separately measures the realized pre-filter
error and post-filter error in the audit. The default campaign observer is
identity (`tve_rms=0`, angular RMS 0, filter alpha 1), preserving the calibrated
legacy plant measurement. Use `render_observer_variants` to create distinct
post-measurement observer arrays from the same saved `source_pmu.npy`, without
rerunning ANDES. It applies each observer once per parent then reapplies
instrument overlays.

The reported additional voltage error is defined as

`sqrt(mean(abs(V_meas - V_true)**2 / abs(V_true)**2))`

over available voltage reports, measured before filtering. For example, an
explicit robustness observer can use `{"tve_rms":0.01,
"angular_noise_rms_rad":0.001,"correlation":0.65,"filter_alpha":0.65}`.
The existing ANDES plant generator adds its calibrated legacy noise before
this observer, so these are additional error parameters, not total measurement
error. This is a research measurement transformation and makes no IEEE
C37.118 P/M class compliance claim.

## Physical stress and limits

The local pinned runtime inspected for this generator is ANDES 2.0.0 with
`GENROU`, `TGOV1N`, `IEEEX1`, `IEEEST`, and `PQ`. Its `GENROU` inertia-like
parameter is named `M` (not `H`). The current wrapper scales `M`, available
governor/exciter time constants and gains, and PQ ZIP weights. Missing requested
parameters produce a hard failure with an audit rather than a fallback. ANDES
`PQ.config` exposes P and Q constant-power/current/impedance weights; the
runtime's legacy plant function resets the load model before transient
initialization, so this generator reapplies requested ZIP weights at
`TDS.init`. ZIP remains a candidate robustness factor until the resulting
transient model response is smoke-verified.

The reviewed code's randomization of `tau`/`droop` is not applied to the ANDES
plant. This generator instead records the model parameters actually changed.
The retry policy from the pinned runtime tries integration steps 1/128,
1/256, and 1/512 seconds with the same event and noise seeds; every attempt
and elapsed time is retained in successful audit or failure metadata. Each parent has an atomic
checkpoint so interrupted blocks resume without redrawing completed parents.
All physical simulation errors, including final nonconvergence, remain explicit
in checkpoint metadata and make generation raise. Do not interpret development or training records as a
completed seven-class evaluation or as results for the previously evaluated
readers.

## Initial measurement

Two 24-second class-3 torque smokes (BUS34, 3074 integration samples) converged
and emitted finite `[720,8,5]` records. The nominal solve took 9.71 s; a second
solve with ±20% model perturbations and ZIP 70/30 constant-power/impedance took
6.91 s with the Python process warm. The first smoke used a prior post-hoc
observer normalization that has since been removed and is not a valid observer
robustness result. The current default observer adds no error/filtering; the
current explicit AR(1) observer has unit-stationary process noise and only
audits its realized TVE-like error without rescaling. Thus a rough 200-parent
train set is 23–32 minutes of simulation time, and a 60-parent calibration set
is 7–10 minutes, before schedule overhead or nonconvergence. These two smokes
are a small sample, not a throughput guarantee.
