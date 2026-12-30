# Paging a two-edge SPARQL join on macOS

A `LIMIT` of 127 can be cheap even when the input to the slice is enormous.
Consecutive outer rows for a join key form a rectangle with that key's inner
adjacency. The executor skips whole rectangles by degree, clips the first and
last and materializes only the requested page in the original traversal order.
The experiment separates this change from two ways of finding inner rows.

**The main gain came from skipping expansion.** On the six fully matched
stress cases, scan paging beat the same executable with paging disabled in
all 36 paired blocks per API. Rank access alone gave mixed results. A merge
cursor helped a specific short-run regression. These are synthetic join
experiments on one boot. They establish no competitor ranking, storage or
ingestion improvement, broad workload speedup or reason to change defaults.

## Controls and results

All APIs ran the same query roster. `ids` and `owned` use embedded Rust
workers. `http` uses the production loopback server with one request in flight.

| Arm | Build | `TL_FACTOR_PAGE` | Purpose |
|---|---|---|---|
| stock | reference | unset | External build control with other code differences |
| off | candidate | unset | Within-build control |
| on | candidate | `1` | Rectangle skipping with scan access |
| rank | candidate | `rank` | Request clipped inner ranks, with scan fallback |
| adaptive | candidate | `adaptive` | Consider a bounded monotone merge on short runs, otherwise use rank or scan |

The table pools **180 successful timed requests per arm and API** over
the same six admitted stress cases. Latencies in ms use the API clock.
Sequential QPS divides requests by summed API time. Lifetime QPS includes
worker startup and teardown. RSS is the largest timed worker peak in MiB.
These are descriptive pooled statistics. The paired estimates below give
each case equal weight.

| API | Arm | p50 | p95 | p99 | Sequential QPS | Lifetime QPS | RSS |
|---|---|---:|---:|---:|---:|---:|---:|
| IDs | stock | 135.751 | 206.287 | 290.570 | 8.25 | 7.41 | 2571.25 |
| IDs | off | 135.556 | 199.817 | 269.932 | 8.52 | 7.66 | 2571.28 |
| IDs | on | 0.028 | 0.244 | 1.149 | 9533 | 653 | 7.03 |
| IDs | rank | 0.025 | 0.242 | 1.001 | 9773 | 660 | 7.02 |
| IDs | adaptive | 0.026 | 0.236 | 1.101 | 9726 | 677 | 7.02 |
| Owned | stock | 137.840 | 203.487 | 239.528 | 8.42 | 7.57 | 2571.31 |
| Owned | off | 134.814 | 196.679 | 239.771 | 8.60 | 7.77 | 2571.30 |
| Owned | on | 0.038 | 0.337 | 1.293 | 8083 | 655 | 7.09 |
| Owned | rank | 0.034 | 0.356 | 1.103 | 8486 | 669 | 7.08 |
| Owned | adaptive | 0.036 | 0.319 | 1.246 | 8251 | 665 | 7.09 |
| HTTP | stock | 137.000 | 203.852 | 244.287 | 8.29 | 7.17 | 2573.14 |
| HTTP | off | 141.350 | 206.498 | 267.859 | 8.25 | 7.16 | 2573.12 |
| HTTP | on | 0.465 | 0.728 | 1.591 | 1960 | 136 | 8.84 |
| HTTP | rank | 0.476 | 0.771 | 1.614 | 1928 | 139 | 8.84 |
| HTTP | adaptive | 0.491 | 0.737 | 1.574 | 1891 | 138 | 8.78 |

Each entry below is the median across cases of the median of six paired
block ratios, followed by the number of losing blocks. In each block divide
the trial's sum of five API durations by the control's sum. **Above 1 is
slower.** The 14 eligible small cases have 84 blocks per API. Five extra
small controls test that the optimization stays inactive. The six admitted
stress cases have 36 blocks per API.

| Cases | Trial / control | IDs | Owned | HTTP |
|---|---|---:|---:|---:|
| Small eligible | on / off | 0.842 · 18 | 0.857 · 19 | 0.941 · 31 |
| Small eligible | rank / on | 1.007 · 39 | 0.995 · 42 | 1.017 · 48 |
| Small eligible | adaptive / on | 0.966 · 33 | 1.003 · 44 | 1.018 · 44 |
| Stress matched | on / off | 0.000416 · 0 | 0.000630 · 0 | 0.002932 · 0 |
| Stress matched | rank / on | 0.993 · 17 | 0.978 · 13 | 1.008 · 20 |
| Stress matched | adaptive / on | 0.997 · 16 | 0.982 · 18 | 1.008 · 17 |

On `singletons`, scan paging lost 6/6, 6/6 and 5/6 blocks against off,
respectively. The rank arm used 127 reads for 127 IDs. Adaptive merged
4,096 rows across 4,096 runs and made zero rank reads. Its ratios against
scan were 0.227, 0.277 and 0.596 with zero losses. Against stock, adaptive
still lost 3/6 HTTP blocks. On `thin-projection`, rank lost every HTTP
block to scan, with median ratio 1.207. Across the matched stress cases,
rank used three reads for 257 IDs per API and adaptive never merged.
Counters come from separate trace runs. The measured panels never exercised
merge retirement.

## Coverage and failures

A cell is one case and API. Each scheduled diagnostic or timed request has
one outcome. A blocked slot contributes no elapsed time, RSS or QPS.

| Panel | Full / partial / excluded cells | Diagnostics OK / refused | Timed valid / planned |
|---|---:|---:|---:|
| pilot01 | 9 / 0 / 0 | 45 / 0 | 180 / 180 |
| small01 | 57 / 0 / 0 | 285 / 0 | 8,550 / 8,550 |
| stress01 | 18 / 0 / 3 | 99 / 6 | 2,700 / 3,150 |
| trillion01 | 0 / 18 / 0 | 54 / 36 | 1,620 / 2,700 |

All 42 refusals were diagnostic engine memory limits in stock and off,
including 14 HTTP 503 responses. There were zero timeouts. `scatter-in`
failed both controls in every API. The surviving membership checks alone
could not establish the chosen slice, so all 450 timed requests were blocked.

The trillion panel uses **2,097,152 physical triples** in a repeated star.
Its 4,398,046,511,104 possible join rows are a logical cardinality. Each
page returned at most 127 rows. An exact check or a shared rank witness
admitted only enabled arms. The other 1,080 timed requests were blocked.
Absolute p50 API times in ms, ordered as IDs, owned and HTTP, were
16.010 / 16.270 / 17.154 for on, 11.383 / 13.297 / 11.944 for rank and
10.644 / 13.004 / 11.194 for adaptive. **No ratios for partial cells.**

Run `./verify.sh` to check the sealed files and regenerate every summary
offline. See [RUN.md](RUN.md) for clocks, correctness boundaries, file
descriptions and fresh acquisition. [Per-case results](results/cases.csv)
include first and repeated requests, both clocks, tail latency, sampled
scratch and missing assignments. [Every matched contrast](results/contrasts.csv)
includes losses. Keep the pilot separate because it repeats three small cases.
