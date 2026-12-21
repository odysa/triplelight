# Deferred target reads for one bounded candidate batch

This follow-up is separate from the [frozen edge controls](packed-payload-protocol.md).
It leaves their source, predictions and receipts intact. It introduces an
explicit `TL_PACKED_SCRATCH=single` choice. The default stays fixed and the
prior `roles` choice keeps its rolling behavior.

## Consumption and memory

```mermaid
flowchart LR
  subgraph Prior
    S[Source reader] --> B[1024 candidate slots]
    B -->|More than 768 words| T[Targets nested inside source]
    B -->|Remainder| U[Targets after source closes]
    T --> O[Streaming consumer]
    U --> O
  end
  subgraph Single
    V{Exact source rows n}
    V -->|Over 1024| S
    V -->|At most 1024| A[Reserve n candidate slots]
    A --> F[Consume source and release reader]
    F --> K[Cancellation check]
    K --> R[Targets execute one at a time]
    R --> P[Streaming consumer]
  end
```

A fixed two-key prefix has an exact rank interval. Let its positive
length be $n$. Each RDF ID contributes to exactly one 64-ID word.
Every nonempty word consumes at least one input ID. Hence $n\le1024$
permits a single batch even on maximally sparse IDs. Its candidate vector
has capacity $n$. Runtime overflow fails before pushing an extra word.
For a larger source the existing rolling algorithm and charge are
selected before reading. Unary and dense-target-only routes have no
filtered target batch and keep their existing accounting.

The single-batch algorithm prohibits every nested target flush. It
finishes and checks the complete source scan before the only target
pass. Thus no source reader owns live buffers while a target reader
runs. The physical runtime still holds one charge through every emitted
root, including nested work or a blocked consumer. Cancellation between
the two stages happens before target execution and output. A storage
error or cancellation still aborts the query and releases the charge.

The source reader previously tracked both the candidate vector and its
flush state. `Batch` now owns the limit, frame insertion, flush policy
and final drain. It gives the prefix directory only closed endpoint
pairs. Each target obtains a fresh monotone intersection cursor, so no
cursor state can survive a change of target or an in-place restriction.
The continuation bit is valid for the current flush only. A final drain
always passes false, which suppresses seam allocation even when the
request uses a carry-capable strategy.

On a 64-bit process let $A$ be the source reader allowance including its
codec scratch, and $B$ the largest of the sequential target allowances
including any staged fetch descriptors. At any point a batch needs
at most $n$ candidates, $n$ survivor masks and $n$ target windows.
Each candidate word yields at most two neighboring frames. A merged
run of $k$ frames has at most $\lceil k/2\rceil$ separate missing runs.
The total number of missing runs is therefore at most the number of
words contributing the original runs. Reserve up to $n$ such ranges
plus one 256-entry staging frame for progressive coverage.
A final batch has no next-batch seam, so it never stages a carry frame.
The single-batch debit is bounded by

$$
\max(A,B) + n(16+8+16+16) + 256\cdot16.
$$

The fixed part overestimates readers without progressive coverage. The
bound is conservative by design. For comparison, rolling charges $A+B$
plus 1,024 slots for each of the first three arrays and the larger of
the progressive workspace and the per-target seam buffers. The same
owner selection, whole or split borrowing, cancellation and refund
rules still apply. A rejection before output permits the original
fallback. An error after beginning execution invalidates any partial
answer.

The bound is about allocator requests owned by these stages and their
declared scratch. It does not estimate physical RSS or constrain caller
allocations. A collector deliberately storing emitted IDs has its own
output vector. Whether peak requested bytes decline in practice needs
an independent check.

## Registered process diagnostic

Run `python3 -B bench/vldb/packed_study/batch_graph.py | shasum -a 256`.
The registration digest must be
`c48631c306fec0bea5100716d3c4611c66a551e631d57661e8d319a6801da103`.
Use a fresh graph with fixed-width IRI suffixes and a 64-ID source
stride. The worker checks actual dictionary ID distances. This realizes
one mask word per source ID, covering all of

* 31 and 32 rows for the filter floor.
* 257 and 512 for partial and complete frames.
* 768 and 769 for the old flush boundary.
* 1,024 and 1,025 for the admission limit and the rolling fallback.

Use independent first-prefix, full-prefix, three-way and empty three-way
restrictions. Cache budgets are 11 and 64 MiB. Every combination has
a role-sized and single-batch control. Each of 128 fresh debug processes
uses the same snapshot and four sequential calls. Keep the first
count for initialization, another count, a streaming callback and a
deliberate vector collector. Keep every failed or refused attempt.
The expected IDs are resolved independently before the calls and the
callback checks their exact order. No SPARQL consumer, process timing
or speed comparison enters this diagnostic.

The isolated Rust probe wraps the system allocator solely for its process,
with counters for successful requested bytes and simultaneous outstanding
layout sizes. It updates the latter after successful reallocation,
using only the new layout in place of the old one. It cannot observe
allocator rounding, internal realloc overlap, foreign allocation, the
stack or physical residency. Results describe requests reaching the
allocator in this build. Rust may optimize out allocation altogether,
as explained by the [GlobalAlloc contract](https://doc.rust-lang.org/std/alloc/trait.GlobalAlloc.html#safety).
No safety property depends on observing an allocation.

Record live high water relative to the pre-call total, gross successful
layout requests, the maximum live increase inside a callback, the ending
balance before and after dropping the output and exact vector capacity in
bytes. Report count, stream and collect separately. Compare memory deltas
only for pairs with the same admission outcome and retain cases where
the reader starts performing more work after a prior refusal.
