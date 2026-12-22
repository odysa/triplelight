# Two expensive groups can be forced without knowing the suffix

For **h = d+2 ≥ 5** and **k = 2 or 3**, every deterministic causal
policy has worst-case price at least

```text
P = [5(k+2)−1]/(2k+5) = 19/9 or 24/11 respectively.
```

The [saturation upper bound](runtime-batch-edge.md#exact-price-of-saturation)
attains this limit. Thus, in this range, scanning the largest ready
batch is minimax even with full feedback from earlier completed groups.
The result closes 24 of the 36 cells left by the
[previous analysis](runtime-batch-padding.md). The
[plan and diagram](runtime-batch-sponsor-plan.md) specify the test grid.

## What the policy can observe

Use the [negative reservation game](runtime-batch-cap.md#model-and-information).
A comparison at byte limit B knows all primary and fixed postings and
the readiness array F. A causal learner at B+Δ can know the fixed
postings, the current frontier and all earlier scans. It commits
a batch **before** inspecting those owners' primary keys or lengths
and before learning their expansions. Neither side shares scan state
between batches. Each owner pays one startup. A turn seeks all k fixed
postings at the minimum head x and advances every primary head below
the greatest returned key g(x). Each moving owner pays one. All
examples below have empty support and finite g at every primary key.

Simulate an arbitrary deterministic rule offline. At each decision
the construction has already fixed the learner's observations. Lists
assigned within its next chosen batch, and the new readiness counts
revealed after it, leave those observations unchanged. This produces
one immutable input for that rule. It gives no randomized lower bound.

## Two opportunities to wait

Take N = 6h+⌈h/2⌉, 16 bytes per retained owner, eight per temporary
head, B = 16N and Δ = 8d. Use zero-based half-open ranges. Let q
grow and set Q = q². The fixed postings are 2 and 6 modulo eight
up to 8Q+6 inclusive, repeating the second for k = 3. Define

```text
xᵣ = 4r,   yᵣ = xᵣ+2,   zᵣ = xᵣ+4
g(xᵣ) = g(yᵣ) = xᵣ+6,   g(zᵣ) = xᵣ+10.
```

An even or odd sequence uses the Q indices of that parity in
0,…,2Q−1. Use two types of assignment.

* A single owner with xᵣ,yᵣ on one parity pays Q(k+1) alone.
* A wider group alternates its parity's xᵣ,zᵣ pairs between two
  owners, omitting the very first x. Each trigger zᵣ moves its own
  head and consumes the next pair's x without consuming that pair's z.
  The final turn moves only one head. This costs Q(k+2)−1.
  On a comparison turn at xᵣ both keys of that pair are on **one**
  owner and fit below g(xᵣ), costing one movement.

F(i) = i+h initially. Assign each of the first t consecutive
singleton groups q keys 8j for j = 0,…,q−1. If t reaches h, set
F(h) = N and drain empty owners thereafter. The comparison can group
all h, so the limiting price is at least S = h(k+1)/(k+h) ≥ P.

Otherwise let the first wider group end at b. Assign its last two
owners the alternating even pairs. Keep F(i) = i+h through i = b−2,
then hold it at b+h−2. In particular the comparison can start at b−2
with h ready. The learner now sees L = h−2 more owners. Assign each
singleton it takes here the even x,y sequence.

If it takes all L separately, expose N and drain empties. The
comparison groups [b−2,b+L), aligning one alternating owner per pulse
with all L singleton owners. Dividing the two bills by Q and taking
q to infinity gives at least

```text
[k+2+L(k+1)] / [k+1+L] ≥ P.
```

Both inequalities for the waiting branches follow at h = 5 by
substitution and the left sides increase in h. Startups and the
cost of fewer than h initial singleton groups are O(1+q) in this
branch, with parameters held fixed.

## When another wider group appears

Suppose s ≤ L−2 of the intervening owners ran separately. The next
wider group ends at o+1, with o < b+L. Assign its final two owners
o−1 and o the even and odd x,y sequences respectively. Leave every
other list in that group empty. Hold F unchanged up to but excluding
o, set F(o) = o+h and reveal N at o+1. This commits no information
before the wider group's start. With the chosen N both full capacities
fit before the drop. Afterwards the comparison has a scalar register
and the learner has d lanes.

The second wider group interleaves the parities. Its first x₀
consumes x₀,y₀,x₁, leaving y₁. Every later yᵣ except the last
consumes xᵣ₊₁ while leaving yᵣ₊₁. Its bill is 2Q(k+2)−1.

Use comparison batches [b−2,o) and [o,o+h), which are feasible
since o−b+2 ≤ h−1. The latter meets m learner groups, a of them
in a single owner, counting the first intersection at o. The
remaining h−1 owners may be partitioned in **any** parts of size
at most d. Assign an odd x,y sequence to each one-owner part and
alternating odd x,z pairs to each wider part, when the rule commits
that group. If its last group continues past o+h, assign the extra
owners empty lists. All unspecified primaries are empty.

In each even comparison interval the first batch moves one owner
from the alternating sequence, s waiting owners and o−1. On odd
pulses the second moves one owner from each of its m intersections.
Omitting startups and the identical initial t singleton costs gives

```text
learner       Q[(m+2)(k+2)−a+1+s(k+1)]−(m+2−a)
comparison    Q[2k+m+2+s].
```

Write m = 3+z. The suffix covers d+1 owners in m−1 parts,
so (a−1)(d−1) ≤ (z+1)d−1. Equivalently
a ≤ 2+z+⌊z/(d−1)⌋. At s = z = 0 the leading ratio is at least P.
Replacing s or z by a larger value preserves this inequality because
k+1 ≥ P and k+2−P ≥ 1+1/(d−1). The inequality is uniform over
the rule's choices as q grows. A still cheaper comparison can only
strengthen the lower bound.

## Checks, failed extensions and reproduction

The [generator](../bench/vldb/component_flow/batch_sponsor_receipts.py)
at `75e965c9a12e944738bc701dc17bfac92599226d` followed registration
`96991e91fce8649de04f31cb6900e87612426021`.
The [archive](../bench/results/runtime-accounting/flow/batch-sponsor.jsonl.gz)
contains 230,100 records, with decompressed ordered SHA-256
`1db8696700e7379276f5edab22f9932ead406ab562ce0eadda41099b7b73cef9`.
A complete regeneration agreed line by line.

The [summary](../bench/results/runtime-accounting/flow/batch-sponsor-summary.json)
checks 2,176 prior prices, all 38 strict coupling cases and 226,800
prefix geometries. The 1,179,204 suffix compositions counted with
multiplicity over parameter and waiting choices include 38 below
the desired target outside the theorem. At h = 4, k = 3, d = 2
the second waiting price is 13/6 < 24/11. At h = d+3 with d ≥ 3
and k = 2, waiting zero then taking parts (1,1,d) gives 11/5 < 20/9.
These leave 12 open cells. Two other failures are already settled by
different arguments. The grid now has 2,164 equalities.

For 1,086 small inputs the replay compared three direct bills per
input, checking the predicted learner cost, the displayed comparison
and the optimum. The comparison matched the optimum 554 times and
cost more in 532. In 440 cases the last learner group crossed the
target boundary. Prefixes with identical choices were checked for
identical observations. The scans test finite arithmetic and
causality. They do not establish the limit by themselves.

```sh
python3 -B -m unittest bench.vldb.component_flow.test_batch_sponsor
python3 -B -m bench.vldb.component_flow.batch_sponsor_receipts replay
```

Use `batch_sponsor_receipts write` with a fresh output directory
to generate a separate archive. No physical allocation, storage
workload, positive witness or elapsed time is modeled here.
