# Integral audit of the remaining all-reset gaps

The [previous dual](pos-reset-dual-results.md) already exposed all
three brackets, dual prices and work counts. Keep the exact 256 B
result intact. At zero price the prior feasible storage saving was
5,573,844 B with 88 B remaining. At 64 B the prior feasible saving
was 3,788,203 B with 107 B remaining. This is retrospective proof
work using the identical journal, physical geometry and worst-reset
objective. Freeze the algorithms before reopening it.

## Proposed bounds

Use the fixed tangent `a/b` from the previous sufficient threshold.
Let `S` be storage saving, `E` the actual worst excess over all reset
patterns, `W` the previous separable surrogate and `D=min(aE−bS)`.
For any strictly improving integer solution above the earlier feasible
`L`, its excess dual cost above `D` cannot exceed

```text
M = −D − b(L+1).
```

At zero price `E=W`. Solve the resulting ordinary integral packing
problem, fixing any individually unaffordable reduced-cost decision.
At 64 B, first hold the previous optimal active choices fixed and
solve the same packing problem on the remaining ranks. Recheck a
recovered witness in the full key stream. Keep the previous lower
bound if no improvement can be recovered.

For an upper bound at 64 B, price the additional credit `W−E`
with an auxiliary nonnegative integer `g`. Evaluate
`min(aE−bS−g(W−E))` by both registered directional oracles. Use
`g = 1 + floor(M / z)` for `z=64,32,16,8,4,2,1` in order. Derive
the resulting maximum integer surrogate allowance `t` among any
improving solutions. Use the strongest certified `t` including
the original upper bound of 557 extra primary calls. A new
solution must have `W ≤ t`. If the exact integral optimum at
`W≤t` cannot improve the incumbent, stop with equality. Otherwise
keep the remaining bracket. Stop the price sequence early at a
certified allowance of at most 64 B or a closed bracket.

## Controls and limits

Compare all unrestricted and conditioned integral packings against
independent bounded knapsack transitions. Verify auxiliary prices
against exhaustive reset patterns on generated small cases. Preserve
infeasibilities, timeouts and price or memory stops. Decline an
individual packing above 4,096 distinct unresolved types, 400,000 B
residual capacity, 32 million binary-item transitions or 12 MiB
of bit-packed decisions. Preserve weaker valid conclusions on a
decline. Check physical oracles with the same per-search 1,024
labels and 24 MiB recipient tape as before. Use one low-priority
worker, a 20-minute timeout, 120 MiB RSS target measured at phase
boundaries and a 100 KiB aggregate output limit. Do not export
item types, ranks or underlying terms. Use no build or VM.
