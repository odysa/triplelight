# Preregistered test of whole-call and multiplicity limits

The [first integral pass](pos-integral-results.md) stopped at zero
call price with 36,948,015 binary transitions against a 32 million
limit. At 64 B per request the recovered relaxed selection saved
3,788,277 B but lost one B equivalent in its worst reset scenario.
The best robust feasible value so far is 3,788,250 B. Keep that
entire record. Use both outcomes to design a second retrospective
audit of the same journal with no relaxation of the resource limits.

## A separate necessary condition at 64 B

A new upper bound fixes an adversarial reset pattern before
choosing the layout. At a mixed rank with positive donor debit
if selected, reset all internal boundaries. Otherwise retain all.
For an ineligible rank also retain all. This realizes the
separable worst debit `W` for every selection before its primary
savings. Let `P` count actual primary calls eliminated for that
fixed pattern. For every feasible layout necessarily `W≤cP`.
The call count is an integer even when the difference between
true and separable worst excess is not a multiple of `c`.

At call price `c=64`, target `T=3,788,251` and the prior tangent
`a/b=485/86`, compute

```text
Z_g = min [ a W − b S − (a+g) c P ].
```

Any improving layout with storage saving `S≥T` satisfies
`P≤floor((−bT−Z_g)/(gc))`. First try
`g=1+floor((−bT−D)/c)=80`, using the earlier exact scalar
minimum `D`. Then try 143, 286 and 571 in order if needed.
Stop when the implied budget for `W` is at most 64 B or when
a search limit is reached. Intersect with the earlier allowance
of 66 B. Reuse the two physical oracles through an equivalent
linearization. Check their recovered minima against independent
direct charges and exhaustive small cases over all eligible
subsets. Use no assumption that the actual worst excess is
attained by this fixed pattern.

## Count departures before allocating

Follow the [integer packing protocol](pos-integral-protocol.md).
For each type with nonzero reduced gain `r` and multiplicity `n`,
departing from its favored bit on more than `floor(M/|r|)` copies
would exceed the residual dual margin `M`. Commit all remaining
copies to their favored bits before planning binary groups.
Keep zero-gain copies unresolved. Verify these strengthened limits
at call prices zero and 64 with the same independent binary and
sliding-maximum packings, then reprice any recovered witness
on the exact worst-reset model. If the 64 B allowance is unchanged
at 66 B, reuse its previous packing and preserve the failed witness.
Keep the previous exact result of 1,093 B at 256 B per call.

## Conditions

Keep the previous [search and resource bounds](pos-integral-protocol.md#controls-and-limits)
for each packing and physical oracle, including the 32 million
transition cap. Use one low-priority, read-only Python process,
120 MiB RSS target checked at phase boundaries, 20 minutes and
100 KiB of anonymous aggregate output. Include all refusals and
unclosed gaps. No build, VM, timing claim or export of the private
journal or individual ranks.
