# A reset-aware Lagrangian bound

The [prior sweep](pos-sweep-results.md) left gaps of 88, 192,984
and 401,490 B at call prices 0, 64 and 256. All of those results
are already known. The coarse upper bound gave every plan the
benefit of 557 primary savings. This retrospective study asks
whether the actual reset charge can tighten the same upper bounds
and improve feasible plans. Use only the identical private frame
journal. Keep the exact whole-donor, independent scan, 256 KiB cap
and terminal holder assumptions.

## Locked objective

Call `S` the storage saving and `E` the largest additional read
charge over every reset pattern in a complete sorted sweep. For
each of the same three prices let `a/b` be the reduced benefit
per debit of the first fractional item of the previous sufficient
budget. If all items fit, take `a=0,b=1`. Minimize `aE−bS` over
the offered choices. This certifies an upper bound on `S` under
`E ≤ 0` without solving the constrained problem exactly.

Use a reverse suffix threshold to price actual primary changes
at the first key of a rank and the worst reset at its last key.
Independently verify by a forward algorithm retaining explicit
endpoint rooms and the current key's charge difference. Keep
component decomposition restricted to the same all-inline active
intervals. All remaining items contribute separable charges. Check
both solvers against exhaustive tiny choices and reset patterns.

Price the reverse solution's active choices with all nonpositive
inactive items. If feasible, spend any credit on inactive items
with the same three-pass fractional threshold and rank-order
residue rule. Reprice the result over the full key stream. Report
this witness even if worse than the previous quota. Keep the
strongest feasible lower bound and the smallest certified upper
bound.

## Additional high-price certificate

At 256 B the earlier local set had 111 B of credit, exactly one
descriptor and no affordable positive item. Test whether even
one such item could fit after primary savings. Force all
nonpositive items, which are monotone improvements on every key.
Minimize `E − 112 n` where `n` counts selected positive items.
If this minimum exceeds −112, no admissible plan contains a
positive item. Use the same two exact searches and retain the
result if this certificate fails.

## Resource limits

Freeze both sources and the public controls before the next
journal read. Retain every completed case on failure. Keep one
low-priority process, 20 minutes, 120 MiB process peak RSS target
checked at stage boundaries, 24 MiB witness tape and 1,024 live
labels at a time per search. Store at most 100 KiB of aggregate
counters on the private experiment with no rank vectors, keys or
terms. No native build, VM or live store is involved.
