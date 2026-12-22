# When can a neighboring batch pay for another cursor?

Under the [transient reservation contract](runtime-batch-cap.md),
always taking the largest available batch has an exact worst-case
price whenever at least two lanes fit. The subtle case is a batch
cut into many pieces by one discovery. A single-owner piece looks
cheap because consecutive keys from one owner can move together.
A trigger from the preceding batch can eliminate that saving.
Pricing the two neighboring intervals jointly resolves this case.

The [registration and structural diagram](runtime-batch-edge-plan.md)
identify prior evidence and the new tests. This analysis concerns
abstract posting requests under **empty support**. No engine policy
changes here.

## Exact price of saturation

Each of N discovered owners occupies w bytes until completion.
At position i the number discovered is F(i), nondecreasing with
i < F(i) ≤ N. The comparison T has budget B ≥ wN. It takes at most

```text
min(F(i)−i, c(i)) owners,    c(i) = max(1, min(h, ⌊(B−wF(i))/s⌋)).
```

The single scalar cursor is free. Larger batches need s bytes for
each head and release their heads before expanding the frontier.
G always takes the largest batch at budget B+Δ. Keep the same
[full-exposure scan](runtime-batch.md#model-and-exact-oracle),
including one primary startup per owner, k fixed seeks per turn,
and one seek per moving owner. The comparison knows all lists and
may use any feasible partition. G commits each batch before learning
new primary keys or discoveries. No state is shared across batches.

Use k ≥ 2, h ≥ 2, d = min(h,⌊Δ/s⌋) ≥ 2 and define

```text
χ = 1 + ⌈(h−1)/d⌉,        u = h−1−(χ−2)d.
```

Take the supremum of G's cost divided by optimal cost over all
finite inputs, including budgets, subject to these parameters.
The exact prices are

| Condition | Worst-case price of G |
|---|---:|
| χ = 2 | 2 |
| χ ≥ 3 and u ≥ 3 | χ(k+2)/(k+χ) |
| χ ≥ 3 and u ∈ {1,2} | max(A,C,P) |

In the last row put e = 3−u. The three terms correspond to an
ordinary batch, a batch with all χ groups, and two coupled batches.

```text
A = (χ−1)(k+2)/(k+χ−1)
C = [χ(k+2)−e]/(k+χ)
P = [(χ+2)(k+2)−e+1]/(2k+χ+2).
```

These are upper bounds against every feasible T. Lower examples
only need one feasible comparison because the optimum can be
cheaper. All tightness statements are limits. The one-posting
case is already covered by [movement invariance](runtime-batch.md#two-charges-for-the-largest-ready-rule).
A single guaranteed lane has a separate optimal **policy** result
in the [unaugmented model](runtime-batch-cap.md#concentrated-drop).

## Which batch can have χ pieces?

Call each G batch intersecting one T batch a group for that batch.
Every T batch [i,j) has at most χ groups. The first contains at
least one owner in [i,j). Every later group starting before j sees
F ≥ j, so reaches j or advances by at least d.

Suppose χ ≥ 3 and u ≤ 2. If a T batch meets all χ groups,
call it exceptional. The χ−2 internal groups each have width at
least d. Their total plus two nonempty boundary intersections
fits h = (χ−2)d+u+1. At least e boundary intersections must have
a single owner. In addition,

* At any preceding start c is at least (χ−2)d+2 because it was
  sufficient for [i,j). With d extra lanes G has capacity h there,
  using d ≥ u. Each preceding T batch can therefore overlap at
  most two G batches. A G start strictly inside it could finish it.
* The first internal group has width at most d+u−1 < h. Its
  start sees F ≥ j and it ends strictly before j. Only the byte
  cap can have limited it. Removing the d extra lanes leaves at
  most u−1 heap slots. The scalar minimum then gives c = 1,
  also at every later start by monotonicity. Every T batch after
  [i,j) is a singleton.

Thus **only one** T batch can be exceptional. The argument is
about a particular comparison partition. Several alternative
choices of [i,j) can exist for the same readiness array.

## Charging a shared trigger exactly once

Use the [interval argument](runtime-batch.md#two-charges-for-the-largest-ready-rule).
A turn of T at a partitions its batch's keys into the interval
I = [a,g(a)), with g the maximum of the k next fixed keys.
Let m owners participate in I. Charge k+m to T. For an infinite
final gap, its m units are the participants' own startup credits.
Every other startup is matched separately once.

Assign each G turn to a minimizing owner and that owner's T interval.
At most one turn per G group can be assigned to I because g is
nondecreasing. If b turns are assigned then b ≤ m. Charge each G
movement at its owner's old key. For any participant at most one
movement can enter from a trigger below a. After it the new head
is strictly greater than a. The next movement at a trigger in I
exits I. For a final infinite I there is no local movement,
so an incoming movement and a single startup still cost at most two.

A bill kb+2m against k+m with b ≤ min(t,m) has ratio at most
t(k+2)/(k+t) whenever t ≥ 2. This proves both nonboundary upper
bounds with t = χ. In the boundary case it also proves A for every
interval with b ≤ χ−1. In particular A ≥ 2.

Only exceptional intervals with b = χ need a change. Choose e of
their one-owner boundary intersections. Charge at most one primary
unit there to I itself. If two are present, the incoming movement
is the extra unit. Its trigger below a must have come from outside
the exceptional batch. The lone owner cannot have its old key in I
and simultaneously offer a lower trigger. Transfer that movement
to the interval of its triggering owner. At infinity transfer only
the incoming movement and keep the startup attached to I.

A receiving T interval can get at most one transfer. Its batch
lies entirely on one side, so there is only one boundary group it
can share. A turn assigned to that interval can occur just once
in that group, moving the relevant boundary owner at most once.
Each exceptional I has at most one transfer on either side.
Its remaining charge is at most

```text
kχ + 2m − e = 2(k+m) + k(χ−2) − e.
```

Here m ≥ χ and k(χ−2)−e ≥ 0, giving ratio at most C.

* Any receiver with one participant costs at most k+3 against k+1,
  a ratio at most two. This covers all later receivers and some
  earlier ones.
* An earlier receiver with m′ ≥ 2 participants already cost at most
  2(k+m′) before the transfer. Pair it with the sending interval.
  The combined denominator is at least 2k+χ+2. The combined
  excess over twice the denominator is at most k(χ−2)−e+1.
  This is exactly the upper price P.

Each such pair uses a different sender and receiver, so summation
proves max(A,C,P). No transfer is required for a sender with
b < χ. No ledger entry is charged twice.

## Matching examples

Use B = wN, Δ = sd, w = 16 and s = 8. For fixed h,k,d all
examples have empty support. For χ ≥ 3 only O(h) owner startups
are needed while the number q of pulses grows.

**Two groups.** Keep qh owners ready until they finish, then reveal
another ⌈h/2⌉ empty owners. G uses q full groups. Take even q and
use the [parity postings](runtime-batch.md#two-adverse-families)
with q pulses. Put opposite colors on each group's first and last
owner, alternating the initial color between groups. Leave the
interior empty. G pays q²(k+2) beyond startup. The comparison pairs
adjacent equal colors across each cut and uses singletons elsewhere.
With p = q/2 each pure pair needs p or p+1 turns and the two endpoint
singletons each need p+1. Total work beyond startup is
k[p²+(p+1)²]+q(q+1). The qh+⌈h/2⌉ common startups are lower order
for fixed h as q grows. This gives ratio two.

**Shifted groups.** Keep 3h owners ready through G's first h owners
and then reveal ⌈h/2⌉ more. A comparison batch of length h begins
j owners before the end of the first G group. It is affordable there.
Every subsequent G group starts with capacity d. Use the
[phase change](runtime-batch-cap.md#repaying-nearly-every-extra-movement)
over the intersections, alternating two active owners where possible.
For m intersections with a singleton intersections, the comparison
pays q(k+m) and G pays q[m(k+2)−a]−(m−a)−1{j>1} beyond startup.
A one-owner initial intersection already coalesces both keys on its
first turn, so it needs no initial deduction.

| Regime | First width j | Intersections m | Singletons a | Limit |
|---|---:|---:|---:|---:|
| u ≥ 3 | 2 | χ | 0 | χ(k+2)/(k+χ) |
| u ≤ 2 | u+1 | χ−1 | 0 | A |
| u ≤ 2 | 1 | χ | e | C |

Here χ ≥ 3. In the middle row h−j = (χ−2)d. In the last row
the final intersection has width u. The first row leaves a
final width of u−1. This proves the three limits directly for G
without requiring any inequality on k beyond k ≥ 2.

**Coupled groups.** Set N = 2h+1+⌈h/2⌉ and

```text
F(i) = h+2       through i = h
       2h+1      at i = h+1
       N         afterward.
```

G starts with G₀ = [0,h), G₁ = [h,h+2), then uses d lanes.
Compare with T′ = [h−2,h+1), T = [h+1,2h+1), singletons elsewhere.
These intervals are affordable at their starts. G₁ contains one
owner from each comparison batch. T has χ intersections and e
singleton intersections, counting its first one in G₁.

Use the following interleaved pulses and fixed postings. Additional
postings duplicate the second.

```text
r = 0,…,2q−1          xᵣ = 4r       yᵣ = xᵣ+2       zᵣ = xᵣ+4
first posting         2,10,…,8q+2
second posting        6,14,…,8q+6
g(xᵣ) = g(yᵣ) = xᵣ+6              g(zᵣ) = xᵣ+10
```

Give even pulses to T′ and odd pulses to T. Within G₁ give each
owner x and y on each of its pulses. In every other intersection
give x and z together to one owner per pulse, alternating two owners
where possible. Omit x on the first pulse of each such intersection.
G₁ supplies the missing x for its comparison batch. Leave all
other lists empty.

The comparison always triggers on x. Each same-parity pulse advances
one owner per intersection. T′ and T together pay q(2k+χ+2).
In G₁ the initial x₀ turn consumes x₀,y₀ and x₁, leaving y₁.
Every subsequent yᵣ turn consumes the intervening xᵣ₊₁ and leaves
yᵣ₊₁, until only the last y remains. This costs 2q(k+2)−1.
Elsewhere zᵣ consumes xᵣ₊₂ of the same parity while leaving zᵣ₊₂.
Each nonsingleton intersection thus pays q(k+2)−1 and each singleton
q(k+1). There are e−1 singletons outside G₁. Summing gives

```text
q[(χ+2)(k+2)−e+1] − (χ+2−e)
```

beyond startup. This attains P in the limit. At h = 4, d = k = 2,
A and C both equal two while P is 19/9. Pricing each boundary
independently would miss this increase.

## Consequence for choosing a policy

The better upper bound between G and always using a singleton
is immediate. In particular, at h = 4, d = k = 2 the singleton
guarantee of two beats the exact worst case for G. A matching
lower bound from the prior composition argument gives a minimax
price of two there.

For χ ≥ 3 and u ≤ 2 the following are sufficient for **C** to be
the best possible deterministic causal guarantee, even when the
learner sees completed scans.

```text
k² + e ≥ 2χ         and          C ≥ P.
```

The first implies k(k+2) ≥ e(k+χ−1), hence C ≥ A.
It also gives S = h(k+1)/(k+h) ≥ C. Indeed h ≥ 2χ−e,
and at this smaller h the cross-multiplied difference reduces
to (χ−e)(k²+e−2χ).

Apply the [first nonsingleton adversary](runtime-batch-cap.md#forcing-the-first-nonsingleton).
A learner using only singletons for the initial h choices pays S
in the limit. Otherwise choose the target comparison's first
intersection width j = u, which fits because u ∈ {1,2}. The
remaining h−j = (χ−2)d+1 positions split into parts of sizes
one through d. Write m = χ+z, z ≥ 0 for the total number of
intersections including the first. Among the m−1 later parts
each singleton costs d−1 units of slack out of (z+1)d−1.
Including the first part gives

```text
a ≤ e + z + ⌊z/(d−1)⌋ ≤ e + 2z.
```

The shifted ratio [m(k+2)−a]/(k+m) is therefore at least C.
After cross multiplication it suffices that
z[k(k+2)+e] ≥ 2z(k+χ), the first condition. This lower bound
uses the causal information restriction. Equality of G's price
alone would give no lower bound against other policies.

## Finite verification and failures

The [registration](runtime-batch-edge-plan.md) is
`4ce8e504df426e5c8ffffe8dbd80a57b53936a9b`. The first
[generator](../bench/vldb/component_flow/batch_edge_cases.py)
at `e664b2b6a6279998ad2013afea408a5135660309` completed all
cases but failed in the summary reader. It expected one pair
per prior gap where the previous file grouped labels by gap.
The [corrected reader](../bench/vldb/component_flow/batch_edge_receipts.py)
at `4c81c1fecd6bc63d6b057fa8d710bb4e1cad817b` validates all
780 grouped labels. The two generated archives were byte-identical.
The [ordered evidence](../bench/results/runtime-accounting/flow/batch-edge.jsonl.gz)
has decompressed SHA-256
`f11eaa15f2ef83a217d494b3b28048548763574cc5290ffbd8e7b459ba1a6097`.

* The [profile checks](../bench/vldb/component_flow/batch_edge.py)
  cover 70,149 parameter settings and 1,025,799 feasible comparison
  intervals. There were 253 full-overlap intervals. Checks included
  838 preceding and 366 following feasible intervals.
* The 1,125 generated inputs supplied 3,375 direct bills.
  Every scan agreed with the independent interval walk. The
  exhibited comparison had optimal cost on 1,095 inputs. It cost
  more on 30 two-pulse parity examples. These are retained.
  In 13 finite coupled examples, G already exceeded max(A,C)
  times optimum even including startup.
* In the 2,176-cell [price grid](../bench/results/runtime-accounting/flow/batch-edge-summary.json),
  P strictly exceeded both other saturation terms in 38 cells.
  The new upper bound and the previous causal lower constructions
  match in 699 additional cells. The displayed sufficient condition
  holds in 692 cells. Altogether 2,095 cells now have matching
  causal deterministic bounds. Of the remaining 81, 36 have a
  narrower gap and 45 are unchanged. The largest remaining gap is
  1/5. Finite arithmetic verifies the envelope, while the proofs
  above justify the limiting prices.

```sh
set -eo pipefail
python3 -B -m unittest bench.vldb.component_flow.test_batch_edge
python3 -B -m bench.vldb.component_flow.batch_edge_receipts verify
python3 -B -m bench.vldb.component_flow.batch_edge_receipts replay
```

At the corrected generator revision use `batch_edge_receipts write`
with a fresh directory followed by `replay` with the same directory.
The installed regression tests also need the committed archive.
No bound here estimates elapsed time, live allocator bytes, spill
costs, positive-witness completion, or the behavior of a stateful
scheduler that carries previous fixed-posting evidence into a batch.
