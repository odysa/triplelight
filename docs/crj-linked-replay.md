# Linking repeated demand inside owned bindings

[Reversible replay](crj-reversible-replay.md) already removed the separate
row tape. It still fetched an ordinal for every mapping when the proofs
finished. This experiment borrows both bound endpoints to locate repeated
occurrences directly. It then marks a small set of survivors or rejections
and restores the surviving bag in order.

The staged scheduler, edge probes and verdicts stay fixed. `TL_CRJ=linked4`
marks positive occurrences. `TL_CRJ=minority4` first counts the multiplicity
of accepted demands and marks the smaller side. Both have width-one variants.
The same layouts also work with staged policies such as
`linked-cycle-priced4` and `minority-cycle-priced4`. All require explicit
selection. The competitiveness proof for traversal work makes no prediction
about the time spent grouping, compacting or freeing rows.

## Structure

```mermaid
flowchart TD
    subgraph Before
        A[Owned input] --> B[Borrow source for demand ordinal]
        B --> C[Staged proofs]
        C --> D[For every row read its ordinal and test its verdict]
        D --> E[Stable compact and restore survivors]
    end
    subgraph After
        F[Owned input] --> G[Borrow source and target cells]
        G --> H[Directory of original pairs and occurrence chains]
        H --> I[Same staged proofs]
        I --> J{Which chains to mark}
        J --> K[Positive only]
        J --> L[Smaller side by multiplicity]
        K --> M[Tail masks in borrowed cells]
        L --> M
        M --> N[Read masks and compact survivors in order]
        H -->|refusal| O[Restore both cells from the directory]
        I -->|refusal| O
        M -->|incomplete verdict| O
        O --> P[Original fallback]
    end
```

## Invariants

Let `N` be the number of input mappings, `D` the number of distinct ordered
endpoint pairs and `P` the number of mappings whose pair has a positive
verdict. Two distinct, bound columns are required. Each cell holds a 64-bit
term identifier. The linked variants decline before mutation for
`N > 2^32 − 1`. The append-only directory stores both original endpoints
and the verdict of each pair. Other columns remain untouched.

| Location | Low 32 bits | High 32 bits |
| --- | --- | --- |
| Source at row `i` | Pair ordinal `d` | Previous occurrence plus one, zero if absent |
| Target at row `d`, during grouping | Last occurrence plus one | Multiplicity in minority mode |
| Target at row `N − C + c`, after grouping | Head if this location doubles as a directory slot | 32 flags for input chunk `c` |

**Grouping.** The first occurrence of the zero-based ordinal `d` cannot
precede row `d`. At row `i`, read the pair before writing a head at row
`d ≤ i`. A first occurrence uses a zero sentinel. A later occurrence saves
the old head in the high source half before replacing it. These links point
strictly backwards. Inductively they partition the grouped prefix by pair.
The target at any future row is still original, including when all pairs
are distinct. No invalid endpoint is visible outside the exclusive borrow.

**Marking.** Once all verdicts are available, a chain contributes its full
multiplicity or zero. The minority policy computes `P` before overwriting
any multiplicity. The high halves of the last `C = ceil(N/32)` target cells
are cleared while the heads in their low halves remain available. Traversing
every positive chain sets exactly `P` bits. Alternatively traverse the
negative chains and invert the live bits of each chunk when consuming it.
The two policies give the same acceptance vector. Among choices of one
uniform initial bit and a point update for every exception, the minority
policy is optimal with `min(P, N−P)` point updates. This bound is specific
to that representation. It does not cover range encodings, per-block
baselines or other algorithms.

**Compaction.** Fetch chunk `c` at `h(c) = N−C+c`. For nonempty input and
`0 ≤ c < C`,

```text
h(c) − 32c = N − C − 31c ≥ N − 32C + 31 ≥ 0.
```

Earlier chunks touched only indices below `32c`. Read the current mask
before moving any rows. Every kept row swaps into the next position of the
accepted prefix, then both endpoint cells are restored from its directory
record. As set bits are consumed from low to high, swaps never cross an
unread row. The prefix has exactly the accepted mappings in original order,
including duplicates and all non-endpoint bindings. Padding is never inverted
into a live bit. Empty input has no chunks.

**Refusal and cancellation.** Until compaction begins, there are no swaps.
A refused allocation, unresolved proof or cancelled grouping restores both
endpoints of the mapped prefix from the directory on drop. After compaction
begins there is no allocation or recoverable refusal. Cancellation aborts
the query. The remaining temporary ordinals form a contiguous region, so
unwinding can restore every still-live mapping without another search.
Rejected row buffers are freed in chunks of at most 4,096, shortening the
interval between cancellation polls. Rollback itself is linear in pending
rows and cannot stop early. This gives no fixed wall-time cancellation bound.

