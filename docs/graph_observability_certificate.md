# Structural observability certificate for isolated fault candidates

`models.graph_observability_certificate.certify_fault_unobservable` can issue a
strictly limited certificate when a candidate fault bus lies in an electrical
component with no available voltage channel and no available current channel
on an in-service incident branch. The graph is rebuilt from the current
ANDES `Line.ue` equation statuses. A status change, including a line reclosing,
therefore changes the graph and must be checked again; a reclosed cut that
reconnects the component to a PMU cannot be certified.

The certificate requires an explicit complete controller-path audit. Known
ANDES controller schemas include optional remote-bus/frequency inputs (for
example, IEEEST `busr`/`busf` fields), so the default is fail-closed. Every
remote signal dependency should be passed as a conservative bus-to-bus link;
any global or unlocalized controller path disables certification. The code
never presumes that all controls are local. Native PMU current channels must
be resolved through the plant's terminal mapping, including remote terminals,
and only current coordinates that are actually available count as observed.

For the IEEE-39 case inspected with ANDES `setup()` (no PFlow/TDS run), the
branch between buses 20 and 34 is `Line_42`; it is in service nominally
(`ue=1`). Replacing that status with `ue=0` yields the singleton electrical
component `{34}` in the case graph. The declared PMU voltage buses do not
include 34. The terminal mapping table lists current branches 2-3, 5-6, 6-7,
10-11, 16-19, 21-22, 28-29, and 1-39, none incident on bus 34. That mapping
file itself marks several identities as historical hypotheses or partial
validation; this graph result is conditional on the runtime plant's actual
`_terminal_lines` mapping and availability mask, not proof of physical CT
wiring.

The initialized IEEE-39 model has active TGOV1N, IEEEX1, and IEEEST devices.
The installed IEEEST schema supports remote `busr` and `busf`; in this case
`busr` is unset and each `busf` points to a BusFreq at its own machine bus.
`audit_native_controllers` resolves these table-based paths but still requires
the caller to attest that no external/user-defined signal path exists. Without
that attestation the certificate remains disabled.

A positive certificate means only that the declared structural graph contains
no observation path under these audited assumptions. It returns the neutral
comparison BF=1 (log BF=0); it does not prefer or delete either hypothesis.
Covariance changes, numerical regularization, and likelihood artifacts are not
physical observation paths. This graph test is not a nonlinear ANDES proof:
island regularization, unlisted controller logic, protection logic, and
unmodeled cross-component couplings can invalidate its assumptions. If any
such path cannot be ruled out, leave `controller_audit_complete=False` or set
`global_controller_path=True`, and no certificate is issued.
