# Joint limits for two queries that differ by one OPTIONAL branch

Two [registered queries](protocol.md) share a mandatory root, a
mandatory fresh leaf and the same private OPTIONAL leaves. The longer
query adds one more two-edge branch. All continuations use the same
forward predicate. The [syntax check](pair_envelope.py) requires
distinct first predicates and a different predicate for every base
spoke. Each leaf variable is private. Terms may coincide.

## Before and after

```mermaid
flowchart LR
  subgraph Before
    A[Projected shorter masks] --> B[Shorter count interval]
    C[Projected longer masks] --> D[Longer count interval]
    B --> E[Independent ratio limits]
    D --> E
  end
  subgraph After
    A --> F[Split each shorter cell by third-branch presence]
    C --> F
    F --> G[Concentrate excess first degree]
    G --> H[Joint convex hull of the two counts]
    H --> I[Exact ratio limits under the observed summaries]
  end
```

The following argument works for any k initial branches. Let X and
Y count all final mappings in the shorter and longer queries. Let T
be the number of continuation triples in the same active RDF graph
and h the number of their distinct subjects. For T > 0 assume
1 ≤ h ≤ T. For T = 0 use h = 0. Set

```text
m = max(1,T)        α = T − h        M = α + 1
```

The [projected masks](coefficients.md) count joint occurrences
before any continuation. Fix a k-bit mask S with s present branches.
Let A be its shorter projected mass. Let B and D be the corresponding
longer projected masses when the new link is missing and present,
respectively. Since missing links preserve a mapping once, H = A − B
counts shorter projected occurrences with at least one new link.
E = D − H is the total of their excess new degrees beyond one.
Consequently H and E must be nonnegative, and H = 0 implies D = 0.

## Sharp linear bounds

For any two real numbers c and d define

```text
f(t) = max(c + d t, M^s (c + d t))
L    = 1 + α if d ≥ 0, otherwise 1
```

The sharp upper bound on cX + dY is the sum over masks of

```text
m^(k−s) [B f(m) + (H−1) f(L) + f(L+E)].
```

When H is zero omit **both** terms involving L. To see why,
expand each projected occurrence of the shorter query separately.
Its missing original links multiply both answers by m^(k−s).
Its active original links give a common correction z in [1,M^s].
An individual child has at most M matches because the other h−1
subjects must each own an edge. Empty postings preserve one mapping.

For a missing new link the longer continuation is global and
contributes m extra choices. For a new link of degree 1+a, its
children are distinct terms. Collectively they can receive at most
α extra choices above one each. This gives the interval
[1+a,1+a+α]. Multiplying by z and choosing the appropriate extreme
for d gives f(L+a). The function f is convex. For nonnegative a
summing to E over H occurrences the sum is maximized by putting E
on one occurrence. For E > 0 the chord joining f(L) and f(L+E)
already gives this bound. Equal zero offsets cover E = 0.

These choices are simultaneously realizable in the stated information
model. Use one fresh mandatory root per projected occurrence. Give
each one mandatory edge and no private OPTIONAL edges. For every
active original branch use exactly one child. Give one continuation
subject M edges and the other h−1 subjects one each. Any active
original child can be this distinguished subject or an unrelated
term. Reuse the distinguished subject in every original branch to
realize z = M^s. Otherwise use unrelated terms to realize z = 1.

Give one active new neighborhood 1+E children and all other active
new neighborhoods one child. Include the distinguished subject
exactly when the upper continuation is desired. Fill the remaining
positions with fresh terms. This satisfies RDF set semantics since
different branches have different first predicates. If α = 0 all
children work, including when T = 0. This construction fixes only
the two projected vectors and T,h. A graph with other prescribed
degree statistics or tied predicates may permit a smaller region.

The [integer algorithm](frontier.py) forms a Minkowski sum of the
extreme pairs just constructed and retains the convex hull. It
attains the linear bound in every direction, hence its hull is
exact. For any positive denominator X the extrema of Y/X occur at
vertices. Hull membership is a necessary check. Some interior
lattice points are unattainable. If h is unobserved, the smallest
admissible h gives the sharp outer hull because its correction
intervals include every other one.

## Earlier subject measurements

The [result](../../../bench/results/wd-chain-product/envelope.json)
uses only the earlier authenticated subject scan, before the
multibranch worker run. It uses the smallest admissible h and no
information from native degree probes. Both older lower bounds
are unchanged. The longer upper bound falls from
12,182,337,105,830,594,867,986,432 to
9,932,861,292,709,367,338,416,896. The original 82–84 bit
counterexample remains. The joint polygon has 11 vertices.
Approximate ratio limits follow. The artifact preserves exact
fractions.

| Evidence | Least Y/X | Greatest Y/X |
|---|---:|---:|
| Original separate intervals | 2,537,943.27 | 35,490,604.37 |
| Marginals of the tightened hull used separately | 2,537,943.27 | 28,937,243.11 |
| Joint hull | 5,365,747.48 | 8,657,168.76 |

These are logical cardinality constraints. They certify neither
an exact length nor delivery of either SELECT bag. The numerical
replay saw retrospective subject summaries and was designed after
the original syntax screen. It uses no query labels for routing
and reveals no predicate identifiers.

## Replay

The tests enumerate 2,310 profiles of one mask with nonnegative
integer degree allocations. They also evaluate both SPARQL bags
explicitly on 1,024 generated graphs with duplicate root
occurrences and shared continuation subjects.

```sh
python3 -B -m unittest docs.vldb.branch_product.test_frontier docs.vldb.branch_product.test_pair_envelope
python3 -B -m docs.vldb.branch_product.pair_envelope "$CHECKOUT" "$SUBJECT_CAPTURE" "$OUT/envelope.json"
cmp "$OUT/envelope.json" bench/results/wd-chain-product/envelope.json
```
