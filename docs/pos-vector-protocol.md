# Vectored POS output study

## Motivation

[The shared page pool](pos-pool-protocol.md) reduces positional write
requests at the expense of gathering the output. Each retiring span
must pay for its in-place permutation, even when almost all of its
pages already belong to long consecutive subranges. The operating
system can write disjoint memory ranges to one consecutive file range.

The candidate uses these existing operations. No new on-disk format,
reader, capacity or change in the admission decision is involved.
The same development controls motivated the design. This is a
mechanism study and cannot establish a workload-level speedup.

## Frozen comparison

Use revision `0e133bcf391f165958ee90e0fb6301ec2190df79` with the
`pos-vectored` feature on all arms. Revisit the six physical snapshots
under the four previous pricing choices in [the pool
comparison](pos-pool-protocol.md). Each case has five arms in order.

1. `auto` uses the original equal-slot selector.
2. `pool` gathers spans using page exchanges.
3. `pages` submits one view per page with unchanged free-list order.
4. `adjacent` merges neighboring views that are physically consecutive.
5. `preserve` also returns each span's pages to the free list in
   departure order, keeping contiguous intervals together.

Each vector submission includes at most 64 views. The same 256 KiB
output budget must include the view array. Retain the 496-page
arena and 96 active prefixes. For an uninterrupted full write of
a span with m pages and g views after optional merging,

```text
1 ≤ ceil(g/64) ≤ ceil(m/64) ≤ 8.
```

The payload and directory span belong to the same run. Their total
page count cannot exceed 496. Therefore each buffered run costs at
most nine submissions. For J buffered runs with A total page grants,
at most 2J + floor((A−2J)/64) are needed. Direct, header and footer
writes are charged separately. Short writes, interruptions and a
scalar fallback can increase requests beyond this idealized bound.
Preserving the return order has no pointwise guarantee on the view
count when later consumers have different span boundaries.

## Measurement and validation

Require byte-for-byte identity against all earlier file digests,
including absence of output for vetoed plans. Compare an independent
event replay for every accepted case. Record the number of runs,
pressure, page grants, occupied intervals, logical copy volume,
segments before submission, total application write requests,
partial writes and fallback requests, memory footprint and all
failures. Separate the logical paired requests from the count of
submitted vectors. Include the header and footer in totals.

Preserve the raw capture with resource and time counters. This is a
shared Darwin ARM64 host, with one run per arm, no cache control and
no speed inference. Test partial-page completion followed by retry
or scalar fallback outside the measurement. The default writer,
automatic selector and Cargo feature set remain unchanged.
