# A storage budget for all terminal-frame resets

This [follow-up](pos-sweep-protocol.md) separates two questions.
Can any strictly neutral subset of POS descriptors save storage on
every sorted key scan? How much storage could be saved under a
combined charge over a **complete** sorted sweep, with arbitrary
boundary resets? The second criterion permits individual losses.
Neither criterion models real query time.

Use the [same single-holder read model](pos-wd-carry.md).
A key needs a contiguous interval of ranks, at one primary request
per capped group. A retained terminal frame may remove the first
rank from the next request. Every reference costs one separate
donor call and its full donor length on every actual use. Even
if two ranks reference the same donor, the two charges are
independent. The local length `Lᵢ` lies in 27–6,171 B, the
descriptor length is 22 B, and the saving is `sᵢ=Lᵢ−22`.
Physical order agrees with logical order. Keep the primary cap
`C=262144`. Feasible changes to the POS payload leave the directory
and the other files unchanged.

```mermaid
flowchart LR
    subgraph Strict
      A[Active key intervals] --> B[Single-rank contact tests]
      B --> C[Separate and clipped eligibility]
      C --> D[Per-key capacity certificate]
      D --> E[Maximum-weight path matching]
    end
    subgraph Priced
      F[Independent donor charges] --> G[Worst internal resets by rank]
      G --> H[Zero debit and relaxed primary budgets]
      H --> I[Three radix passes]
      I --> J[Feasible integral prefix and fractional bounds]
    end
    E --> K[Independent scan and per-key charges]
    J --> K
```

## Strict call neutrality is hereditary

For one key consider the separate scan and the scan clipped by
one rank if its first frame is also the terminal frame of the
preceding key. These cover every possible service of the key on
any increasing subsequence without repetition. In particular, if
a nonadjacent earlier key shares its first frame, all intervening
keys are in that frame too.

Adding a descriptor cannot increase primary calls. It can save
at most one per occurrence by the [half-cap lemma](pos-stream.md).
Undo the substitution inside the group containing that occurrence
and keep the expanded frame with the shorter side. The larger
side needs at most one new request. Both the shorter side and
the expanded frame individually occupy at most half a cap. Since
a descriptor also adds a donor call, total calls are nondecreasing
by set inclusion on each key and mode. A clipped-away occurrence
changes neither charge.

It follows that every subset of a call-neutral layout is itself
call-neutral. In particular every selected rank must individually
save **one** primary call on each key and mode that still touches
it. Eligibility requires all those intervals to exceed the cap.
A rank touching three or more keys has an interior singleton
with no possible primary saving. A rank touching two can be
eligible only at a shared boundary of consecutive active keys.

### Linear individual test

Fix an active interval and one candidate middle frame. The
prefix before it costs `p` groups and the suffix after it costs
`q`. Let `x` be the width of the last greedy forward group in
the prefix and `y` the width of the first greedy backward group
in the suffix. Omit nonexistent sides. When the middle width is
`w`, the minimum group count is

```text
p + q + 1 − max |Z|
Z ⊆ {left, right} present at this position
w + [left in Z] x + [right in Z] y ≤ C.
```

**Proof.** The group containing the middle frame can take one
tail of the prefix and one head of the suffix. Removing one such
piece can remove at most one group on its side, since it fits
one group itself. To remove the last group of a prefix, at
least `x` bytes must be taken. After `p−1` groups greedy forward
packing has covered the longest possible prefix. The symmetric
minimum for the suffix is `y`. Conversely those exact fragments
can be attached to the middle and the remaining groups left
unchanged. ∎

One prefix pass stores the count and tail length at each position.
A reverse pass keeps the corresponding suffix values, checks that
the formula recovers the original count, and tests width 22.
Repeat on the clipped suffix when applicable. This gives all
individual tests in time linear in the active ranks, including
shared boundaries, without constructing a separate modified
sequence for each candidate.

### A capacity certificate and exact matching

An uncut key of width `W` originally needs `k` groups. Let `S`
be its largest candidate saving. Selecting `r` references while
keeping calls neutral requires `k−r` primary groups. It follows that

```text
W − r S ≤ (k−r) C
r ≤ floor((k C − W) / (C − S)).
```

Intersect this limit with the number of eligible ranks. If every
key can take at most one, then the individual tests are sufficient
whenever no two selected candidates touch the same key. The
condition is exact because there is no interaction between
different keys' primary partitions. To require byte neutrality
as well, exclude any rank whose donor costs more bytes than it
saves. No other choice in the same key can compensate that loss.

Number the active keys in order. An eligible rank uses one key
or two consecutive keys. Keep the best single-key saving `uⱼ`
at each position, zero if absent. Let `bⱼ` be the eligible bridge
saving between `j−1` and `j`. Then the best prefix score obeys

