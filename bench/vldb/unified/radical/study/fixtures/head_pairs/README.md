# Pinned paired search checks

Primary design recorded 2026-12-21 21:38 UTC before any on-graph
outcome of this executable. Keep all input hashes and prior packets
from the P-split campaign. No elapsed-time inference is intended.
The primary operator is `236805484fd09b77da8534854e29354b5700ea3c`.
Archive the actual invocation revision and binary hashes in the
ledger. Any new arm needs a separate registration and ledger.

```text
Before    sampled rows → forward witness proof → raw BFS
After     repeated weighted packet → scalar or proof on checked F
                                     ↳ full packed read counters
          raw SPO → independent reverse BFS → every distance cell
                  ↳ independent row scan → every witness edge
```

The protocol fixes compact and expanded YAGO, GO-basic, citations
and 10M split-skew in that order. Compact and expanded use the same
selected YAGO projection. All are training data. Use the earlier
[17 × 17 registry](../../../results/spans/registry/README.md), including
all duplicate occurrences and weights. Preserve integer IDs including
u64::MAX. The four smaller F-runs-reverse images are regenerated
once from strict SPO. The larger one is an immutable archived input.
Verify both the input and packet SHA-256, recompute every distance
by reverse BFS over physical edges, and compare the packet exactly.
An independent scan of the physical input verifies every distinct
emitted witness edge, including the predicate.

For each graph run forward, reverse and paired schedules in order.
Each schedule has two fresh processes. The first computes the scalar
and traces the packed image. The second retains proof rectangles and
enumerates all occurrence paths. Each invocation includes its own
validated opening. Count opening and search separately. The
[implementation and invariant](../paired.md) specify tie-breaking,
termination and positive self-returns.

- The scalar traces the same immutable column reads as the richer
  operator. Verify the exact read counts. The packed count includes
  the column base and all participating data words on each invocation.
  Every read is charged, including repeated visits. A straddling
  word touches two lines in the wire model. Report misses in two
  initially empty eight-way LRU tables with 64-byte lines and 32 KiB
  or 2 MiB capacity. The model omits hardware prefetch, the process
  layout, query workspaces and external caller buffers.
- Distinguish 289 ordered occurrence pairs, the product of distinct-ID
  counts, the product of contiguous signature classes and the number
  of positive rectangles. Count each coordinate's seed insertion once
  after grouping. Each additional arrival is a distinct head for that
  cursor. Record offered transitions, all rank probes, active head
  expansions, prior and fresh contact probes, searches without further
  expansion and cells whose first contact was improved.
- Count every output path, length, order, rectangle membership and
  shared interior. Record retained vector capacities and the reusable
  caller buffer separately. The payload of reported IDs is eight
  bytes per ID. A path also has two occurrence ordinals, each fitting
  in one byte here. Record interior steps and in-place swaps. Formatting
  and ledger storage are separate. Scalar retains a u128 answer.
- A 256 MiB dynamic request budget applies separately to each call.
  The Rust and registry children have a 180-second timeout and an
  observed RSS requirement below 2 GiB. Require 15 GiB free and cap
  each generated child file at 32,000,000 bytes. A single low-priority
  worker runs each child sequentially. Any failure is retained.
  Source scans and Python checks are extra work and outside child
  peaks. Each call uses the complete packed image, so compare its
  opening bytes with its warm query work.

Use the common directory containing `l4-pilot-*` and `l4-10m-adaptive`
as `$SOURCE`. Supply the five original packet files in `$PACKETS`.
The 10M image is `$ARCHIVED`. From the radical directory run

```sh
rustc +1.100.0 --edition=2021 -O -D warnings -C overflow-checks=on \
  --cfg 'feature="footprint"' study/paired.rs -o "$OUT/paired"
rustc +1.100.0 --edition=2021 -O -D warnings -C overflow-checks=on \
  study/fixtures/registry.rs -o "$OUT/oracle"
cd study/fixtures/head_pairs
HEAD_EXE="$OUT/paired" HEAD_ORACLE="$OUT/oracle" python3 -B -m unittest test_campaign.py
nice -n19 python3 -B campaign.py "$OUT/primary.jsonl" \
  --exe "$OUT/paired" --oracle "$OUT/oracle" --image "$ARCHIVED" \
  --sources "$SOURCE" --packets "$PACKETS"
python3 -B campaign.py "$OUT/primary.jsonl"
```

The last command rechecks the archived arithmetic and witness
structure without source graphs. Add `--sources "$SOURCE"` to repeat
the raw edge membership checks.
