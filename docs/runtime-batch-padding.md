# Choosing a few singletons on purpose

Always taking the largest available batch can amplify one sudden
drop in capacity. A counterintuitive response is to take **more**
small batches immediately after the drop. The known cost of an
extra fixed scan can buy a better bound on how many times owners
move across the edge of a comparison interval. The result concerns
a worst-case guarantee. On all 68 generated adversarial shifts for
the new rule, the previous saturation rule actually cost less.

The [registration](runtime-batch-padding-plan.md) fixes the new
trials and diagram. This work extends the
[causal reservation game](runtime-batch-cap.md). The finite parameter
grid was already available during design. The analysis retains
empty support, unit prices, full fixed-posting exposure and private
immutable posts. Widths are committed before inspecting the next
owners' primary lists. The learner is deterministic and can remember
completed scans. A comparison can see all lists and future discovery.
No engine setting changes here.

## A causal lower bound on a fully ready queue

For k ≥ 2 fixed postings and h ≥ 3 lanes, let

```text
r = 3 if h = 3 or k ≥ 3, otherwise 4
ρ = min(2, r(k+1)/(k+r)) = min(2, h(k+1)/(k+h)).
```

An arbitrary deterministic causal learner has worst-case price
at least ρ even on a fully ready queue with enough space for h
heads throughout. This closes the h = 3 case whenever d ≥ 2
since the [saturation bound](runtime-batch-edge.md) is two and
the singleton bound is h(k+1)/(k+h).

