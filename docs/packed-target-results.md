# Repeating a checked target across layout changes

This follows the [registered small experiment](packed-target-protocol.md)
and the [GCP regression diagnosis](packed-reuse-limits.md). The question
is whether retaining partially checked (P,O) lists on V6 or shared POS
changes the demand that caused the multi-input regression. Two changes
have independent controls. Neither is enabled by default.

```mermaid
flowchart LR
  subgraph Before
    a[Sorted tails] --> b[Batch]
    b --> c[Selective V5 coverage or uncached windows]
  end
  subgraph Opt_in
    d[Sorted tails] --> e[Optional identical-restriction removal]
    e --> f[First live batch]
    f --> g[Compute target frame windows]
    g --> h[Eight prefix hints per index]
    g --> i[Existing complete posting or checked coverage]
    h --> j[Admit under the same memory budget]
    j --> i
    j --> k[Uncached scan on refusal]
    k --> l[Mask intersection]
    i --> l
  end
```

## Semantics and resources

`TL_PACKED_REUSE=immediate` extends the progressive filter to checked
projected POS and adaptive targets. `second` defers a new admission
until another nonempty demand for that prefix. `rank` also requires
the first logical frame rank of that previous request to be in the new
windows. The demand may occur in the same query. A complete posting can bypass all three policies. The
existing full/reuse pool, dense-span, minimum-size and cancellation
checks still apply. No trace switch is needed for execution.

An immutable index's nonempty two-term prefixes occupy disjoint row
ranges. Their positive exclusive end ranks uniquely identify them.
Eight (end rank, first frame) pairs occupy 128 bytes on 64-bit hosts,
charged in the packed pool directory, including when the experiment
is off. Clearing the generation clears the hints. History determines
admission only. It never establishes frame validity. A frame still
requires checked data and a release-published completion bit before a
reader can use its masks. See the [coverage proof](../bench/vldb/packed_progressive.md).
Reported admission bytes count new reservations. They exclude fixed
directory space and transient workspaces and do not measure peak RSS.

Independently, `TL_PACKED_DEDUP=targets` removes identical restrictions
from an accepted three-to-eight-list intersection. A duplicate needs
the same immutable index instance and both identical prefix terms.
Each fixed tail is a set, so the same restriction adds no further
membership condition. Keep the first occurrence. Fall back before
emission if fewer than two restrictions remain. Multiplicities from
other bindings stay with the upstream SPARQL operator.

## Controlled replication

