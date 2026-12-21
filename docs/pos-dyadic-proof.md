# Aligned placement without reserving the extent

The [protocol](pos-dyadic-protocol.md) fixes a 496-page output
arena. The scheduler already knows each span's length in pages and
the total free count. It cannot predict how often logically adjacent
pages will occupy consecutive addresses. The following policy
separates allocation from the scheduler's eviction decisions.

## Invariants

An allocated page has exactly one owner until its span is written.
The data plane uses the page's own index as its physical address,
with a separate link for the order of pages within each span.
A grant first attempts the immediate physical successor of that
span's current tail. On a miss choose the first page of a wholly
free, aligned interval. Consider widths in decreasing order from
8 through 4 and 2 to 1. `deferred` restricts this search to width 1
only for a new span's first page. Claim just that page.

The occupancy map and link lists start empty. Taking one free bit
and adding one tail preserves disjointness and the total. Retiring a
span submits the pages in link order. Consecutive physical pages can
share one view. Only the final page can be partial, so adjacent ranges
concatenate without a gap or additional bytes. Clear a span's bits
only after [successful output](pos-vector-results.md). The scheduler
knows it has room before any append. Width 1 is always considered,
so two writers using different physical placements need exactly the
same number of pages after every grant or retirement. Induction over
the requests then gives the same pressure cuts, active intervals,
direct writes, logical runs and output bytes.

## Constant bounded state

Number the pages in 31 groups of 16. For one group let f be the
16-bit mask of free pages. Let `a[0] = f`. For levels j from 0 to 2,

```text
a[j+1] = a[j] & (a[j] >> 2^j).
```

The bit at p in `a[j]` indicates that all 2^j pages starting at p
are free. This follows by concatenating equal halves. Mask this
result by the aligned positions `0xffff`, `0x5555`, `0x1111` or
`0x0101` for the four levels. Each possible aligned interval fits
in a single group since the widths divide 16.

One 31-bit summary per level marks the groups with **no** free
interval of that width. A grant probes at most four summary words,
takes the lowest eligible group and then its lowest aligned start.
Updating one occupancy bit changes only its group's four summary
bits. Empty occupancy and summary words are both zero initially.
The state costs 31 × 2 + 4 × 4 = 78 bytes within the scalar gather
histogram's existing allocation. The two modes are fixed at writer
creation and cannot be active simultaneously. The Rust tests
compare all 65,536 possible group masks to explicit range scans,
exercise exhaustion, and cycle through every page as the only free
page. The independent Python model uses ordinary sets of page
numbers and searches all relevant aligned intervals directly.

## Limits of contiguity

Consider one span with v views. A view starts exactly when a grant
is not at the physical successor of the prior page, including the
first grant. Call a grant pressured if every aligned octet has an
occupied page immediately before it. Let h be the number of such
grants to this span. Each unpressured view of `dyadic` starts at
the first page of an aligned octet. There are 62 such starts, and
a span cannot consume a start twice before retiring. Therefore

```text
v ≤ 62 + h                   for dyadic
v ≤ 63 + h                   for deferred.
```

The additional one allows the first grant to use a narrower interval.
With a width of 64 views per vector, h ≤ 2 suffices for a single
uninterrupted submission in the first case, h ≤ 1 in the second.
These are sufficient conditions only. Local fragmentation can
force multiple submissions even with zero pressure **evictions**.

For a counterexample use a 433-frame advancing chain and 16 stalled
prefixes. Each frame has a 512-byte body and a 36-byte directory
entry. Complete the long chain's first frame, one frame of each short
chain, the remaining long frames, then every short chain's final
frame. The long chain and pending prefixes occupy exactly
`433 + ceil(433 × 36 / 512) + 32 = 496` pages before the long
chain retires. The longest `dyadic` span has 93 views vs 32 for
`first` and 9 for `deferred`. The
[physical test](../crates/triplelight-storage/src/disk_index/transpose/stream/schedule/pool/pages/vector/tests.rs)
checks the entire file and verifies 35 vs 34 vector submissions.

The second [offline counterexample](../bench/vldb/packed_study/dyadic_model.py)
uses a 382-frame chain and 29 short chains, each with two initial
frames and a third deferred until after the long chain finishes.
It fills `382 + ceil(382 × 36 / 512) + 3 × 29 = 496` pages.
The longest `deferred` span now has 65 views. The maximum size over
the full 96-way sweep of this second family is 127 views. This
extension was designed after the first family exposed the original
allocator's weakness. Both examples fit in memory and require no retries.
