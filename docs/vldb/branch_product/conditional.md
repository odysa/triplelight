# Check corresponding OPTIONAL weights across two answers

Two individually consistent counts can conceal a disagreement about
which first links were present. We fix this supplementary diagnostic
before observing the multibranch worker and the [independent
continuation scan](independent.md). It reads their saved replies
separately. No graph access or change to either registration is needed.

## Before and after

```mermaid
flowchart LR
  subgraph Before
    A[Shorter masks] --> B[Scalar X]
    C[Longer masks] --> D[Scalar Y]
    B --> E[Joint polygon]
    D --> E
  end
  subgraph After
    F[Shorter corrected weights] --> G[Bound Y before inspecting longer weights]
    H[Earlier projected masks] --> G
    G --> I[Test each new missing and present pair]
    J[Longer corrected weights] --> I
    I --> K[Retain failures and uncovered pairs]
  end
```

## A failure invisible to scalar checks

Use the two original branches and one added branch from the
[paired setting](pair-envelope.md). The projections in increasing
mask order are `(0,1,1,0)` and `(0,1,1,0,0,0,0,0)`. All new links
are missing. There are five triples for the common continuation.
With corrected shorter vector `(0,1,5,0)`, the two counts must be
30 and 150. Now swap the 1 and 5 in the unchanged part of the
longer vector. The scalar counts and every single-query range
remain correct. However the new link is absent on every projected
mapping. Its omission preserves the original weight within each
mask. The swap violates two constraints below.

## Conditional bounds

Use the notation and hypotheses of the [paired
analysis](pair-envelope.md). Fix a shorter mask with s set bits.
The earlier scan gives projected masses A, B and D for the old
mask and its missing and present extensions. Then H = A − B old
occurrences have the new link, with E = D − H new neighbors beyond
one each. Each old occurrence weighs between 1 and U = M^s. Here
M = T − h + 1, with h distinct owners of the T continuation
triples. Use h = 1 when T is positive and unobserved support can
be as small as one. Use h = 0 for T = 0. Set m = max(1,T).

Let C be the observed corrected coefficient on that shorter mask.
Its old occurrences with a new link retain total old weight R, so

```text
max(H, C − BU) ≤ R ≤ min(HU, C − B).
```

The missing extension must have corrected coefficient C − R.
For H positive, the present extension has corrected coefficient L
satisfying

```text
R  + E max(1, R − (H−1)U) ≤ L
L ≤ MR + E min(U, R − (H−1)).
```

Each active occurrence of old weight z with 1+a new neighbors
contributes between z(1+a) and z(M+a). Its distinct children
together receive at most T−h extra continuation choices. The
smallest possible z at fixed R is max(1, R−(H−1)U). The largest
is min(U, R−(H−1)). Concentrating all E extra neighbors on the
lightest or heaviest occurrence attains the respective bound
in the relaxation that allows independent integer weights and
independent continuation gains. With H = 0 require R = L = E = 0.

The complete contribution to Y from this mask, before its old
missing-branch multiplier, is m(C−R)+L. Its lower and upper
bounds are piecewise linear in R. Evaluate the interval endpoints
and the clipped breakpoints 1+(H−1)U and U+H−1. Multiply each
result by m^(k−s), where k is the old number of branches, then
sum over masks. This takes constant work per mask, counting
arbitrary-precision arithmetic as one operation. The shorter
weights and earlier projections alone determine the interval.
The subsequent mask checks use the longer weights as well.

These tests give necessary conditions for a single RDF graph.
They can admit impossible weights. With four continuation edges
on exactly one owner, three occurrences having one original
link each could weigh 1 or 4 individually. The interval permits
total weight 4 even though every possible sum is divisible by 3.
The [exhaustive test](test_conditional.py) checks 378 small
parameter combinations against all assignments in the relaxation.

## Reproduction

Use the [original native](protocol.md) and [independent](independent.md)
archives. Supply their separate report files. Recheck each original
receipt byte for byte. The independent branch requires all four
calibration cases. A missing scalar leaves the polygon check open.
A missing trace, contradictory projected shape or unsuccessful
attempt never supplies inferred coefficients. Preserve the earlier
status and every mismatch even if the other source is successful.
Do not count a successful internal check as a new exact answer.

```sh
P=docs.vldb.branch_product
python3 -B -m unittest "$P.test_conditional" "$P.test_joint_check"
python3 -B -m "$P.joint_check" "$CHECKOUT" "$MARGINALS" "$NATIVE" "$WORKER_REPORT" \
  "$OUT/native-pair.json" --schedule "$SCHEDULE"
python3 -B -m "$P.joint_check" "$CHECKOUT" "$MARGINALS" "$STAGES" "$SCAN_REPORT" \
  "$OUT/independent-pair.json"
```
