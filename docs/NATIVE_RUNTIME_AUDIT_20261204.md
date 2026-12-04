# Native runtime CPU audit (2026-12-04)

## Finding

The timing gap in the supplied preflight (`CPU 0`: 26.5 s total; `CPU 2`: 43.1 s; `CPU 2` torque alarm: 14.95 s versus 8.87 s deadline) is consistent with Windows hybrid-core placement. This audit ran no reader, simulation, calibration, or label scoring. The machine reports an Intel Core Ultra 9 185H, 22 logical CPUs and 16 physical cores. `GetSystemCpuSetInformation` reports efficiency class 1 for logical CPUs 0–1, 10–19, and class 0 for CPUs 2–9 and 20–21. The fixed linear-algebra workload independently measured the latter class slower on this host.

The previous lane selection `cpu_affinity()[::2]` starts with CPUs `[0, 2, 4, 6]`: one class-1 CPU and three class-0 CPUs. For the same SPD 180×180 solve plus 180×180 by 180×32 matrix product, representative isolated rates were CPU 0: 2,559 iterations/s, CPU 2: 1,703, CPU 4: 1,582, CPU 6: 1,902, compared with CPU 12: 3,927, CPU 14: 3,812, CPU 16: 3,829, and CPU 18: 3,959. Thus CPU 2 was 2.3× slower than CPU 18 in this workload. This supports affinity as a concrete contributor to the preflight spread; it does not establish that affinity is the only cause.

## Affinity recommendation and limits

Use one logical CPU from each of four distinct class-1 physical cores: `[13, 18, 17, 14]`, corresponding to core IDs `[12, 18, 16, 14]`. These were the four fastest measured physical cores and avoid sibling CPUs. Pin every worker to its selected CPU; do not derive the worker list by taking every other CPU from the allowed list. Preserve the same fixed CPU assignment for all readers in any later comparison. The four-way concurrent microbenchmark reached about 3,054 aggregate iterations/s (roughly 746–785 per lane), far below the sum of isolated rates. The result shows shared-resource/power contention in this workload, so four workers should not be assumed to deliver fourfold throughput. Measure actual reader latency on the chosen lanes before making a runtime claim.

NumPy, SciPy, and ANDES were imported without constructing or running a simulation. `threadpoolctl` then reported three loaded OpenBLAS libraries, each configured for one thread. This confirms the requested single-thread BLAS setting after those imports. The benchmark pins one CPU at a time, excludes a warm-up solve, and runs two 220 ms trials per allowed CPU. Its workload is a hardware placement diagnostic, not a proxy for the nonlinear ANDES reader. Windows CPU-set class/core metadata and every trial are preserved in the JSON receipt.

The runtime’s constructor/startup contribution may be excluded only when reporting post-construction inference time and must be recorded separately. Data-dependent scale/operating-point fitting is not generic model loading; it belongs in the measured end-to-end latency unless the deployment protocol explicitly completes it before the prediction clock starts. Dynamic model initialization at report 23 remains inside the prediction interval. No filtering of failed or slow records is justified by this hardware audit.

## Receipt

- Machine/CPU-set metadata, per-CPU trials, concurrent four-lane results, and post-import thread-pool state: [native_cpu_timing_audit_20261204.json](../output/native_cpu_timing_audit_20261204.json).
- Receipt SHA-256: `630d0134ab0ad3ecd5561b0d59c8e14ced05cc79f8e53c444c0c5059983e1e63`.
- No development or blind labels were read, and no simulation, reader, calibration, or full-run evaluation was launched.
