# G / H paired session

**Native time ratio** is G time divided by candidate time. Above 1× favors the candidate. Each value is a geometric mean of eight paired block ratios. Each nested subset includes both predicate orders. See the [study design](../README.md) for clocks and controls.

![Paired time ratios](overview.svg)

| Profile | Interface | Pass | Ratio | Time change | Slower blocks | Slower cases | Slower requests |
|---|---|---|---:|---:|---:|---:|---:|
| nested | Rust IDs | first | 8.489× | -88.22% | 0/8 | 3/18 | 21/144 |
| nested | Rust IDs | repeat | 9.096× | -89.01% | 0/8 | 3/18 | 20/144 |
| nested | HTTP | first | 6.515× | -84.65% | 0/8 | 6/18 | 27/144 |
| nested | HTTP | repeat | 7.060× | -85.84% | 0/8 | 1/18 | 21/144 |
| ordinary | Rust IDs | first | 1.019× | -1.85% | 4/8 | 3/11 | 46/88 |
| ordinary | Rust IDs | repeat | 0.972× | +2.85% | 5/8 | 8/11 | 58/88 |
| ordinary | HTTP | first | 0.928× | +7.71% | 7/8 | 9/11 | 56/88 |
| ordinary | HTTP | repeat | 0.912× | +9.67% | 6/8 | 9/11 | 53/88 |

A slower case has a ratio below one across the eight blocks. A slower request loses its individual block comparison. The [full case table](cases.tsv) keeps both counts. The [strata](strata.tsv) also show the other nested subsets and ordinary arities.

## Ordinary controls

U/G and W/H compare disabled and enabled execution in the same binary. U/W compares the two disabled builds. Each ratio divides the left time by the right time.

| Interface | Pass | U/G | W/H | U/W |
|---|---|---:|---:|---:|
| Rust IDs | first | 6.772× | 6.911× | 0.998× |
| Rust IDs | repeat | 8.136× | 7.920× | 0.999× |
| HTTP | first | 2.598× | 2.472× | 0.976× |
| HTTP | repeat | 2.833× | 2.558× | 1.010× |

## Physical successor seeks

Both interfaces gave these counts. The first two columns of counts use p first. The last two swap p and q. Only the k = 8 and k = 9 rows below were timed.

| Ancestors k | Children | G · p | H · p | G · q | H · q |
|---:|---:|---:|---:|---:|---:|
| 7 | 64 | 4,253 | 333 | 2,363 | 396 |
| 8 | 256 | 66,081 | 1,295 | 33,951 | 1,550 |
| 9 | 256 | 66,085 | 66,069 | 33,955 | 33,939 |
| 10 | 64 | 4,265 | 4,249 | 2,375 | 2,359 |
| 33 | 64 | 4,357 | 4,341 | 2,467 | 2,451 |

Each [paired diagnostic](probes.tsv) below required two accepted searches and matching answers. A rise in peak bucket probes describes one internal cost. It does not measure total CPU work.

| Profile | Case/API pairs | Fewer seeks | Same | More | Higher bucket peak | Changed peak charge |
|---|---:|---:|---:|---:|---:|---:|
| nested | 84 | 62 | 22 | 0 | 0 | 0 |
| ordinary | 38 | 2 | 36 | 0 | 0 | 0 |
| stress | 10 | 6 | 4 | 0 | 0 | 0 |

## Attempt accounting

| Profile | Triples | Snapshot bytes | Workers | Diagnostic | Timed | Matched | Memory limits |
|---|---:|---:|---:|---:|---:|---:|---:|
| stress | 184,852 | 3,172,929 | 8 | 40 | 0 | 24 | 16 |
| nested | 799,930 | 4,582,317 | 36 | 168 | 1,152 | 1,320 | 0 |
| ordinary | 6,547 | 85,096 | 72 | 216 | 1,408 | 1,624 | 0 |

All 16 [memory refusals](failures.tsv) came from disabled controls on four chains at 1 MiB. Each enabled arm matched all ten pressure answers. None of the pressure calls entered timing.

The [forecast ledger](forecasts.tsv) preserves all eight original fill errors among 168 nested diagnostics. The post hoc endpoint column is separate from the original model verdict.

Other tables cover [every diagnostic](diagnostics.tsv), [block totals](blocks.tsv), [all contrasts and losses](contrasts.tsv), [latencies and rates](clocks.tsv) and [worker lifetimes and RSS](workers.tsv).

Background CPU samples include all 27 busiest processes in the total. One full core is 100%.

| Sample | fseventsd | WindowServer | Top 27 total |
|---|---:|---:|---:|
| before | 99.7% | 74.6% | 227.2% |
| after | 98.5% | 73.8% | 246.2% |