## Failed placement and checks

A mask array placed at the front can be overwritten before it is read. On
33 rows take ordinal 1 at positions 1 and 32 and ordinal 0 elsewhere, with
only ordinal 1 accepted. Swapping row 1 into row 0 destroys the second
mask. The prefix layout returns only position 1. The tail layout returns
both positions. The [standalone model](../bench/vldb/crj/postings/linked_model.py)
keeps this counterexample and enumerates all 1,156 equality patterns up to
length seven, including empty input. For 17,223 assignments of verdicts it
compares stable output and exact chain lengths with direct filtering at
chunk widths 2, 3 and 32, on both sides. Reduced widths force head and mask
overlap even in very short inputs. The
[Rust tests](../crates/triplelight-exec/src/path/crj/rows/slot.rs) also cover
coincident heads, partial chunks, high endpoint bits, failures during
directory growth, unfinished proofs, cancellation and release of budget.

## Cost model

Grouping still reads all `N` original pairs and writes the borrowed cells.
The ordinary directory, input and search reservations remain live. The
extra replay buffer is zero for all four slot layouts in the dispatch log.
The bit-based control can still reserve a separate verdict bitmap.

| Work after proofs | Direct slot | Linked | Minority |
| --- | ---: | ---: | ---: |
| Directory verdict passes | `D` | `D` | `2D` |
| Per-row verdict tests | `N` | 0 | 0 |
| Chain visits | 0 | `P` | `min(P, N−P)` |
| Mask clears and reads | 0 | `C` each | `C` each |
| Survivor restorations | `P` one cell | `P` two cells | `P` two cells |
| Rejected rows destroyed | `N−P` | `N−P` | `N−P` |

Linked marking introduces indirect accesses and the second borrowed endpoint
increases writes. Releasing rejected rows still takes linear work. There is
no end-to-end sublinear bound or reason to treat a chain visit, mask read,
table probe and row destructor as equally expensive.

## Frozen predictions

[The preceding ledger](../bench/results/crj-posting-oracle/slots/runs.jsonl)
fixes the cohort, order, complete serialized-body hashes, independent
typed HDT answers and schedule counters. All ten cases use `SELECT *` with
bag semantics. In nine cases the eligible path is the last filter. On
`c2rpqs/125` a fixed filter follows it, so the 209 final answers would
underestimate the work. The independent HDT evaluator removed only that
fixed filter and returned [257 mappings](../bench/results/crj-posting-oracle/links/prefix.json)
on a 4,096 MiB Java heap. A prior attempt at 768 MiB exited with code 3
and [no certificate](../bench/results/crj-posting-oracle/links/prefix-attempt.json).
The exit code alone does not establish a cause.

Across the ten original dispatches, the independent prediction is
27,227,058 input rows, 416,443 distinct demands summed over queries,
850,852 mask words and 732,123 survivors. The minority policy should mark
710,935 rows. Only `c2rpqs/126` should invert, marking 32 rejections in
place of 21,220 acceptances. Saving 21,188 chain visits incurs an extra
416,443 directory tests and multiplicity bookkeeping. Timing remains an
empirical question.

## Adversarial projected bags

A [planted graph](../bench/vldb/crj/postings/linked_planted.py) gives
each row a distinct witness but projects only its two endpoints. The
25,519 triples form six independent relations. Negative sources have an
edge to a decoy, so a missing source alone does not explain rejection.
Each of six layouts ran all six queries in one process with a 128 MiB
query budget. All [36 attempts](../bench/results/crj-posting-oracle/links/planted.json)
matched the independently constructed typed bags and the complete response
order of the direct control. Repeating the capture with graceful EOF
produced an identical receipt.

| Case | Input | Pairs | Positive rows | Minority marks | Invert |
| --- | ---: | ---: | ---: | ---: | --- |
| One heavy positive | 4,112 | 17 | 4,096 | 16 | yes |
| Sixteen light positives | 4,112 | 17 | 16 | 16 | no |
| Exact tie | 4,096 | 3 | 2,048 | 2,048 | no |
| None | 192 | 3 | 0 | 0 | no |
| All | 192 | 3 | 192 | 0 | yes |
| Partial word | 33 | 2 | 2 | 2 | no |

The first two cases reverse which side has more distinct pairs. A policy
counting distinct labels would choose the larger set of rows in both.

## Query-local measurements

