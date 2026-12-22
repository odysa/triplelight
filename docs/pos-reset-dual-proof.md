# Exact price of the worst boundary resets

The [sweep certificate](pos-sweep-proof.md) assigned all conceivable
primary savings to every relaxed solution. We can instead price
the adversary **inside** a dynamic program. A fixed candidate now
chooses its own primary cuts. Its cost uses the most expensive
permitted reset pattern for that same choice. This is a scalar
oracle for a Lagrangian upper bound. An optimal scalar price
does not by itself solve constrained storage selection.

Use the [registered domain](pos-reset-dual-protocol.md). A sorted
sweep of the nonempty keys can retain the decoded terminal frame
between any adjacent pair, or start the next key without it. Each
descriptor use pays for a complete independent donor request.
The primary cap is `C`, a call is priced at `c` bytes, and all
frame lengths are positive integers no greater than `C`.

```mermaid
flowchart LR
    subgraph Coarse
        S[Storage and donor debits] --> K[Fractional selection]
        P[All attainable primary savings] --> K
    end
    subgraph Coupled
        T[Fractional boundary price] --> A[Active intervals]
        A --> R[Reverse threshold with worst reset]
        A --> F[Forward endpoint charges with delayed maximum]
        T --> J[Separable inactive ranks]
        F --> V[Check equality]
        R --> V
        V --> U[Scalar upper bound]
        J --> U
        R --> W[Fix active choices and refill inactive budget]
        W --> Y[Full witness reprice]
    end
```

## An endpoint formula for a fixed layout

A candidate `X` saves `S(X)` stored bytes. Its worst extra charge
over all reset patterns relative to the independent layout under
the same pattern is `E(X)`. Write `vᵢ = dᵢ + c − sᵢ` if selected,
where `sᵢ` is the storage saving and `dᵢ` the full donor length.
Use `vᵢ=0` if omitted. The rank touches `mᵢ` consecutive keys.
Let `A∞(X)` count primary requests when always retaining the terminal
frame. For a mixed rank `i` let `βᵢ(X)` be the number of additional
primary requests on its **last** key when the leading frame is
read instead of retained. This is zero or one by adding or deleting
a single leading frame. The inline comparator is `I`.

```text
E(X) = c [A∞(X) − A∞(I)] + Σᵢ vᵢ
     + Σᵢ where mᵢ>1 [
          (mᵢ−2) max(0, vᵢ)
          + max(0, vᵢ + c [βᵢ(X) − βᵢ(I)]) ].
```

**Proof.** Start with the unbroken sweep, in which each rank
is used once. Internal boundaries of different ranks are disjoint.
Each of the `mᵢ−2` interior singleton keys can be served from its
predecessor or requested separately. The primary charge of such
a reset cancels against inline. Resetting the last key of the
rank adds the same donor and byte terms plus the difference
between its two primary increments. All these choices can be
realized simultaneously because the last frame after a key does
not depend on how the key started. The formula takes the maximum
at each choice independently. ∎

## Storage upper bound

For positive `b` and nonnegative `a` minimize

```text
D = min_X [a E(X) − b S(X)].
```

