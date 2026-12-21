# Charging the input of a dense-target intersection

A two-input filter may hold a dense target posting while it streams a
shorter source. The original reader returned the target's construction
workspace before reading that source. A cache hit skipped construction
entirely. In both cases the source could request up to 256 KiB of raw
read capacity plus frame buffers outside the packed pool's ledger.

The default engine disables these compressed filters. The affected
experimental route includes `target`, adaptive choices, and reuse of a
dense target by `hybrid` or `progressive` where supported. Earlier memory
figures for those requests cannot establish strict workspace compliance.

```mermaid
flowchart LR
    subgraph Before
        A[Build or reuse dense target] --> B[Pin retained posting]
        B --> C[Read source with no separate debit]
    end
    subgraph After
        D[Build or reuse dense target] --> E[Pin retained posting]
        E --> F{Reserve source reader}
        F -->|Yes| G[Read and emit under both charges]
        G --> H[Refund temporary bytes]
        F -->|No| I[Fallback before output]
    end
```

## Bound and refusal

The [source lease](../crates/triplelight-storage/src/disk_index/packed/scratch.rs)
uses the same [reader calculation](../crates/triplelight-storage/src/disk_index/reader.rs)
as a complete posting, with the ordinary coalescing cap. At most 256 KiB
covers both local and optional donor-run reads. For at most 64 descriptors
the local read capacity can shrink to the sum of all their lengths.
The sum dominates every contiguous physical read even with reordered POS
offsets. The reader receives that exact cap. Add 12 KiB for frame buffers
and 22 KiB if the index can read an OSP donor. These conservative payload
charges are at most 268 KiB and 290 KiB respectively. They exclude stack
frames, allocator overhead, prefix lookup cache and result storage.

Reservation occurs in the source pool before its scan. It never evicts.
A target posting can remain cached when source admission fails. A refusal
transfers control to the existing fallback before any output. With
insufficient free space this can change route selection, latency and
completion under a timeout. For an accepted scan the smaller allocation
cap preserves every possible physical read. An error after output is
fatal to the query. Completion, storage error and unwinding all refund
the independent lease. A diagnostic emits `packed_source` with `state`
and `scratch` under `TL_PACKED_TRACE=1`.

## Historical scope

The [offline test](../bench/vldb/packed_study/test_source_charge.py)
recounts completed `packed_filter` traces in ten frozen archives.
Their original validators check the archived bytes and experiment
rosters. A target build reports visits equal to its positive target block
count. A resident hit reports zero. Each path streams a source. The
three follow-up controls `bgp`, `confirm` and `multi` record no such
two-input filter events.

| Development archive | Filter completions | Target build | Target hit |
|---|---:|---:|---:|
| Follow-ups, probes | 294 | 52 | 53 |
| Follow-ups, skew | 237 | 51 | 45 |
| Same boot, gap | 16 | 0 | 0 |
| Same boot, integrated | 18 | 4 | 0 |
| Same boot, progressive | 86 | 4 | 16 |
| Target order, ordered | 960 | 32 | 256 |
| Target order, scatter | 960 | 32 | 256 |
| **Total** | **2,571** | **175** | **626** |

The 801 affected events comprise 647 scans of 257 input rows, 77 of
5,578 and 77 of 11,398. Summing one 256 KiB raw read capacity ceiling
per event gives 200.25 MiB. This sum spans distinct traces, repeated
requests and experimental arms. It measures exposure to an uncharged
allocation. It supplies neither observed RSS nor peak concurrency,
actual I/O, or a count of unique queries. The diagnostic passes do
not identify the precise balances in the separately timed workers.
Interrupted scans and other datasets lie outside the count.

The frozen results remain unchanged. The [new test](../crates/triplelight-storage/src/disk_index/packed/tests/target_charge.rs)
forces a one-byte deficit on a cold target and a hit, independently
obtains the 513 ordinary answers and checks exact funding, nested
refusal, cancellation and an invalid interior frame. The same-pool
test clears the cache while the result callback holds both charges.

```sh
python3 -B -m unittest discover -s bench/vldb/packed_study
cargo test --locked -p triplelight-storage --lib disk_index::packed
```
