# Learning short rows from a compressed merge

The [previous experiment](../embedded-merge-projection-01/) decoded
two entire target streams at reader startup. That helped repeated
queries but required knowing which predicates to project. Can the
reader learn from ranks already requested by a join?

**Partial success.** Over five passes at a fixed combined graph and
projection budget, a 16 MiB sparse cache recovered nine timed attempts
on one known query. Projecting both columns in advance still recovered
ten more. Small budgets and competition between queries exposed two
different limits on sparse replay.

## Mechanism

Only short rows in physical direction qualify. For a given predicate,
a rank window starts recording after observing 4,096 decoded values.
This threshold counts observed values, not distinct values. Below it
the snapshot has a predicate directory but no replay pool unless a
different predicate qualified. The first admission allocates the pool
inside the request. The cache never scans the rest of a column.

For a physical edge e, the directory index is floor(e/32) within its
predicate. The low half of a 64-bit descriptor marks observed offsets.
The upper half points into an append-only array of 32-bit values.
For an observed offset j the array index is

    base + popcount(mask & ((1 << j) - 1)).

Each stored value contains the exact two-bit term tag and 30-bit
payload. Unrepresentable values are skipped. A descriptor is published
only after writing its values, using a release operation paired with
acquire on read. The first writer wins. Losing allocations stay charged
until snapshot teardown. A descriptor never changes, so a missing bit
cannot become a false positive. If any rank is absent the reader
returns to ordinary decoding. Triple membership, row order and output
multiplicity still come from the underlying index and join.

The initial single buffer published a block whenever the scan changed
physical blocks. Center order interleaves physical degree bands. A
return to an already published block could not fill missing bits.
Four buffers separate degrees 1, 2, 3 and 4 through 32. The last group
can still interleave. Incomplete final buffers are discarded. This
is an optional cache and has no completeness guarantee.

## Embedded results

Same local 1,253,567,798-triple graph, eight previously examined
generated queries, four order rotations, persistent readers and
a two-second request deadline. Each binary includes all policies
in its comparison. All use directed routing, short physical rows,
16 MiB tracked query budget and 1,024-row output batches.

First we kept the graph budget at 128 MiB and charged projections
separately. Over three passes, short rows and one replay lane each
completed 84/96, four lanes completed 86/96 and eager completed 94/96.
See [all attempts](panel/report.txt). The single lane remained below
the short-row baseline in throughput.

We then split 128 MiB between graph and projection vectors. The
shared directed table, query allocations, dictionary, stack, allocator
overhead and other process memory are separate. Each reader ran five
passes. Rates include the measured 6.456 seconds of eager construction
across its four readers. Common reader startup is excluded.

| Policy | Graph MiB | Projection allowance MiB | Completed | Completions/s |
| --- | ---: | ---: | ---: | ---: |
| Short rows | 128 | 0 | 140/160 | 2.086 |
| Four lanes, small | 120 | 8 | 140/160 | 2.106 |
| Four lanes | 112 | 16 | 149/160 | 2.420 |
| Manual P27 + P570 | 115 | 13 | 159/160 | 2.613 |

The small replay pool exhausted its 1,521,240 value slots in every
rotation. The larger pool did not rescue a timeout in either of
the first two passes. All nine additional completions came in passes
three through five on the same P570/P27/Q6256/P30 query. This makes
the benefit sensitive to repetition. See [per-pass tails and failures](split/report.txt).
The graph budget also changes in this comparison, so it does not
isolate the effect of replay capacity alone.

## The larger cache can admit the wrong column

In a [mixed trial](actual/report.txt), original WDBench multiple_bgps/168
preceded P570/P27/Q6256/P30. At 16 MiB the first predicate consumed
437,409 directory entries. Its directory alone left too little space
for either P27 or P570, despite free value slots. At 8 MiB the large
predicate could not enter, leaving room for both later directories.

We repeated the pair in both orders, alternating the first reader
and using a 30-second deadline. Both arms split 112 MiB for the
graph and 16 MiB for replay. A new option refuses a predicate
needing more than two thirds of the total directory. This heuristic
was chosen after seeing the failure. It does not bound overall
slowdown or guarantee space for any particular next column.

| First query | Measured query | Unrestricted ms | Capped ms |
| --- | --- | ---: | ---: |
| 168 | P570/P27 | 3459, 3604 | 1513, 1555 |
| 168 | 168 | 1375, 1360 | 1490, 1496 |
| P570/P27 | P570/P27 | 1441, 1507 | 1450, 1489 |
| P570/P27 | 168 | 1460, 1523 | 1461, 1482 |

Each number is the median of the final three repetitions within
one launch. The [complete record](cap/report.txt) includes first
executions. When 168 ran first, capping recovered the later query
at the expense of 168 itself. In reverse order both policies admitted
the same predicates. This small experiment does not measure a full
workload or generalize to independent cache states.

## Scope and checks

The source archive contains opt-in patches only. The fixed four
staging buffers are part of each rank window and charged as such
even on control arms of this experimental binary. All graph and
projection budgets are per reader. There is no eviction, compaction
of lost reservations or transfer across snapshots. OS cache state
was uncontrolled. The two-second trials measure deadlines on repeated
queries, and the 30-second trials measure completed work. They should
not be pooled. No production defaults change.

The final private storage suite passed 556 tests with seven ignored,
including cross-block gaps, competing publications, sparse admission
and the directory limit. Clippy and the structural check passed.
Every completed result matched prior ordered and multiset digests
and the previously independently checked row counts. This is not
independent per-binding validation. See [reproduction](reproduce.md).
