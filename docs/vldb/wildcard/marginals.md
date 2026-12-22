# Which first-edge projections matter for dependent OPTIONALs?

A subject scan can compute several logical projections together.
To isolate the value of higher-order information, hold the graph,
all assignments and all continuation predicate totals fixed. Reprice
the same [registered packet](README.md) four ways, allowing more
projection sizes at each step. This is an information comparison.
The physical scan remains the same.

## Before and after

```mermaid
flowchart LR
  subgraph Before
    A[First edges all optional] --> B[Base size]
  end
  subgraph After
    B --> C[Empty continuation totals]
    C --> D[Add a singleton promotion per branch]
    D --> E[Minimize over compatible missing counts]
    E --> F[Compare with the complete projection table]
    F --> G[Check row, JSON and buffer floors]
  end
```

## Exact information from the singleton projections

Start with the two-edge case. Let `B = F[∅]` be the base size
after discarding all continuations. For branch i the projection
promoting only its first edge has size `F[{i}]`. Their difference
`aᵢ = B − F[{i}]` is the number of base occurrences **missing**
first edge i. Each such occurrence incurs a continuation factor
`Uᵢ ≥ 1`, the total number of edges of the continuation predicate
in the graph with a minimum of one. Present first edges incur at
least one choice. These are mandatory multiplicities of independent
branches, including duplicates from earlier joins.

Regard each of the B occurrences as a set of missing branch indices.
The price of set A is the product of the U values indexed by A.
Only the column sums of incidence are known. Find the least
total price over all integer arrangements with these column sums.
If B is zero the answer is zero. Pad to three columns by adding
zero missing counts with unit prices.

Write `S = a₁+a₂+a₃`. There is an optimum whose set sizes differ
by at most one. If an occurrence with two misses meets an empty
one, splitting them cannot cost more because
`UV + 1 − U − V = (U−1)(V−1) ≥ 0`. The same reasoning holds
for three misses meeting none, by grouping two factors together.
If three misses meet one, the singleton belongs to the triple.
Remove their common factor and use the two-miss inequality.
Each exchange preserves column sums and reduces the sum of squared
set sizes. These are all unbalanced pairs on at most three indices.

- If `S ≤ B`, assign the misses to disjoint occurrences.
- If `S ≥ 2B`, exactly `S−2B` occurrences miss all three.
  For each index k the other two indices occur as a pair
  `B−aₖ` times.
- Otherwise `E = S−B` occurrences miss a pair. Let `pᵢⱼ`
  count occurrences missing i and j, with k the remaining index.
  Exactly `aₖ−E+pᵢⱼ` occurrences miss just k. Thus each pair
  needs `pᵢⱼ ≥ max(0,E−aₖ)`. Together with the sum E these are
  all constraints. A balanced arrangement exists by the exchanges.
  Its total price is `B + Σ aᵢ(Uᵢ−1) + Σ pᵢⱼ(Uᵢ−1)(Uⱼ−1)`.
  Satisfy the three minima, then assign the residual to a pair
  with minimum coefficient. All quantities stay integral.

The [implementation](marginals.py) checks every constructed set
count and all three marginals, even for padded columns. The
[exhaustive oracle](test_marginals.py) checks 11,907 combinations
of table size, marginals and penalties against every feasible multiset
for zero through five base occurrences and prices from 1, 2 and 5.

This guarantee is sharp when the only information is B, all
singletons and the continuation totals for two-edge branches with
fresh predicates. Give each occurrence a distinct root and one
mandatory triple. Add one first edge on each present branch.
Put each continuation's triples on keys never reached by those
first edges. This realizes the chosen missing sets at their exact
prices. Coincident predicates or extra graph statistics can impose
constraints beyond this model.

Conversely higher-order projections can matter without bound.
With two branches let `B=2`, both missing counts one and both
prices U. Two separate misses cost `2U`. One double miss and
one occurrence without a miss cost `U²+1`. Both graphs agree on
the singleton data. The promotion of both first edges distinguishes
them. The ratio of these floors grows without bound.

## Scope on the registered data

Use the same three-edge convention as the original [interval](model.py).
If a second predicate is globally empty its third step starts
unbound on every occurrence. Multiply that global contribution
into every stage after the base, and put a unit missing penalty
on this branch. Otherwise keep its second predicate total as the
missing penalty. A nonempty second step can never lose rows at a
later OPTIONAL. The construction for sharpness concerns two-edge
branches only. Compare the floors with all 73 controlled originals.
There are 76 branches, so the base and singleton stage requires
149 of 154 first-edge projections. The continuation stages all
use the same 24 global totals. No physical I/O gain follows from
omitting five logical projections in a replay. The six additional
control queries stay in the original scan.