Both captures use the [same reader](https://github.com/odysa/triplelight/commit/eb743e88f172b65951dfb1394de7817aa4034904),
binary hashes, OS boot, dictionary and 1,402,467-triple arithmetic
fixture. V5 and V6 each have an independent and a shared POS base.
First run the four original files. Repeat using logically ordered
POS for the two shared bases from the [physical placement study](pos-order-results.md).
The independently encoded files are identical across trials. These are
local Darwin ARM64 development observations on a shared host. New
workers clear application state. OS residency is uncontrolled and
execution order is fixed. Retained timing fields support no speed,
cold-cache or tail-latency claim.

Each trial uses 1,056 workers. Cross five strategies (adaptive,
original progressive, immediate, second, rank) with duplicate removal
off/on, then add a cursor baseline. Replay each group for three cycles.
Keep all seven priming requests separately at cycle −1. The shared
group uses the gap queries. Settings, full inventories and query hashes
are in the first record of each [capture](../bench/results/vldb-target-order-v1/).

| Interface | Original POS calls checked | Ordered POS calls checked |
|---|---:|---:|
| Embedded Rust IDs | 6,644 | 6,644 |
| HTTP | 6,644 | 6,644 |
| Separate instrumented HTTP | 6,644 | 6,644 |

All 39,864 typed answers match the independently generated expected
multisets. The embedded probes additionally check ID row counts. The
diagnostic parser retains every packed event and all block-cache slots.
A target visit counts a logical frame request after coverage. Read
counts and bytes are application-level positional reads across the
instrumented slots, including dictionary activity. They say nothing
directly about physical device I/O.

Pair each diagnostic request with its counterpart after logical
placement. All packed events, bytes, hits, misses and evictions
match. On each independent base all 1,661 POS read counts also match.
On each shared base 1,000 calls use fewer POS reads and 661 tie.
The totals fall by 254,790 positional reads on V5 and 254,814 on V6.
The change in placement itself consumes no extra retained target masks.

## Where reuse pays and where it loses

Three isolated cycles of `31-reorder` on shared V6 follow. Visits,
reuses and bytes are identical across placements for each row.

| Strategy | Visits | Reused | New mask B | Read B | Reads, scatter | Reads, ordered |
|---|---:|---:|---:|---:|---:|---:|
| Cursor | 0 | 0 | 0 | 115,206 | 1,562 | 1,562 |
| Adaptive | 4,698 | 0 | 0 | 355,994 | 4,757 | 56 |
| Original progressive | 4,698 | 0 | 0 | 355,994 | 4,757 | 56 |
| Immediate | 1,602 | 3,096 | 66,104 | 137,326 | 1,664 | 37 |
| Second | 3,146 | 1,552 | 66,104 | 246,386 | 3,207 | 47 |
| Rank | 3,146 | 1,552 | 66,104 | 246,386 | 3,207 | 47 |
| Adaptive + dedup | 4,632 | 0 | 0 | 342,794 | 4,697 | 41 |
| Immediate + dedup | 1,536 | 3,096 | 66,104 | 124,126 | 1,604 | 22 |

Immediate admission initially spends 66,104 mask bytes for two
targets. It avoids eight visits on the first cycle but needs 25
ordered reads against adaptive's 24. On the next two cycles it
visits only 22 ranks each and needs six reads per cycle. Removing the
repeated restriction makes those two cycles require no target visits,
though they still read 4,400 bytes each. Across all three cycles the
combined arm still reads 8,920 more bytes than the cursor. Two
changes together cannot establish either change's individual effect.

* **Deferral.** Second-demand admission avoids first-cycle allocation,
  but pays the same eventual 66,104 bytes. Rank and second have no
  difference in the measured work counters anywhere in these fixtures.
  Unit tests cover demand changes where their admission decisions differ.
* **Sparse reads.** On `20-scattered` immediate uses 264 ordered reads
  and 17,916 bytes. Cursor takes 262 and 17,796. Adaptive uses only
  eight reads but transfers 63,936 bytes. In the pair sequence, immediate
  uses 287 ordered reads and 231,271 bytes versus adaptive's 30 and
  254,731. At a call price above 23,460 / 257 ≈ 91.28 bytes, the
  latter has the lower modeled transfer-plus-call cost.
* **Order.** Immediate visits 3,267 target ranks and reuses 19,320 in
  either direction of the eleven-query sequence. Ascending order needs
  1,512 reads on ordered POS and descending needs 1,968. Identical
  coverage counts alone cannot select an access strategy.
* **Negative and inactive controls.** On the primed multi-input group,
  every enabled strategy reports zero target visits and 810,742 bytes
  including the prologue. Complete postings already satisfy the demand.
  Each capture removes 840 repeated restrictions, confined to
  `28-repeated`, `31-reorder`, `32-late-empty` and `34-eight`. These
  include cases with no change in reads. No dedup benefit generalizes
  to distinct bag witnesses.

The [first forced test failure](../bench/results/vldb-target-order-v1/initial-failure.txt)
is preserved. A test expected four concurrent successful 1 MiB
workspace reservations in a 2 MiB adaptive pool. One reader retained
another 8,384 bytes. Three workspace refusals reached a test assertion
that expected every callback. The 6 MiB test now checks concurrent
exact results. The 2 MiB test explicitly forces a refusal before any
callback, releases the reservation and checks two serial demands.
The alternative policies pass the same cancellation and corruption tests.

## Reproduction

Use the Rust source pin above with the [integrated build commands](packed-integrated.md).
Set `RELEASE/revision` to the full hash. The original work directory
has the four independent/shared V5/V6 stores as `1/db` through `4/db`.
The ordered work directory uses `synthetic-v5` and `synthetic-v6` with
`independent/db` and `ordered/db` below each. The scratch and output
paths below must be fresh. The compact replay requires no stores.

```sh
p=bench/vldb/packed_study
python3 -B "$p/target_trial.py" "$RELEASE" "$ORIGINAL" "$TMP/a" "$TMP/a.jsonl.gz"
python3 -B "$p/target_trial.py" "$RELEASE" "$ORDERED" "$TMP/b" "$TMP/b.jsonl.gz" --ordered
python3 -B "$p/target_release.py" bench/results/vldb-target-order-v1 --details "$TMP/report"
```

The last command checks both decompressed SHA-256 seals, rederives
every expected result and worker order, then emits signed deltas
by group, cycle and query and the paired placement effects. This
development panel justifies a future randomized, same-boot GCP test.
It does not resolve the earlier cold HTTP tail or establish a
safe default policy.
