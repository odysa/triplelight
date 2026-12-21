# Revocable source ownership for a single compressed batch

The [offline comparison](packed-source-pricing.md) suggests that a
selective intersection can often recover its entire remaining input
with a small source mask. The experimental `TL_PACKED_RETAIN_SOURCE=spare`
arm implements a narrow version of that policy. **It is disabled by
default.** A deterministic native test below exposes a competing
request that loses its grant while the source is pinned.
The [deferred publication control](packed-source-commit.md) uses the
same schedule to test a shorter pin lifetime.

```mermaid
flowchart LR
  subgraph Before
    A[Same scratch grant] --> B[Direct source]
    B --> C[Mask candidates] --> D[Progressive targets] --> E[Consumer]
  end
  subgraph Spare
    F[Same scratch grant] --> G{Every owner validated?}
    G -->|yes| H[Read dense source words]
    G -->|no| I[Scan complete selected span]
    I --> J[Publish only checked owners]
    H --> K[Clip into one candidate batch]
    J --> K
    K --> L[Drop staging and source pin]
    L --> M[Progressive targets] --> N[Consumer]
    O[Other admissions] --> P[Retire idle source masks first]
  end
```

## Admission

Set the following options on a fresh process to enable the same
physical configuration as the model.

```sh
export TL_PACKED_TAIL=reuse TL_PACKED_LAYOUT=adaptive TL_PACKED_SCRATCH=single
export TL_PACKED_REUSE=immediate TL_PACKED_RETAIN_SOURCE=spare
export TL_PACKED_FILTER=progressive TL_PACKED_MULTI=progressive
export TL_PACKED_OVERLAP=coverage TL_PACKED_SOURCE=all
export TL_PACKED_BOUNDARY=edges TL_PACKED_TARGET_LIMIT=span
export TL_PACKED_FETCH=off TL_PACKED_BORROW=0 TL_PACKED_GUARD=owners RAYON_NUM_THREADS=1
```

`TL_PACKED_SOURCE` selects physical projection readers. The separate
retention switch requests voluntary source ownership. Selection
requires all of the following.

* Ordinary progressive overlap discovery found every closed endpoint.
  The original source endpoints and prefix ranks are retained on the
  stack before clipping. There are no extra discovery reads.
* The original source has at least 512 rows, with at most half that
  many 64-ID words over its full span. The immutable index supports
  projection and a reusable dense mask. The ordinary half-pool test,
  metadata charges and 32-slot limit continue to apply.
* The normal scratch grant succeeded for a single batch. The closed
  clipping interval spans at most 1,024 words, even when fewer source
  rows would suffice to prove the batch bound. This also bounds dense
  replay work across sparse holes.

An ineligible or unaffordable source follows the original read path.
A failed workspace request still returns the original refusal before
any output. A validation or read error propagates. There is no fallback
after a source has supplied partial candidates. Rolling execution
retains its existing behavior.

## Why a partial allocation can answer a complete request

Let `[l,h]` be the intersection of the input extents. Source rows
are strictly ordered under one fixed two-key prefix. Clip the physical
span to whole owner frames around `l` and `h`. Only the original
prefix boundaries may cut through a frame. The predecessor of an
omitted left boundary must end strictly below the full key for `l`.
If right ranks are omitted, the final selected fence must reach the
full key for `h`. The reader checks these conditions against the index
directory. Therefore no omitted owner can supply a bit in `[l,h]`.

On the first missing authority bit, scan the entire selected span at
the already granted cap. The ordinary decoder checks every frame.
Stage a complete frame before atomically OR-ing its masks, then release
its owner bit. Cancellation or corruption can leave a checked prefix
of owners behind. No bit for an unfinished frame becomes authoritative.
Batch output is deferred until the whole read returns successfully.

A replay acquires **every** selected owner bit before reading any
word. If neighboring owners share a word, all present bits in the
closed interval belong to acquired owners. Other concurrent additions
are either idempotent writes of those same bits or outside the interval.
The final bit masks remove all outside bits, including a neighbor's
contribution in a boundary word. This argument preserves ordered
ID delivery and permits a later, wider request to use fragments that
the first request's candidate batch had discarded. No partial mask is
published as an ordinary posting or offered to general seeks.

