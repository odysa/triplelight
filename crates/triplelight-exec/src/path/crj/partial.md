# Partial negative closure reuse

Set `TL_CRJ=partial-forward` or `TL_CRJ=partial-reverse` before starting
the worker. Compare with `forward` or `reverse` in a fresh worker on
the same input. These experimental modes never participate in `auto`.

The path filter must receive a materialized bag with two distinct,
fully bound endpoint columns and one atomic `+` or `*` link, possibly
inverted. Forward requires one common target. Reverse requires one
common source. A differing goal declines the batch with `mixed_goal`
before any probe. A syntactically fixed endpoint still uses the existing
fixed-endpoint path, whose Membership search can memoize closed DFS
components. Streaming producers cannot establish the row precondition.

## Proof and scope

The first negative search between **different** endpoints must pay
through every list end. Its origin together with all its discovered
vertices forms a closed set excluding the goal. A later search may skip
any queued member while continuing all other branches. For example, a
second origin may reach both a certified hub and a private branch that
reaches the goal. A positive discovery wins immediately, even after
other postings were skipped.

This proof becomes available only at complete origin exhaustion. An
earlier hub-only proof would require evidence about the hub's descendants
while the first origin still has work pending. Neither a partially paid
prefix nor a pruned search publishes such evidence here. A failed
positive-length return to the origin excludes a cycle but cannot rule
out a zero-length continuation into the goal, so it cannot seed the set.

The certificate is a stable ordinal in the existing charged directory.
It belongs to one active graph, immutable snapshot, predicate, orientation
and goal. The batch cannot expose pruned cursors as complete reachability
sets. Original row order and duplicates survive acceptance-mask replay.
Failure before replay abandons the speculative result. No second visited
index or copy of the closed set is built.

## Diagnostics

`TL_CRJ_LOG` retains the directional control's paid event counters and
adds five aggregate counts for these modes.

| Field | Count |
| --- | --- |
| `certificate_roots` | Fully paid roots selected as evidence, at most one |
| `skipped_vertices` | Queue entries consumed without an edge or end delivery |
| `pending_skips` | Skips leaving at least one other posting to consider |
| `positive_after_skip` | Distinct demands won after a skip |
| `sealed` | Distinct demands rejected using one or more skips |

The optional **private** `TL_CRJ_TRACE` stream uses version 3. The
`skips` array contains `[round,s,t,node,certificate_root,pending]` in
queue order, after that many paid events. The final item is 0 or 1.
Skips create no synthetic end, round or root-local work increment.
A negative demand that used a skip has decision `seal`, including when
its last private posting had a paid end. The trace may be omitted at
the existing event or demand limits or after 65,536 skips. Its skip
buffer reserves growth against the same query budget. Keep the raw
trace private because it contains term IDs.

Run `cargo test -p triplelight-exec --lib path::crj::tests::partial`
for the paired controls, graph and direction checks, duplicate bags,
identity and cycle cases, cancellation and tight memory boundaries.
