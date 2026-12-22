# A reservation limit can change the best batching strategy

If the frontier's future sizes are known, a backward pass recovers a
factor-two search guarantee even when a later starting position allows
a **shorter** reach. With only current information, one unexpected
expansion can make every owner in a batch run separately. In that
model the singleton policy has the best possible deterministic
worst-case ratio without extra space. A small additional reservation
gives a continuum of stronger guarantees.

These are mathematical results for a proposed contract, separate from
the current [FIFO window implementation](runtime-window.md). The
[registration and before/after diagram](runtime-batch-cap-plan.md)
define the inputs and finite checks. No optimizer setting, allocator,
physical traversal or default changes here.

## Model and information

Use the [negative FIFO game](runtime-batch.md#model-and-exact-oracle).
The component is unsupported throughout. Every primary starts at cost
one. Each turn exposes all k fixed postings. A finite gap advances
each participating owner at cost one. An infinite gap ends the batch
without a movement. Owner order, queue discovery and postings are
immutable. Choosing a batch commits its full extent. It cannot be
resized after a first probe. The following bounds assume no further
work cutoff or allocator refusal.

After i owners, the nondecreasing readiness F(i) satisfies
i < F(i) ≤ N. Each discovered owner uses w bytes retained until
completion. During checking a batch of b ≥ 2 owners, temporarily
reserve sb bytes for their heads. Release this space before expanding
the owners. One owner alone uses a scalar register. N, w, s, the batch
cap h ≥ 1 and budget B ≥ wN are known. Under the comparator budget,

```text
c(i) = max(1, min(h, floor((B−wF(i))/s)))
f(i) = min(F(i), i+c(i)).
```

The offline comparison knows F and all lists, and may use the
[suffix dynamic program](../bench/vldb/component_flow/batch.py)
over i < j ≤ f(i). Its choices obey the same scan interface.
The learner has B+Δ bytes, Δ ≥ 0. Define

```text
d = max(1,min(h,⌊Δ/s⌋))
χ = 1 + ⌈(h−1)/d⌉.
```

At least d lanes fit whenever ready. In particular, adding a
second lane requires space for two heads. The free singleton
register and one heap slot cannot form a pair in this contract.

A causal learner sees the current frontier, past completed scans and
their outcomes. It may even know the fixed postings. It cannot inspect
the next owners' lists, their lengths or future expansion counts
before committing. Indistinguishable prefixes below refer to this
interface. An offline simulation can assign lists as a function of a
deterministic rule's choices, because those choices depend only on
information already fixed. The randomized lower bound instead uses
one distribution of inputs independent of all random choices.

## Knowing the profile

A capacity drop may make f decrease. For example take F =
(5,5,5,7,7,7,7), h = 3, w = 16, s = 8, B = 112. Forward saturation
cuts at 3,4,5,6,7, so a feasible comparator batch [2,5) overlaps
three learner batches.

When F is known, work backward from N. For each selected endpoint
choose its earliest feasible predecessor. Every predecessor exists
because singletons are feasible. For any three consecutive cuts
p < q < r, no start in [p,q) reaches r. Every comparator interval
therefore overlaps at most two of these batches. The
[separate probe and movement charges](runtime-batch.md#two-charges-for-the-largest-ready-rule)
give a factor of two for either request class, or 4/3 in total for
one fixed posting. Record first reach while scanning starts forward
to compute the predecessor table in O(N) time and O(N) extra words.
The accounting excludes both this table and the acquisition of F.
This is an information comparison, with no claim that a physical
search knows future discoveries for free.

## Causal deterministic bounds

**Fixed probes alone have exact ratio χ.** For the upper bound
choose the largest affordable ready batch at each step. Consider a
comparator batch [i,j) with j−i ≤ h. Its first overlapping learner
batch includes at least one owner from the interval. Each subsequent
start inside it sees F at least j, so advances by at least d or
finishes the interval. Hence at most χ learner batches intersect it.
This argument uses monotonicity of F even when f is nonmonotone.

Consider a comparator gap with m participating owners. Each learner
turn can be charged to a minimizing owner and a containing comparator
gap. At most one such turn per intersecting batch can be charged to
this gap. There are at most min(m,χ). The earlier two-movement proof
per owner still holds, including the single startup credit at infinity.
Thus the unit price ratio is at most

```text
[k min(m,χ) + 2m] / (k+m).
```

For χ ≥ 2 this increases up to m = χ and is nonincreasing thereafter.
The singleton policy separately guarantees S = h(k+1)/(k+h).
Choose the better guaranteed policy. At k = 1, the endpoint of
each occupied gap is fixed and movements are invariant under
grouping, so replace 2m by m in the numerator. Width one is exact.
For h ≥ 2 the resulting range for the deterministic minimax ratio is

```text
L = χ(k+1)/(k+χ)
L ≤ R ≤ U = min(S,χ(k+2)/(k+χ)).
R = L if d = 1 or k = 1.
```

### Concentrated drop

Let M = 3h owners be ready initially, and set N = M+⌈hs/w⌉,
B = wN. The frontier stays at M until a specific expansion, which
reveals every remaining owner. Before it, full batches are affordable
when ready. After it, the learner has capacity d and the comparator
has one lane.

A deterministic learner chooses a first width r without knowing
which expansion reveals the remaining owners. Put that expansion
on the last chosen owner, t = r−1. The comparator can start a full
h-owner batch at t. Give the owners

```text
t, t+1, t+1+d, t+1+2d, …      restricted to [t,t+h)
```

identical lists of q even keys. There are exactly χ of them.
All other lists are empty. Every fixed posting consists of the odd
successors. The first active owner runs in the learner's initial
batch, the others in distinct later batches. Even observing the
first postings cannot change this separation. The comparator covers
all active lists together. Fixed costs are χkq against kq. Total
costs are N+χq(k+1) against N+q(k+χ). As q grows the ratio tends
to L. With d = 1 we have χ = h, so L = S. This proves the exact
unaugmented price.

## A shift attaining the upper bound

Define u = h−1−(χ−2)d, so 1 ≤ u ≤ d. Suppose

```text
u ≥ 3        and        k² ≥ 2χ.
```

Then R = U = χ(k+2)/(k+χ). The following family forces an extra
movement per pulse in every sufficiently large learner group.
It needs at least two fixed postings.

### Forcing the first nonsingleton

Keep the preceding frontier construction and choose q large, with
Q = q². Fix the following keys and postings in advance, continuing
through index Q.

```text
xᵢ = 4i    <    tᵢ = 4i+1    <    yᵢ = 4i+2    <    sᵢ = 4i+3
posting 1       all tᵢ
posting 2       all sᵢ
any others      duplicate posting 2
g(xᵢ) = sᵢ                  g(yᵢ) = tᵢ₊₁
```

Give each initial singleton choice the same q keys x₀,…,x_{q−1}.
If the first h choices are all singletons, place the discovery jump
at the end of that prefix. Grouping the h owners together forces
ratio S in the limit. Under the stated conditions S ≥ χ(k+2)/(k+χ).
Indeed h ≥ 2χ and k(k+1)−χ ≥ k(k+2)/2, giving
h[k(k+1)−χ] ≥ kχ(k+2).

Otherwise place the jump at the end of the first nonsingleton batch.
A target comparison batch of length h starts at its last two owners.
These positions and the entire target fit in the initial M owners.
The comparator can reach the start by running the prefix alone.
Its earlier costs are O(hq), negligible relative to Q.

### Repaying nearly every extra movement

Let the learner intersect the target in m consecutive groups.
The first group has two target owners, and the remaining groups
have sizes at most d summing to h−2. Put a = number of one-owner
intersections. Use up to two active owners per group and leave all
remaining lists empty. For i = 0,…,Q−1 assign xᵢ and yᵢ to the
same owner, alternating the owner by parity of i inside each
nonsingleton group. In a singleton group use the sole owner every
time. Omit x₁ in the first group and x₀ in all later groups.

The comparison always sees xᵢ. It pays k+m per pulse since every
group contributes precisely one participating owner. In the first
learner group, x₀ starts a normal turn. The missing x₁ then forces
a turn at y₁. Every later learner group starts directly at y₀.
A yᵢ turn consumes that key and the next xᵢ₊₁, but leaves yᵢ₊₁.
This change of phase persists. A nonsingleton group makes two
movements on these turns except for the last pulse. A singleton
coalesces both into one. No knowledge of future group boundaries
is needed when assigning these lists following the learner's choice.

The learner's target work beyond startup is exactly

```text
[m(k+2)−a]Q − (m−a) − 1.
```

The first nonsingleton loses one extra movement at x₀. Making
the final y jump infinite deducts m more, without changing the
target's aligned cost. The limiting ratio against this feasible
comparison is at least

```text
P(m,a) = [m(k+2)−a] / (k+m).
```

### Counting small groups

Because h−2 = (χ−2)d + u−1 and u ≥ 3, write m = χ+z
with z ≥ 0. The remaining m−1 groups fit at most
(m−1)d − a(d−1) owners. Consequently

```text
a ≤ z+1+⌊(z−u+2)/(d−1)⌋.
```

For z = 0 no singleton is possible. For z > 0 the bound implies
a ≤ 2z. The inequality P(m,a) ≥ χ(k+2)/(k+χ) is equivalent to

```text
k(k+2)z ≥ (k+χ)a.
```

It follows from k² ≥ 2χ. This establishes the registered lower
bound against every deterministic policy using only the stated
observations. The lower construction is different for a different
deterministic policy. It gives no adversary that sees a private coin.

For example h = 8, k = 3 and four guaranteed lanes give χ = 3
and exact ratio 5/2. At eight bytes per head this corresponds to
32 extra bytes. The unaugmented price is 32/11. These values price
the frontier model and exclude scheduler CPU and working state.

## A sparse hidden jump against randomized policies

Let Δ = 0. Make M+h−1 owners ready initially and keep enough
undiscovered for the same capacity drop as before. Choose t uniformly
from 0,…,M−1. The expansion at position t reveals all remaining
owners. Give only the last a owners of [t,t+h) the identical
q-pulse lists from the concentrated family. Here 1 ≤ a ≤ h.
Every owner before t has an empty posting. The optimal cost is
N+q(k+a), attained by putting the h-owner interval together.

Fix the learner's coins and couple all inputs to the same sequence
of decisions on the pre-jump history of empty owners. A batch
committed across t has residual length r counting t itself. At
most its first overlapping active owners can share a turn. After
the jump only singletons are affordable. Thus the additional number
of active batches is exactly

```text
D(r) = min(a−1,h−r).
```

Each complete pre-jump group of width ℓ contributes all residuals
from 1 to ℓ to the average over possible t. The function D is
nonincreasing, so its mean there is at least

```text
D̄ = (1/h) Σ_{r=1}^h D(r) = (a−1)(2h−a)/(2h).
```

At most h−1 candidate positions are left in an incomplete final
group. The expectation over t is at least (1−(h−1)/M)D̄.
Averaging over coins gives the same lower bound. Some fixed input
therefore forces cost ratio at least

```text
1 + kq[1−(h−1)/M]D̄ / [N+q(k+a)].
```

Let M grow and let q/M grow. The limiting lower bound becomes

```text
1 + k(a−1)(2h−a) / [2h(k+a)].
```

On this restricted one-jump family the bound is sharp. A uniform
initial width in 1,…,h followed by full-width batches until the jump
makes r uniform for every fixed t. There is enough initial readiness
through the latest candidate's full window. This equalizes the cost
of all jump positions at the stated limit.

The strongest integer a is found by clipping and rounding on both
sides of √((k+1)(k+2h))−k. Differentiation gives a derivative
with sign (2h+1)k+2h−2ka−a². In particular, h = 16 and k = 1
give a = 7 and price 203/128, compared with 49/34 when all 16
owners are active. Sparse suffixes are harder to combine because
a batch crossing t may miss all the active positions. At fixed k
and h growing, choose a growing with a/h approaching zero. The
lower bound approaches 1+k, matching the universal singleton upper
bound in the limit. This does not establish the finite-width
randomized minimax value over unrestricted readiness profiles.

## Post-registration sharpening

The following analysis uses the same recorded compositions.
It was developed after inspecting the first panel.

For z > 0 and u ≥ 3 the counting bound in fact gives
a/z ≤ 1+1/(u−2). Up to z = u−3 the integral bound gives a ≤ z.
Above that point use d ≥ u to bound the extra quotient. Equality
occurs at z = u−2 with u−1 singleton parts and χ−2 full parts
of width d. Thus the width-two initial intersection construction
reaches the **raw** price χ(k+2)/(k+χ) on all post-jump compositions
exactly when

```text
(u−2)k² + (u−3)k ≥ (u−1)χ.
```

This criterion describes the shifted construction. A different
construction can give a stronger bound when it fails. The minimum
with S and the other proof arms still matter.

For all k ≥ 2, d ≥ 2, h ≥ 2, also consider a first target
intersection of width j = 1, or j = 2 when h ≥ 3. Wait for the
first nonsingleton as before, and choose the target start j slots
before its end. A one-owner initial intersection pays one movement
per pulse and is counted in a. Since j < h there is at least one
later group to supply x₁. For every j, minimize P(m,a) over all
ordered compositions of h−j into parts of sizes 1,…,d, including
the initial group when counting m and a. Call this value Pⱼ.
A policy that never selects a nonsingleton in the prefix still
pays at least S in the limit. Otherwise the target can use whichever
of these first widths gives the stronger guarantee. Hence the lower
bound becomes

```text
max(L, min(S, max over eligible j of Pⱼ)).
```

The [second checker](../bench/vldb/component_flow/batch_cap_discrete.py)
counts these compositions independently of the registration's
prefix recurrence. For p parts and b singleton parts, first choose
their b positions. Subtract two from every remaining part. The
number of ways to distribute the remaining sum is a coefficient
of (1+x+…+x^(d−2))^(p−b), evaluated by inclusion and exclusion.

## Verification, failures and limits

The [design](runtime-batch-cap-plan.md) was frozen at
`5727bf6ca2fdeaebdc073d171c434ce146a5e13d`. The
[generator and verifier](../bench/vldb/component_flow/batch_cap_verify.py)
at `0863abbc837effcb73bff6e5e0a10663134c3675` produced 19,460
[records](../bench/results/runtime-accounting/flow/batch-cap.jsonl.gz).
Regeneration matched all decompressed lines and the
[original summary](../bench/results/runtime-accounting/flow/batch-cap-summary.json).
The ordered SHA-256 was
`99fd9cd98153e2920e4c1defb9511a4a8a9141876cf2fd39d792352e3e530985`.

* All 16,330 profile settings passed both overlap bounds. Forward
  overlap reached three on 29 settings. The backward schedule
  used fewer batches on 29, tied on 13,771 and used more on 2,530.
  An overlap bound alone does not predict the number of batches.
* All 273 concentrated and 416 shifted posting cases matched the
  pulse calculations. The aligned comparator was optimal on all
  416 shifted cases. Direct scans charged 546 concentrated bills,
  1,248 shifted bills and 32,496 uncertain-jump bills.
* The 256 randomized curves include all active suffix widths.
  The nine finite horizon grids compare every pre-jump partition
  and phase on eight candidate positions. Every position met the
  uniform-phase equality.

The first summary aggregates 2,222,304 composition counts into
64,134 below, 12,990 equal and 2,145,180 above the raw shifted target.
It includes **formal k = 1 arithmetic**. A single posting cannot
realize the two-posting construction. The
[separate recount](../bench/results/runtime-accounting/flow/batch-cap-discrete.json)
retains that group without using it as evidence for the shift.

| Composition domain with u ≥ 3 | Parameter cells | Below | Equal | Above |
|---|---:|---:|---:|---:|
| Registered k² ≥ 2χ | 947 | 0 | 3,453 | 1,964,651 |
| Other k ≥ 2 | 43 | 4,954 | 1,407 | 108,945 |
| Formal k = 1 only | 66 | 59,180 | 8,130 | 71,584 |

Twenty-two of the 43 remaining multi-posting cells had at least
one loss. At h = 8, k = 2, d = 4 the two-owner first group followed
by parts 1,1,4 gives P = 7/3, below 12/5. We retain this obstruction.
It does not refute a guarantee restricted to k² ≥ 2χ.

Of 2,176 capacity and posting parameter cells, 391 had matching
separated and upper prices, 947 additional cells met the registered
shift criterion and 58 more closed under the separate composition
analysis. This leaves 780 with a gap between the exhibited bounds.
The largest remaining difference in this grid is 2/5. Finite
enumeration checks the arithmetic. The limiting claims follow
from the constructions as pulse lengths grow.

```sh
set -eo pipefail
python3 -B -m unittest bench.vldb.component_flow.test_batch_cap
python3 -B -m bench.vldb.component_flow.batch_cap_receipts verify
python3 -B -m bench.vldb.component_flow.batch_cap_receipts replay
python3 -B -m bench.vldb.component_flow.batch_cap_discrete |
    cmp - bench/results/runtime-accounting/flow/batch-cap-discrete.json
```

At the registered generator revision, use `batch_cap_receipts write`
followed by a fresh output directory and then `replay` with that
directory. The newer test file also checks the committed archive.

The model does not charge allocator overhead, the finite stack,
maintenance of the queue's index, the backward predecessor table,
posting compression, spill I/O, or work after a positive witness.
The goal is to isolate how **the timing of a reservation** changes
which requests can share a scan. Deploying a transient allocation
would additionally require real measurements of allocation failures,
cleanup, aborts, peak heap usage, withholding of memory from other
operators and the scheduler's own CPU time.
