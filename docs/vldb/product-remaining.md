# Separate check for the three open guarded products

The [first independent comparison](product-confirmation.md)
confirmed 330 of 333 candidate integers. The three remaining
direct and guarded pairs agreed with each other. Their agreement
alone does not establish an exact answer. This follow-up is
targeted after examining those outcomes.

## Before and after

```mermaid
flowchart LR
  subgraph Before
    W[227 wide and 106 guarded products] --> P[330 independent confirmations]
    W --> R[Three agreeing pairs without a reference]
  end
  subgraph After
    L[Original archive] --> S[Replay all 666 attempts]
    S --> O[Reproduce the first comparison byte for byte]
    O --> Q[Identify the six pending attempts]
    D[Separately calibrated HDT sizes] --> V[Reconcile complete integer evidence]
    Q --> V
    V --> N[Supplement with the original denominator]
  end
```

[The registration](../../bench/results/wd-product-reference/remaining.json)
pins the first report, the original native receipt digest, and the
six ordered attempt slots. The two pending shapes with an incoming
edge to a fixed class can be solved by streaming shared-ID supports
against that class. The third shape needs the incoming edge count
over a set of objects selected by a fixed subject. Every disconnected
component contributes a factor. Each independently computed length
must include the full component product.

Keep earlier counts and later evidence separate. Record a missing
or refused reference as unresolved. If two independent methods
disagree, report a conflict and withhold that answer. Compare each
accepted size against the original direct and guarded integers
separately. A result above the original delivery limit is still
a numeric check only. No derived integer supplies a projected
multiset.

```sh
python3 -B -m docs.vldb.product_remaining "$CHECKOUT" "$OUT/remaining.json"
cmp "$OUT/remaining.json" bench/results/wd-product-reference/remaining.json
python3 -B -m unittest docs.vldb.test_product_remaining
```
