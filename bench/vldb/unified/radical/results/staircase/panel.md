# Staircase navigation on seven synthetic and four training inputs

The [registered structural comparison](../../study/fixtures/staircase-panel.md)
at `132dab70a33b164a7ed736eda8943012be4d4aef` completed once from
00:35:45 to 00:37:13 UTC on 2026-12-22. Shared-host elapsed times are
excluded. All 77/77 workers passed their 90 probes and round trips.
All 64 admitted complete scans matched raw ordered triples in six
orders. The prescribed threshold omitted 13 Scan replays and six
cache simulations. Every omission and observation is in the
[ledger](primary.jsonl), SHA-256
`104fe2f7dd513747a10e12b97381fa479661a7fb040870f3744b7eff06c55bc6`.

The [flattened results](primary.txt) contain separate image fields.
Terms includes all distinct subject IDs, the PO labels and their OP
permutation, with their column headers. Payload, navigation, framing
and replicas in that table refer to the remaining incidence image.
Term strings are external. Nominal read bytes include repeated probes.
They exclude native arrays, arithmetic, sorting and actual physical
cache or device traffic. The ledger also records sorted and buffered
entries. Peak process RSS ranged from 4,079,616 to 256,868,352 bytes
including generation, the oracle, serialization, reopen and queries.

## Where the single payload helped

| Input | N | Exact K | Guarded F bytes | Exact Scan bytes | Exact Sweep bytes |
|---|---:|---:|---:|---:|---:|
| Identity | 32,768 | 1 | 184,557 | 133,219 | 133,423 |
| Falling | 32,768 | 32,768 | 184,557 | 245,963 | 806,839 |
| Coupled | 24,576 | 2 | 67,821 | 34,395 | 34,647 |
| Square | 16,384 | 128 | 581 | 1,219 | 2,191 |
| Strip | 32,768 | 4 | 33,605 | 23,643 | 23,903 |
| Repeated | 32,768 | 449 | 2,141 | 12,755 | 17,775 |
| Shuffled | 32,768 | 32,768 | 184,557 | 245,963 | 806,839 |

On the coupled adversary the fast Pair method leaves 4,097
chains, 113,887 Sweep bytes and 269,344 nominal probe bytes. One
augmentation phase reaches two chains, 34,647 bytes and 160,264
probe bytes. Pair and Exact have the same chain count and all
common structural access fields on every other input. Identity
versus falling isolates the sign of the slope. Strip has only
four paths because one path can take both vertical and horizontal
steps. Square and repeated show the opposite extreme, with long
identical neighborhoods that the earlier run grammar represents
more cheaply.

## Where the navigation overwhelmed it

| Training input | N | K | Guarded F bytes | Exact Scan bytes | Exact Sweep bytes |
|---|---:|---:|---:|---:|---:|
| Ontology | 71,496 | 55,672 | 541,287 | 421,773 | 1,431,081 |
| Citations | 352,807 | 341,937 | 1,279,381 | 2,008,667 | 8,938,503 |
| YAGO compact | 299,694 | 262,076 | 3,760,719 | 3,398,677 | 8,927,073 |
| YAGO expanded | 1,001,790 | 636,235 | 14,522,367 | 13,472,293 | 28,165,617 |

Expanded YAGO has the same 8,822,566 term bytes in all three guarded
layouts. The canonical incidence payload is 4,786,944 bytes in
Guarded F and 4,624,584 in either staircase. The latter pays 25,008
navigation bytes for Scan and 14,718,128 for Sweep. Even a replicated
mirrored F totals only 16,305,853 bytes. On citations the staircase
payload alone, 1,883,384 bytes, exceeds the complete 1,279,381-byte
Guarded F image. Removing navigation cannot close that gap.

| Training input | Guarded F probe B | Exact Scan probe B | Exact Sweep probe B | Sweep/F SPO | Sweep/F POS |
|---|---:|---:|---:|---:|---:|
| Ontology | 392,464 | 198,033,792 | 619,184 | 0.81 | 3.16 |
| Citations | 6,424,640 | 1,198,138,384 | 10,143,368 | 0.99 | 2.48 |
| YAGO compact | 886,968 | 747,462,176 | 1,595,960 | 0.76 | 3.32 |
| YAGO expanded | 4,664,792 | 2,130,645,376 | 7,490,952 | 0.67 | 4.38 |

The last two columns divide nominal read bytes over complete ordered
scans. On these four inputs Sweep reduces SPO reads and increases
POS reads. It also loses to mirrored F on both complete orders in
all four cases. Probe reads exceed Guarded F on **all eleven**
inputs. The 32 KiB cache simulation sometimes moves differently,
including 120 versus 264 misses on coupled. This is no evidence
of speedup. Beyond the self intersections, only square and citations
have positive cross-sample joins, 2,304 and 61 respectively. The
probe is consequently dominated by checks and negative intersections.
Both YAGO projections derive from related data.

## Recheck

From the radical directory use the measured executable digest.

```sh
HASH=890696cefcd112af0d0e9d21f8dcfb660c7eec876d465d160c2d441859fbdd23
python3 -B study/fixtures/staircase.py results/staircase/primary.jsonl \
  --sha256 "$HASH" | cmp - results/staircase/primary.txt
```

The offline check uses the frozen parent scripts. A replay against
the sources requires the [four training artifacts](../../study/fixtures/head_pairs/audit.py).