The [ledger](../bench/results/crj-posting-oracle/links/runs.jsonl)
records all 84 local embedded ID requests on the same 1,253,567,798-triple
store. Each process uses two Rayon workers, a 1,024 MiB cache setting,
a 60-second per-call engine timeout and a fresh
[accounted spilling budget](runtime-accounting.md). These runs isolate
space, work and correctness. They do not measure service throughput,
cold starts or latency.

Six 1,024 MiB processes each repeated the smallest and largest probes
after the initial ten. All 72 matched the earlier typed bags, full
response order and schedule-specific counters. The two marking policies
matched every per-query HDT multiplicity and predicted occurrence count.

| Schedule | Layouts | Events per ten | Edges per ten | Largest query peak (B) |
| --- | --- | ---: | ---: | ---: |
| Staged width four | Direct, bits, linked, minority | 541,288 | 323,292 | 763,637,432 |
| Cycle-priced width four | Linked, minority | 490,922 | 279,990 | 770,978,136 |

The second schedule reduced edge work but increased the peak by 7,340,704
bytes. Altering the replay layout alone reduced neither peak on this cohort.
All six arms recorded 29,474,240 rows at materialized operator boundaries
per ten, including repeated visits to the same logical rows. Each used
zero spill bytes.

Six additional processes tested the largest case followed by the smallest
on the same worker at 729 and 728 MiB. At 729 MiB, direct, linked and
minority all completed. At 728 MiB, all three refused a 4,194,304-byte
increment after reaching a high-water mark of 759,836,344 bytes. Ordinary
fallback then timed out. Reservation bytes released while unwinding were
742,554,288, 742,554,160 and 755,137,968 respectively. The timeout can
interrupt fallback at different points. Every subsequent small request
succeeded. Across all arms the 81 completed requests returned 10,782,495
verified rows. All 84 reports showed zero residual reservations, spill bytes
and cleanup failures.

**The query peak can be much larger than the path stage peak.** In 24 of
84 requests it was larger. For example, the direct layout on
`c2rpqs/124` kept no rows and peaked at 189,424 bytes in the measured
path filter. Total query reservations peaked at 119,966,808 bytes.
Queries 126, 127 and 123 also exceeded 100 MB despite stage peaks below
2 MB. All four have another grounded path. These totals alone cannot
identify which allocation caused the peak.

## Reproduction

Run from the repository root. Keep intermediate logs private. Use the source
revisions below for the binaries and the integrated checkout for the scripts.
The original WDBench checkout and store are hash-checked before dispatch.

```sh
worker=03eb24207922006b5b59646ad3a94867e865f25f
builder=f6227fc5fb83a671c0f0dfb43fbf7f0e9d97cc23
tmp="$(mktemp -d)"
export CARGO_TARGET_DIR="$tmp/target" CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
git worktree add --detach "$tmp/worker" "$worker"
git worktree add --detach "$tmp/builder" "$builder"
cargo +1.100.0 build --release --locked --features runtime-probe --bin wdbench-ids \
    --manifest-path "$tmp/worker/bench/vldb/wdbench/Cargo.toml"
cargo +1.100.0 build --locked --features server,async --bin triplelight \
    --manifest-path "$tmp/builder/Cargo.toml"
ids="$tmp/target/release/wdbench-ids"
root=bench/results/crj-posting-oracle/links
python3 -B -m bench.vldb.crj.postings.linked_planted capture \
    "$tmp/target/debug/triplelight" "$ids" "$tmp/planted" \
    --builder-revision "$builder" --revision "$worker"
python3 -B -m bench.vldb.crj.postings.linked_dispatch capture \
    "$WDBENCH_SOURCE" "$WDBENCH_STORE" "$ids" "$tmp/links" --revision "$worker"
python3 -B -m bench.vldb.crj.postings.linked_dispatch project \
    "$ids" "$tmp/links" > "$tmp/verified.jsonl"
python3 -B -m bench.vldb.crj.postings.linked_dispatch report | cmp - "$root/report.json"
python3 -B -m bench.vldb.crj.postings.linked_planted report | cmp - "$root/planted-report.json"
python3 -B -m bench.vldb.crj.postings.linked_model | cmp - "$root/model.json"
python3 -B -m unittest bench.vldb.crj.postings.test_linked_dispatch
```

For the intermediate bag use JDK 21 and the repository's pinned HDT tool
and index. The independent checker consumes the original HDT with the same
derived graph mapping as the full-query reference.

```sh
python3 -B bench/vldb/crj/reference/linked_prefix.py \
    "$HDT" "$tmp/prefix.json" --heap-mb 4096 --tool "$HDT_TOOL" \
    --index "$HDT_INDEX" --source "$WDBENCH_SOURCE" --timeout 420
```
