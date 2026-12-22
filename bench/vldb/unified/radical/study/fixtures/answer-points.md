# Fixed traces can carry answers

The [dominance argument](../../results/staircase/window-points.md)
requires a static, known trace. This separate implementation tests
two stronger alternatives to physical reorientation.

```text
Before    inverse requests → paths → prices → cut → instructions
                                                   ↓
                                     rewrite → queries → restore

Answers   inverse requests → paths → bindings → ordered u32 answers
                     forward-only slots ↗                   ↓
                                           original trace verification

Cache     original trace → ordinary reader → first answers → repeats
```

[Answers](../../incidence/cycle/orientation/placement/window/answers.rs)
stores the neighbor itself in each u32 binding while discovering the
incoming groups. It records the extra row write for each distinct
forward role outside those groups. It emits a u32 array in original
request order, then validates from that array on every execution.
For the singleton permutation the only possible output is zero.
The ordinary input and output checks still run. Expected targets
cannot guide any lookup.

Cache answers the first execution using ordinary packed lookups and
stores the returned slots only if there are further executions.
Then it serves the same positions from that array. It never consults
the group markers outside ordinary inverse decoding. Cache avoids all
planning. Both controls have zero movement or restoration cost beyond
the common final verification against the file.

Use the [previous worker interface](window-points.md) with mode names
`answers` and `cache`, respectively order codes 8 and 9. Both count
u32 replay array traffic under `memo`. Answers charges array creation
in `planner_vectors`, while Cache charges its initial stores in `memo`.
Add packed reads, memo traffic, planner bytes and any movement on
each tested arm. Exclude only the same original trace traffic and
common image validation. In addition to the 12Q-byte input vector
the reservation for Answers is 4Q + H(U) + 16U when N > 1, where
U = min(N,Q) and H has the [previous definition](window-points.md).
Cache reserves 4Q exactly when R > 1. Opening, fixed overhead and
capacity accounting use the previous rules.

The comparison is specific to finite permutation lookups with a
materialized, unchanging trace and immutable answers. It does not
provide a service for arbitrary subsequent requests, changing images
or general queries that can branch after a result. A negative outcome
for physical flips here establishes the importance of granting an
immutable competitor the same foreknowledge.
