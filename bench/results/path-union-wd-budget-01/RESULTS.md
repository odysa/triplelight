# WDBench positive return under a fixed query allowance

All 794 assignments remain visible, including 196 memory refusals. The 598 typed matches include pilot and diagnostic calls. Only the timed phase contributes latency samples.

## Acquisition and verdicts

Every acquisition exited 0. Audit exit 3 records a complete archive with adverse outcomes. Worker exit 0 indicates normal termination. Exit −15 records controlled server shutdown by SIGTERM. Neither provides credit for a failed answer.

| Phase | Workers | Calls | Matches | Refused | Accepted traces | Declined | Exit 0 | Exit −15 | Audit exit |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| pilot | 2 | 2 | 2 | 0 | 2 | 0 | 1 | 1 | 0 |
| diagnostic | 144 | 144 | 92 | 52 | 38 | 32 | 72 | 72 | 3 |
| timed | 324 | 648 | 504 | 144 | 0 | 0 | 162 | 162 | 3 |

## Memory feasibility

The target has 235 rows. The three singleton controls have 30, 46 and 204. All 54 control probes at 1,024 MiB matched without a union trace. They provide correctness checks only. Both pilot probes used Span at 1,024 MiB and matched. Pilot probes stay outside the sweep.

![Two API outcomes at each query allowance](budget.svg)

Each cell gives direct matches over the five diagnostic budgets, in MiB. A dash means no match at a tested allowance. All other target probes hit the query memory limit. No timed or historical call contributes to these sets.

| Arm | Rust | HTTP |
|---|---:|---:|
| S Stock | — | — |
| U Unset | — | — |
| P Packed | 8, 1024 | 8, 1024 |
| C Compact | 8, 1024 | 8, 1024 |
| B Single | 8, 1024 | 8, 1024 |
| A Adaptive | 4, 8, 1024 | 4, 8, 1024 |
| L Plain | 4, 8, 1024 | 4, 8, 1024 |
| I Bits | 4, 8, 1024 | 4, 8, 1024 |
| T Span | 2, 4, 8, 1024 | 2, 4, 8, 1024 |

## Diagnostic charges and seeks

At 1,024 MiB both APIs reported the same counters for each active strategy. The table counts the shared candidate identifiers once, then adds the SCC workspace. Packed and Compact report requests. The other five report charges. These are component subtotals, excluding unrelated operators and the engine cache. Seeks count calls to the index, including calls served from memory.

| Arm | IDs B | SCC B | Subtotal B | Count | Fill | Edge | Order | All seeks |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| P Packed | 1,436,928 | 5,029,248 | 6,466,176 | 570,131 | 570,131 | 717,598 | 235 | 1,858,095 |
| C Compact | 1,436,928 | 3,592,320 | 5,029,248 | 570,131 | 570,131 | 718,011 | 235 | 1,858,508 |
| B Single | 1,436,928 | 5,029,248 | 6,466,176 | 0 | 570,131 | 717,598 | 235 | 1,287,964 |
| A Adaptive | 1,436,928 | 5,029,248 | 6,466,176 | 0 | 570,131 | 717,598 | 235 | 1,287,964 |
| L Plain | 1,436,928 | 3,592,320 | 5,029,248 | 0 | 570,131 | 718,011 | 235 | 1,288,377 |
| I Bits | 1,436,928 | 3,615,136 | 5,052,064 | 0 | 570,131 | 717,598 | 235 | 1,287,964 |
| T Span | 409,424 | 3,615,136 | 4,024,560 | 0 | 570,131 | 717,598 | 235 | 1,287,964 |

[All traced charges and prefixes](accounting.tsv) · [Physical counters](data/traces.tsv)

A refused initial count gives a prefix bound. An unpaid search has no charged subtotal. For Span, the component peak is the largest of column construction, retained IDs plus search, and retained IDs plus the surviving bitmap and output. Do not add the output to the search peak.

### Span across all five allowances

Both APIs agreed on each row. Span retained 409,424 bytes of identifiers and reached 410,448 bytes during construction. At 1 MiB the column finished, but the search never opened. At 2 MiB the smaller stack admitted the traversal. At 4 MiB and above the strategy reserved a larger stack. A larger allowance can increase the component charge.

