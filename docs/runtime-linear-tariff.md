# What a segmented frontier can charge to one arrival

This note analyzes the [optional component frontier](runtime-linear-plan.md).
Incremental bucket splitting is classical. The starting points are
[Litwin's linear hashing paper](https://www.cs.cmu.edu/~christos/courses/826-resources/PAPERS%2BBOOK/linear-hashing.PDF)
and [Larson's dynamic hash tables](https://www.vldb.org/dblp/db/journals/cacm/Larson88.html).
[Baeza-Yates and Soza-Pollman](https://static.aminer.org/pdf/PDF/001/025/562/analysis_of_linear_hashing_revisited.pdf)
also study how expansion rules affect the analysis. The formulas here
concern the particular fixed split rule and accounting below. No priority
claim about linear hashing, incremental rehashing or its prior analyses
is implied.

## Scope and claim

Charge each old record **inspected and relinked** in a split one unit H.
Charge each such record that changes bucket another unit M. Count every
candidate equality comparison in the unsuccessful pre-insert lookups
as one C. For n ≥ 1 distinct successful arrivals, keep one bucket per
active ID, no deletions, one append-only queue, one split before linking
each new ID after the first, and a fixed residue per ID. Allow arbitrary
hash choices, including collisions among distinct IDs. No duplicate
lookup or separate anchor appears in this sequence. The state of each
record depends only on its residue and arrival time, since splitting
does not depend on occupancy.

For nonnegative prices a,b the sharp supremum of `(aH+bM)/n` over
this scalable model is

```text
2(a+b) + max(0, (a−b)/3, (2a−3b)/5).
```

Thus H alone costs less than 12n/5, M alone less than 2n, and their
sum less than 4n. The two separate worst ratios cannot be attained
simultaneously. The lookup component remains quadratic under collisions.
Below we give exact finite maxima for aH+bM and C+H separately.
The work counter prices each H once and each M as a recorded subset.
Additional prices on M are analytical. These are not bounds on wall
time, allocator cost, cache misses or the number of query results.

The asymptotic statement allows the word and residue domains to grow.
The engine bounds active non-anchor IDs below 2²⁰ and uses a 64-bit
mix. Finite upper bounds hold for any admissible IDs. Equality examples
presume enough distinct symbols with specified truncated residues.
The synthetic physical panel also fixes a concrete dictionary and
ordinary evaluator, which impose extra constraints.

## Counting visits in a split phase

Write `n=U+s` with `U=2^r` and `0≤s<U`. The transition out of size
`t=B+i` with `B=2^j` and `0≤i<B` splits bucket i. Entry ℓ arrives
at size ℓ, numbered from one, after that insertion's split. It is
inspected in phase B exactly when

```text
ℓ ≤ B + (h mod B) < n.
```

The inspection migrates it to the new bucket exactly when bit j
of h is one, numbering bits from zero. All B old records at the
start of a complete phase are inspected once. At most B−1 of the
new records can be inspected before that phase ends. All lower
bits set achieves every such visit and migration simultaneously.
Summing 2B−1 over complete phases gives `2U−2−r`.

The s insertion sizes ℓ from U through n−1 can each choose their
residue to visit and migrate once in the partial phase. The final
arrival cannot be inspected. For an earlier arrival in `[B,2B)`
with B<U, getting one extra visit while preserving all old visits
requires `h mod B ≥ ℓ−B` and `h mod U < s`. This is possible precisely
when `ℓ−B<s`. To preserve all prior migrations too, the bits j through
r−1 must be one. The smallest possible residue modulo U then becomes
`U−B+ℓ−B`. Bit r can still be one to make the last inspection migrate.
Losing an old inspection or migration to get a final one cannot improve
the corresponding separate maximum. Each record can be optimized
independently. Hence

```text
max H = 2U−2−r+s + Σ_{j<r} min(2^j,s),
max M = 2U−2−r+s + Σ_{j<r} max(0,s−U+2^j).
```

Both sums start at j=0. Bounds for the joint price require deciding
whether a last inspection justifies losing earlier migrations.

## Exact finite joint maximum

Let `c=a+b`. For an arrival born in an earlier phase B, giving up
an entire old inspection costs c relative to the old optimum with
all migrations. The most the partial phase can return is c. Therefore
a positive bonus requires keeping every earlier inspection. Suppose
we can lose up to q earlier migrations. Minimizing the residue clears
the q highest bits in positions j through r−1, or all those bits if
fewer exist. This leaves a minimum `max(B,U/2^q)−B+ℓ−B`. The number
of earlier arrivals that can obtain the extra inspection with at most
q missing migrations is consequently

```text
T = U/2^q
F_q = Σ_{B<T} min(B, max(0,s−T+B)) + Σ_{T≤B<U} min(B,s),
```

where B runs over powers of two starting at 1. With `F_{−1}=0`
and `g(q)=max(0,c−bq)` the sharp finite joint price is

```text
V(n) = c(2U−2−r+s) + Σ_{q=0}^r (F_q−F_{q−1}) g(q).
```

Indeed each arrival takes the smallest feasible loss of migrations
if the bonus is positive, and retains the complete-phase choice
otherwise. This constructs a simultaneous witness.

## The three possible worst ratios

Summation by parts gives nonnegative coefficients on each F_q,
namely `g(q)−g(q+1)` before r and `g(r)` at r. Linearly interpolate
s. In each interval between consecutive dyadic endpoints
`0,1,2,4,…,U`, F_q is convex. Each term's slope can decrease only
at T or at a power B. Therefore V is convex within each interval.
Dividing by the positive affine `U+s` cannot raise the maximum
above both endpoint ratios. Using s=U by continuity yields the next
complete-power value.

At `s=U/2^d` for `1≤d≤r`, direct substitution gives `F_q=qs` for q<d
and `F_q=(d+1)s−1` for q≥d. The endpoint ratio is bounded above by,
and for fixed d approaches as r increases,

```text
2c + (Σ_{i=1}^{d−1} g(i) + 2g(d) − c) / (2^d+1).
```

The powers themselves approach 2c. For a≤b only `g(1)=a` can be
positive among these terms, so powers suffice. For a>b, d=1 adds
`(a−b)/3` and d=2 adds `(2a−3b)/5`. When d≥3 the numerator of the
extra fraction is at most `a+d(a−b)−c≤d(a−b)` since `g(i)≤a−b`
for i≥2. Since `3d≤2^d+1`, d=1 dominates those endpoints. This
proves the stated supremum. One obtains its three pieces in order
at n approaching large powers, 3U/2 for `b≤a≤4b` and 5U/4 for
`a≥4b`. At boundary prices either adjacent family suffices.

## Exact collision-plus-split bound

With one lookup head and one split head per arrival after the first,
plus one charged append for each arrival, total frontier probes are
`3n−2+C+H`. Consider a hypothetical common residue h for every arrival.
Let `z_t(h)` indicate whether that residue belongs to the selected
bucket at size t before splitting. Its total relinks would be
`S_n(h)=Σ_{t=1}^{n−1} t z_t(h)`. For arbitrary residues h_i, expanding
both sums gives

```text
nH − Σ_i S_n(h_i)
  = Σ_{i<j} Σ_{t=i}^{j−1} [z_t(h_i) − z_t(h_j)].
```

For a pair compared on arrival j, both keys share the pre-insert
bucket at size j−1. Earlier partitions were coarser, so every
summand for the pair vanishes. A pair never compared contributes
at most two. Every complete phase in its interval contains exactly
one selected bucket per residue. Only two partial endpoint phases
can differ. Thus

```text
H ≤ max_h S_n(h) + 2 (n(n−1)/2−C) / n.
```

For n≥2, C+H is maximized when every pair collides and one common
residue maximizes S. The n=1 result follows directly. More generally
the same witness maximizes `pC+aH` whenever `p≥2a/n`.

At a power n=U the largest S is `2U−2−r`. Otherwise a common
residue x modulo U with x<s gives

```text
S_n(x) = 2U−1 + Σ_{i<r} (r−i) 2^i bit_i(x).
```

Even x=0 beats all choices missing the partial phase. To optimize
the positive bit sum, try s−1 and every way to lower its first
differing set bit while setting all lower bits to one. At most
r+1 candidates suffice. For n=15 the maximizing common residue
achieves H=23 while the standalone maximum is 25. The gap shows
why summing independent maxima would be loose. For n=384 a
different witness can achieve both 885 relinks and 630 migrations,
with all 73,536 candidate comparisons. The Rust boundary test
requires success at 75,571 probes and rollback at 75,570.

## Independent finite checks

[Closed formulas](../bench/vldb/component_flow/linear_tariff.py)
are checked against a [direct simulator](../bench/vldb/component_flow/linear_check.py).
The simulator enumerates 21,773 residue vectors through n=7 for the
pair inequality and exact C+H maximum. Through n=128 it traces every
insertion position and 2U residues independently, constructs 1,408
witnesses across eleven prices, then runs each full split sequence.
A further 128 common-residue witnesses check the finite collision
maxima. The [receipt](../bench/results/runtime-accounting/flow/linear-tariff.json)
also lists examples up to the finite engine cap. Those larger entries
are formula evaluations only.

```sh
python3 -B -m bench.vldb.component_flow.linear_check |
    cmp - bench/results/runtime-accounting/flow/linear-tariff.json
```
