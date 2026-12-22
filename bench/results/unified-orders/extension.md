# Full native scans in all six orders

This supplement leaves the [parent experiment](README.md) intact.
Use its full image only when the registered builder completed and the
original, independently replayed result agrees with the image digest.
The production source is an immutable four-index store. The reader is
the same binary used for the parent comparison. The
[producer](https://github.com/odysa/triplelight/tree/8077ba8e5d3a2ec508d2e46b695792d1d4b1b01a/bench/vldb/unified/production)
can emit two more direct orders and can reverse the final two
coordinates within one first-key group.

```mermaid
flowchart LR
    subgraph Before
        A[Production SPO and POS] --> B[Full D image]
        B --> C[Two cold checks]
        D[Sorted 100M subset] --> E[Six projected checks]
    end
    subgraph After
        F[Same full D image] --> G[Stream one permutation]
        H[Production SPO POS PSO OSP] --> I[Direct producer]
        H --> J[Regroup SPO or OSP tails]
        I --> K[Strict row and EOF comparator]
        J --> K
        G --> K
        K --> L[Both process reports and source digests]
    end
```

## Fixed questions

Compare 1,253,567,798 rows per scan. Add cold PSO, OSP, SOP and OPS
in that order. A cold six-order check requires all four plus the
complete native parent including its SPO and POS comparisons. The
warm sequence is SPO, POS, OSP, PSO, OPS, SOP. It has its own six
outcomes. It cannot repair a cold failure. Each state has one
attempt per scheduled order. Record refusals, missing pages, reader
errors, producer errors and timeouts. Keep an attempted comparison
even when a previous one failed. Missing a usable parent blocks
the dependent experiment.

Require zero or full resident pages of the physical permutation
and candidate image immediately before each cold or warm scan.
Record preparation outside the elapsed pipeline time. The 2,700 s
limit covers the producer and consumer together. Both inherit the
24 GiB address-space ceiling. Check the 20 ms sampled sum of RSS
against 24 GiB and require 4 GiB of free disk. A short-lived process
can escape a poll. Keep individual wait4 peaks as well. The internal
reader grant is 22 GiB. No scratch files are expected.

SOP reads SPO. OPS reads OSP. Check the exact SHA-256 of the input
order against its own earlier direct scan. The output order must
agree row for row with the candidate including strict monotonicity
and exact EOF. Charge the producer's sort work, CPU, reservation,
peak pairs, groups and elapsed time. The producer reserves up to
2 GiB of 16-byte pairs for one group. No disk fallback is allowed.
A group exceeding this grant fails that comparison. A successful
stream checks 30,085,627,152 bytes. An elapsed rate includes consumer
validation and pipe backpressure. It cannot measure uninstrumented
index speed or SPARQL latency.

## Checking group accounting

Let `g` be the number of groups, `k` the reported largest size and
`a` the number sorted. The `a` sorted groups must each have between
two and `k` rows, and the others between one and `k`. Check the two
sums separately. At least one nonempty category must have enough
rows to give one of its groups exactly `k` after paying the minimum
for all its other groups. This also suffices for consistency of the
totals. Assign one maximum to such a group and distribute each
remaining category sum across the available intervals. The checker
compares these conditions to every partition and choice of sorted
groups through eight rows. It also rejects fabricated provenance,
overspent reserves, stale host records and changed cache inventories.

## Reproduction

Use [the pinned trial driver](../../vldb/unified/trial/order_extend.py)
and the parent native directory, including its result, binding and
per-phase files. A separate JSON file binds the parsed parent
protocol under `orders`, the input identity of the new binary under
`producer`, and the output of `order_extend.design()` under `design`.
Keep the original comparison binary and worker settings. Before
execution verify the file against its registered digest. Execute
with one worker per process on the registered Linux host. From
`bench/vldb/unified/trial` run each of `cold` and `warm` once in a
fresh output directory.

```sh
python3 -Werror -B -m unittest test_order_extend
python3 -B order_extend.py "$state" "$protocol" "$native" "$output" \
  --execute "$producer" "$reader" "$store"
python3 -B order_extend.py "$state" "$protocol" "$native" "$output"
```

The second driver invocation replays captured receipts without opening
the underlying graph. An error in the first invocation can leave
a complete ledger containing refusals. Validate that ledger and
retain the original exit status.

The initial local exercise used 26,181 distinct triples with repeated
input records, a four-order production store and an isolated D image.
All ten strict comparisons agreed with independent sorted orders on
two repetitions. Reported first-key peaks were 4,265 for SOP and
4,001 for OPS. The local cache and Linux RSS fields were simulated
in the checker fixture. No cache, memory or timing result follows
from that exercise.
