# Peak memory of right-deep unary intersections

A projected unary subquery can finish and retain its entire result
while the other side runs. This creates a peak that a join's own
scratch ledger cannot show. Here we study the **order of evaluation**
of a fixed tree. Operand positions at each join stay fixed.

## Model and boundary

There are `d ≥ 2` leaves. Number them from the outermost one to
the innermost one, in left-to-right order. The output of leaf `i`
has `n_i` rows. Join `i` intersects this leaf with the subtree
beginning at `i+1`. For a single fixed predicate and object the
subject is unique in a set of RDF triples. With only that subject
in scope the output sizes therefore obey

```text
k_d = n_d
0 ≤ k_i ≤ min(n_i, k_{i+1})
b(leaf i) = n_i
b(join i) = n_i + k_{i+1}
B = max_v b(v)
```

All sizes use one common row unit. For logical used bytes on the
64-bit executor, one unary row needs a 24-byte row header and an
8-byte term ID. The `b` values are mandatory local inputs at a
join and completed outputs at a leaf. Each local evaluation `v` has
a hidden peak `c(v) ≥ b(v)`. It includes every **local** allocation,
including the output under construction, any simultaneous input
arrays, tags, hash tables, reader buffers, replacements and replay.
One may also charge simultaneous temporary-file space at a fixed
nonnegative price per byte. The formulas do not set those costs to
zero. They require a fixed peak per invocation, independent of its
start time, or the same conservative envelope for every schedule.

A serial schedule computes each node once, without interleaving
the inside of one node with another. No ancestor can discard, spill,
compress or regenerate a completed child. A completed output has
fixed size until its parent consumes it. Let `D_S(v)` count the
completed rows outside the active invocation's own inputs. Then

```text
P_S(c) = max_v {c(v) + D_S(v)}
W      = max_v c(v) ≤ OPT(c)
```

This is a model for successful execution. Independent parser,
result conversion and serialization phases can contribute a common
peak `F`, replacing both compared peaks by `max(F, peak)`.
A common fixed footprint persisted throughout can be added to both.
These changes cannot worsen a multiplicative upper bound. Tightness
uses the isolated model without those extra costs.

### Why contiguous subtrees suffice

Suppose one child starts before the other. Until its parent runs,
that child's partial or complete frontier always holds at least
its final output size once a first node finishes. At each earlier
frontier there is some live descendant. Its size is at least that of
the child's eventual result by contraction. Move all remaining work
of the first child before all work of the second, preserving both
internal orders. The first child loses any overlap with the second.
The second now coexists with just the first child's final output,
which cannot cost more than the earlier frontier. Outside retention
at each individual node is therefore weakly smaller. Applying this
exchange recursively produces a postorder dominating the original
schedule **simultaneously for all local costs**.

An expanding join can break the argument. For `n=(1,1,2)`,
`k=(0,2,2)` and local costs `(3,4,2,3,3)` in leaf-then-join
order, executing the leaves in order `2,1,3` before the two joins
has peak 4. Both contiguous choices at the root have peak at least
5. Repeated mappings, extra variables and hidden projection columns
are outside the unary contraction guarantee.

### Known costs and completed inputs

The usual tree-evaluation recurrence is an exact offline oracle.
Write `A_i` for the local leaf peak, `J_i` for the local join
peak and `P_i` for the optimal subtree peak.

```text
P_d = A_d
P_i = max(J_i, min(max(A_i, n_i + P_{i+1}),
                   max(P_{i+1}, k_{i+1} + A_i)))
```

At **join entry** the minimum possible peak in simultaneously
materialized **inputs alone** is `B`. Every local pair is compulsory.
Evaluating the inner subtree first at every upper join attains this
minimum, as no higher leaf is waiting when a join starts. Either
bottom orientation works. The outer-first order reaches `Σ_i n_i`
at the bottom join, and has no larger join-entry sum elsewhere.
The first `d−2` leaves each cost at most `B` and the final pair
together costs at most `B`. Thus the ratio is at most `d−1`.
It is exactly `d−1` for outer leaves of length `n` and two
disjoint bottom leaves of length `n/2` each, with `n` even.
The full execution peak includes potentially much larger `c(v)`.

## Unknown peaks with one bottom comparison

Let `m=min(n_{d−1},n_d)`. Compute the smaller bottom leaf first.
Otherwise always compute the inner subtree first. A leaf at any
higher level runs beside a completed result of size at most `m`.
At the bottom one leaf waits through the other. Every join starts
with no extra materialized input. Hence

```text
max_v D_S(v) = m
P_S ≤ W+m
P_S / OPT ≤ 1+m/B ≤ 3/2
```

