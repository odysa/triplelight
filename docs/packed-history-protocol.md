# Registered admission after observed reuse

The [causal screen](packed-causal-evaluation.md) reduced forced
source calls and retrieved bytes but never saved more bytes than it
copied while also reducing calls. Most fills at its largest strict
saving went unused. Delay opening a lease until a key has recent
history. Preserve the exact prior policy grid as both baseline and
matched control. These are familiar cache admission ideas. The
questions here concern the opportunity left by delaying acquisition
and the pressure caused by charging that decision in compressed
frame units.

The traces, two orders, prior optima and frequency census are known.
The 170 obligatory source scans map to 170 distinct queries. There
are 95 source keys. A preliminary anonymous cross-check gave 14 keys
with at least three visits, spanning 73 requests. Even with unbounded
history, waiting for the second visit before copying leaves at most
45 potential hits. Verify these figures from the immutable evidence.
No held-out set, timing or new store access.

## Controls

Use the four history lengths `h ∈ {1,4,16,64}` and both orderings.
Reserve `8(h + 1)` bytes on every request for a ring of `h` unsigned
64-bit posting starts and one write cursor. In this single immutable
index an eligible nonempty posting has a unique start and cannot start
at the all-ones sentinel. No other key data may be accessed between
requests except the prior resident lease. The ring never certifies
a hit. Store every forced access in request order, counting duplicates
and observing the ring before writing. Scan all `h` entries on every
access. Count comparisons and record bytes separately from storage IO.

Take all 192 existing choices of ceiling, whole or edge, replacement,
call credit and copy budget. Subtract the ring from both the net pool
and the total ceiling, never twice from either one. The ring stays
charged even on an idle request. Compare three admission gates.

* Zero prior sightings. Execute the original causal rule at this
  smaller budget after paying for the ring.
* Require one previous sighting within the ring before filling.
* Require two previous sightings within the ring before filling.
  Keep the impossible `h = 1` case.

A positive affordable hit remains valid even if its key has aged out
of the ring. On a gate miss suppress the fill offer, including its
search effort. Keep or release the old entry using the original rule.
Do not alter any score, credit, filter or threshold. Retain every
sequence and the original no-ring control. Check every funded
prefix. Separately compare with zero controller storage, charging
any causal pressure due to the ring and keeping uncertain bounds.
Compare both call and saved-payload reductions, unused leases,
copies, net savings at a one-for-one sensitivity, and regressions
against both matched and original controls.

## Opportunity and limits

For each gate report counts of eligible acquisitions, later hit
opportunities and an exact maximum number of hits in an ideal
single-slot model with no capacity or call constraints. Separately
derive upper bounds on saved payload and saved minus copied for
variable request widths. In that relaxation a resident fragment
may use any integral byte length up to its original core width
and funded capacity. It can satisfy up to the lesser of that
length and each subsequent compulsory width. Prove the lease
objective, verify it by enumeration on small schedules and account
for nonoverlap in physical time. Compare to the actual fixed prior
offline prefix witnesses, checking whether those plans themselves
obey the bounded copy rule.

## Transfer and release

Use the same frozen sparse receipts and paired cases. Bind to
`causal.json.gz` SHA-256
`67966074323e47537ed6b46fce1b4c54c8e50cc6df03cf245c6c4a74c9c99d28`.
Freeze the producer before calculating the new results. One serial
low-priority process, 600 seconds, 32 MiB uncompressed public archive.
All 4,608 sequences of 170 requests, including failures. Keep every
comparison descriptive. Release anonymous counters, exact distance to
the preceding occurrence (zero for first sightings), enclosing bytes
and shared trace hashes. Exclude ranks, query identities and terms.

The public replay must validate the funded registers and ranks of
admissions from the anonymous receipts. A separate independent check
will recompute the physical decisions using the frozen sparse
directory, opposite grouping direction and direct offer enumeration.
