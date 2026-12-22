# Pricing a primary cut from two possible final groups

The [unrestricted allowance](pos-run-price-proof.md) gave each
placement all the primary requests it could ever save. A read
can disappear only if that same key fits into fewer groups.
A small partition calculation bounds how many stored bytes a
cut requires. A second price then bounds how much donor reward
can survive that displacement requirement.

```mermaid
flowchart LR
    subgraph Before
        X[All descriptors at a fixed reset] --> Y[Global primary allowance]
    end
    subgraph Local
        A[Inline key widths] --> B[Minimum total overflow by cut count]
        C[Private donor schedules] --> D[Scores at several slopes]
        B --> F[Upper gain per candidate number of cuts]
        D --> F
        E[Two mixed endpoint choices] --> F
        F --> G[Match adjacent endpoint choices]
    end
    Y --> H[Intersect storage ceilings]
    G --> H
```

Use the [same common reset and doubled donor scores](pos-run-price-proof.md#one-necessary-inequality)
for all three delivery models. At call price `c`, target
slope `a/b` and fixed storage choice, let `W` denote donor
and requested-byte excess before any primary savings. A
schedule has doubled reward `2(bS−aW)`. Every primary request
actually saved adds `2ac`. Only keys with more than one
primary read at the common reset need examination.

## Minimum overflow of a partition

Consider one such key after clipping a held prefix, if any.
Let `Vᵢ` be the inline bytes of its first `i` ranks and `C`
the primary limit. Let `H(i,t)` be the least possible sum of
positive group overflows over partitions of that prefix into
**at most** `t` nonempty contiguous groups. An empty prefix
costs zero. One group costs `max(0,Vᵢ−C)`.

If shortening individual frames lets a schedule fit in `t`
calls, then in each group the selected ranks must collectively
displace at least the original overflow. Thus total displacement
is at least `H(i,t)`. This calculation permits fractional or
unavailable shortenings. It never requires a real layout to do
better than its own partition. In particular

```text
H(i,t) ≥ max(0,Vᵢ−tC).
```

For fixed `t≥1`, `H(i,t)` is nondecreasing in `i` and each
increment is at most the width of the added rank. Delete the
last rank from an optimal partition to show the first fact.
Append the new rank to the final group to show the second.
The empty-prefix step follows directly.

For `t≥2`, let `j` be the earliest cut for which the last
group fits, meaning `Vᵢ−Vⱼ≤C`. Such a cut exists because
every individual rank fits. For all earlier cuts `k<j`, the
cost of choosing that cut is

```text
H(k,t−1) + Vᵢ−Vₖ−C.
```

It is nonincreasing in `k` by the increment bound. For
`k≥j` the cost reduces to `H(k,t−1)` and is nondecreasing.
Therefore the optimum uses either `j` or `j−1` when the
latter exists. This two-cut test holds even when no primary
grouping can attain the aggregate-volume lower bound.

### Index the table by calls removed

Let `Aᵢ` be the fewest inline calls for the prefix. Greedy
packing from the end gives `Aᵢ=Aⱼ+1`. Because one rank fits,
`Aⱼ₋₁` is either `Aⱼ` or `Aⱼ−1`. When evaluating
`H(i,Aᵢ−p)` for a desired reduction `p≥1`, the candidate
at `j` therefore uses the **same** reduction in an earlier
prefix. The other uses that reduction or `p−1`. Start with
the zero row at `p=0`. At each positive reduction use the
direct one-group cost wherever `Aᵢ−p=1`. All other needed
cells use only two live rows. Induction on `(p,i)` yields
all required costs in `O(nP)` time and `O(n)` auxiliary
space for `n` ranks and maximum reduction `P`. The
[implementation](../bench/vldb/packed_study/run_pressure.py)
uses five arrays of unsigned 32-bit values. The largest
allowed prefix is at most `160000×6171` bytes.

For example, five 90 B ranks fit three 225 B reads. Two
reads have 450 B total capacity, exactly their combined
volume. Yet any two-group cut puts at least three ranks
together. At least 45 B must be displaced.

## A local support price

A mixed rank can appear at either end of a long key. All
interior ranks touch only this key. Call the latter ranks
and all its single-key ends private. The private pre-primary
reward separates by key because bounded donor groups only
serve contiguous full ranks of one key. For a proposed cut
count `p`, take the applicable lower bound from above and
subtract any displacement awarded to mixed endpoints, clipping
at zero. The result `T` is a necessary private storage saving.
Reject the cut count if even sharing every private offer saves
less than `T`.

Write `U(a,b)` for the maximum private doubled reward from
the [optimistic donor program](pos-run-price-proof.md#rolling-prefix-scores).
For each positive local slope `u/v ≤ a/b`, any actual private
score with `S≥T` obeys

```text
2(bS−aW)
    = (a/u) 2(vS−uW) − 2(av−ub) S/u
    ≤ (a U(u,v) − 2(av−ub) T) / u.
```

Round down because the target score is integral. Minimize
over the [registered slopes](pos-run-contact-protocol.md),
including `a/b` itself. Subtract `U(a,b)` and add `2acp`.
Maximize the resulting possible improvement over all cut
counts, including the zero improvement for `p=0`. This bonus
is never larger than the original full primary allowance.
Each private score was already included once in the global
uncredited objective, so add only this **improvement**.

## Shared mixed endpoints

A mixed rank with doubled single-reference score `r` has
already contributed `max(0,r)` to the global objective. For
choice `x∈{0,1}` charge the loss `max(0,r)−xr` once. Include
its storage saving in a key's threshold only when chosen and
actually touched by that key. A leading mixed rank removed
by terminal retention contributes no displacement there.

The same mixed rank can occur in at most two long keys.
All intervening keys touched by that rank fit inside it.
Thus if it occurs twice it is the right endpoint of one
active interval and the left endpoint of the next. Other
intervening intervals cannot contain a repaid primary cut.
Keep the best accumulated bonus at each bit of the latest
right endpoint. When shared, require the next left bit to
match and skip the second penalty. Otherwise take the best
preceding bit and pay for any new left endpoint. Enumerate
both choices for the new right endpoint and add the
conditional bonus. Induction over the ordered intervals gives
the exact optimum of these locally bounded terms.

Two keys of three 100 B ranks each, under a 222 B cap,
illustrate why the common bit matters. They share only
the boundary rank. Let its donor cost 74 B and let the other
ranks have no offer. At `c=64` and `a/b=16` the endpoint's
doubled loss is 3,684. Each key could save one call worth
2,048. A single key cannot cover that loss, yet a common
choice improves the objective by 412. Charging the endpoint
twice would exclude a real improvement. Giving it away would
grant 4,096 instead.

The linked calculation still relaxes hidden donor splits,
the location of useful displacements within a key, and
primary partition boundaries during donor grouping. The
result is a bound on the modeled whole-sweep trade, with
no claim of physical attainability.