With `B=0` there is no retention and all schedules tie. Any order
must have one bottom leaf resident when the other executes. The
bound is **instance-exact deterministic minimax**, given the
retained sizes and lower bounds `b(v)`, with arbitrary hidden local
peaks and no inspection of future costs. Follow a deterministic
algorithm on the all-minimal profile. Give the bottom leaf it starts
second local peak `B`, leaving everything else minimal. The
algorithm has seen the same history when it initiates that leaf, and
pays at least `B+m`. An offline schedule starts the expensive leaf
first. Its peer and every other step then fit within `B`. This
construction also covers adaptive deterministic schedules.

Here the sharp lower is for the stated uncertainty set, where
any costs above the floors are permitted. An executor with stronger
mandatory local costs can have a smaller ratio. In particular,
an in-memory join retaining both inputs and its whole result can
use the stronger floor `n_i+k_{i+1}+k_i`. The deterministic proof
still works after increasing any join floors and redefining `B`,
as long as leaf floors remain the same. The general game below
allows arbitrary stronger local floors, including at leaves.
Its closed-form examples use the original floors.

The comparison uses at most four dictionary lookups and two exact
POS counts. Run it before admitting any waiting input. If its own
peak is `C`, the total upper bound becomes `max(C, W+m)`.
A first leaf of size `x≤γy` against its peer of size `y` instead
gives ratio at most `2−1/(1+γ)`. Two-sided multiplicative
estimates within a factor `ρ` imply `γ=ρ²`. Without the
comparison, always starting the left bottom leaf gives factor 2.
For `n=(a,1)` with disjoint leaves and `c=(a,a+1,a+1)` it pays
`2a+1` against `a+1`. A fair bottom coin without any counts gives
expected ratio at most `3/2` against an oblivious adversary, since
the expected first leaf size is half the bottom sum. For a blind
coin that does not know the bottom sizes, placing the larger leaf
on the more likely side of that two-leaf example makes the bound
tight in the limit.

### What real bytes certify

Spare capacity may invalidate contraction in physical vector sizes.
At a pair's entry the executor can sample

```text
outer.capacity() × size_of::<Row>() + Σ row.capacity() × size_of::<TermId>()
```

for each live completed vector. Inner-first still has only one
waiting vector at any instant and no extra vector at a join. Let
`H` be the largest waiting capacity in bytes and `B'` the largest
mandatory local pair capacity in bytes. Each waited-on vector occurs
in its eventual pair. Thus `H≤B'` and the corresponding certificate
is `1+H/B'≤2` when `B'>0`, under fixed capacities and local traces.
The sharp `3/2` used-row claim need not hold for byte capacities.
Neither certificate covers allocator metadata or cache effects
unless separately modeled.

A spilled unary join writes each input row once with an ordinal.
Raw records cost 16 bytes. A packed record uses two lanes of one to
eight bytes, so never exceeds 16. Restarting a reader does not write
a new input file. With successful cleanup and serial execution, all
partition files across both inputs therefore contain at most
`16 B` bytes simultaneously, where `B` is measured in rows.
Even if every pair spills, cumulative file payload is bounded by
`16 Σ_{i<d}(n_i+k_{i+1})`. These bounds exclude filesystem blocks,
directory entries and lock metadata. Failed cleanup can retain
several runs and defeats the simultaneous bound. A memory model
must also include **both** materialized vectors while the first
input is written, any still-resident sibling and the active spill
workspace. Local costs can include that overlap without changing
the derivation. Random partition seeds and adaptive retries can
change actual local peaks and completion. No bound compares two
unrelated random traces or promises an RSS quota.

## A finite game for arbitrary hidden peaks

For randomized schedules, fix a distribution over orders **before**
observing any hidden local peak. The adversary sees the distribution
and chooses one profile, independently of the realized coins.
The observable inputs `n,k` are fixed. Complete orders suffice by
the frontier exchange, including for the adversary's offline optimum.
For postorders `S,T` put

```text
L_T    = max_v { b(v) + D_T(v) }
h(S,T) = max_v { D_S(v) − D_T(v) }
```

Assume `B>0`. For any distribution on `S` its exact worst expected
peak ratio equals

```text
1 + max_T E_S[h(S,T)] / L_T .
```

For the upper bound take an actual optimum `T` for the adversarial
cost profile. Then `P_S≤P_T+h(S,T)` and `P_T≥L_T`. The root has
no retained sibling, so `h≥0`. Conversely, for any `T` choose
`c(v)=L_T−D_T(v)`. All local floors hold, and `T` has peak
`L_T`. Every order pays at least `L_T` at the root. The peak of
each `S` now equals `L_T+h(S,T)`. This supplies an exact finite
zero-sum game without discretizing any hidden peak.

## Closed form for homogeneous chains

When `n_i=k_i=1` for all leaves, the static randomized minimax
ratio is exactly

```text
4/3 − 1 / [6(3^(d−1)−1)] .
```

