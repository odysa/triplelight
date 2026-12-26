# Pending bits in the posting directory

On a fixed set of 432 common-endpoint requests, storing pending bits in the posting directory saved eight charged bytes on 180 requests and tied on 252. That comparison keeps the **same opposite-first schedule** and runs without event recording. The maximum charge across requests stayed at 2,184 bytes. This is a memory accounting experiment. It does not measure process RSS, execution speed or production admission rates.

## Reproduce the comparison

From the repository root, run `sh bench/vldb/crj/composite/replay.sh`. It checks the earlier captures too. To verify only this bundle with a trusted source and two external digests, run

```sh
python3 -IB -W error bench/vldb/crj/composite/release_gate.py verify \
  bench/results/crj-packed-01/bundle --packed \
  --revision b1546d6d2a3bb2605c562d357b024948925b3769 \
  --build-pin b0602d108aca1b8ce55b5f58e7ce76593a2403b332e5a1b857d1f7289eae4796 \
  --receipt-pin 0633972a32aed503bb35dd126c453151815786b5d6c1290ad1041ba1eb209368
```

The verifier reconstructs the [summary](summary.json) from 20 compressed streams. It checks a separate [build record](build.json) through the receipt and checks its file digest in the replay script. A digest binds bytes to a reviewed record. It cannot prove how an executable was built.

To capture again, follow [the clean build protocol](../../vldb/crj/composite/RELEASE.md) at the revision above and pass `--packed` to both capture and verify. Recompute and review the new digests. Commit and target-specific build data, time counters and compressed bytes may change. This archive used Rust 1.100.0, the release test profile, one test thread and an Apple M1 Max with 64 GiB of memory. It ran the Rust operator in memory.

## What changes

A canceled first touch advances a virtual posting prefix. If the selected traversal later reaches that predecessor, it still owes a physical first touch. The [deferred schedule](../../vldb/crj/composite/DEFERRED.md) records that obligation by the insertion number of its posting. The separate layout uses a lazily allocated vector of 64-bit words. The experimental layout uses a prefix of the existing 32-bit hash slots. Only the all-tie schedule reads `TL_CRJ_PENDING=packed`, once per process. All controls run in fresh processes.

For a directory of `m` slots, the current append-only table doubles before it would exceed `3m/4` records. One bit per ordinal needs `ceil(3m/128)` words. At `m=8`, one word and six records leave an empty slot. For powers of two at least 16, the prefix occupies at most `m/8` words, leaving at least `m/8` empty slots. Linear probing wraps to the first hash slot. A full-width product maps each initial probe to the suffix. The key and ordinal are never truncated.

The slot array retains its length and its growth schedule. A rehash copies existing marks, zeroes the new mark words and rebuilds the hash suffix from the append-only records. The old and new buffers both count during growth. No reclaiming or sorted-tail table uses this layout. At equal capacities and with successful reservations, the paired executions make identical posting decisions and reserve the same directory bytes. The packed version removes the external bitmap reservation. The argument does not bound probe time. Tight budgets can alter which reservations succeed.

## Evidence and negative results

The four variants are composite, rebate, opposite-first with separate storage, and opposite-first with packed storage. Each ran twice across the same 432 requests, with and without event recording. All 3,456 scheduled records passed. There were no missing records, denials or answer differences. The composite control binds 14,184 independently checked cuts, shared across variants.

| Events | Packed compared with | Lower | Tied | Higher |
| --- | --- | ---: | ---: | ---: |
| Off | Separate opposite-first | 180 | 252 | 0 |
| On | Separate opposite-first | 132 | 300 | 0 |
| Off | Composite | 72 | 360 | 0 |
| On | Composite | 88 | 340 | 4 |

Without events the 72 decreases versus composite were 96 bytes each. They include scheduling effects. With events, four cases grew by 128 bytes. These are zero-based records 124–127 on the start fixture with meeting and quarter price. The traced peaks were 3,784 bytes on composite, 3,920 on separate and 3,912 on packed. Without events the corresponding peaks were 1,288, 1,296 and 1,288 bytes. The difference against composite therefore depends on recording. Event counters alone cannot identify all concurrent allocations. The [complete paired histograms](summary.json) preserve the increases.

The verifier checks every recorded event against the schedule model. For the two opposite-first layouts it also compares trace bytes and answer bytes exactly. An independent process then disables event collection, retains work and charge meters, and must reproduce each answer and every meter except two clocks and the peak charge. This second observation cannot certify a detailed transcript by itself. The assertion against a peak increase compares only the two opposite-first layouts within a recording mode.

The separate and packed schedules both spent 20,872 weighted units versus 21,492 for composite. The saving follows from the tie policy. Packing adds no work saving in this model.

## Additional finite check

Set `BINARY` to the release executable from the build protocol. Run the four-vertex comparison separately.

```sh
TL_CRJ_PENDING=packed "$BINARY" --ignored --exact \
  path::crj::tests::composite::opposite_all_four_vertex_graphs \
  --test-threads=1 --color never --nocapture
```

On all 65,536 directed graphs with four labeled vertices, the test compared 9,437,184 executions and found 7,696,776 strict work savings totaling 38,086,697 weighted units versus the control. These reproduce the separate schedule's counts. The fixed goal, pivot orders, prices and two proof settings follow [the prior restrictions](../../vldb/crj/composite/DEFERRED.md). This enumeration checks scheduling and answers. It cannot establish a universal peak bound.
