# Reopening a spilled join one row at a time

The [runtime observer](runtime-accounting.md) showed how to measure
a reservation refusal and the lifetime of scratch runs independently.
Here we change the working set of a spilled compatible-mapping join.
The mode is opt-in on a per-query `MemoryBudget`. It does not change
the spill decision, the input algebra, memory limits, other blocking
operators or the default query path.

On a planted skew example both input vectors passed the existing
individual size checks. Reopening their full partitions required more
than the budget. Streaming completed all four affected attempts in
the final diagnostic, with peak reservations of 43,232 bytes under a
168 KiB budget. These are **logical workspace charges**, excluding the
incoming row vectors themselves. They say nothing about process RSS
or latency.

```text
Before
    left and right rows → sequential partition writers charged twice
       → full left and full right partitions + hash table
       → tagged result rows → sort by both positions → rows

After
    left and right rows → one set of charged writer buffers
       → smaller partition as flat IDs and bucket links
       → probe one row at a time
           ├─ one contributing pair, left probe → rows in arrival order
           └─ other cases → sort positions and permute row headers in place
```

The [policy guide](runtime-policies.md) compares these controls and
the [one-word file summaries](runtime-lengths.md) used for later
growth decisions.

## Opt-in interface

```rust
let budget = MemoryBudget::spilling(168 << 10)
    .with_streaming_join_spill()
    .with_accounting();
let opts = Options { memory_budget: Some(&budget), ..Options::default() };
let result = query_with(&snapshot, text, &opts);
let report = budget.report().unwrap();
```

The hidden builder enables the experiment for joins that were already
going to spill. The tests sometimes use `with_spill_rows(1)` to isolate
the post-spill choice. An ordinary `MemoryBudget::new` without a scratch
directory never writes a run. No server behavior changes.

## Algorithm and scope

A key consists of columns bound in every input row on both sides.
Every compatible pair must agree on those columns. If there is no such
column the existing nested-loop path remains in use. Otherwise the
same hash state assigns both sides to files. Matching keys land in the
same partition. An empty partner eliminates a partition without reading
it.

Write the inputs sequentially and drop each vector after its write.
For a nonempty pair let `n` be the smaller row count, `w` the number
of variable slots and `b` the least power of two at least `n`. The
[partition index](../crates/triplelight-exec/src/join/spilled/stream.rs)
holds a contiguous `n×w` array of term IDs, one source ordinal and
one link per row, and one tail index for each of `b` buckets. The
64-bit charge is

$$
8nw+16n+8b.
$$

Hold one read buffer, one encoded record, one decoded row and one
transient candidate. Check every key column on a bucket hit, then use
the same SPARQL compatibility and merge routine as the original join.
The logical left and right argument order is preserved even when the
physical left partition is smaller. All matching occurrences survive.

### Preserving order

The incumbent result visits left input positions in order and, within
each, visits the right positions in order. In the general case each
output carries a separate tag consisting of these two positions and
the current destination index. The two source positions uniquely name
a pair of input occurrences. Sorting tags therefore gives a unique
permutation, including duplicate solution mappings. Following each
permutation cycle once puts the row headers in the required order
without constructing another output vector.

A common alternative is to prepend each build row at the head of its
hash chain. This reverses the right input order. The second version
instead stores one tail pointer into a circular list. Inserting the
new row after the old tail, then advancing that pointer, preserves
the file order with one link and no auxiliary array. If exactly one
partition pair has two nonempty files and its left input is probed,
the probe and the matching subsequence of every bucket are already
in increasing input order. These two conditions suffice to drop all
result tags and the final sort. They are checked against actual file
row counts after both writes.

### A growth guarantee with simultaneous reservations

[Output growth](../crates/triplelight-exec/src/join/spilled/stream/ordered.rs)
reserves header capacity and ID capacity before appending a row. A
temporary charge covers the old headers while replacement arrays
exist. Existing ID allocations stay in place. Conservative accounting
can make an otherwise feasible final capacity unreachable after a
poor growth choice. The first version encountered this effect.

For direct-order output let `U` be the product of the two file row
counts. Every output consumes one distinct pair, hence there are at
most `U` rows. Let `p` be the charge per output slot, `h` its header
charge and `M` the bytes available to the output after the index,
read workspace and run metadata have been reserved. Assume `M` stays
fixed, array sizes are representable and the allocator succeeds.

**Claim.** If `Up≤M`, the direct-order path never fails a growth
reservation, even with simultaneous header charges.

At a growth point there are `n` live slots, all occupied. Maintain
the invariant `Up+nh≤M`, true initially. An ordinary growth to `j`
slots with `n<j≤U` uses at most `jp+nh≤M`. If `Up+jh≤M`, take
this step. Otherwise reserve all `U` now. The invariant guarantees
that final step fits. The last affordable point can precede the
final ordinary doubling. This proof also covers the exact boundary
`Up=M`, where the first allocation must already take `U` slots.
The [test](../crates/triplelight-exec/src/join/spilled/stream/tests.rs)
checks 864 combinations of bound, width and available space.

A loose Cartesian upper bound can still lead to unnecessary reserved
capacity. If the upper bound does not fit, the method attempts ordinary
bounded growth until the actual results stop or one increment fails.
The guarantee does not extend to changes in concurrent usage or to
the tagged path.

## Failure accounting

* A cancelled query unwinds both run owners, the partition index and
  pending output. Polling covers records, long chains including denied
  matches, tag sorting and permutation cycles. The original key
  discovery pass precedes this dispatch.
