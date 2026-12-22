# A limit on buying storage with bounded donor reuse

The [strict test](pos-run-calls-results.md) rules out even one
stored byte saved while protecting both calls and requested bytes
at every reset. The [priced optima](pos-coupled-call-results.md)
for independent donors permit a trade. Bound the same trade with
coalesced requests, including an arm with carried donors. This
extends the existing retrospective work on the 1.25B V5 journal.

## Question and controls

Maximize total POS payload saved subject to no increase in
requested bytes plus `c` times the call count for **any**
terminal reset pattern on one complete sweep of sorted keys.
Keep the [successful bounded model](pos-run-calls-protocol.md)
and equally cached inline comparator, each at both matched
primary caps of 262,144 B and 249,802 B. Price each call at
0, 64 or 256 byte-equivalents. Test independent references,
fresh batches and batches with carry. A group within a
primary request can serve up to 16 consecutive full single-key
ranks with up to 12,342 B of new donor payload. A checked
overlapping donor may bridge groups of the same chain in the
carry arm. Do not allow carry between keys or across holes.

Use the [common adversarial reset](pos-whole-call-proof.md)
for each call price. Bound the total number of primary calls
saved at this reset by choosing all available descriptors.
Keep the earlier sum of per-key maximum credits separately.
Ignore primary partition boundaries inside eligible runs
when pricing donor work. This grants more freedom to the
reader than the actual model.

## Registered bounds

The private journal records pair lengths and adjacency of POS
keys. It omits the individual lengths, skips, offsets, lane
values and checksums required to verify OSP continuity. Keep
any legal split of the pair lengths in each group under the
[V5 equations](pos-run-calls-proof.md#reconstructing-split-costs-on-the-width-lattice).
For carried chains charge half the sum of pair lengths plus
half the two unmatched outer donor lengths. Lower-bound these
endpoints independently and permit inconsistent hidden lengths
between groups. Keep the full least fresh cost when no boundary
is shared. Include ordinary singleton delivery in every arm.

For each `c` and positive rational `a/b`, maximize twice
`b` times storage saved less twice `a` times the relaxed read
excess before primary savings. Use exact integer arithmetic.
Add the corresponding primary credit, divide by `2b` and round
down. Intersect all resulting upper bounds and the total
unpriced displacement. Keep separate the calculation with
no primary credit, which bounds a stricter problem. Use
integer prices

```text
1 2 4 6 8 10 12 16 20 24 28 32 36 40 48 56 64 96 128
```

and the [independent price](pos-reset-dual-proof.md) for each
call cost, respectively `161/93`, `485/86` and `869/278`.
Reconcile the three independent scores at these prices with
the earlier receipts. Preserve all prices regardless of which
ones contribute the smallest bounds. Do not infer attainability
from any positive upper bound.

## Validation and handling

Compare a rolling prefix program against exhaustive small
placements, group boundaries and carry choices, with direct
enumeration of possible donor splits. Exercise synthetic
cap boundaries, incompatible lengths, mixed ranks and a
partial final rank. Include the public synthetic V5 journal.
The five adaptive controls do not satisfy the width model.

Run one low-priority read-only Python worker on the private
journal once the sources and generated checks are frozen.
Limit the worker to 20 minutes, 120 MiB peak RSS checked
at phase boundaries and 100 KiB aggregate output. Preserve
stops and mismatches. Publish only aggregate counts, price
results, resource records and commitments. No private source
frames, labels, terms or rank lists leave the workspace.
