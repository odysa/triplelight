# When can a zero-payload POS alias replace a real read?

The [resident-address model](pos-run-alias-protocol.md)
changes the unit of physical storage. Logical POS directory
entries remain in rank order. A tagged entry contributes no
local payload, so the next inline frame starts immediately
after the previous inline frame. During one key scan those
remaining frames can be fetched together up to the primary
cap, even through a sequence of aliases. A selected rank still
costs one independent whole-donor read per actual use.

```mermaid
flowchart LR
    subgraph Existing
        A[Resident POS entry] --> B[Read 22 B descriptor]
        B --> C[Read complete OSP donor interval]
    end
    subgraph Proposed
        D[Tagged logical POS entry] --> E[First OSP row]
        F[Resident OSP lengths and checksums] --> G[Rebuild canonical descriptor]
        E --> G
        G --> H[Check descriptor and fetch full donors]
        H --> I[Verify both frames and selected POS sequence]
    end
```

## An address without a new directory field

The current V5 [logical directory](../crates/triplelight-storage/src/disk_index/mod.rs)
stores a last triple, a CRC and a 64-bit payload length.
The [canonical 22 B reference](../crates/triplelight-storage/src/disk_index/shared.rs)
contains the first donor byte offset, row skip, last frame's
row count minus one, and two length and CRC pairs. Absent
second-donor fields are zero. All these values follow from
the **starting OSP row**, the number of requested rows, the
paired OSP row count and one or two resident OSP block entries.

A new format could reserve the high length bit and use the
remaining 63 bits for that row number. A tagged address is
admissible only in range, with checked arithmetic through the
last requested row and the expected immutable OSP snapshot.
Keep the POS directory checksum on the rebuilt descriptor.
The enclosing directory identity must cover the tagged entry.
The ordinary donor checks still apply to both complete frames
before emitting rows, with POS order and fence validation.
A missing, truncated or changed donor source is a refusal or
error. Existing readers require a separate format identifier.

At open, an ordinary POS metadata slot can hold either the local
offset and length or the row address with zero local length.
Use only inline lengths to advance the file offset. This
requires the logical-order directory layout. The existing
shared format uses some of its length bits for reordered slots.
The hypothetical change grants no additional slot for reordered
payloads. The [audit](../bench/vldb/packed_study/run_alias.py)
tests the arithmetic of this design. It does not encode, read
or validate a native file.

## Call monotonicity

Every frame here is at most half the request cap. Inserting
one frame into an inline ordered list increases its minimum
primary count by at most one. If inserted between groups,
allow one additional group. If inserted inside a group, the
smaller fragment is at most half the cap. It fits beside the
inserted frame. The larger fragment fits on its own. The
empty-list case also needs one additional group.

Removing a rank and charging one donor call for it therefore
cannot reduce total requests on a key. This holds regardless
of the other choices. Whole-sweep equality at the reset and
retained endpoints requires equality on every key in each
mode. It then holds for every intermediate reset pattern.
Furthermore **every subset** of a call-neutral selection must
also be call-neutral. If the metadata needs one extra request
per use, even one alias becomes impossible under this rule.
The resident-directory assumption is material.

## Which singletons can repay a call?

A one-rank key pays exactly one request with or without
an alias, or zero when the leading rank was retained.
A multi-rank key fitting one read cannot repay any alias
when started separately. For a longer key, use the
[linear contact test](pos-sweep-proof.md#linear-individual-test)
with middle width **zero** under both starts. A held leading
rank imposes no test in the retained mode. Removing the
middle frame lets the final prefix and initial suffix group
meet if their widths sum to at most the cap. When one side
is empty the nonempty side alone determines the count.

To check all incident keys without expanding the full sweep,
let `l` indicate continuation from the preceding frame and
`r` continuation into the next one. If a frame contains only
one key, it belongs to `l OR r` multi-rank keys. If it contains
several keys, it belongs to `l+r` such keys. Interior keys
of a mixed frame are necessarily singletons. Each multi-rank
incidence requires two successful votes at its own key.
A cold and retained mode that coincide give two votes from
one test. An offered rank survives only with all required
votes. A missing one rules it out even when many other
ranks are also selected.

## Independent aliases and a path of remaining choices

A survivor with zero multi-rank incidences is independent
of every other rank. Take all such aliases with positive
storage savings in the call-only arm. When protecting bytes
on every use, also require donor payload at most the inline
width. The same test applies to remaining candidates.

For a multi-rank key let `A` be the original number of
primary requests, `B` its payload and `M` the largest
surviving width there. A neutral selection of `q` aliases
must leave at least one inline rank. Otherwise it would
issue one request per rank while any two inline ranks fit
together. Thus

```text
q ≤ A−1
B−qM ≤ (A−q) C
q ≤ floor((AC−B)/(C−M)).
```

Also bound `q` by the candidate count. If no key can pay
twice, a survivor with one multi-rank incidence belongs
privately to that key. A survivor with two must link adjacent
over-cap keys. Nontrivial keys never occur between the two
multi-rank ends of the same frame. Take the best private
choice per key. Compare extending a prefix solution with this
choice against the solution two keys back plus the shared
choice. Induction on the last key gives the exact maximum
storage saving. Retain a witness and reconstruct both
endpoint costs independently.

If a key may admit several choices, retain the same feasible
matching. For a separate upper bound charge each multi-rank
key its quota times the largest individual saving, capped
by its available savings. This may count a bridge twice.
The resulting gap stays explicit.

## Storage, bytes and requests

One chosen rank saves its full local width `L` minus the
stated metadata surcharge. Its payload change per use is
`d−L` with `d` the summed donor lengths. Each mixed rank
appears between once and its key count `m` times. Its internal
reset boundaries are disjoint from those of every other rank.
Thus the exact best and worst aggregate requested-byte changes
are sums of `min(d−L,m(d−L))` and `max(d−L,m(d−L))`
respectively. The per-use guard is stronger than requiring a
nonpositive aggregate. The call-only optimum has no byte
guarantee.

This model counts requested payload, independent logical
calls and stored bytes. It excludes directory memory traffic,
address reconstruction CPU, filesystem page alignment and
OS caching. A duplicate table of just the 16 B OSP block
records would be an additional memory charge. Side-table
controls also assume residence and exclude allocator overhead.
