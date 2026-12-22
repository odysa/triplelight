# Recover the full-sequence peak under a fixed positional call count

The [native scoped worker](packed-phase-evaluation.md) reduced the
opening peak. The five unchanged replay phases brought the peak
over acquisition and reuse back to 271,832 B. Reuse this failure as
a design input. These cases are known, including both deliberately
adverse layouts. Do not claim an unseen test set or elapsed gains.

## Exact geometry

Keep all 50 opening geometries, immutable held intervals and five
replay windows, strict frame boundaries, no overread and the original
maximum bytes per call. First minimize call count as before. For
the opening, require a single reusable temporary allocation and a
nonoverlapping caller-side vector table of 0, 32 or 48 B. Derive
the smallest combined capacity, taking the fewest descriptors and
then smallest table on ties. Compare a separate under-constraint
with at most the previous minimum descriptor count. Also evaluate
the sensitivity of allowing one extra opening call. If the original
grant is insufficient, keep the failure and allow the earlier
multiple-phase plan only as a labeled fallback.

On replay, prohibit rereads of retained bytes. Minimize single-buffer
capacity while preserving each missing range's original number of
submissions. Compare full previous scratch, shrinkage at the same
physical groups and exact regrouping. An all-resident hit must need
no source temporary bytes. Keep the same lease and account for
checked decoder paths separately.

Cross-check tiny instances by exhaustive contiguous partitions.
For the frozen fixture use an independently formulated reachability
or dynamic verifier of minimality. Keep infeasible grants and the
differences in descriptor count, allocation volume, and peak.
Use one low-priority process per pass, a 300 s replay bound, and at
most 32 MiB of public evidence. Freeze software before full transfer.
The input is the public compressed archive
`870c5dac51a99ce30313e8d85e53c64a3e245e6e06d95c5487256408c772ed22`.

## Later native validation

Stage a separate disposable native worker after the geometric proof.
Recheck all assembly, answer and memory accounting. Retain the
previous scopes and report maximum requested live heap over each
complete sequence including the already-live lease on every replay.
Record the increased planning work and unhelpful cases. Only the
later native protocol may change test code. This analysis uses no
production changes, customer data, new Rust builds or live reads.