Write `t=d−2` for the number of joins above the bottom pair,
and `N=3^(t+1)−1`. Index the upper joins `1..t` from the root.
Both players orient the bottom pair by a fair coin. Unless explicitly
switched, each upper join evaluates the inner subtree first.
The following probabilities put mass on at most one upper switch.

| Upper switch | Schedule | Dual adversary |
|---|---:|---:|
| `j` | `3^(j−1)/N` | `2·3^(t−j+1)/N` |
| None | Remaining mass | `2/N` |

For any `T` with `u` upper switches, `L_T=2+u` because all
of those completed leaves are present at the bottom join.
For the claimed support, the expected `h` over just the bottom
coins is as follows.

| Schedule | Dual with no upper switch | Dual with switch `j` |
|---|---:|---:|
| No upper switch | `1/2` | `1` |
| Switch `i` | `3/2` | `2` if `i<j`, `1/2` if `i=j`, `1` otherwise |

Indeed, against no upper switch the final extra retention is the
schedule's switch count plus one on a bottom mismatch. A sole dual
switch exposes one unit when that leaf is reached before any earlier
switch in the schedule. If `i<j`, leaf `j` sees two retained units
under `S` and zero under `T`. When `i>j` the difference there
is one and no other node exceeds it. Equal upper schedules differ
only at the bottom.

Put `p_i=3^(i−1)/N`. Against the first column the excess ratio
is `(1/2+Σ p_i)/2`. Against column `j` it is
`(1+Σ_{i<j} p_i−p_j/2)/3`. Both are
`v=1/3−1/(6N)`. Against a dual with probabilities `q_i` and
`q_0=2/N`, the no-switch row gives
`q_0/4+(1−q_0)/3=v`. The difference for row `i` is
`q_0/2 + Σ_{j>i} q_j/3 − q_i/6=0`.

If `T` switches at least twice, `L_T≥4` and the schedule's
expected `h` is at most `1+Σ p_i<7/6`, giving excess less than
`7/24<v` whenever these actions exist. Conversely, if `S`
switches at least twice, the bottom alone gives expected `h`
at least `3/2` against a single dual switch and `5/2` against
none. These off-support rows cannot beat the dual. The two laws
therefore certify the exact minimax value, including `d=2`.

## Skew, a negative result and a general upper bound

Equal lengths do **not** maximize the randomized ratio. For
`n=k=(2,5,5,5,5)` the game has value `56/41>4/3`.
The schedule chooses no switch with probability `31/41` and
the root alone with probability `10/41`. The dual chooses a single
upper switch at positions `1,2,3` with respective probabilities
`16/41,13/41,12/41`. Both orient the bottom fairly. The verifier
checks both sides against all 16 pure orders.

For arbitrary contracting chains there is a **7/5 upper bound**
using only leaf sizes, without the intersection sizes `k`.
The best universal constant lies between `56/41` and `7/5`.
This existence proof uses no more than one upper switch in any
sampled schedule. It does not assert optimality of that restriction.

Normalize the bottom sum to 1. If the sum is zero use the
deterministic inner-first rule. Let `m≤M` be the normalized
bottom sizes. If `m≤.40` use the deterministic smaller-first
rule. Otherwise `.40<m≤.50`. Write `a_i` for the upper leaf
sizes and `r_i=k_{i+1}` in these units. Contraction gives
`r_i≤min(m,a_j)` for every upper `j>i`.

Find the **last** upper position `L` with `a=a_L<.34`.
If none exists choose a fair bottom, no upper switch. Otherwise
start the smaller bottom leaf with probability
`q=(M−a)/(1−2a)`. Independently select the upper switch as follows.

| Size | Action |
|---|---|
| `a<.25` | Switch `L` with probability `p=(.10−.40a)/(.25−.50a)` |
| `.25≤a≤.30` | No switch |
| `.30<a<.34` | Find the last `E<L` with `b=a_E<.08`. If it exists switch `E` with probability `1/4` |

Unused probability always selects no switch. All decimals here are
exact rational numbers. The expected switched size `μ` is at most
`.035` in the first case. Multiply through by the positive
denominator to obtain `.40a²−.1175a+.00875≥0`, whose discriminant
is negative. In the third case `μ≤.02`.

### Verification of the 7/5 bound

For a fixed adversary `T` let `A` be its total switched upper
size. The bottom join forces `L_T≥1+A`. We prove
`E h(S,T)≤.40(1+A)`. At an upper leaf `i` a schedule holds
the sum of sizes of earlier switches, plus `r_i` if it does not
switch at `i`. At an upper join it holds just the earlier sum.
At the bottom let `X` be the size of the first leaf under `S`
and `δ` indicate a bottom mismatch. In all cases

```text
h(S,T) ≤ size switched by S + max(m,Xδ) .
```

