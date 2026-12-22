# Price the worst reset and a whole primary saving together

The [fixed-pattern bound](pos-whole-call-proof.md) used one set of
resets for both the read debit and the number of calls saved.
The [enhanced price](pos-integral-proof.md) used a true maximum
debit but lost integer granularity. We can keep both benefits by
counting a second reset pattern in the **same** oracle.

```mermaid
flowchart LR
    A[Rank and encoding choice] --> B[Per-use debit]
    A --> C[Reset rule for a separate call credit]
    B --> D[Signed offset at the last contact]
    C --> D
    D --> E[Original worst-reset searches]
    E --> F[Integer primary limit]
    F --> G[Contracted capacity]
    G --> H[Reprice witness on all resets]
```

## Two adversaries for one selection

Keep `c>0` as the call price. For a layout `X` let `S` be its
storage savings. For any reset pattern `u` write `Wᵤ` for extra
read cost before primary savings and `Pᵤ` for primary requests
eliminated relative to the all-inline layout using `u`. The
following quantities depend on the same `X`.

```text
W = maxᵤ Wᵤ
E = maxᵤ (Wᵤ − cPᵤ)
P* = min { Pᵤ : Wᵤ = W }
```

The [common pattern](pos-whole-call-proof.md#a-pattern-common-to-all-selections)
`U` attains `W` for every layout. Its whole primary saving is
`Pᵁ`. In general

```text
0 ≤ W−E ≤ cP* ≤ cPᵁ.
```

The second inequality follows by evaluating `E` on the pattern
attaining `W` with the fewest saved primary requests. For each
choice `P∈{Pᵁ,P*}` compute the exact scalar minimum

```text
H_g(P) = min_X [a E − b S − g c P].
```

At positive `a,b,g` every feasible improvement with `E≤0`
and `S≥T` satisfies

```text
H_g(P) ≤ −bT − gcP
P ≤ floor((−bT − H_g(P))/(gc))
W ≤ c floor((−bT − H_g(P))/(gc)).
```

With `Z_g` the common-pattern minimum and `D_g` the earlier
enhanced minimum, a pointwise comparison of their objectives gives

```text
Z_g ≤ H_g(Pᵁ) ≤ H_g(P*) ≤ D_g ≤ D.
```

This orders the *unrounded* prices. The allowance from `H_g`
can be stronger than that from `D_g` because primary savings have
integer granularity. Only improving layouts need satisfy the
new allowance.

Adding a descriptor with nonpositive per-use excess cannot raise
`E` or reduce `S`. It also cannot decrease `Pᵁ` or `P*`. For `Pᵁ`
the pattern is fixed and shortening only helps. For `P*`, previously
the unselected rank admitted all internal reset choices among
maximizers of `W`. Its selection only restricts those choices.
For each remaining pattern its primary savings cannot decrease.
Thus the same forced nonpositive choices remain safe.

## Signed contact offset

The [exact worst-reset recurrence](pos-reset-dual-proof.md#an-endpoint-formula-for-a-fixed-layout)
already computes the maximum over all internal resets. A second
pattern can be priced without storing a second frontier. Consider
one rank with `m` keys. Let `v` be the per-use debit for this
encoding, zero if left inline. For a mixed rank the only internal
boundary with a possible primary difference is the start of the
last key. Let `h∈{−1,0,1}` be its additional primary indicator
relative to inline. The contact correction at that boundary
for the true maximum is

```text
max(0, av+ach) − max(0, av).
```

For the common pattern choose offset `z=gc` when `U` resets
here, otherwise `z=−gc`. For the fewest-savings pattern take
`z=gc` if `v>0`, `z=−gc` if `v<0` and `z=0` if `v=0`. Ties at
one rank are independent of all other reset choices. A tie
eliminates fewer primary calls by resetting exactly when `h>0`,
with either choice legal at `h=0`.

Now give the original oracle call coefficient `(a+g)c` and
artificial per-use price `av+z`. Its new contact correction is

```text
max(0, av+z+(a+g)ch) − max(0, av+z)
  = max(0, av+ach) − max(0, av) + gc·R(h)
```

where `R(h)=h` at `z=gc`, `R(h)=0` at `z=−gc` and
`R(h)=max(0,h)` at `z=0`.

**Proof.** At zero contact both sides vanish. If `z=gc` then
`v≥0`. A positive contact adds the full extra `gc` and at a
negative contact the two offsets inside the first maximum cancel.
The subtracted maximum now contains `gc`. For `z=−gc` we have
`v≤0`. The positive contact cancels the offset and the negative
contact stays nonpositive. The last case `z=0` occurs only at
`v=0`. Both sides reduce to `(a+g)c max(0,h)`. ∎

For all terms before this contact, absorb the artificial offset
into the storage reward by adding

```text
z + (m−1) [max(0,av+z) − max(0,av)].
```

This leaves the underlying separate debit and storage terms
unchanged. Ordinary primary differences have coefficient
`(a+g)c`, as required for primary requests present in both
adversaries. Interior singleton resets have no primary difference.
The [adapter](../bench/vldb/packed_study/reset_coupled.py)
therefore computes the joint price through both previous physical
search directions. Its state and limits are unchanged except for
the increased one-call price band. Direct recharging separately
computes the true excess, the common savings and the fewest
savings under separable maximizers. A feasible lower bound still
requires an actual full-sweep witness.
