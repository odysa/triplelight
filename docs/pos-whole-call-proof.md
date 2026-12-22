# Whole-call limits for a fixed adversarial reset pattern

The [integer relaxation](pos-integral-proof.md) priced the
difference `W−E`. Here `W` is the maximum donor and byte excess
before any primary savings. `E` is the maximum total excess over
all reset patterns. Their difference need not be an integer
multiple of the call price `c`. A different approach derives an
integer constraint on primary savings *in one specific pattern*.

```mermaid
flowchart LR
    subgraph Prior
        A[Actual worst excess] --> B[Value discount in bytes]
        B --> C[Integer byte allowance]
    end
    subgraph Updated
        D[Common reset pattern] --> F[Two directional oracles]
        F --> G[Integer limit on actual primary calls saved]
        C --> H[Intersect necessary budgets]
        G --> H
        H --> I[Contract repeated choices]
        I --> J[Two knapsack recurrences]
        J --> K[Check recovered witness under every reset]
    end
```

## A pattern common to all selections

A mixed POS frame touches `mᵢ>1` consecutive keys and admits one
reset decision at each interior boundary. If shared, it saves
`sᵢ` stored bytes and its independent donor costs `dᵢ` read bytes
and one call per use, with net cost `vᵢ=dᵢ+c−sᵢ`. A frame
without a reference has zero net cost. Choose one fixed pattern
`U` from layout-independent metadata. If a reference is available
and `vᵢ>0`, reset every interior boundary of this rank. In all
other cases retain the final decoded frame. A boundary between
ranks offers no shared frame and makes no cost difference.

For any selection `X` this pattern attains exactly the separable
maximum `W(X)=Σᵢ∈X max(vᵢ,mᵢvᵢ)` before primary savings. Each
selected rank is requested once if its per-use excess is
nonpositive and `mᵢ` times otherwise. Unselected ranks contribute
zero. Distinct ranks have disjoint interior boundaries.

Let `P(X)` be the number of primary requests saved relative to
inline POS under this **same** pattern. It is a nonnegative
integer because a selected reference only shortens a primary
frame. Regardless of which pattern attains `E(X)`,

```text
W(X) − cP(X) ≤ E(X) ≤ W(X).
```

Thus for every robustly feasible layout `W(X) ≤ cP(X)`. In
particular a necessary condition for a small excess of `W` over
one call is a second **whole** primary saving under `U`.

## Pricing the number of calls

Take the positive prices `a,b,c,g` from the [protocol](pos-whole-call-protocol.md).
For any desired storage saving `T` define

```text
Z_g = min_X [a W(X) − b S(X) − (a+g)c P(X)].
```

A feasible selection with storage saving `S(X)≥T` satisfies

```text
Z_g ≤ a(W(X)−cP(X)) − b S(X) − gcP(X) ≤ −bT − gcP(X).
P(X) ≤ floor((−bT−Z_g)/(gc)).
W(X) ≤ c floor((−bT−Z_g)/(gc)).
```

No assumption is needed that `U` is worst after primary savings.
In fact the fixed-pattern minimum can be weaker than the earlier
enhanced minimum. Intersect both bounds. This price only limits
layouts attaining `T`, so retain the previous feasible saving
if the new bound excludes improvement.

## Reusing the directional searches

Use the [exact physical searches](pos-reset-dual-proof.md) with
call coefficient `k=(a+g)c`. For each rank write `x=1` if shared
and zero otherwise. Set `δ=k` when the fixed rule chooses a reset
and `δ=−k` when it chooses retention. Use `δ` as the artificial
per-use price even when `x=0`. Give the corresponding choice
a reward

```text
r = δ + (m−1) max(0,δ) − a x max(v,mv) + b x s.
```

With no contact correction the resulting cost is exactly
`a x max(v,mv) − b x s`. At the start of a mixed frame's
last key the additional primary indicator relative to inline is
`h∈{−1,0,1}`. The correction to the last maximum equals

```text
max(0,δ+kh) − max(0,δ) = kh  when δ=k
                         0  when δ=−k.
```

This is precisely the correction under `U`. Ties do not change
the scalar value. Other primary terms follow the ordinary
single-key transitions. Consequently the [adapter](../bench/vldb/packed_study/reset_whole.py)
can use the earlier forward and backward programs unchanged.
The selected and unselected options of a rank always receive
the same artificial sign. Forcing descriptors with nonpositive
per-use excess remains valid because they improve storage,
cannot raise `W` and cannot increase primary demand under the
fixed pattern. Outside over-cap intervals `P` vanishes, so the
earlier separable minimum applies. A direct greedy charge of
the recovered witness checks the transformation.

## A multiplicity bound for the integral fill

Use the [dual loss identity](pos-integral-proof.md#the-residual-integer-problem)
at target `T`. The total cost of departing from the favored bits
is at most the margin `M`. For a group of `n` interchangeable
items with the same positive weight `w` and saving `s`, let
`r=b s−a w`. If `r≠0`, the group can switch at most

```text
q = min(n, floor(M / |r|))
```

copies. If `r>0`, preselect `n−q` before allocating a capacity
table. If `r<0`, drop `n−q`. For `r=0` keep all copies free.
Taking one favored positive copy into the base adds `b s−a w`
to the fixed part of the scaled allowance and removes exactly
the same reduced gain from the free part. Dropping a favored
zero bit changes neither term. This preserves both the dual
ceiling and every eligible *multiplicity*.

Items are interchangeable for the surrogate packing. Their
positions can affect actual primary savings, so this argument
makes no claim of equivalence after physical contacts. Retain
the original ranks for a representative of every selected
multiplicity and use the full worst-reset model on that witness.
An infeasible witness supplies no new lower bound. At zero call
price positions do not affect feasibility. The two independent
packing recurrences and the earlier resource caps still apply.
