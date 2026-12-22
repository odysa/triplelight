# Put a POS projection address inside its resident directory

The [strict impossibility](pos-run-calls-results.md) charged
a 22 B POS payload for every projected rank. Change exactly
that premise for independent donor reads. This retrospective
test uses the [same 1.25B source](pos-wd-holdout.md) and the
public synthetic V5 control. It changes no store or reader.

## Proposed address

In logical order each V5 POS directory entry contains its last
triple, a checksum and a 64-bit length. A distinct format could
tag the length's high bit and store the starting OSP row in
the lower 63 bits for eligible projections. Such a rank has
zero local payload. Inline widths still determine contiguous
local offsets. The ordinary canonical descriptor can be rebuilt
using that row number, rank size and the paired resident OSP
directory. Retain the checksum on that descriptor. Charge one
complete authenticated donor request for **every** use, even
when an adjacent reference overlaps a donor. No chain, cache
hit, gap, overread, carry or speculative access on OSP.

Assume the current immutable paired directories are resident
and the source identity has been checked. Report the case of
a separate 16 B copy of OSP block metadata per source rank.
Also test a resident side table costing 8 or 22 extra stored
bytes per selected reference. In all cases the old 64-bit
length slot serves as an address. Consider separately one
extra lookup request per use when metadata is unavailable.
Do not change directory size, eliminate a donor, alter row
order or charge term data to the journal.

## Physical guarantees

Compare equal primary caps of 262,144 and 249,802 B. Charge
ordered, longest-prefix packing of remaining inline frames
across omitted ranks within each key. Each complete sweep
visits every nonempty predicate-object key in order. Compare
with inline POS under the same arbitrary reset choices at
terminal frame boundaries.

Maximize storage independently for two requirements.

* No extra total calls at either endpoint, hence under every
  matched reset pattern if no individual call count decreases.
* Additionally, no selected rank may increase requested bytes
  at any use.

Test the three stated storage overheads in each arm. Derive
the exact answer if every key permits at most one reference,
including keys contained wholly inside mixed ranks. Handle
adjacent shared choices consistently. If the single-choice
condition fails, report both restricted savings and an upper
bound. Record actual calls, payloads, storage and checksum
reconstruction counts for each witness, plus commitment to
the selected bit vector. Retain losses in the call-only arm.

## Validation

Independently enumerate tiny layouts and all reset patterns.
Test a single key rank, multiple keys entirely within one
rank, a mixed bridge, partial terminal retention, and a
case admitting multiple calls on a long key. Pin a public
V5 replay and reconcile inline totals with the previous two
primary controls. The journal cannot certify any particular
encoded address or verify the contents of a native store.

Freeze tests and source before the first private run. Use
one read-only low-priority Python worker with a 20 minute
limit, 120 MiB peak RSS checked at phase boundaries and a
100 KiB aggregate output limit. Preserve stops and failures.
No individual addresses, ranks, names, graph data or raw
journal files leave the workspace.
