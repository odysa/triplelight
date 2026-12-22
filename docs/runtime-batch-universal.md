# The exact deterministic price for any reservation width

In the [negative posting game](runtime-batch-cap.md#model-and-information),
**three policy families suffice for all parameter values**. Choose
among scanning one owner, saturating the available width, and taking
one short run of single-owner scans at a capacity threshold. The
choice takes a constant number of integer operations. Earlier list
feedback cannot improve its worst-case guarantee.

Consider N ordered owners with private primary postings and k fixed
postings. Each batch starts its owners, then repeatedly seeks every
fixed posting from the least current key and advances the affected
owners. Every individual seek costs one. Support is absent and
the batch must finish before changing its extent. The learner sees
the current nondecreasing ready prefix F(i), plus all prior scans
and possibly the fixed lists. It cannot see any next primary posting,
length or expansion before committing. The comparison sees everything
and respects the same ordering and scan interface. State is private
to a batch. The ratio is the supremum over finite inputs, including
budgets, at the stated h, k and d. The entire theorem is about these
mathematical request costs. It excludes early positive answers,
randomized strategies, memory outside this contract and elapsed time.

## Selector

A retained owner costs w. Temporary heads cost s each, except for a
free scalar cursor used alone. At prefix i the comparison has budget
B ≥ wN and may take at most F(i)−i ready owners, with capacity

```text
c(i) = max(1, min(h, ⌊(B−wF(i))/s⌋)).
```

The learner has B+Δ and observes its raw allowance
`λ(i) = ⌊(B+Δ−wF(i))/s⌋` before clipping to h, readiness or the
scalar minimum. Use

```text
d = max(1,min(h,⌊Δ/s⌋)),       χ = 1+⌈(h−1)/d⌉
S = h(k+1)/(k+h).
```

For d = 1 or k = 1 the price is χ(k+1)/(k+χ). Use singletons
at d = 1 and saturation at k = 1. For k,d ≥ 2 with χ = 2 use the
better of S and two, by singletons and saturation respectively.

Otherwise k,d ≥ 2 and χ ≥ 3. Define

```text
r = χ−2,     a = h−2−rd ∈ [0,d−1],       m = χ+a−1
A = (χ−1)(k+2)/(k+χ−1)                   Q = χ(k+2)/(k+χ)
C = [χ(k+2)−(2−a)]/(k+χ)                 P = [(χ+2)(k+2)−(2−a)+1]/(2k+χ+2)
R = [m(k+2)−a]/(k+m).
```

Take the smallest guaranteed price in the applicable row.
Any tie is permissible.

| Conditions | Singletons | Saturation | Scalar run |
|---|---:|---:|---:|
| a ≤ 1 | S | max(A,C,P) | See exception |
| a ≥ 2 | S | Q | R when R ≤ min(S,Q) |

The exception is k = 2, χ = 3, a = 1 and d ≥ 3. Include the
[one-scalar guarantee](runtime-batch-scalar.md) of 11/5 at the
first λ(i) = d. Elsewhere in the first row use the ordinary two
choices.

For the second row the complete implementation is as follows.

```text
saturate → first λ(i) ≤ τ → take a singletons, or stop at N → saturate
           d+⌊(a−2)/r⌋ ≤ τ ≤ d+a
```

Every integer in the interval works. The left endpoint is the
**latest** guaranteed trigger in this family when R is strictly
best. Choosing a smaller threshold can miss the drop altogether.
We do not claim the right endpoint is maximal.

## Lower bound from the first wide choice

The one-posting and one-lane results follow from
[movement invariance and concentration](runtime-batch-cap.md#causal-deterministic-bounds).
At χ = 2 use the [run lower bound](runtime-batch-padding.md#a-causal-lower-bound-on-a-fully-ready-queue)
for h ≥ 3. When h = 2 two identical lists on opposite sides of
the first cut give S by the
[initial-width adversary](runtime-batch-cap.md#concentrated-drop).

For larger χ we use that adversary with the first two positions of
the target placed at the **end** of the learner's first nonsingleton.
Taking h initial singleton groups already pays S in the limit.
Otherwise the first wider group is followed by a drop to d lanes.
The remaining h−2 owners split into arbitrary nonempty parts of
size at most d. For M intersections including the initial pair
and t singletons, the [shifted pulses](runtime-batch-cap.md#repaying-nearly-every-extra-movement)
force at least

```text
[M(k+2)−t]/(k+M).
```

Always using singletons after that initial pair gives
`L = [(h−1)(k+1)+1]/(k+h−1)`. Comparing L with S, the sign
of the difference is the sign of h−k².

**a ≥ 2.** Write M = χ+z. There are r+1+z parts of total size
rd+a. Each singleton uses d−1 units of unused space, so

```text
t ≤ z+1+⌊(z+1−a)/(d−1)⌋.
```

For z < a−1 this gives t ≤ z. The lower price is then at least
min(Q,k+1), since each added denominator unit contributes at
least k+1. For z ≥ a−1 the shifted numerator lies on or above the line
of slope k+1−1/(d−1) through its endpoint values at M = m and
M = h−1. Indeed each further step adds k+1 before subtracting
the floor term, which grows by at most (z+1−a)/(d−1) in total.
Those endpoints give R and L. A ratio of affine functions with
positive denominator has its minimum at an endpoint.

If h ≥ k² then L ≥ S. Otherwise h ≥ 3χ−2 gives L ≥ Q, since

```text
[k(k+1)−χ](h−1−χ) ≥ (χ−1)(k+χ).
```

Here k(k+1)−χ ≥ k+χ and h−1−χ ≥ χ−1. In either case we obtain
min(S,Q,R). This argument permits every response to the observed
prefix, including feedback-dependent choices.

**a = 0 or 1.** The [boundary theorem](runtime-batch-edge.md#consequence-for-choosing-a-policy)
already gives C when k²+2−a ≥ 2χ and C ≥ P. If the first
condition fails then h ≥ 2χ−(2−a) > k² and L ≥ S. For a = 0
there are at least r subsequent parts. Starting at M = χ−1
the singleton bound is
`t ≤ z+⌊z/(d−1)⌋` for z additional parts. The same endpoint
line now gives min(A,L), with A > C. For a = 1 use the earlier
bound from z = 0, giving min(C,L). If A > C in this last case,
χ > k(k+1)+1, implying C > k+1 > S. Thus these lower bounds
suffice whenever C ≥ P.

The sign of C−P is the sign of

```text
χ(k²+2k−1)−(2−a)(k+2)−2k²−5k.
```

The negative cases are exactly χ = 3 with k = 2, or χ = 3 with
k = 3 and a = 0. For a = 0 use the
[two-event lower bound](runtime-batch-sponsor.md) at d ≥ 3.
At d = 2 the two-posting case gives two by the boundary argument
and S, and the three-posting case uses
[unequal waits](runtime-batch-stair.md). For a = 1 and k = 2
the shifted endpoint gives min(S,C), which is S at d = 2
and [11/5](runtime-batch-scalar.md) thereafter.

## Why the threshold works

It remains to prove the second-row scalar upper guarantee. Suppose
a ≥ 2 and R ≤ min(S,Q). Write K = k(k+1) and T = K+1−χ. Then

```text
R = k+1−T/(k+m),      A = k+1−T/(k+χ−1).
```

Since S < k+1, T is positive and A ≤ R. The condition R ≤ Q
gives (a−1)T ≤ k+m and therefore R ≥ k. We also have
R ≥ 2+1/(k+2). For k ≥ 3 this follows from R ≥ k, and for
k = 2 from χ ≥ 3 and a ≥ 2, giving R ≥ 7/3.

Let c mark the first learner batch start with λ(c) ≤ τ, or the
end of the input if there is none. The following arguments use the
[interval charges and transfer rule](runtime-batch-edge.md#charging-a-shared-trigger-exactly-once).
For one comparison interval I with v participants, charge k+v.
With b assigned learner turns the basic bill is kb+2v and b ≤ v.
One true scalar with an assigned turn saves one movement. A group
meeting the comparison in one owner can also save one if its
incoming movement is transferred to the external triggering
interval. The same accounting uses one startup credit per
participating owner at infinity. Other startups match directly.

For a bound R ∈ [2,k+1], one can check v = b and all available
groups assigned. Removing an extra participant saves at most
two from the numerator while removing one from the denominator.
Conversely inserting a missing group at v = b adds at least
k+1 per unit of denominator even when it is a scalar. For a
boundary transfer only the *actual* assigned groups can require
external payment.

### Comparisons ending by c

Every full internal group has width at least τ+1 since it has
enough ready owners for the comparison's entire remainder.
Up through χ−1 groups the bound A suffices. Meeting χ groups
requires r internal groups, leaving at most

```text
h−2−r(τ+1) = a−r(τ+1−d) ≤ 1
```

positions beyond the two mandatory edge owners. This rules out
any further groups and gives at least one single-owner edge. With
χ assigned turns transfer the extra incoming movement there.
The local bound becomes

```text
[χ(k+2)−1]/(k+χ) = k+1−T/(k+χ) ≤ R.
```

Such a comparison had width at least r(d+1)+2. The learner could
therefore afford h at any earlier start, so every earlier
comparison meets at most two groups. Its receiving interval costs
at most 2+1/(k+2) times its own bill, using the single-receiver
bound and the direct one-participant estimate.

The first internal group had at most d+a positions, since even
the other r−1 internal groups need at least d each. It ended
before exhausting the ready comparison. Thus the comparison
capacity there, and forever after, is at most a < d. Every
later comparison has at most a owners. Those meeting no true
scalars need only the two-group estimate. Those meeting the run
can touch at most one other group since the run has length a.
Even a final truncated run at the end obeys this property.
Including one received movement, their bill is at most

```text
[(k+1)a+2]/(k+a) ≤ R,
```

since T ≤ K−2 and k+m ≥ k+a. The same argument covers any
comparison starting at or after c, where base capacity is at
most max(1,τ−d) ≤ a.

### A comparison crossing c

At most one comparison crosses c. Suppose p learner groups
cover the part before c. Its length is at least
1+(p−1)(τ+1). If the remaining length is at most a, then p ≤ r+1 = χ−1.
Indeed r+1 internal earlier groups plus both edges require at
least (r+1)(d+1)+2 > h positions. Padding missing true
singletons up to a and earlier groups up to χ−1 therefore gives
at most m groups with a deductions.

Otherwise the crossing includes all a true scalars. The total
number of groups is at most

```text
p+a+⌈[h−1−(p−1)(d+1)−a]/d⌉
  = m+⌈(2−p)/d⌉.
```

With at most m groups the standard bill gives R. An additional
group requires p = 1 and every available position. The crossing
starts with one owner before c and finishes with one owner
after r full groups of width d. Transfer at both single-owner
edges. Their recipients see at most two groups earlier and scalar
comparisons later, since the entire h positions were affordable
at the crossing's start and the first width-d internal group
leaves fewer than two comparison heap slots. The resulting bill is at most

```text
[(m+1)(k+2)−a−2]/(k+m+1)
 = [R(k+m)+k]/(k+m+1) ≤ R.
```

An earlier χ-group case already forces later widths to be at
most a and cannot coexist with this one. Each receiving interval
can receive only once because it shares only one boundary group
and only one trigger in that group can be assigned to it.

### Why a later trigger is unsafe

Set w₀ = d+⌊(a−2)/r⌋. Hold 3h owners ready through the first
learner group of width h, then reveal the remainder. Use N large
enough to allow h initially, B = wN+s(w₀−d), Δ = sd. The
learner now has exactly w₀ lanes forever. Any threshold below
w₀ misses the trigger. A shifted comparison starts two owners
before the cut and spans h. The suffix has r complete w₀ groups
and a residual of a−r(w₀−d) ∈ [2,d−1]. The full charge Q
therefore applies in the limit. This establishes the sharp lower
endpoint whenever R < min(S,Q).

## Reproduction and limitations

The [plan](runtime-batch-universal-plan.md) was frozen at
`d62ed3058fba55fd0c577448daca3ccc5748b835`. The
[selector](../bench/vldb/component_flow/batch_universal.py),
[independent response calculations](../bench/vldb/component_flow/batch_universal_checks.py)
and [scan panel](../bench/vldb/component_flow/batch_universal_cases.py)
at `bd49c2b12bda310ac5a64e33e4dd159452242188` produced the
[ordered archive](../bench/results/runtime-accounting/flow/batch-universal.jsonl.gz).
Full regeneration matched decompressed SHA-256
`d59c3bd77f045fa228597c208aa5c2d5bae83c4ffa579236e3a668cac9616142`.

The [summary](../bench/results/runtime-accounting/flow/batch-universal-summary.json)
retains all 2,176 earlier prices. Over 148,992 grid labels,
saturation alone had the smallest listed guarantee in 143,184,
singletons in 4,873 and the scalar run in 708. The 227 remaining
labels had tied guarantees. This uniform integer grid carries no
workload frequencies. Two additional cases give the intervals
25–30 at (104,2,24) and 32–42 at (134,2,30). The 619 strictly
optimal multi-scalar cases including those two give 2,365 tested
thresholds and 430,457 crossing geometries. In 75 cases the
lower endpoint exceeds d.

In the finite scan panel the exact-d rule and the lower endpoint
differed on only one of 11 profiles. Comparing that endpoint with
the exact-d rule across all 220 inputs gives six improvements,
12 losses and 202 ties. Comparing it with saturation on the
44 inputs aimed at saturation gives nine improvements and 35 ties.
On the 44 reciprocal inputs aimed at the lower endpoint it instead
gives 12 losses and 32 ties. There are 1,320 direct scan bills.
The feasible comparison tied the optimum in 206 inputs and cost
more in 14. No average-case improvement follows from the theorem.

```sh
python3 -B -m unittest bench.vldb.component_flow.test_batch_universal
python3 -B -m bench.vldb.component_flow.batch_universal_receipts replay
```

To generate an independent copy, replace `replay` with `write`
and a fresh directory. This audit supplements the symbolic
argument. The unrestricted domain claim does not extrapolate from
the finite sample.