Because `q≥1/2`, this has expectation at most `μ+.50`. It
settles `A≥.34`. If no `L` exists and `A<.34`, there are no
upper switches in either order and the fair bottom costs at most
`M/2≤.30` in expectation.

For the remaining cases `A<.34`, so `T` cannot switch after
`L`. For `0≤u≤a` define

```text
g(u) = u + max(q(m−u), (1−q)(M−u)).
```

This bounds `E max(u,Xδ)` for either orientation of `T`.
The two branches are equal at `a`, and
`g(a)=a+(m−a)(M−a)/(1−2a)≤.25+.50a` by the arithmetic
and geometric mean inequality.

**If `T` switches at `L`**, choosing that same switch cancels
its contribution at every later node. Earlier right subtrees weigh
at most `a`, so this choice costs at most `g(a)` in expectation.
When `a<.25` the mixture therefore costs at most
`.50−p(.25−.50a)=.40(1+a)`. For `.25≤a≤.30` the bound
`.50` suffices. For `a>.30` the general `.50+.02` suffices.

**If `T` omits `L`** and `a≤.30`, every switched adversary
leaf has right result at most `a`. Even when `S` switches `L`
no nonbottom difference exceeds `a`. At the bottom an extra
`a` beyond this bound can matter only on mismatch. Thus the
expectation is at most `g(a)+qμ`. For `a<.25`, `q≤.70`
and the result is at most `.375+.70·.035<.40`. For
`.25≤a≤.30` it is at most `g(a)≤.40`.

**If `T` omits `L`** and `a>.30`, we have
`1/2≤q≤.8125` and `g(.08)≤.34`. Indeed
`g(.08)=.08+q(m−.08)` increases with `a`. With `a=.34`
its numerator after subtracting `.08` is proportional to
`(.66−m)(m−.08)`, decreasing for `m≥.40`.

* If `T` switches only before `E`, all those right results
  weigh at most `b<.08`. The bound is `g(.08)+μ≤.36`,
  also valid when `E` is absent and `T` has no upper switch.
* If `T` switches at `E` and nowhere later, matching that
  choice cancels the later charge. The mixture costs at most
  `.75g(a)+.25g(.08)≤.75·.42+.25·.34=.40`.
* Otherwise some switch before `L` costs at least `.08`
  because it lies after `E`, or `E` is absent. For any sampled
  upper choice its size plus `max(a,Xδ−A)` bounds `h`.
  Compared to `max(a,Xδ)`, the mismatch saves at least
  `min(m−a,A)≥.06` with probability at least `1−q≥.1875`.
  Thus `E h≤.42+.02−.06·.1875<.40(1+.08)`.

The finite game then gives the claimed bound. This covers unknown
operator peaks and arbitrary intersections under contraction. The
static mixed experiments are mathematical schedules only. No
randomized scheduling is enabled in the executor.

## Relationship to earlier work

Ordering known computations by the difference between peak and
retained space is the generalized Sethi–Ullman rule
([Appel and Supowit, 1987](https://www.cs.princeton.edu/~appel/papers/sun.pdf#page=9)).
[Optimal tree traversals for sparse matrix factorization](https://perso.ens-lyon.fr/loris.marchal/docs-data-aware/ipdps-2011-optimal-tree-traversals.pdf)
already treats postorder versus unrestricted execution and secondary
storage. Database work studies [memory and concurrency in right-deep
hash-join trees](https://www.vldb.org/conf/1990/P469.PDF#page=5)
and [joint optimization of operator memory and pipelining](https://www.cse.iitb.ac.in/~sudarsha/Pubs-dir/MemCogComad2000.pdf).
We use the known-cost recurrence as an oracle. Our question concerns
unknown operator peaks, one bottom cardinality comparison and the
intersection bound forced by unary RDF projections. We make no
priority claim for postorder evaluation or optimal known-cost scheduling.

## Executable checks

The [exact verifier](../bench/vldb/spill/scope_bound.py) enumerates
all feasible retained sizes in `{0,1,2}` through four leaves.
It compares each unrestricted serial schedule with its contiguous
exchange, checks the cost recurrence against all serial orders,
uses zero or one extra unit at each node and validates the exact
hidden-peak game against the saturated adversarial profiles.
The completely empty cases omit ratios with zero denominator.
It also checks all pure opponents through ten equal leaves,
the unequal five-leaf game and 1,200 threshold-boundary cases
in both bottom orientations. Rational arithmetic is exact.
The expansion and uncounted counterexamples remain in the
[receipt](../bench/results/runtime-accounting/stream/scope-bound.json).

```sh
set -eo pipefail
python3 -B -m bench.vldb.spill.scope_bound |
    cmp - bench/results/runtime-accounting/stream/scope-bound.json
python3 -B -m bench.vldb.spill.scope_plan |
    cmp - bench/results/runtime-accounting/stream/scope-plan.tsv
```
