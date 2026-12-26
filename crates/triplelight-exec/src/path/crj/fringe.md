# Bounded negative certificates for a shared goal

Set `TL_CRJ=fringe-forward` or `TL_CRJ=fringe-reverse` in a fresh worker.
Compare against the same orientation of [union](union.md) and the plain
direction in the same row and neighbor order. The explicit controls use
the materialized row filter with two distinct, fully bound endpoint columns,
a common opposite endpoint, and one graph snapshot, predicate and direction.
No streaming producer, strip replay or later search can reuse the cursors.
Each distinct demand has one verdict. Row replay preserves duplicates.

## Reuse rule

Each fresh search checks the table only at the first nine posting starts,
including its origin. Misses and consecutive skips each consume a position.
No operation skips a partly read list. An edge or list end costs one event.
A skip advances the queue for free and leaves other pending branches live.

After a completed negative between different endpoints, attempt to insert
the origin and up to eight distinct non-origin discoveries in FIFO order.
A skipped vertex can occupy a slot. A nonempty path back to the origin
never occupies a second slot. Preserve the first publisher of each vertex
for the entire batch. A positive, a zero-length check, a failed nonempty
return to the goal and a missing predicate publish nothing.

Induct on completed searches. Every previously published vertex excludes
the goal. If a path from this root to the goal exists, its first skipped
vertex would contradict that invariant. Without such a vertex the search
must see the goal before exhaustion. Every discovery is reachable from the
root, so each retained vertex of a completed miss also excludes the goal.
The retained subset may have outgoing edges to omitted vertices. The
argument relies on the fixed goal and makes no closure assumption.

## Bounds and diagnostics

The extra table retains at most nine vertices per eligible negative.
Publication reads a prefix of the existing discovery chain and makes no
adjacency reads. Search state and queue sizes still depend on the graph.
The shared allocator charges the table's records and index, including old
and new buffers during growth. A refusal invalidates the speculation and
leaves input intact. Cancellation uses the existing paid-event, skip and
publication checks.

In an eligible `TL_CRJ_LOG` record, `fringe_k` is 8. `fringe_lookups` counts
posting starts tested, including misses in an empty table. `fringe_candidates`
counts attempted insertions, including repeated vertices. `fringe_vertices`
and `fringe_bytes` describe the last completed publication and its table
capacity. `peak_bytes` covers the operator's charged peak. The existing
`certificate_roots`, `composed_roots`, `redundant_roots`, `skipped_vertices`,
`pending_skips`, `positive_after_skip` and `sealed` retain their union meanings.
Check `events = edges + list_ends`. A fallback may have attempted work
after the last completed publication. Keep its failure reason separate.

Private tiny traces (`TL_CRJ_TRACE`) use v5 with `fringe_k=8` and the v4
tuple `[round,s,t,node,owner,pending]`. A reader must require the matching
strategy, version and bound. Reconstruct owners from completed negative
prefixes in demand order. Check every skip against the earliest owner,
the nine posting positions, the exact paid round and the remaining queue.
Reject a paid posting on a required hit and any skip outside this window.
Readers restricted to v3 or v4 must reject v5. Keep these tapes private.

The focused tests under `path::crj::tests::fringe` include a covered tenth
posting, a nonclosed prefix on a cycle, consecutive skips, a surviving
positive branch, both directions, budget refusal and interruption.
