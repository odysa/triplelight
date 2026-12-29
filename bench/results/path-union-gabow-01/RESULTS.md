# Crossover results

All workloads are synthetic. Diagnostic calls recorded the active search and memory charges. Timed calls ran separately without tracing.

| Profile | Triples | Snapshot bytes | Processes | Diagnostics | Timed | Correct | Memory limits |
|---|---:|---:|---:|---:|---:|---:|---:|
| stress | 184,852 | 3,172,929 | 8 | 40 | 0 | 22 | 18 |
| ordinary | 6,547 | 85,096 | 72 | 216 | 1,408 | 1,624 | 0 |
| fan | 663,220 | 3,745,393 | 36 | 32 | 512 | 544 | 0 |

Snapshot bytes sum the six file lengths reported before and after each profile. All assigned requests were attempted. No timeouts, blocked slots or unverified answers occurred.

## Native clocks

Each K/G ratio is the geometric mean of eight paired block totals. A ratio above one favors G. Change gives the percentage difference in G time relative to K. The last two columns count slower G cases and slower individual requests respectively.

| Profile | Interface | Pass | K/G | Change | Slower cases | Slower requests |
|---|---|---|---:|---:|---:|---:|
| ordinary | Rust IDs | first | 0.963× | +3.79% | 6/11 | 50/88 |
| ordinary | Rust IDs | repeat | 0.977× | +2.32% | 6/11 | 42/88 |
| ordinary | HTTP | first | 0.938× | +6.64% | 8/11 | 48/88 |
| ordinary | HTTP | repeat | 1.037× | -3.60% | 3/11 | 42/88 |
| fan | Rust IDs | first | 8.172× | -87.76% | 0/8 | 1/64 |
| fan | Rust IDs | repeat | 8.820× | -88.66% | 0/8 | 2/64 |
| fan | HTTP | first | 6.417× | -84.42% | 1/8 | 10/64 |
| fan | HTTP | repeat | 6.736× | -85.15% | 0/8 | 4/64 |

* **Ordinary queries** had 23/44 (52.3%) slower case comparisons and 182/352 (51.7%) slower individual requests.
* **Fan challenge** had 1/32 (3.1%) slower case comparisons and 17/256 (6.6%) slower individual requests.

### Ordinary controls

Physical successor probes were unchanged in 38/38 directly matched diagnostic case and interface pairs. The ordinary suite includes unsupported forms. A missing marker gives no direct credit. See [every diagnostic decision](diagnostics.tsv).

U runs the K executable with the selector unset. W does the same for G. U/W measures variation between the disabled builds. U/K and W/G compare within each build.

| Interface | Pass | U/W | U/K | W/G | Lowest K/G case | K/G |
|---|---|---:|---:|---:|---|---:|
| Rust IDs | first | 0.994× | 7.242× | 7.022× | no_candidates | 0.618× |
| Rust IDs | repeat | 1.008× | 8.351× | 8.096× | base | 0.797× |
| HTTP | first | 1.002× | 2.817× | 2.637× | mixed_reverse | 0.832× |
| HTTP | repeat | 0.993× | 2.685× | 2.806× | base | 0.924× |

### Fan order and physical probes

The two interfaces agreed on each row below. Counts refer to the physical predicate probes in the diagnostic traversal. The logical successor totals come from the model. The generic evaluator was omitted on fan.

| Vertices | First predicate | K observed | G observed | K prediction error | G prediction error |
|---:|---|---:|---:|---:|---:|
| 32 | p | 1,026 | 154 | 0 | 0 |
| 32 | q | 620 | 183 | 0 | 0 |
| 128 | p | 16,386 | 634 | 0 | 0 |
| 128 | q | 8,636 | 759 | 0 | 0 |
| 512 | p | 262,146 | 2,554 | 0 | 0 |
| 512 | q | 132,860 | 3,063 | 0 | 0 |
| 1,024 | p | 1,048,578 | 5,114 | 0 | 0 |
| 1,024 | q | 527,868 | 6,135 | 0 | 0 |

## One MiB pressure checks

Each row represents both interfaces. These are component reservation peaks in bytes, excluding storage cursor bodies, input and unrelated query allocations. Active counts include returned siblings. The star has only two DFS levels. A refusal has no latency ratio.

| Case | K active | G active | K bytes | G bytes | K outcome | G outcome |
|---|---:|---:|---:|---:|---|---|
| cap65535 | 65,535 | 65,535 | 956,674 | 585,248 | match | match |
| cap65536 | 65,535 | 65,536 | 956,674 | 585,248 | memory_limit | match |
| wide64 | 64 | 64 | 1,048,220 | 175,852 | match | match |
| wide40960 | 40,960 | 40,960 | 1,048,220 | 499,436 | match | match |
| star64 | 64 | 64 | 2,096 | 2,096 | match | match |

K filled the 65,535-slot stack on cap65536. Its ordinary fallback reached the memory limit on both interfaces. U and W reached that same limit on all four chain cases and matched the star on both interfaces. [All 18 failed requests](failures.tsv) are retained. A failure contributes neither an answer nor a timing ratio.
