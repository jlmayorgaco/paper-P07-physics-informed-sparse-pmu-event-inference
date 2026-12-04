# Primary ANDES latency audit (2026-12-04)

## Integrity and scope
- Primary results.json SHA-256: 92c47dc20c59525aba38cd3a7eb997c2c03de63807caecbfc3383cea80a389f6 (matches the requested anchor).
- clocked-alarms.zip SHA-256 observed locally: 1efdf5638c8452e8ad695f4eed615d21c47e9ae3de6c3e91d77089a1d7b5add8; 10 members matched the ZIP manifest.
- The three local 555-row raw ledgers passed cli/andes7.py canonical sha256 recomputation, matched their per-method seals, and matched the released JSONL rows and seals.
- These checks establish internal consistency and agreement with the supplied result hash. No external signature or independent ZIP digest was available, so this audit does not claim independent external authentication of the ZIP.
- Source chain: reproducibility/bootstrap.py and cli/andes7.py match the primary freeze; bayes_v3.release._event_match came from output/reproducibility/runtime/src/bayes_v3/release.py, whose digest matches the frozen runtime entry and runtime manifest.
- Scope excludes all active replay artifacts under output/review_revision_20261204; no model, simulation, or heavy profiling was run.

## Method
For each primary truth event, the frozen _event_match greedily assigns one unused alarm in onset/code order. It accepts onset <= detected <= onset+45 reports and detected/30 <= publish_call_end_seconds <= onset/30+1.5 s; earliest (detected, publication time, alarm index) wins.
For matched alarms, latency is publish_call_end_seconds - onset/30; observed horizon is (observed_at_prefix - onset)/30; remainder after the observed prefix is publish_call_end_seconds - observed_at_prefix/30. Quantiles use NumPy linear interpolation. Event latency and both components are conditional on timely matches; misses/ineligible events are counted separately and receive no imputed 1.5 s latency.
The remaining-after-prefix quantity is coalesced: it can include deliberate/coalesced waiting and call execution. Row records do not retain per-call start/end lists; pure queue delay and computation cannot be separated. calls, compute_s, startup_s, and max_backlog_reports below are separately aggregated across records, not attributed to individual alarms.

## Matched event latency by method and class
| Method | Class | Events | Matched | Misses | Latency n / median / p95 / max (s) | Observed horizon median / p95 / max (s) | Remainder median / p95 / max (s) |
|---|---:|---:|---:|---:|---:|---:|---:|
| physics | 1 | 120 | 120 | 0 | 120 / 0.136903 / 0.408190 / 0.835805 | 0.100000 / 0.168333 / 0.433333 | 0.036903 / 0.254977 / 0.402472 |
| physics | 2 | 120 | 119 | 1 | 119 / 0.131102 / 0.497078 / 1.446993 | 0.100000 / 0.200000 / 0.600000 | 0.031102 / 0.352090 / 0.897119 |
| physics | 3 | 120 | 76 | 44 | 76 / 0.942561 / 1.310495 / 1.481227 | 0.850000 / 0.966667 / 1.200000 | 0.102029 / 0.405697 / 0.483651 |
| physics | 4 | 60 | 51 | 9 | 51 / 0.191164 / 1.075248 / 1.419909 | 0.100000 / 0.483333 / 0.800000 | 0.084758 / 0.566170 / 1.004733 |
| physics | 5 | 30 | 21 | 9 | 21 / 1.258817 / 1.455783 / 1.489842 | 1.166667 / 1.233333 / 1.266667 | 0.106137 / 0.193568 / 0.289842 |
| physics | 6 | 30 | 24 | 6 | 24 / 0.903096 / 1.340551 / 1.395823 | 0.850000 / 1.061667 / 1.200000 | 0.045656 / 0.389335 / 0.517926 |
| physics | 7 | 30 | 30 | 0 | 30 / 0.036133 / 0.238995 / 0.354584 | 0.000000 / 0.103333 / 0.166667 | 0.036133 / 0.135662 / 0.187918 |
| trees | 1 | 120 | 95 | 25 | 95 / 0.626720 / 1.176889 / 1.338744 | 0.566667 / 1.010000 / 1.300000 | 0.059391 / 0.209679 / 0.536769 |
| trees | 2 | 120 | 0 | 120 | 0 / — / — / — | — / — / — | — / — / — |
| trees | 3 | 120 | 0 | 120 | 0 / — / — / — | — / — / — | — / — / — |
| trees | 4 | 60 | 3 | 57 | 3 / 0.727731 / 0.965813 / 0.992266 | 0.666667 / 0.906667 / 0.933333 | 0.060328 / 0.060991 / 0.061064 |
| trees | 5 | 30 | 0 | 30 | 0 / — / — / — | — / — / — | — / — / — |
| trees | 6 | 30 | 0 | 30 | 0 / — / — / — | — / — / — | — / — / — |
| trees | 7 | 30 | 0 | 30 | 0 / — / — / — | — / — / — | — / — / — |
| cnnf | 1 | 120 | 95 | 25 | 95 / 1.035846 / 1.227659 / 1.450959 | 1.000000 / 1.043333 / 1.366667 | 0.035846 / 0.149823 / 0.243508 |
| cnnf | 2 | 120 | 0 | 120 | 0 / — / — / — | — / — / — | — / — / — |
| cnnf | 3 | 120 | 0 | 120 | 0 / — / — / — | — / — / — | — / — / — |
| cnnf | 4 | 60 | 4 | 56 | 4 / 1.097949 / 1.211896 / 1.220674 | 1.050000 / 1.128333 / 1.133333 | 0.047949 / 0.083562 / 0.087340 |
| cnnf | 5 | 30 | 0 | 30 | 0 / — / — / — | — / — / — | — / — / — |
| cnnf | 6 | 30 | 0 | 30 | 0 / — / — / — | — / — / — | — / — / — |
| cnnf | 7 | 30 | 0 | 30 | 0 / — / — / — | — / — / — | — / — / — |