## Accounting and retirement

An existing coverage entry can serve either role. A new source-only
entry has one revocable flag in place of a redundant first-frame number
derived from the full row interval. On the tested 64-bit layout the
coverage overhead remains 176 B, the pool directory remains 776 B and
a frame still stages at most `256 × 16 = 4,096` bytes of word fragments.
The single-batch formula already prepays this staging space. It is
released before target staging or any consumer callback. A replay also
pays the full temporary allowance. These are charged application bytes,
excluding allocator rounding, stack and OS buffers.

Only the directory may create a new pin. Pinning, promotion and
retirement use the same per-pool lock. A target attaching to a
source-only mask permanently promotes it for its remaining lifetime.
Using an existing target as a source never demotes it. An idle source
has exactly one strong reference, held by the directory. Retiring it
drops the allocation and refunds its own pool under that lock. No
reader, cancellation check or output callback executes under the lock.
Clearing the cache changes the generation. A previously pinned entry
continues to own its charge until its final reader returns.

For a serial stream with disjoint source and target roles, a single
owner pool, no other retained admissions and no concurrency, let `L`
be capacity, `B` mandatory live charges and `S` idle source charges.
When an ordinary scratch or target request `x` fits without sources,
the deficit `max(0, x+B+S−L)` is at most `S`. Releasing idle source
entries in slot order covers that deficit. If it would fit in a free
target slot but the directory is now full, at least one excess slot is
an idle source and can be reused. If `x+B>L`, discarding all sources
would still fail and no ordinary scratch or target purge is attempted.
This proves grant preservation under those assumptions, independent
of how often discarded masks have to be rebuilt.

The statement excludes pinned peers, split borrowing, incoming
postings that can already evict, generation changes, role changes and
nested certificate allocation. Partial borrowers can reclaim available
capacity before a later aggregate rollback. Credits are still bounded
per owner. There is no guarantee that preserving grants reduces elapsed
time or avoids speculative work.

## Native negative and validation

A deterministic two-thread fixture pauses query A in its first source
check after admission. A scans 512 IDs against 8,193. An unrelated
prior debit leaves its source pool with exactly the 16,723 B needed
for a peer's 32-ID selective intersection. A's 17,454 B scratch belongs
to a separate target pool. Both source frames were already decoded.
On the 64-bit fixture the only extra debit is a 256 B source mask.

| Policy | A scratch B | Pinned mask B | Peer grant while paused | Peer grant at A's first output | A IDs |
|---|---:|---:|---|---|---:|
| Off | 17,454 | 0 | Accepted | Accepted | 512 |
| Spare | 17,454 | 256 | **Declined** | Accepted | 512 |

The decline occurs before peer output. In both arms the retry returns
32 IDs during A's first callback. All charges balance afterward.
This controls ordering without using elapsed time. It demonstrates
that revocation alone cannot preserve the serial guarantee for a
reader already in flight. It establishes no frequency estimate.

```sh
cargo +1.100.0 test --locked -p triplelight-storage --lib \
  disk_index::packed::tests::spare -- --nocapture
cargo +1.100.0 test --locked -p triplelight-storage --features pos-vectored --lib
cargo +1.100.0 test --locked --manifest-path bench/vldb/unified/production/Cargo.toml \
  --features pos-vectored --lib
```

The first command prints the paired `spare_contender` records. The
tests also cover promotion in both role orders, widening over a seam,
V5, V6, shared POS, the 512 largest unsigned IDs through `u64::MAX`,
a 1,024-word boundary, a full directory, an impossible request, one
byte short, corruption, cancellation and clearing during a replay.
Set `TL_PACKED_TRACE=1` outside timed runs for `packed_source_cache`
and `packed_source_owners`. A promotion changes priority without a new
debit. A capture reports owner demand before the read and cannot be
interpreted as successful completion on its own.
