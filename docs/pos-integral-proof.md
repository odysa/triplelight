# Closing an integer storage gap from reset-aware prices

The [scalar bound](pos-reset-dual-proof.md) optimizes a price for
the worst combination of retained POS boundaries. It can leave a
gap because storage choices are indivisible. This follow-up uses
the [same constraints](pos-integral-protocol.md). In particular,
one sorted sweep visits all keys. It may retain the final decoded
frame or reset independently at each boundary. A selection is
feasible if the worst additional read charge `E` relative to
equally cached inline POS is nonpositive. No per-query guarantee
follows from this constraint.

```mermaid
flowchart LR
  A[Previous feasible solution and exact price] --> B[Fix active choices]
  A --> C[Value the remaining primary credit]
  B --> D[Ordinary capacity on inactive ranks]
  C --> E[Necessary full-layout capacity]
  D --> F[Eliminate expensive departures from the scalar solution]
  E --> F
  F --> G[Grouped integer choices]
  G --> H[Binary packs and decision tape]
  G --> I[Independent residue recurrence]
  H --> J[Compare integral optimum and true witness charge]
  I --> J
```

## An enhanced necessary budget

Keep the notation of the [sweep bound](pos-sweep-proof.md).
Descriptor `i` saves `sᵢ` stored bytes and has separate donor
charge `vᵢ=dᵢ+c−sᵢ` per actual use. Its contribution to the
separable worst charge is `Wᵢ=max(vᵢ,mᵢ vᵢ)`. For selection `X`
write `S` for total saving, `W` for the sum of selected `Wᵢ`,
and `E` for the actual worst charge. Primary savings are
nonnegative, but `W−E` need not be a multiple of the call price
because the worst pattern can change.

Let `L` be the attained feasible saving and `T=L+1` the next
possible integer improvement. Use the earlier integer tangent
`a/b` with `b>0`. For a positive integer `g` evaluate

```text
D_g = min_X [ a E − b S − g (W − E) ].
```

The [same two directional searches](pos-reset-dual-proof.md)
apply with coefficient `a+g` for `E` and an additional additive
reward `gWᵢ` per selection. A nonpositive item remains compulsory
without loss. Adding it decreases or preserves each pattern's
price by at least `−Wᵢ`, so the enhanced credit cannot fall.
On ranks outside over-cap key intervals, `W` and `E` agree.
Hence their scalar contribution is identical at all `g`.

Any improving feasible plan obeys

```text
D_g ≤ (a+g) E − b S − g W ≤ −b T − g W
W ≤ floor((−b T − D_g) / g).
```

Take the strongest upper bound `t` over the registered price
sequence and the earlier maximum-primary bound. Every strict
improvement must lie in the ordinary packing relaxation with
`W ≤ t`. The incumbent itself need not satisfy this stronger
necessary condition for an **improvement**. At zero call price,
`W=E` and `t=0` is exact without any added search.

## The residual integer problem

For the necessary budget, force all nonpositive items and use
`B=t−Σ Wᵢ` over these items. For the conditional lower bound,
freeze active decisions, force all remaining nonpositive items
and set `B=−E` of this partial solution. In the latter case all
unfixed items are outside the active intervals and contribute
exactly `Wᵢ` to the worst debit. Write `S₀` for the initially
fixed saving. The remaining items have integer benefit `sᵢ` and
positive weight `wᵢ=Wᵢ`. Each can be taken once.

Define reduced gains `rᵢ=b sᵢ−a wᵢ` and take the unconstrained
baseline bits `yᵢ=[rᵢ>0]`. For any completion `x` with extra
weight at most `B`,

```text
U = b S₀ + a B + Σ max(rᵢ,0)
U − b S(x) = a (B − Σ xᵢ wᵢ) + Σ |rᵢ| [xᵢ ≠ yᵢ].
```

Both terms on the right are nonnegative. If `U < bT` there is
no strict improvement. Otherwise fix every item with
`|rᵢ| > U−bT` to its baseline bit. This is a standard reduced-cost
argument. The problem-specific step was deriving the budget from
the shared-key reset game. The remaining unresolved items can
include zero-price ties. Negative residual capacity after fixing
the mandatory bits also excludes an improvement.

## Two independent finite recurrences

Group unresolved items with equal weight and benefit. For a type
`(w,s)` of multiplicity `n`, retain at most the quantity that fits.
Binary groups of sizes `1,2,4,…` plus any remaining quantity
represent every count up to that bound. A descending 0/1
capacity pass records one decision bit per group and capacity.
Backtracking gives exact selected multiplicities. Within a type
the earliest eligible ranks are used. Any equivalent ordering
has identical cost in the packing instance, though it can change
actual primary discounts in the unrestricted relaxation.

Independently consider the old capacity values `F` before the
type. For one residue `j` modulo `w` and capacity `j+kw`,

```text
F′(j+kw) = k s + max { F(j+hw) − h s : max(0,k−n) ≤ h ≤ k }.
```

A sliding maximum implements this second recurrence without
binary splitting. The values must agree. Check the reconstructed
choice on the original full sweep, including all resets and
primary effects. Per-type information, ranks and vectors are kept
private.

For each restricted solve let `A` be its resulting capacity and
`p` its number of binary groups. The first pass takes
`O(p(A+1))` time and uses one row of values plus `p(A+1)` bits.
The second uses one linear capacity row and a sliding queue,
with time proportional to capacity times the number of affordable
types. The [worker](../bench/vldb/packed_study/reset_integer.py)
checks explicit type, capacity, transition and decision-tape
limits. A stopped packing leaves the weaker price bound intact.

A conditional candidate can improve only the feasible lower
bound. The unrestricted relaxation supplies the upper bound on
any strict improvement. If that relaxation finds an improving
selection with `E>0`, keep the upper bound and the failed witness.
An exact result requires equal lower and upper bounds.
