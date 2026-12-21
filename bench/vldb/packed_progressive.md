# Progressive target masks for repeated compressed joins

## Motivation and related work

An unprimed filter may reread hundreds of checked frames on each call.
An eager target posting avoids that repetition by paying for every
frame, even if the workload touches a small subset. The experimental
`progressive` policy stores a checked mask for the requested subset and
tracks exactly which frame ranks have contributed to it. It works on
uneven two-list intersections and shrinking filters with three to eight
inputs. All switches default to off.

Incremental indexing and caching have long histories. [Zhang, Long and
Suel](https://archives.iw3c2.org/www2008/papers/pdf/p387-zhangA.pdf)
study compressed inverted-list caching and skipping. [Holanda et al.](https://www.vldb.org/pvldb/vol12/p2366-holanda.pdf)
study incremental index construction under response-time budgets.
The question here concerns existing sorted RDF prefix frames. Can a
word mask shared across queries certify both matches and absences
when boundaries cut through the same word? The contribution to test
is the combination of rank coverage, checked V5 projection and a
shrinking multi-input filter. Demand caching, bitmaps and incremental
construction themselves are established techniques.

## From one retained boundary to selective coverage

```mermaid
flowchart LR
  subgraph Before
    A[Fence windows] --> B[Validate each requested frame]
    B --> C[Filter current words]
    B -.carry.-> D[Last frame of this batch]
    D --> C
  end
  subgraph Progressive
    E[Same logical windows] --> T[Query binds index and coverage]
    P[Pool of prefix coverage masks] -.pins entry.-> T
    T --> F{Rank covered?}
    F -->|No| G[Read and stage an entire checked frame]
    G --> H[OR every word and publish the rank bit]
    F -->|Yes| I[Acquire the rank bit]
    I & H --> J[All demanded ranks available]
    J --> K[AND candidates with the target masks]
    K --> L[Next target, ordered emission or popcount]
  end
```

The immutable index owns a bounded table of exact two-ID prefixes.
Only the active query binds a pinned entry to its index reader. The
table stores data and accounting without a reference back to the index.
Each entry stores a bit per frame and one bit per ID in the dense
span rounded to whole 64-bit words. It becomes eligible only on its
first surviving batch. Sparse spans, non-retaining modes, old formats,
V6 and POS indexes with external references use existing paths.
A complete resident posting takes precedence. An incomplete entry
cannot answer arbitrary cursor probes or be mistaken for a full posting.

A query computes the same windows as the [fence filter](packed_multi.md).
When a rank is already covered it needs no new projection. Remaining
ranks form disjoint ascending ranges. They use the existing checked
reader and can be grouped under a byte budget. A grouped read can
transfer unused bytes across holes. Only requested frames contribute
to the masks. Multi-input feedback counts both covered and newly read
ranks so a saving cannot by itself change target order.

## Why a zero bit can be trusted

Fix an immutable target prefix. For any ID x, the sole possible owner
is the first upper fence at least the tuple (prefix, x), or a sentinel
if there is no such rank. The directory order and exact prefix bounds
are those of the existing checked reader. For each live word, look up
the lowest and highest live IDs. The ranks in this closed interval,
clipped to the prefix, cover every possible hit. There can be at most
two of them. A strictly interior rank would have to hold 256 distinct
IDs between two endpoints in one 64-ID word. If the two ranks differ,
the live endpoints themselves require both ranks. A sentinel contributes
no read. Thus each nonempty interval consists exactly of demanded owners.
Merging adjacent intervals preserves the union.

A frame contributes bits only after decoding, checksum, boundary, order
and prefix checks succeed. Workers stage at most 256 word fragments in
private memory. They then OR them into atomic words before publishing
the frame's bit with release ordering. A reader tests coverage with
acquire ordering. A reader that sees an uncovered rank validates and
publishes it itself before consulting the masks. Coverage words are
modified only by atomic read-modify-write operations. Their release
sequences preserve the earlier contributions to a shared flag word.
Concurrent writers compute the same fragments for the same immutable
rank. OR preserves contributions on either side of a split word.

Consequently every matching live bit has been set before the AND and
every set bit belongs to the target. An uncovered bit has no meaning
outside this filter. In particular it cannot certify absence for a later
query demanding an unvisited rank. Cancellation can leave previously
validated frames in the table. An invalid frame contributes no bits,
and an I/O error propagates to the operation.

## Logical work bound

Consider one continuously resident entry, successful serial requests,
an initially empty coverage set and a fixed realized sequence of target
demands. Let Dᵢ be the distinct owner ranks required at step i, and B
the number of frames in this prefix. Let K₀ be empty. The update is

    Rᵢ = Dᵢ ∖ Kᵢ₋₁
    Kᵢ = Kᵢ₋₁ ∪ Rᵢ

The Rᵢ are pairwise disjoint. Summing their sizes telescopes to

    V = |⋃ᵢ Dᵢ| ≤ min(B, ∑ᵢ |Dᵢ|)

Any comparator required to validate the same demanded owners must
inspect each distinct rank at least once. This gives equality with
the optimum **under that validation contract**. A repeated demand for
one rank can cost one read here while rereading the demand or scanning
the whole prefix each costs B reads over B repetitions.

This elementary bound neither ranks join orders nor bounds elapsed
time. A comparator using additional summaries or trusted upper-fence
hits can avoid validations. Prefix discovery, endpoint reads, source
scans, directory work, masked operations and extra bytes fetched across
holes are outside V. Concurrent readers can duplicate in-flight reads.
A cache clear or eviction starts a new residence interval. A request
that cannot obtain coverage still has the checked fence path. The
model does not claim optimality across these events.

## Memory and limitations

The directory has 32 slots in the existing packed pool. An admitted
entry of W dense words and B logical ranks reserves

    8 W + 8 ceil(B / 64) + sizeof(Coverage) + 64 bytes

using the actual atomic word size in code. The pool also charges the
fixed table. One admission may consume at most half its pool and may
only use uncommitted bytes. A complete posting can retire idle partial
entries. Occupied slots are never overwritten by another speculative
request. A full table can therefore miss a workload shift. Pinned
allocations remain charged through a clear or a competing publication.
The query's existing 1 MiB transient reservation includes staging and
the list of uncovered intervals. Each of 1,024 candidate words can
induce at most one run of missing ranks among its one or two neighbors.
Allocator overhead, thread stacks and OS cache pages require separate
measurement.

The allocation spans the dense ID range, even for a tiny request.
There is no claim of savings in on-disk bytes. Progressive filtering
may lose on one-shot work, widely scattered IDs, repeated directory
searches or contention. Measure memory, the first call and full traces
of later requests independently before considering any default change.

## Checks

```sh
cargo test --locked -p triplelight-storage --lib progressive
python3 -B bench/vldb/packed_progressive.py
python3 -B -m unittest discover -s bench/vldb -p 'test_packed*.py'
python3 -B -m unittest discover -s bench/vldb/wdbench -p 'test_packed*.py'
```

The independent reduced model enumerates 1,548,288 two-demand traces
over six IDs, three-row frames, two-bit words, each prefix alignment
and both possible suffixes. It checks direct owner selection against
windows, exact answers before and after reuse, and an enumeration of
offline validated subsets. In 126,168 traces the union costs strictly
less than either a full scan or rereading every demand. This finite
model is a regression check, with a purposefully small domain and
uniform weighting of cases. It is not a workload estimate.

Use `TL_PACKED_TAIL=full`, `TL_PACKED_LAYOUT=adaptive` and either
`TL_PACKED_FILTER=progressive` or `TL_PACKED_MULTI=progressive`.
For the first switch hold a fence control fixed. For the second hold
adaptive filtering with the same complete residents fixed. The
`packed_progressive` trace records how many targets admitted fragments
and how many logical visits used prior coverage.
