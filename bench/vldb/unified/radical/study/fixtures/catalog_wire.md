# Bounded migration for the predicate catalog

Use this opt-in extension of the [wire writer](wire.md) and
[ordered verifier](replay.md) with the [predicate layouts](predicates.md).
Old defaults continue to emit the original bytes.

```text
Earlier   POS runs → expand P over D labels → move O → merge OP
Now       POS runs → validate and quote → P or K,T[,samples]
                                          ↓
                                 move O → same OP merge
Reopen    marker → bounded header scan → independent full validator → ordered feed
```

## Construction and verification

SPO always contains little-endian [S,P,O] u64 triples in that order.
The second feed is sorted by POS. A native writer expects [P,O,S]
fields, a pair writer [S,P,O]. Preserve both producer statuses. Use
consistent snapshots. The run directory already used by the merge
gives the key and initial label of every P, with D as a synthetic
final boundary. Strictly increasing keys and cuts starting at zero,
ending at D establish the partition. A single scan checks these
properties and gives the key extent before price selection. Then the
column builder consumes the same immutable directory. The exact quote
sizes the backward move. Neither the packed O words nor OP positions
depend on the new P codes. Every compact writer enforces its file
ceiling even without census receipts.

For A(n,x) = 8 ceil(n bit_length(x)/64), let B(n,x)=17+A(n,x).
At observed D labels, P keys and key extent Y, flat costs B(D,Y),
cuts cost B(P,Y−max(0,P−1))+B(P+1,D−P), sampled adds
B(ceil(D/512),max(0,2P−1)). These follow by subtracting the
increasing ordinal from the keys and cuts after subtracting the first
key. The page code uses its declared maximum. Guarded takes sampled
only at a strict saving against flat, preferring cheaper direct cuts
for P=D. The bounded writer plugs that exact charge into the
[census inventory](bounded.md), still validating actual feed counts.
Without a census replace D by the row bound N, P by the predicate
bound Q, both key extents by u64::MAX and D−P by N. The separate
upper envelopes are monotone. For guarded take the smaller of flat
and sampled envelopes since selected cuts cost no more than sampled.

| Mode | Requested vector ceiling B | File ceiling B |
|---|---:|---:|
| Flat | 18,955,159,128 | 42,375,408,557 |
| Cuts | 18,955,265,442 | 32,346,968,374 |
| Sampled or guarded | 18,959,856,163 | 32,351,559,095 |

These are static calculations for N=1,253,567,798, subject bound
92,498,623, Q=8,604, star cap 65,536. At those dimensions the sampled
charge is bounded by 68,832 key bytes, 33,352 cut bytes, 4,590,704
page bytes and 51 header bytes. Charge compact columns and 4,096
bytes of descriptor reserve alongside the merge. All original model
exclusions apply. In particular vector requests exclude allocator
rounding, processes, input buffers and file caches. The file
ceiling remains larger than a 24 GiB address limit. Opening needs
its own gate and can refuse even when writing succeeds. The header
gate checks 13, 14 or 15 column descriptors (237, 254, 271 bytes)
and charges an extra 4,096 bytes on compact images. A successful
gate alone proves neither validity nor equality to an external graph.

## External costs

No new sort is needed if both ordered feeds exist. If deriving POS,
charge the separate external sort, temporary runs and all input
passes. Two raw feeds already transfer 48N bytes without duplicates.
A separate paired census reads another 48N, each trusted full replay
another 24N plus the image and header passes. Count duplicates too.
No census totals or slot counts prove the two sources identical.
Verify reconstruction against trusted SPO before use. POS and OPS
replays independently stress the two label orders.

For final size I, O payload L and nonempty input, file writes are
I+L, reads for the move L and reads for the heap merge between L and
L+8(P−1). A boundary can split one word. Thus logical file traffic
is at most I+3L+8(P−1), excluding feeds, census and verification.
Buffer refill seeks and filesystem transfer can cost more. Compact
P work is linear in P plus page count, with guarded flat expansion
still linear in D. The merge keeps its P-way buffers and
O(D log(2+P)) comparison cost. The disk ceiling reduction is a change
in worst-case guarantees. It says nothing about actual WD2 savings
or time.

## Reproduction

Run from the radical directory. Choose fresh paths.

```sh
for worker in ingest replay fixtures/census
do
    rustc +1.100.0 --edition=2021 -D warnings -O -C overflow-checks=on \
        "study/$worker.rs" -o "$OUT/$(basename "$worker")"
done
python3 -B study/fixtures/catalog_probe.py "$OUT/ingest" "$OUT/replay" "$OUT/census"
"$OUT/ingest" catalog guarded wire-plan 65536 1253567798 92498623 8604
```

[The archived panel](../../results/catalog/wire.tsv) uses 2,049
distinct triples, duplicates every 37th, five predicates spanning
all u64 widths up to MAX and star cap 11. For each layout, canonical
pair-bounded and native-wire produce identical bytes. Each succeeds
at both exact plan limits and refuses either limit decreased by one
before output. All eight files pass gate and complete SPO, POS, OPS,
native POS and native OPS replay. The synthetic savings depend on
the deliberately extreme key range. See [the separate stress
controls](../../results/catalog/README.md) for adversarial degrees,
lookup costs and mixed pages.
