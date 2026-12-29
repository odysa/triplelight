# Positive return under a fixed memory budget

## Which answers survive projection

Consider one unbound repeated endpoint, one all-unbound input row and a positive repetition of a compiled alternative of forward predicates in the current graph. The outer path may be reversed, since swapping equal endpoints preserves the diagonal. Inner inverse arms, sequences and unsupported bindings stay on their ordinary routes. The experiment checks identity paths separately. Zero steps would invalidate the argument below.

Let E be the union of the selected edges and D the intersection of its subject and object supports. Every vertex on a positive closed walk has an incoming and outgoing edge on the walk, so the entire walk lies in D. Conversely every walk in the induced graph E[D] uses original edges. A vertex therefore qualifies exactly when it belongs to a nontrivial strongly connected component or has a self-loop. A singleton without a loop contributes nothing. Repeating an arm or having multiple witnesses cannot add a second binding for the same endpoint.

Sorted per-predicate scans expose the next subject and object in each support. Seeking the smaller side to the larger skips only impossible matches. Advancing after equality yields each candidate once. Outgoing neighbor probes intersect the union with this sorted domain on demand. The iterative lowlink search finalizes whole components. The successor index skips already discovered ranks only when a frame's lowlink is zero and its root rank has been tested or passed. Such edges cannot lower that value. An unresolved nonroot already reaching stack position zero is cyclic, and a singleton root still receives its self-loop test. The compact variant omits this shortcut.

For each surviving ID the first arm with **any** outgoing edge determines its position, including an edge to a sink outside D. Scanning the sorted survivors in arm order and marking emitted IDs reproduces the engine's first-occurrence order. This local order also determines which rows survive a slice. SPARQL does not require different engines to choose the same slice in the absence of ordering. Any failed reservation discards the private stage before fallback on the original input. No positive prefix represents a complete result.

## Which allocations fit

P and C count first and collect second. B and A collect in one pass. B uses the packed search. A uses two-byte ranks through 65,535 candidates and four-byte ranks thereafter. At 65,535, zero-based ranks end at 65,534. The value 65,535 still fits as a one-past cursor or an absent mark in its own field.

For n candidates, I retained ID slots, rank width R and peak charged stack pairs K, the B/A search arrays require

```text
8 I + R (3 n + 4 K) bytes.
```

Each mark carries three ranks. Each pair carries an unresolved rank and a three-rank frame. Every frame has a distinct unresolved rank, although many unresolved ranks can remain after their frames return. Thus growth must follow unresolved occupancy. K includes old plus new capacity during a successful growth charge, even before reallocation succeeds. Exact IDs and full stacks cost 36n for P and B, 28n for C and 22n for narrow A. For one-pass collection the separate temporary ID bound is 24n, including overlap. If tightening fails for lack of budget, A can retain narrow slack only when 4I ≤ 7n. This gives at most 28n for that search. Input, private probe bodies, output rows and other live charges still matter. Shared backend data, allocator overhead and process RSS are outside the formula.

## Witnesses and limits

Each [boundary graph](evidence/independent/README.md) has four variants with one answer, the final isolated self-loop. Rewiring one acyclic edge raises n from 65,535 to 65,536 while preserving selected edge count. At 1 MiB, even 20n bytes for wide IDs and marks alone would exceed the allowance. The scan reports a prefix of 65,536 with `domain_complete=0`. The external graph oracle establishes the exact count. At 2 MiB both widths ran.

For n = 65,535 at 1 MiB, A recorded K = 4 at depth two and K = 384 at depth 256 in `boundary1`. In `guard1` the deeper chain reaches 8,194. Growth beyond 8,192 needs at least 8,192 + 8,193 overlapping pairs. IDs, marks and pairs require at least 14 × 65,535 + 8 × 16,385 = 1,048,570 bytes. Six bytes remain for other charges, too few even for the input. The [trace](pressure.tsv) shows the previous paid peak K = 12,288 and 45,056 edge seeks before decline. The guard also changes selected edge count from 98,431 to 102,400. This is a feasibility witness, without isolating depth as a timing effect.

[Source commitments](evidence/source.sha) identify `path/cycles/mod.rs`, `path/cycles/union.rs` and `path/cycles/union/adaptive.rs` in the experimental executor. This argument relies on ordinary SCC and ordered intersection properties. It establishes no new asymptotic bound on storage seeks or fallback work.