| MiB | Decision | Stack B | SCC B | Component peak B | Seeks |
|---|---:|---:|---:|---:|---:|
| 1 | declined | 0 | 0 | 410,448 | 570,131 |
| 2 | accepted | 2,560 | 743,840 | 1,153,264 | 1,287,964 |
| 4 | accepted | 2,873,856 | 3,615,136 | 4,024,560 | 1,287,964 |
| 8 | accepted | 2,873,856 | 3,615,136 | 4,024,560 | 1,287,964 |
| 1024 | accepted | 2,873,856 | 3,615,136 | 4,024,560 | 1,287,964 |

## Timing at 1,024 MiB

Times below are milliseconds on the API’s native clock. The nearest-rank median is the ninth sorted observation. The 95th and 99th percentiles both equal the maximum of 18 observations. Serial QPS divides 18 by total native seconds. No successful-answer latency or rate is defined for a refused arm. The [complete timing table](latency.tsv) includes client-wall summaries and all refusal counts.

### Embedded Rust

![Embedded Rust distribution by strategy](rust.svg)

| Arm | First | p50 | p95 = p99 | QPS | Repeat | p50 | p95 = p99 | QPS |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| S Stock | 0/18 | — | — | — | 0/18 | — | — | — |
| U Unset | 0/18 | — | — | — | 0/18 | — | — | — |
| P Packed | 18/18 | 2,343.03 | 2,426.87 | 0.426 | 18/18 | 620.15 | 716.00 | 1.574 |
| C Compact | 18/18 | 2,337.40 | 2,480.42 | 0.427 | 18/18 | 622.41 | 715.75 | 1.581 |
| B Single | 18/18 | 2,149.52 | 2,273.24 | 0.462 | 18/18 | 457.71 | 530.97 | 2.163 |
| A Adaptive | 18/18 | 2,159.77 | 2,383.53 | 0.459 | 18/18 | 462.15 | 528.90 | 2.121 |
| L Plain | 18/18 | 2,158.90 | 2,290.32 | 0.461 | 18/18 | 465.10 | 494.07 | 2.139 |
| I Bits | 18/18 | 2,162.59 | 2,263.03 | 0.463 | 18/18 | 460.89 | 523.19 | 2.161 |
| T Span | 18/18 | 2,139.76 | 2,242.74 | 0.465 | 18/18 | 461.68 | 513.02 | 2.164 |

### HTTP

![HTTP distribution by strategy](http.svg)

| Arm | First | p50 | p95 = p99 | QPS | Repeat | p50 | p95 = p99 | QPS |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| S Stock | 0/18 | — | — | — | 0/18 | — | — | — |
| U Unset | 0/18 | — | — | — | 0/18 | — | — | — |
| P Packed | 18/18 | 2,385.16 | 2,482.72 | 0.419 | 18/18 | 622.04 | 745.26 | 1.592 |
| C Compact | 18/18 | 2,355.75 | 2,500.26 | 0.422 | 18/18 | 619.62 | 721.81 | 1.586 |
| B Single | 18/18 | 2,212.66 | 2,445.31 | 0.447 | 18/18 | 464.36 | 546.59 | 2.117 |
| A Adaptive | 18/18 | 2,186.45 | 2,347.66 | 0.452 | 18/18 | 463.04 | 525.69 | 2.126 |
| L Plain | 18/18 | 2,218.25 | 2,289.42 | 0.451 | 18/18 | 461.71 | 523.26 | 2.145 |
| I Bits | 18/18 | 2,190.08 | 2,392.48 | 0.453 | 18/18 | 464.16 | 507.07 | 2.139 |
| T Span | 18/18 | 2,210.36 | 2,290.51 | 0.454 | 18/18 | 462.67 | 496.60 | 2.165 |

## Paired observations

Each entry gives the geometric mean of 18 within-block native latency ratios, then the number of blocks in which the numerator was slower. A ratio above one is a regression. The two passes reuse workers. Read columns separately. [All 168 comparisons](pairs.tsv) retain each block ratio for each API, pass and clock. The combinations share observations.

