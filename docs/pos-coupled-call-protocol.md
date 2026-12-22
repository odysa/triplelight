# Charge whole-call credits under the true adversary

The [fixed-pattern prices](pos-whole-call-results.md) counted
integer primary savings but used a weaker debit than the true
maximum. At 64 B per request this still left a gap of 27 B.
This final targeted calculation on the same journal aims to
combine the stronger adversary and whole-call rounding. Keep
the exact zero-price and 256 B results. The two failed
certificates and the mixed-reset counterexample remain public.

Use the existing [notation](pos-whole-call-proof.md), target
`T=3,788,251`, `a=485`, `b=86` and `c=64`. For each layout the
separable objective `W` allows a family of maximizing resets.
Compare two definitions of `P` within this family.

1. Use the original common pattern, chosen before layout selection.
2. Keep the fewest possible primary savings among all maximizing
   patterns, resolving every zero-debit tie adversarially.

For each definition compute `H_g=min(aE−bS−gcP)`, keeping `E`
equal to the actual worst excess under any reset. The pattern
defining `P` need not realize `E`. For every feasible improving
layout `W≤cP` and `P≤floor((−bT−H_g)/(gc))`. Keep the original
four prices `g=80,143,286,571` and stop after the first pair
that proves an allowance at most 64 B. Keep both results at
that price, including any weaker or stopped searches. Bound
each between the earlier fixed-pattern and enhanced minima,
using the original scalar minimum as a fallback upper check.

Reuse both physical oracle directions through a signed offset
at mixed-frame contacts. Recount each witness directly and
check the equivalent transformations by exhaustive small
instances enumerating reset choices and layouts. If the new
allowance is stricter than 66 B, solve the corresponding
[contracted packing](pos-whole-call-proof.md#a-multiplicity-bound-for-the-integral-fill)
with both integer recurrences and evaluate the chosen witness
on the full worst-reset sweep. An infeasible solution does
not increase the feasible lower bound.

Retain all [previous resource limits](pos-integral-protocol.md#controls-and-limits),
including one read-only low-priority Python worker, 120 MiB peak
RSS checked at phase boundaries, 20 minutes, a 100 KiB aggregate
receipt and no VM, build or disaggregated exports.