## Record-level aggregates (555 records per method)
| Method | Field | n | Median | p95 | Max |
|---|---|---:|---:|---:|---:|
| physics | calls | 555 | 440.000000 | 720.000000 | 720.000000 |
| physics | compute_s | 555 | 19.188279 | 24.310636 | 81.087167 |
| physics | startup_s | 555 | 4.202311 | 11.913795 | 23.485636 |
| physics | max_backlog_reports | 555 | 7.000000 | 80.300000 | 370.000000 |
| trees | calls | 555 | 720.000000 | 720.000000 | 720.000000 |
| trees | compute_s | 555 | 5.552074 | 22.069005 | 35.956087 |
| trees | startup_s | 555 | 0.306971 | 3.145261 | 7.571058 |
| trees | max_backlog_reports | 555 | 1.000000 | 51.300000 | 174.000000 |
| cnnf | calls | 555 | 718.000000 | 720.000000 | 720.000000 |
| cnnf | compute_s | 555 | 5.623011 | 17.729425 | 36.573533 |
| cnnf | startup_s | 555 | 0.343205 | 5.292556 | 17.279208 |
| cnnf | max_backlog_reports | 555 | 2.000000 | 19.000000 | 258.000000 |

## Clock and constructor scope
In cli/andes7.py, build_reader is timed as startup_s and finishes before replay_one starts its own wall clock. Matched publication latency therefore excludes reader construction; startup is shown separately. The call runtime aggregate is not a per-alarm execution time.

## Reconstruction files and hashes
- Primary result: reproducibility/andes7/results.json — 92c47dc20c59525aba38cd3a7eb997c2c03de63807caecbfc3383cea80a389f6.
- Primary package: reproducibility/andes7/clocked-alarms.zip — 1efdf5638c8452e8ad695f4eed615d21c47e9ae3de6c3e91d77089a1d7b5add8.
- Freeze closure: e127a42292ab8234058d33bb1b7f0245cf7081e7b1158b4b0ee9af010c29fe26; run closure/panel: e127a42292ab8234058d33bb1b7f0245cf7081e7b1158b4b0ee9af010c29fe26 / e7093a25a9002cb8385348761923f06733e82f0afe48770f55abc2ccabc7aa65.
- JSON companion records member digests, raw ledger seal digests, raw row sample digests, matching formulas, class-level quantiles, and record-level aggregates.