Every feasible solution with `E ≤ 0` satisfies
`S ≤ floor(−D/b)`. Choose `a/b` as the reduced benefit per debit
at the boundary of the [earlier fractional fill](pos-sweep-proof.md#near-optimal-storage-with-a-bounded-radix-search).
If every item fits, set `a/b = 0/1`. The original separable
relaxation with no primary saving is tight for the fractional
problem at this tangent. Its value `D₀` and the maximum possible
primary saving `P` give independent checks

```text
D₀ − a c P ≤ D ≤ D₀.
```

A rank with nonpositive `vᵢ` when selected is always safe to
include. It cannot increase any key's cost because it shortens
the primary frame. Other per-use prices stay unchanged. The
oracle forces these ranks. For an extra test, replace `b S` by
`112 n` and use `a=1`, where `n` counts selected items with positive
`vᵢ`. A minimum greater than −112 excludes every feasible layout
with at least one such item. If so, the nonpositive set alone
maximizes storage. Failing this test is inconclusive.

Only keys exceeding the cap with all ranks inline can have a
primary saving. Their intersecting components contain all the
nonseparable terms. When an inactive key is split at a component
boundary, every full or clipped fragment fits in a single primary
request or is empty, regardless of selection. Its primary
difference against inline stays zero. Its per-use term is a
sum over ranks plus an optional reset on its first rank. A new
fragment begins at the first key of its first rank and gains no
new internal reset. Thus solving the components independently
preserves `E`, including all reset choices. Outside the components,
a selected rank contributes `max(vᵢ,mᵢvᵢ)`. These ranks are priced
independently for the dual. For a feasible witness, fix the
active choices and the nonpositive outside choices. If this leaves
credit, apply the original integral fill to only the remaining
outside items. Keep an infeasible fixed-active result as such.

## Backward algorithm

Use the [suffix threshold](pos-wd-cut-proof.md#reverse-transition)
`T` of the first key. For a given encoded continuation, `T` is
the smallest amount of incoming room that saves one call.
Unreachable room `C` marks a discontinuity or an empty suffix.
Prepending width `w` costs one additional call exactly when
`w+T>C` because the freshly opened group has room `C−w`.
Let `β` denote this indicator and `β₀` the corresponding indicator
in a separate backward scan of the inline layout.

For an encoding of rank `i` with storage reward `r`, prepend the
following price and threshold to the candidate suffix. Use
`r=b sᵢ` for a selected item in the storage dual, zero when
omitted. The count test instead pays 112 per positive item.

| Rank | Additional price | New threshold |
|---|---|---|
| Single key | `a [vᵢ + c(β−β₀)] − r` | `w+T` if it fits, otherwise `w` |
| Mixed | `a [vᵢ + (mᵢ−2) max(0,vᵢ) + max(0,vᵢ+c(β−β₀))] − r` | `w` |

For a single key this is the ordinary primary difference between
the candidate and the inline suffix. For a mixed rank the first
key's fresh primary call cancels against the corresponding
inline call. The last key is clipped at the unbroken endpoint.
The extra debit to restore its first rank is exactly the final
maximum in the endpoint formula. If the first key does not
continue the preceding rank, reset the new threshold to `C`.

A smaller threshold at no greater price dominates. Room supplied
directly can only help a smaller threshold. If the relevant
boundary is a reset, the adversarial maximum is nondecreasing
in the contact indicator. For a fixed earlier continuation, the
difference in contact savings between two suffixes is at most
one call. Equivalently, first fix every reset choice and compare
the two ways of packing the currently open key. Earlier calls
are identical and only the final prefix group's contact can
save a call. Maximizing over resets preserves this bound. Hence
a candidate at least `ac` worse than the least empty-room price
cannot strictly improve any completion. At `ac=0` keep one
minimum. The integral frontier has at most `max(1,min(C,ac))`
labels. This broader objective does not use the two-residue
bound from the fixed-mixture case.

## Independent forward check

The [implementation](../bench/vldb/packed_study/reset_dual.py)
also scans each component forward. It keeps two free-room
coordinates, the cost through the current key assuming retention,
and the difference if that key started separately. Advance the
two positions and independent inline positions by greedy packing.
Upon closing a key, add the positive part of the current difference.
At a mixed rank charge the interior singleton maxima and open
the final key with difference `a vᵢ`. Its clipped room is zero.
Its separate room is `C−w`.

Within each equal difference class, lower costs with at least as
much space in both coordinates dominate. An earlier start with
more room can save at most one future call in either endpoint.
Thus the same one-call price band is safe **within the class**.
The forward algorithm makes no use of the suffix recurrence.
Each recovered active choice is repriced over all actual keys,
including the independent inactive charges. The registered
1,024-label and 24 MiB tape stops are additional resource limits.
Both can refuse a computation even when the theory gives a
finite frontier.