| Numerator / reference | Rust first | Rust repeat | HTTP first | HTTP repeat |
|---|---:|---:|---:|---:|
| C / P | 0.9979 · 6 | 0.9963 · 9 | 0.9936 · 7 | 1.0039 · 10 |
| B / P | 0.9237 · 0 | 0.7280 · 0 | 0.9386 · 2 | 0.7521 · 0 |
| A / P | 0.9290 · 1 | 0.7422 · 0 | 0.9282 · 1 | 0.7488 · 0 |
| L / P | 0.9256 · 0 | 0.7370 · 0 | 0.9292 · 1 | 0.7420 · 0 |
| I / P | 0.9219 · 0 | 0.7291 · 0 | 0.9248 · 1 | 0.7445 · 0 |
| T / P | 0.9172 · 0 | 0.7282 · 0 | 0.9232 · 0 | 0.7359 · 0 |
| B / C | 0.9256 · 0 | 0.7306 · 0 | 0.9447 · 1 | 0.7492 · 0 |
| A / C | 0.9309 · 1 | 0.7450 · 0 | 0.9342 · 0 | 0.7459 · 0 |
| L / C | 0.9275 · 0 | 0.7397 · 0 | 0.9352 · 0 | 0.7391 · 0 |
| I / C | 0.9238 · 0 | 0.7318 · 0 | 0.9308 · 0 | 0.7416 · 0 |
| T / C | 0.9191 · 0 | 0.7309 · 0 | 0.9291 · 0 | 0.7331 · 0 |
| A / B | 1.0057 · 9 | 1.0196 · 10 | 0.9889 · 5 | 0.9957 · 9 |
| L / B | 1.0020 · 10 | 1.0124 · 11 | 0.9899 · 6 | 0.9866 · 7 |
| I / B | 0.9980 · 7 | 1.0015 · 9 | 0.9853 · 9 | 0.9898 · 6 |
| T / B | 0.9929 · 8 | 1.0003 · 9 | 0.9835 · 8 | 0.9785 · 7 |
| L / A | 0.9963 · 10 | 0.9929 · 10 | 1.0010 · 9 | 0.9909 · 9 |
| I / A | 0.9924 · 8 | 0.9823 · 10 | 0.9964 · 8 | 0.9941 · 8 |
| T / A | 0.9872 · 9 | 0.9810 · 7 | 0.9946 · 9 | 0.9828 · 6 |
| I / L | 0.9960 · 8 | 0.9893 · 6 | 0.9953 · 8 | 1.0033 · 10 |
| T / L | 0.9909 · 5 | 0.9880 · 6 | 0.9935 · 9 | 0.9918 · 8 |
| T / I | 0.9948 · 9 | 0.9987 · 10 | 0.9982 · 9 | 0.9886 · 9 |

## Timed worker memory

MiB for 18 workers per arm and API. Each worker peak spans startup, first and repeat. Process RSS includes the executable, engine, mapped pages and other state. The cgroup also accounts for the collector and charged file cache. Neither measure isolates query scratch. S and U include only failed calls.

| Arm · p50 / max | Rust RSS | Rust group | HTTP RSS | HTTP group |
|---|---:|---:|---:|---:|
| S Stock | 3,549.00 / 3,570.75 | 4,578.01 / 4,595.77 | 3,534.99 / 3,602.10 | 4,564.22 / 4,620.49 |
| U Unset | 3,548.99 / 3,560.25 | 4,575.77 / 4,586.14 | 3,542.34 / 3,608.65 | 4,567.93 / 4,625.91 |
| P Packed | 1,769.25 / 1,769.50 | 3,040.48 / 3,041.41 | 1,775.15 / 1,776.72 | 3,043.91 / 3,046.83 |
| C Compact | 1,767.48 / 1,767.61 | 3,038.02 / 3,038.92 | 1,773.24 / 1,773.66 | 3,042.20 / 3,042.82 |
| B Single | 1,774.79 / 1,775.48 | 3,047.05 / 3,048.50 | 1,783.72 / 1,787.52 | 3,053.13 / 3,056.67 |
| A Adaptive | 1,774.92 / 1,775.50 | 3,046.51 / 3,049.32 | 1,783.63 / 1,787.70 | 3,052.67 / 3,057.59 |
| L Plain | 1,773.48 / 1,773.75 | 3,045.31 / 3,046.75 | 1,783.36 / 1,787.73 | 3,052.69 / 3,056.38 |
| I Bits | 1,773.70 / 1,773.86 | 3,044.82 / 3,046.82 | 1,783.31 / 1,783.85 | 3,052.86 / 3,054.60 |
| T Span | 1,768.61 / 1,769.74 | 3,040.32 / 3,042.59 | 1,774.75 / 1,775.31 | 3,043.77 / 3,045.43 |

The [worker ledger](data/workers.tsv) retains all 470 assignments across phases, including launch readiness, post-run resident pages, process CPU time, page faults and block I/O counters. Join it to the [call ledger](data/calls.tsv) by phase and unit. A repeated unit belongs to one worker.