```text
D₀ = 0
Dⱼ = max(Dⱼ₋₁ + uⱼ, Dⱼ₋₂ + bⱼ)
```

with the second option omitted when unavailable. A bridge covers
both last keys. Otherwise the last key is independent. This is
ordinary path matching after the eligibility reduction. If the
capacity certificate leaves a possible multiple incidence, the
worker reports the restricted matching and an upper bound from
summing per-key capacities, explicitly allowing double counting
of boundary ranks in that upper bound.

## Worst price over all resets

Value a read at bytes plus `c` per request, with `c ≥ 0`.
For each chosen descriptor set `vᵢ = dᵢ + c − sᵢ`, where `dᵢ`
is the donor length. Let `mᵢ` be its key multiplicity. Excluding
primary request savings, the **exact maximum** extra charge
over all reset patterns is

```text
W(X) = Σᵢ∈X max(vᵢ, mᵢ vᵢ).
```

**Proof.** With no resets each rank is served once. For each
reset at an internal boundary of a rank, that rank is served one
more time. Two consecutive key intervals share at most one frame,
so no boundary is internal to two ranks. Thus a reset at a positive
`vᵢ` boundary never forfeits a saving at another rank. Cut every
positive boundary and retain every negative boundary. ∎

Checking only the independent and uninterrupted endpoints would
be unsound. In the [two-rank example](pos-wd-carry.md), both
endpoints save bytes, respectively four and two. Resetting only
at the positive boundary adds seven. This is also preserved in
the [tests](../bench/vldb/packed_study/test_pos_sweep.py).

Let `P` be the sum over keys of the larger primary call saving
across their two service modes **using every eligible descriptor**.
This upper-bounds primary savings of any selection because
shortening preserves feasibility of every prior grouping. For
the true worst extra charge `E(X)` including primary calls,

```text
W(X) − cP ≤ E(X) ≤ W(X).
```

Use the realizing resets for `W` for the lower bound. For the
upper bound, primary savings are always nonnegative. Thus
`W ≤ 0` suffices for no excess and `W ≤ cP` is necessary.
The verifier also computes the exact worst charge for a given
placement. At each key, compute both contact costs by revisiting
its full interval and its clipped suffix. Add their maximum.
This is attainable because an earlier reset never changes
the terminal rank available at the following boundary. A key
served entirely from the held frame retains that same frame.

## Near-optimal storage with a bounded radix search

Include all ranks with `vᵢ ≤ 0`. They strictly improve storage
and can never hurt a per-key combined charge. The sum of their
negative costs gives credit `B`. Every remaining item has positive
weight `wᵢ=mᵢvᵢ` and benefit `sᵢ`. The sufficient and necessary
budgets above reduce to ordinary knapsack capacities `B` and
`B+cP`. A fractional fill in order of increasing `wᵢ/sᵢ` upper
bounds the best integral benefit at either capacity. The worker
finds both fractional boundaries without sorting the items.

For `S=6149`, two distinct fractions with denominators at most `S`
differ by at least `1/S²`. Therefore `floor(wᵢ S² / sᵢ)` gives
the exact ratio order with exact ties. Extending the denominator
range by even one can invalidate this scale. An initial unit
test passed the out-of-range denominator 6,150 and exposed a
collision. That case remains a negative control. At the declared
prices through 256, `sᵢ ≥ 5`, `mᵢ ≤ 256` and `dᵢ ≤ 12342`
keep every key below `2⁴⁵`.

At each of three 15-bit passes accumulate total weights and
benefits in the next digits of at most two active prefixes.
Commit complete buckets up to the fractional item and refine
the boundary bucket. All items in the final bucket have the
same ratio, so its fractional contribution follows by one
integer division. Round down the bound. Choose a feasible prefix
at the sufficient budget, breaking ties by rank. Spend any
residual credit on affordable remaining items in rank order.

The gap between the feasible saving and the sufficient fractional
bound is less than 6,149 B, since only the fractional item's
remaining part was discarded. The wider bound at `B+cP` covers
*every* plan with `E(X) ≤ 0`. For `c=0` both fractional bounds
are identical. A nonzero gap is a certificate of remaining
uncertainty, with no assertion of exact optimality.

The radix counters require at most two prefixes times two
arrays of 32,768 unsigned 64-bit entries. The input words,
choice flags, key intervals, contact scratch and Python runtime
are separate. This is a multi-pass offline algorithm. The
individual contact screen, weighted path recurrence, fractional
knapsack relaxation and radix selection use standard techniques.
The claims here concern their exact connection to the two POS
service modes and the certified all-reset debit.
