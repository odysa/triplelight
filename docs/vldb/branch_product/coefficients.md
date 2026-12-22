# Checking individual OPTIONAL branch contributions

The [count protocol](protocol.md) fixes one through three private
two-edge branches. We can check more than the final scalar because
the independent [subject scan](../wildcard/observations.md)
already counted every subset of promoted first edges. It also
measured the global continuations.

## Before and after

```mermaid
flowchart LR
  subgraph Before
    R[Native count] --> I[Compare with independent interval]
  end
  subgraph After
    S[Subject scan] --> M[Invert promoted counts by first-edge mask]
    A[Native projected mass per mask] --> C[Check every projected mass]
    M --> C
    Q[Independent global predicate totals] --> T[Check tail sizes]
    P[Native continuation masses] --> V[Rebuild scalar with integer arithmetic]
    T --> V
    C --> V
    V --> B[Compare typed count]
  end
```

## Coefficient identity

Number the branches by the order of their first links, even when
their continuations finish in a different order. At mandatory root
`x` write `D(x)` for the set of branches with a nonempty first
neighborhood. For `i` in this set let `d_i(x)` be the first degree
and let `h_i(x)` be the sum over its first neighbors of their
second degrees clipped below at one. Let `B(x)` be the number of
mandatory and private choices. For a first-edge mask `S` define

```text
A_S = sum over x with D(x)=S of B(x) product over i in S of d_i(x)
C_S = sum over x with D(x)=S of B(x) product over i in S of h_i(x)
U_i = max(1, number of triples of the continuation predicate i)
```

The promoted count with required mask `R` is the sum of `A_S` over
all supersets of `R`. Each present branch makes at least one
continuation per first edge and at most `U_i` of them. It follows
that

```text
A_S <= C_S <= A_S product over i in S of U_i
cardinality = sum over S of C_S product over i outside S of U_i
```

The polynomial is multilinear in formal branch variables. Two
branches sharing a continuation predicate substitute the same
value in different variables. A missing first branch contributes
all global continuation choices. No degree of an unrelated
present branch thereby changes.

The independent subject scan certifies each `A_S` and `U_i`.
The native `C_S` remain internal diagnostics unless checked against
a separate continuation traversal. In particular two different
coefficient vectors may yield the same count. When all continuation
predicates are the same, the scalar depends only on the sums of
coefficients grouped by the number of missing branches. For example,
two masks with exactly one missing branch contribute the same
monomial. Agreement of that scalar alone cannot establish how its
weight was distributed.

## Replay

Run the [decoder](coefficients.py) and [reconciliation](diagnosis.py)
from the registered acquisition. Use the exact subject packet that
produced the published receipt. Check its digest before extracting
the tail counts. A zero coefficient triggers no multiplication by
irrelevant large factors. Keep failed workers and invalid traces
separate from clean scalar responses. Do not turn an interval match
into an exact reference. The [small graph checks](test_coefficients.py)
compare 384 combinations of one to three branches and seven
independently present triples against explicit left joins, including
opposite orientations and interleaved completions.

```sh
python3 -B -m unittest docs.vldb.branch_product.test_coefficients docs.vldb.branch_product.test_diagnosis
python3 -B -m docs.vldb.branch_product.diagnosis "$CHECKOUT" "$OUT/private" "$OUT/schedule.json" \
  "$SUBJECT_CAPTURE" "$OUT/report.json"
```

Every stage commits to its complete ordered response sequence,
including traces and reservation ledgers. A refusal to start
propagates to later assignments. Keep the unredacted archive out
of the public repository.
