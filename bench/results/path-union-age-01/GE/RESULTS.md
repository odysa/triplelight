# G / E paired session

**Native time ratio** is G time divided by candidate time. Above 1× favors the candidate. Each value is a geometric mean of eight paired block ratios. Each nested subset includes both predicate orders. See the [study design](../README.md) for clocks and controls.

![Paired time ratios](overview.svg)

| Profile | Interface | Pass | Ratio | Time change | Slower blocks | Slower cases | Slower requests |
|---|---|---|---:|---:|---:|---:|---:|
| nested | Rust IDs | first | 12.079× | -91.72% | 0/8 | 1/18 | 10/144 |
| nested | Rust IDs | repeat | 12.711× | -92.13% | 0/8 | 1/18 | 8/144 |
| nested | HTTP | first | 8.465× | -88.19% | 0/8 | 0/18 | 8/144 |
| nested | HTTP | repeat | 9.326× | -89.28% | 0/8 | 1/18 | 13/144 |
| ordinary | Rust IDs | first | 0.969× | +3.19% | 6/8 | 7/11 | 47/88 |
| ordinary | Rust IDs | repeat | 0.976× | +2.46% | 4/8 | 7/11 | 54/88 |
| ordinary | HTTP | first | 1.048× | -4.58% | 4/8 | 2/11 | 41/88 |
| ordinary | HTTP | repeat | 0.987× | +1.34% | 5/8 | 8/11 | 45/88 |

A slower case has a ratio below one across the eight blocks. A slower request loses its individual block comparison. The [full case table](cases.tsv) keeps both counts. The [strata](strata.tsv) also show the other nested subsets and ordinary arities.

## Ordinary controls

U/G and W/E compare disabled and enabled execution in the same binary. U/W compares the two disabled builds. Each ratio divides the left time by the right time.

| Interface | Pass | U/G | W/E | U/W |
|---|---|---:|---:|---:|
| Rust IDs | first | 6.998× | 6.572× | 1.032× |
| Rust IDs | repeat | 7.918× | 7.619× | 1.014× |
| HTTP | first | 2.498× | 2.612× | 1.002× |
| HTTP | repeat | 2.698× | 2.619× | 1.017× |

## Physical successor seeks

Both interfaces gave these counts. The first two columns of counts use p first. The last two swap p and q. Only the k = 8 and k = 9 rows below were timed.

| Ancestors k | Children | G · p | E · p | G · q | E · q |
|---:|---:|---:|---:|---:|---:|
| 7 | 64 | 4,253 | 333 | 2,363 | 396 |
| 8 | 256 | 66,081 | 1,295 | 33,951 | 1,550 |
| 9 | 256 | 66,085 | 1,297 | 33,955 | 1,552 |
| 10 | 64 | 4,265 | 339 | 2,375 | 402 |
| 33 | 64 | 4,357 | 385 | 2,467 | 448 |

Each [paired diagnostic](probes.tsv) below required two accepted searches and matching answers. A rise in peak bucket probes describes one internal cost. It does not measure total CPU work.

| Profile | Case/API pairs | Fewer seeks | Same | More | Higher bucket peak | Changed peak charge |
|---|---:|---:|---:|---:|---:|---:|
| nested | 84 | 66 | 18 | 0 | 32 | 0 |
| ordinary | 38 | 2 | 36 | 0 | 2 | 0 |
| stress | 10 | 6 | 4 | 0 | 8 | 0 |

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
| before | 184.5% | 74.8% | 327% |
| after | 99.4% | 82.7% | 241.7% |
