# Ruling out a donor batch without seeing its offsets

The [bounded donor model](pos-run-calls-protocol.md) permits
one OSP request to serve several contiguous POS descriptors.
When can a placement avoid **any** extra calls, compared with
equally cached inline POS? The [rank journal](pos-wd-holdout.md)
gives the combined length of each descriptor's donors. It
omits the actual OSP positions, individual lengths and skips.
We can still eliminate impossible batches before charging
any credit for them.

```mermaid
flowchart LR
    A[Inline key costs and complete frame lengths] --> B[Per-key primary slack]
    C[Summed donor lengths] --> D[V5 interval equations]
    D --> E[Minimum fresh and carried bytes]
    E --> F[Maximum storage displaced by one donor call]
    F --> B
    B -->|Multiple calls possible| U[Conservative upper bound]
    B -->|At most one| G[Fresh batch only]
    G --> H[Separate and retained contact tests]
    H --> I[Path matching with singleton bridges]
    I --> J[Relaxed storage ceiling]
```

## From a complete sweep to a local restriction

Use the [bounded-call expansion argument](pos-demand-cut.md#total-calls-under-bounded-in-group-reads)
for each key separately. Every descriptor is `R=22` bytes and
the largest original frame has length `M`. A donor request
serves at most `K=16` descriptors inside one primary read. A
primary read of at most `C` bytes with `k>0` donor calls would
occupy at most `C+kK(M−R)` bytes after restoring those ranks.
Under `K(M−R)≤C−2(M−1)` this is at most `(k+1)(C−M+1)`.
Longest-prefix grouping needs at most `k+1` inline reads,
because every group before the last contains at least `C−M+1`
bytes. A group with no donor calls is already inline.
Consequently total calls on each key cannot decrease, including
when its leading frame is already held. Whole-sweep neutrality
in both endpoint modes requires equality on every key in each
mode. Any mixture of the same resets then has equality too.

Consider a key when it starts without a retained frame. Let
`B` be its original payload and `A` its original primary call
count. If the maximum payload displaced by one donor call is
bounded by `J<C`, repaying `r` donor calls requires

```text
B−rJ ≤ (A−r) C
r ≤ floor((AC−B)/(C−J)).
```

Also `r≤A−Amin` where `Amin` uses all descriptors, since
shortening only helps primary partitioning. The [screen](../bench/vldb/packed_study/run_calls.py)
takes the smaller limit. All keys at or below the cap have
zero slack for a donor call. When a key may have several,
bound its savings by `rJ` and the sum of available descriptor
savings. Summing per-key ceilings is safe even if it counts
a descriptor more than once.

## Reconstructing split costs on the width lattice

A verified chain requires complete constant-key V5 ranks
and two complete constant-key OSP frames per descriptor.
One full donor consists of two constant columns and a
distinct ordered subject lane. It therefore has length

```text
b = 27 + 32w,      8 ≤ w ≤ 64.
```

There are 256 different subject IDs, and each column uses
a whole bit width on all 256 rows. A rotation preserves
distinctness. The same condition applies to a full single-key
POS frame. An isolated reference requires neither condition.
The first and last donor frames of a **successful** chain
must satisfy it even if only some rows are used.

Let `dᵢ` be the known sum for a candidate pair. Consecutive
successful descriptors overlap in a complete donor, so

```text
dᵢ = bᵢ + bᵢ₊₁.
```

Start with the possible final donor lengths
`[283,2075]` in steps of 32. When prepending an equation to
a feasible interval `[l,h]`, reject any sum outside the
required residue `566 mod 32`. Otherwise assign

```text
l′ = max(283, dᵢ−h)
h′ = min(2075, dᵢ−l).
```

Both endpoints retain the correct residue. An empty interval
rules out the entire extension. Conversely, every permitted
point has a neighboring donor in the previous interval and
thus a complete assignment of lengths satisfying the equations.
This says nothing about the actual physical offsets, skip,
checksums, row order or values.

For `n` descriptors let `F` be the sum of their pair lengths
at alternating positions counting from the **last** one.
Those pairs are disjoint. For odd `n` they cover all donors.
For even `n` they omit exactly the first. At the final
interval `[l,h]` this gives

| n | Least fresh transfer | Least with first donor held |
|---|---|---|
| Odd | `F` | `F−h` |
| Even | `F+l` | `F` |

Use the held lower bound when computing `J`, allowing even
an unverified carry. Keep every potential chain of length at
most 16 whose lower bound fits 12,342 B. Include the largest
single descriptor displacement separately. This cannot
underestimate the saving of one call. The two arms with and
without carry coincide once every key can repay at most one
call, because its only batch must start fresh. Decoded
terminal POS retention does not authorize carrying an OSP
donor across a different key.

## One donor call

When each active key can afford at most one donor call, a
nonempty placement on that key must be a singleton reference
or a single complete eligible batch. A batch with multiple
descriptors consists exclusively of single-key ranks. It
therefore persists in the separately started and retained
versions of the scan. Its donor bytes must meet the fresh
limit. To protect bytes per key as well as calls, require
those bytes to be at most the sum of displaced POS bytes.
A candidate passing this necessary test can still fail the
actual physical checks.

For a potential interval of `n` consecutive ranks, combine
the compressed primary descriptors into one indivisible token
of width `22n`. This is necessary because one grouped donor
request serves only descriptors in the same primary read.
The [greedy contact formula](pos-sweep-proof.md#linear-individual-test)
then gives the exact smallest number of primary groups under
this constraint, allowing any legal partition. Check for a
reduction of one in both modes. A deterministic reader can
also split a batch at a primary boundary, losing that credit.
Allowing realignment is optimistic.

The best private alternative per key is now the maximum of
the original singleton saving and the best screened interval.
A mixed singleton can cover two adjacent keys. It can never
touch a third while preserving calls since that would include
an interior singleton with no primary credit. Use the
[earlier matching](pos-sweep-proof.md#a-capacity-certificate-and-exact-matching)
on these private and bridge values. This solves the optimistic
one-call problem exactly. When a multiple-call ambiguity
remains, retain the restricted value for audit and report
the separate slack upper bound.

A prefix pass prices both start modes. A reverse pass extends
all potential runs ending at each rank using a constant number
of integers per extension. For `N` ranks and `T` occurrences
within over-cap keys this adds `O(N+KT)` work and two prefix
arrays over the longest key to the earlier singleton test.
Only aggregate counts leave the audit.
