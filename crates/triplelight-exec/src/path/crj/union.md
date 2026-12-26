# Composing negative certificates in input order

Use fresh workers with `TL_CRJ=union-forward` or `union-reverse`.
Compare with `partial-forward` or `partial-reverse` on the same ordered
bag, then with the matching plain direction. Admission remains restricted
to two distinct fully bound endpoint columns and a common opposing
endpoint for one immutable graph, predicate and orientation. Streaming,
strip-only and mixed-goal plans cannot consume this evidence.

The first eligible negative must exhaust every posting. After that,
skip a queued vertex only before reading its posting, and only on a hit
in the published set. On any complete negative between distinct endpoints,
merge its origin and discovered vertices, even if the last step was a
skip. Every outgoing edge from a newly added vertex was paid. Every
skipped vertex already belonged to a closed set excluding the goal.
Induction therefore gives a closed union excluding the goal. No prefix,
positive, missing predicate, zero-length check or failed return to the
goal publishes. Duplicate demand rows retain their own positions.

The one extra table is local to the batch. Each vertex retains its first
publishing origin. Hash lookup takes expected constant work per posting
boundary. Each newly certified search walks its own discovery chain once.
No member list for an earlier publisher is copied or rescanned. The
table charges record and hash capacities through Space, including old
and new buffers during growth. Allocation refusal aborts speculation
before row replay. Cancellation also unwinds the batch.

In a successful aggregate report, `certificate_roots` counts strict
enlargements. `composed_roots` counts the enlargements that used skips.
`redundant_roots` counts already covered origins. `union_vertices` and
`union_bytes` describe the last completed table, with capacities in
bytes. `peak_bytes` measures overall reservation high water. Compare
`events = edges + list_ends` with an oracle replay in the same root and
neighbor order. Offline subset optimization may reorder publishers
ahead of positive demands, so its optimum is a lower bound for the
corresponding publication allowance.

Private traces are v4. The skip tuple retains the v3 order
`[round,s,t,node,owner,pending]`. The owner must be the earliest
publisher covering the vertex. Reconstruct ownership by merging the
origin and visited vertices only after each eligible negative decision,
including a seal. Never overwrite earlier owners. Continue to verify
v3 with the single-owner rule. Aggregate logs contain no graph IDs.

Focused tests live under `path::crj::tests::union`. The cyclic example
from the publisher oracle predicts 25 plain, 15 single-publisher and
14 composed deliveries in the supplied order. This is a work-count
prediction, with no timing claim.
