# What the cold read model attributes to compression

This is a **model-only census** of 1,087 ordered conjunctions from the
[registered transfer domain](packed-payload-transfer.md). Every estimate
comes from the reconstructed generated V5 files and the unchanged
[primary model](packed-payload-protocol.md). It never consumes the new
worker archives. The 24 paired measurements from that domain constitute
a separate validation. All statements below are predictions.

## Reproduction

```sh
p=bench/vldb/packed_study
python3 -B "$p/role_payload_census.py" --detail > census.json
python3 -B "$p/role_payload_order.py"
```

The complete predictions have canonical SHA-256
`3de5bd2e7cbcb71d05acc013a9c8a2bf6ff7221bc8e613b5221521e93a98764e`.
There are 2,174 reader/order records, including declines and regressions.
For byte and call differences $d_B,d_R$ from the cursor, each record
reports the exact nonnegative equivalent bytes per call $c$ for which
$d_B+c d_R<0$, using a rational crossover when needed. The second
comparison includes the one immediate repeat from the registered design.
This makes the physical trade-off explicit without equating calls to
CPU cycles or assuming a transfer rate.

| 11 MiB policy | Cold mandatory bytes | Cold calls | Byte wins / ties / losses | Call wins / ties / losses |
|---|---:|---:|---:|---:|
| Cursor | 6,981,949 | 18,359 | | |
| Hybrid with edges | 6,800,407 | 8,647 | 197 / 820 / 70 | 503 / 571 / 13 |
| Fence with edges | 6,779,263 | 8,682 | 197 / 827 / 63 | 503 / 571 / 13 |

Both compressed policies accept 762 orders and remove 701,958 mandatory
scalar probes. A second immediate request pays another 1,818,374 bytes
under hybrid and 3,212,353 under fence, compared with zero for the
resident cursor. Including repeats, hybrid has 161 byte wins, 499 ties
and 427 losses. Fence has 161 wins, 416 ties and 510 losses. Warm
behavior reverses the aggregate cold result. The comparison concerns
only the two mandatory triple orders and assumes zero eviction.

## Control for target order

All 197 predicted cold byte wins occur in the same 615 three-way
selective conjunctions. To isolate the source of that change, keep the
same minimum-cardinality driver and price two physical readers at two
target orders. For each order, the cursor uses the two exact search
bounds for every surviving key. The compressed reader uses the oracle
owner ranks of the same live keys, consecutive physical reads and the
checked discovery edges. Each target predicate removes precisely the
same keys under both readers.

| Fixed driver, 615 orders | Cursor bytes | Compressed bytes | Cursor calls | Compressed calls |
|---|---:|---:|---:|---:|
| Syntax order of remaining targets | 4,088,610 | 4,088,610 | 10,802 | 4,512 |
| Increasing cardinality, stable ties | 3,537,305 | 3,537,305 | 8,941 | 4,259 |
| Best of both permutations per request | 3,531,845 | 3,531,845 | 8,923 | 4,241 |

The last row uses either of the two legal permutations, including the
reverse of the syntax order. It minimizes bytes followed by calls using
the actual survivor sets. It is an offline oracle for this fixed driver.

Within a fixed order the **bytes match in every case**. The cardinality
choice explains all 197 byte wins and 20 losses in this subset. Relative
to a cursor with the same cardinality order, the grouped direct reader
saves 4,682 calls on 286 orders. Remaining orders tie in calls. This
effect also appears on the three primary selective triples. Changing
target order alone accounts for all 8,805 bytes of their predicted
savings. Compression with grouping still removes 58 of the 77 calls
after matching order. This separates execution from plan selection.
Any claim about the new measured byte savings must keep this distinction.

The canonical digest of the detailed matched-order calculation is
`d3a6a2d975a6498ac9b14c53b2af4ee45d777ce3a882dbf4aa390607dcb99d1c`
on the 615 census orders. Its three primary controls have digest
`3bdb8e760794bc96e2b34ea8d37d74491eeacdca9dc7cfc3363675bfc7e9d92a`.
Exact equalities depend on this graph's rank boundaries. Upper-bound
searches, a short terminal frame, different eviction behavior or
differently ordered predicates can change them.