Use q even pulses from the [parity example](runtime-batch.md#two-adverse-families).
Both fixed posting patterns are chosen before play. A list has
color E or O, or is empty. In units of q/2 and ignoring startup,
a pure group of j nonempty owners costs k+j, with one extra
ordinary turn of k+j requests for E. A mixed two-endpoint group
costs exactly 2(k+2) units, even with empty internal owners.

Keep a current color and the length L of the open run of that
color. Start with L = 0.

* For a singleton choice, append one owner of that color.
* For a wider choice set n = 1 if L is nonzero modulo r and
  n = 0 otherwise. Give the first owner the current color only
  when n = 1. Leave all internal owners empty. End that run.
  Switch colors and give the last owner the new color. It starts
  the next run at length one.

This only uses the current committed width and earlier history.
A deterministic learner can be simulated against those choices
to produce a single fixed input. No future primary list is needed
for assigning an observed prefix. A learner that sees future
lengths or private coins would require a different argument.

Each pure run in the comparison is contiguous and can be covered
by J = ⌈(L+n)/r⌉ groups. Empty owners take separate singleton
batches. Let m be the preceding wider choice's activation bit or
zero for the initial run. Allocate k+1+m units to the last endpoint
of that earlier group and k+2 to every active first endpoint.
That split pays exactly 2(k+2) on a mixed group. Thus for each
completed run the learner and comparison have leading charges

```text
A = (k+1)L + m + (k+2)n,      D = kJ + L + n.
```

Then A−ρD ≥ m−n. Each full block of r contributes a nonnegative
amount by r(k+1−ρ) ≥ ρk. A nonzero residue x with n = 1 contributes,
after subtracting m−n,

```text
(k+1−ρ)x + (k+3−ρ) − ρk ≥ 2(k+2−ρ) − ρk ≥ 0.
```

The inequalities telescope. Allow the final incomplete run one
loss of at most ρk units, with its terminal bit n set to zero.
The E correction and startups cost O(N(k+r)) ordinary requests
on N owners. At least N/h owner groups have an active last key.
Grow N and q to make the endpoint and lower-order terms vanish
at fixed h,k. The lower price follows.

## A causal upper rule after one capacity drop

For the remaining argument use

```text
d = ⌊Δ/s⌋ ≥ 2,   χ = 1+⌈(h−1)/d⌉ ≥ 3,   u = h−1−(χ−2)d ≥ 3
a = u−1,         m = χ+a−1,             R = [m(k+2)−a]/(k+m).
```

Let S = h(k+1)/(k+h). Assume

```text
max(k,2+1/(k+2)) ≤ R ≤ min(S,k+1−1/(d−1),χ(k+2)/(k+χ)).
```

For earlier groups set χ′ = 1+⌈(h−1)/(d+1)⌉. If χ′ < χ require
χ′(k+2)/(k+χ′) ≤ R. Otherwise put u′ = h−1−(χ−2)(d+1) and require

```text
u′ ≤ 2,    (χ−1)(k+2)/(k+χ−1) ≤ R,
[χ(k+2)−(3−u′)]/(k+χ) ≤ R.
```

Under these sufficient conditions R is the **exact deterministic
causal minimax price**. Saturate until the first batch start c
where ⌊(B+Δ−wF(c))/s⌋ = d. Check the allowance before clipping
to readiness. Take a consecutive singletons there, or as many as
remain, then resume saturation. Since the comparison now has zero
heap lanes, it uses only scalar singletons from c onward. At most
one comparison batch starts before c and ends after c.

### Pricing a batch

Use the [interval charges](runtime-batch-edge.md#charging-a-shared-trigger-exactly-once).
A comparison interval with v participants costs k+v. If b
learner groups have assigned turns there, b ≤ v. Normal charges
are bounded by kb+2v. A single-owner learner batch can never
have two movements on the same comparison interval. Every such
assigned singleton saves one unit. A single-owner **intersection**
with a larger group saves the same unit if we transfer any extra
movement to the external trigger. Such a transfer is used below
only for the single exceptional batch whose neighbors overlap at
most two groups. A receiving interval gets at most one transfer,
costing at most 2+1/(k+2) times its own charge for v ≥ 2 and at
most two for v = 1. Infinity uses the same single startup credit.

To check the price R ≥ 2 it suffices to check v = b, since each
additional owner costs at most two. When testing an upper bound
one can also insert missing groups, even as singleton groups.
Each increases the numerator by at least k+1 and denominator
by one, and R ≤ k+1. Thus a successful check on the enlarged
bill implies the bound on every smaller exposed subset.

### Before the drop

Each full internal learner group has at least d+1 owners inside
a comparison batch ending no later than c. Its readiness already
covers that comparison batch. Thus at most χ′ groups intersect
it. If no drop occurs this argument covers the whole input.
For χ′ < χ the ordinary bound suffices. For χ′ = χ it suffices
unless all χ groups are needed. In that case the first internal
group has width at most d+u′. The comparator at this start has
capacity at most u′ ≤ 2, so all later comparison batches have
at most two owners. All earlier starts could fund full learner
width because the exceptional batch itself had length at least
(χ−2)(d+1)+2. Hence earlier comparisons overlap at most two groups.
At least 3−u′ edge intersections are singletons, giving exactly
the assumed bound by transfer. No other batch can need such a
transfer in this case.

### Crossing the drop

Suppose a comparison batch starts before c and ends after it.
Let p ≥ 1 learner groups cover its earlier prefix. They consume
at least 1+(p−1)(d+1) positions. If the later suffix has length
at most a, its owners are singletons and p ≤ χ−1. Adding missing
singletons and ordinary groups gives at most m groups with a
singleton deductions, as required.

Otherwise the suffix uses a singletons then consecutive groups of
width d, possibly ending with a partial group. Readiness covers
the entire comparison batch at every internal start. The total
number of groups is at most

```text
p+a+⌈[h−1−(p−1)(d+1)−a]/d⌉ = m + ⌈(2−p)/d⌉.
```

There are at most m unless p = 1. Even then m+1 is possible
only with the entire h positions used, one owner before c and one
in the last group. These two additional singleton intersections
can be charged by transfer. Every earlier comparison overlaps
at most two groups since the learner could afford h slots there.
All later comparisons are singletons. The enlarged bill is

```text
[(m+1)(k+2)−a−2]/(k+m+1) = [R(k+m)+k]/(k+m+1) ≤ R.
```

A prior exceptional batch would have limited this one's length
to two. Thus the two transfer arguments cannot conflict. Batches
starting at or after c need only the ordinary singleton estimate.
This proves the upper bound.

### Matching lower bound

Use the [shifted adversary](runtime-batch-cap.md#forcing-the-first-nonsingleton)
with first intersection width two. Repeated singleton choices
already give S. Otherwise let the learner form χ+z intersections,
z ≥ 0. The total number t of singleton intersections satisfies

```text
t ≤ z+1+⌊(z−u+2)/(d−1)⌋.
```

This is the bound from fitting h−2 owners in the remaining
χ+z−1 groups. Let z₀ = u−2. At z = z₀ there are at most
a = z₀+1 singletons, giving price at least R. Equality uses
a singletons and χ−2 full d-groups after the first two owners.
For z < z₀ the integral bound gives t ≤ z, so it suffices
that both χ(k+2)/(k+χ) and k+1 are at least R. For z > z₀
write δ = z−z₀. The shifted numerator increases by at least
δ(k+1)−⌊δ/(d−1)⌋ over the value at z₀. This covers the δ
additional units of denominator since R ≤ k+1−1/(d−1).
All learner responses therefore give the stated lower limit.

## Reproduction and negative cases

The frozen plan was
`2ce55a5d7a482c7f1876617315a5c77a3e84dadd`. The
[generator and ordered verifier](../bench/vldb/component_flow/batch_padding_receipts.py)
at `45a8c03f1ca95e7965dc9a3100aa18102caac42e` produced
[8,752 records](../bench/results/runtime-accounting/flow/batch-padding.jsonl.gz)
with ordered SHA-256
`2a8986c2ce1c478ba2d849e2630f21b646c26cbd4ae3c98755c948d8509aa2d0`.
An independent regeneration agreed line by line.

The [summary](../bench/results/runtime-accounting/flow/batch-padding-summary.json)
checks all 2,176 earlier prices. The causal color proof closes
30 cells. The deliberate-singleton conditions hold in 17 cells,
15 newly closed. This gives 2,140 equalities and 36 still open.
The finite checks include 2,735 crossing geometries, 25,891 active
group and singleton count combinations, 38,850 ordered response
compositions and 11,659 direct bills. The pure comparison was
optimal on 3,392 of 3,705 color examples and more expensive on
the other 313. Its feasibility suffices for the lower proof.

Every one of the 68 identical-key controls paid more under the
new rule, doubling fixed seeks. **All 68 shifted examples created
against the new rule also paid more than saturation.** After
seeing that result we performed a [reciprocal check](../bench/vldb/component_flow/batch_padding_pair.py)
on the earlier saturation adversary for the same parameters.
The new policy then cost less in 51 cases and tied in 17. The
[separate result](../bench/results/runtime-accounting/flow/batch-padding-pair.json)
retains both directions and their ordered commitment.

For h = 8, k = 2, d = 4 the guarantee improves from 12/5 to 7/3.
With 16 finite pulses and the common startup, the new rule cost
249 against 185 on its own shifted input and 201 against 216 on
the earlier saturation construction. These are abstract charges
on selected adverse inputs. They supply no evidence of a better
average or a production-policy recommendation.

```sh
set -eo pipefail
python3 -B -m unittest bench.vldb.component_flow.test_batch_padding
python3 -B -m bench.vldb.component_flow.batch_padding_receipts replay
python3 -B -m bench.vldb.component_flow.batch_padding_pair |
    cmp - bench/results/runtime-accounting/flow/batch-padding-pair.json
```

To regenerate from the pinned generator use
`batch_padding_receipts write` with a fresh output directory and
`replay` with the same directory. Tests and reciprocal analysis use
the committed evidence. The model excludes positive witnesses,
partial exposure, real allocation failures and elapsed time.