* Truncating the input after both writes produces a storage failure.
  A diagnostic checks all 864 written bytes as aborted, followed by a
  successful query on the same budget. The cancellation fixture checks
  393,264 abandoned bytes and successful reuse.
* Impossible table dimensions are rejected before capacity arithmetic
  can wrap. The sentinel refusal is `u64::MAX` even at a maximum budget.
  It identifies an unrepresentable request.
* The charge excludes allocator overhead, filenames, stack objects,
  filesystem blocks, kernel buffers and shared caches. Child materialized
  rows were individually fit-checked by the evaluator. They are not
  charged as retained join workspace while the first run is written.
  Returning a vector also transfers it to the evaluator's existing
  output-size check. A private ledger cannot establish a process-wide
  memory ceiling.

## Planted controls and regressions

The [SPARQL fixtures](../tests/spill/join.rs) check exact RDF terms,
multiplicities and order, including an unbound slot and repeated
language-tagged literals. Skew uses 4,097 rows on one side and three
on the other. Only one large-side row is compatible. When the right
side has three rows, the run threshold is forced to one. When the
right side is large, the ordinary build estimate causes the spill.
Both raw IDs decoded after execution and fully owned solutions are
checked against the same independently specified three-row answer.

The dense example has 48 rows on each side. Every one of its 2,304
pairs matches. Its final estimated row bytes are 92,160. A 64 KiB
budget cannot hold that answer. All variants still fail, and the
streaming paths have **higher** reservation peaks in that failed
case.

The [tagged capture](../bench/results/runtime-accounting/stream/tagged.tsv)
and [direct capture](../bench/results/runtime-accounting/stream/direct.tsv)
each retain 16 attempts with seven paired control cases and two
additional I/O checks. The table reports observed peak reserved bytes
on the shared local ARM64 debug host. The charged raw run payloads
are unchanged at 98,400 bytes for skew and 2,304 for dense. A cell
marked limit returned no rows.

| Case | Limit (KiB) | Existing | Streaming with tags | Streaming with direct order when eligible |
|---|---:|---:|---:|---:|
| Large left, IDs and owned | 168 | 86,016 limit | 43,232 | 43,232 |
| Large right, IDs and owned | 168 | 86,016 limit | 43,232 | 43,232 |
| Dense | 64 | 32,768 limit | 55,179 limit | 63,371 limit |
| Dense | 128 | 129,024 | 108,427 limit | 122,763 |
| Dense | 512 | 262,144 | 427,915 | 208,779 |

The first candidate regressed at 128 KiB. With 1,024 occupied
slots it failed the extra 49,152-byte header reservation. At 512 KiB
its peak also exceeded the existing path. Direct order removes the
tags for this case. At 128 KiB the algorithm takes the full bound
from 512 slots before another doubling would make the replacement
unaffordable. This resolves the planted regression without changing
the limit.

Neither the old peak nor the new peak alone compares actual heap use.
The existing path checks some charges after constructing the output and
its run partition estimate can be rejected before anything is read back.
Each of the four changed completion outcomes therefore reflects a change
in both physical layout and admission. The tiered accounting and
one-partition order rule are integrated in the second candidate.
Performance on multiple skewed keys, large real queries and concurrent
budgets remains unmeasured.

The storage control supplies a regular file as the scratch directory.
Its failure and the subsequent retry share a budget. The retry's
unwound and materialization counters are consequently cumulative.
All completed test calls check zero live spill bytes, zero outstanding
reservations and no cleanup failures. The [independent accounting
model](../bench/vldb/spill/verify.py) recomputes the status, peak,
bytes and row counters for every recorded attempt. Its fixed writer
descriptor size applies to the measured toolchain and host.

A [separate spill codec experiment](runtime-packed.md) crosses the two join paths
with packed ordinal records, including both dense refusals at 64 KiB.

An [allocation experiment](runtime-scratch.md) isolates lending decoded rows
and reusing rejected candidates, with separate controls for both.

## Reproduction

Verify both frozen ledgers from a checkout containing this document.

```sh
root=bench/results/runtime-accounting/stream
python3 -B bench/vldb/spill/verify.py | cmp - "$root/summary.json"
```

Rebuild the two original Rust revisions to replay the measurements.
Separate target directories prevent reused test binaries. The
diagnostics contain neither queries from a private corpus nor clocks.

```sh
set -eo pipefail
root=bench/results/runtime-accounting/stream
tmp="$(mktemp -d)"
export CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 CARGO_PROFILE_TEST_DEBUG=0 CARGO_PROFILE_DEV_DEBUG=0
for variant in tagged direct; do
    revision=329cd6cf4b1ed0f9d6f694551f60120635e800c4
    if [ "$variant" = direct ]; then revision=ed6dd4120b9942c1d1a681666be774a2488a4b1a; fi
    git worktree add --detach "$tmp/$variant" "$revision"
    (
        cd "$tmp/$variant"
        export CARGO_TARGET_DIR="$tmp/target-$variant"
        cargo +1.100.0 test --locked -p triplelight-exec --lib join::spilled::stream
        cargo +1.100.0 test --locked --test spill join:: -- --nocapture --test-threads 1 \
            > "$tmp/$variant.log" 2>&1
    )
    git worktree remove "$tmp/$variant"
    python3 -B bench/vldb/spill/verify.py --extract "$tmp/$variant.log" | cmp - "$root/$variant.tsv"
done
```
