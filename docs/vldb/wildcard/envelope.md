# Sharp bounds for three consecutive OPTIONAL edges

The [original projection](README.md#recovering-missing-parent-mass) records
one multiplicity for every pattern of missing and present first edges,
plus one total per continuation predicate. These numbers already
determine the best possible lower and upper bounds for a broader class
of chains. In particular, one bound child cannot use every triple of
two later predicates independently. The intermediate terms it reaches
are distinct.

## Before and after

```mermaid
flowchart LR
  subgraph Before
    T[Continuation totals] --> P[Multiply all maxima]
    M[Sum of all masses] --> P
    P --> B[Product upper bound]
  end
  subgraph After
    T --> V[Two feasible pairs per branch]
    C[Mass for each set of present edges] --> D[Combine one branch at a time]
    V --> D
    D --> A[Maximum over consistent choices]
  end
```

This is a retrospective calculation from an existing scan. It changes
neither the [registered intervals](../../../bench/results/wd-wildcard/report.json)
nor the original outcomes.

## One branch

Use three separate left joins on the same duplicate-free RDF graph.

```sparql
OPTIONAL { ?x :p ?y }
OPTIONAL { ?y :q ?z }
OPTIONAL { ?z :r ?w }
```

The root is bound. All child variables are fresh when introduced.
An edge on either continuation may be reversed. Regard a pair as
ordered from parent to child in the given direction. Use the
[SPARQL left join](https://www.w3.org/TR/sparql11-query/#defn_algLeftJoin)
and [basic graph pattern](https://www.w3.org/TR/sparql11-query/#BasicGraphPatterns)
semantics without filters or nested groups. We count solutions before
any duplicate elimination.

Let `a` and `b` count occurrences with the first child absent and
present, respectively, after the first edge. Let `m` and `n` count
the distinct RDF triples of the fixed predicates `q` and `r`.
Write `N = max(1,n)` and `u(z) = max(1,degree_r(z))`.

* If `m = 0`, every occurrence leaves `?z` unbound and has exactly
  `N` continuations. The answer is `(a+b)N`.
* If `m > 0`, an absent first child gives
  `G = ∑ over (y,z) in q of u(z)` continuations. A present child `y`
  gives `E(y) = ∑ over z in q(y) of u(z)` if that set is nonempty.
  It gives **N** otherwise, since the last group sees an unbound
  `?z` and can bind every `r` edge.

For `m > 0`, the contribution is at least `am+b`. The sharp upper is

```text
max( (am+b)N, (a+b)(m+N−1) ).
```

To prove it, let `E` be the largest possible value of `E(y)` on this
graph, including the fallback `N`. If a maximizing child has `k > 0`
neighbors, all `k` targets are distinct. Over those targets the sum of
`u(z)−1` is at most `N−1`. Indeed, either all degrees are zero or their
sum is at most `n` and at least one unit is removed. Each of the other
`m−k` edges contributes at most `N` globally. Therefore

```text
E ≤ k+N−1
G ≤ E+(m−k)N ≤ k+N−1+(m−k)N.
```

When only the fallback maximizes `E`, the same inequalities hold with
`k = 1` by `G ≤ mN`. The right sides are affine in `k` from one to
`m`. The pair `(G,E)` is thus bounded coordinatewise by a point on
the segment with endpoints `(mN,N)` and `(m+N−1,m+N−1)`. These
endpoints agree for `m = 1`. Any nonnegative linear combination is
maximized at one endpoint, proving the upper bound.

For example, with one present occurrence, no absent occurrence and
`m = n = 2^40`, the old upper was `2^80` and the new one is
`2^41−1`. With only one absent occurrence the old upper is sharp.

## Consistent choices across branches

For `t` private branches use the [recovered masses](README.md#recovering-missing-parent-mass)
`c[K]`. Each counts the mandatory matches and all first-edge choices
with precisely the branches in `K` present, including independent
private-spoke multiplicities. In each pair below the first coordinate
is for absence, the second for presence.

| Continuations | Lower pair | Upper choice 0 | Upper choice 1 |
|---|---:|---:|---:|
| Only q with U = max(1,m) | (U,1) | (U,U) | (U,U) |
| q and r with m = 0 | (N,N) | (N,N) | (N,N) |
| q and r with m > 0 | (m,1) | (mN,N) | (m+N−1,m+N−1) |

For branch pairs `v_i` the objective is

```text
∑ over K of c[K] ∏ over i of v_i[1 if i in K else 0].
```

A bound parent contributes at most its branch's maximum over all keys.
Private variables permit multiplying these upper bounds per occurrence
even for interleaved chains. The objective increases weakly with each
coordinate and is linear in any single pair with the others fixed.
Replace one segment point after another by an endpoint without
decreasing it. This gives an upper bound that uses one choice per
branch across **all** masks. The lower pairs give a lower bound directly.

The consistency matters. For two branches each with `m = n = 3` and
`c = [0,1,1,0]`, maximizing each contribution separately gives 90.
The actual maximum is 60. The four consistent choices give 54, 60,
60 and 50.

The [implementation](envelope.py) replaces one presence bit at a time
by a choice bit. For every pair of coefficients differing in that bit,
take the two dot products with the upper choices. Previously replaced
bits stay fixed. After all steps, the largest entry is the upper bound.
For the lower bound fold each pair into one entry. Both use
`O(t 2^t)` integer operations and `O(2^t)` integers including the input.
The running time of arbitrary-precision arithmetic also depends on
operand lengths.

## When the bounds are attainable

Assume only the masses and continuation totals are given. Allow fresh,
distinct predicates, unrestricted first-edge degrees and enough fresh
IRIs. For each mask with positive mass create one root with `c[K]`
mandatory witnesses and one first edge to a common branch key `y₀`
for each present branch. There are no private spokes. This realizes
all the required masses and hence the same projection answers.

For each three-edge branch with `m > 0`, create `n` distinct final
edges at a single `z₀` for either upper choice.

* For choice 0, create `m` edges from distinct keys including `y₀`
  to `z₀`. This gives `G = mN` and `E(y₀) = N`.
* For choice 1, create `m` edges from `y₀` to distinct targets
  including `z₀`. This gives `G = E(y₀) = m+N−1`.
* For the lower pair use distinct keys including `y₀`, each with
  one edge to a different target. Put all final edges elsewhere.

For `m = 0` no middle edges are needed. If only the middle predicate
is present in the query, assign its edges to distinct keys for the
lower bound and all to `y₀` for the upper. Reverse triples as needed
to implement the prescribed orientations. All these constructions
combine independently. Repeated predicate names or fixed degree
statistics can exclude some constructions. The inequalities continue
to apply to the original fragment, including reused predicates.

## Retrospective check

The [aggregate](../../../bench/results/wd-wildcard/envelope.json)
covers the same 73 assignments. The four with three edges all tighten.
The other 69 tie. Two exact intervals remain exact. No interval becomes
newly exact, falls below the unsigned 64-bit boundary or newly certifies
at most 100,000 rows. No execution success or typed result follows from
this calculation.

| Prior upper bits | New upper bits | Prior divided by new, rounded down |
|---:|---:|---:|
| 52 | 51 | 2.151 |
| 57 | 56 | 2.151 |
| 61 | 57 | 22.590 |
| 61 | 60 | 1.952 |

Use the private query checkout and original private capture from the
[replay](README.md#replay). The checker verifies the original transcript,
the resulting scalar vector and all prior intervals before processing
the cases in their registered order. No graph access is required.

```sh
python3 -B -m unittest docs.vldb.wildcard.test_envelope
python3 -B -m docs.vldb.wildcard.envelope "$CHECKOUT" "$OUT/private" "$OUT/envelope.json"
cmp "$OUT/envelope.json" bench/results/wd-wildcard/envelope.json
```

The tests exhaust all 4,096 triples of binary relations on two terms
for each of four continuation orientations. They also check predicate
reuse, both endpoints of 84 generated nonuniform examples, a six-branch
direct enumeration, zero totals and large integers.
