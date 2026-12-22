# Exact primary-cut audit after one-frame sensitivity

The [first report](pos-wd-holdout.md) and [fair control](pos-wd-carry.md)
have already exposed the original seven placements, masks, storage,
separate-scan prices, 1,107 inline overflow calls and full-sweep
transfer bytes. This follow-up is a **retrospective mechanism check**.
Freeze its implementation before opening the private journal again.
Use only the same compressed file, read only. No new source
observation, query run or elapsed-time comparison is planned.

## Questions

* What are the missing full-retention primary counts? Reprice all
  seven fixed layouts at all nonnegative integer call prices for
  `q=100` and `q=1000`. Every certified interval in the earlier
  analysis must be contained in the corresponding exact interval.
  Every exact interval must lie in the earlier outer interval.
* With the placement itself variable, does the separable test using
  expected multiplicity lose to an exact solution? Keep zero gaps,
  all deteriorations and all refusals. Distinguish changes in
  stored bytes, transfer and requests. Treat score ties as ties.
* How many physical ranks require joint decisions? Compare an
  independent forward search to the reverse threshold algorithm.
  Track surviving states, work and skipped regions. No build-time
  or peak loader memory conclusion is supported.

## Fixed prices and budget

Take the same whole-frame model, logical order, full donor charges,
256 KiB primary cap and fair terminal-frame holder. A batch size
averages uniformly over its phases. Keep all single-key scans.
For every other setting the comparator also gets the holder.
Use the following additional descriptor selections.

| q | c | Batch sizes |
|---:|---:|---|
| 1,000 | 64 | 1, 2, 7, full |
| 1,000 | 256 | 1, full |
| 100 | 256 | 1, full |
| 1,000 | 0 | full |
| 100 | 0 | full |

Two and seven are the earlier sign transitions. The remaining
parameters come directly from the earlier audit. Do not use the
new results to pick more favorable cases. All input commitments
come from the previous [aggregate ledger](../bench/results/vldb-pos-wd-v1/holdout.json.gz).
The output may contain sums, peaks, result and input hashes and
worker metadata. Never publish keys, frame lengths by rank, the
journal or a selected bit vector. Use one low-priority process,
a 20-minute deadline, 120 MiB peak RSS target and at most 100 KiB
of aggregate output. Stop on a missed bound and retain the
failure. No new native build is needed.

## Solver contract

An interval wider than the cap in the all-inline case is an
active key. Only ranks in the union of active intervals need
global decisions. Split components when successive active
intervals do not intersect. Price component deltas against the
new local choice. Inactive primary terms must be invariant.
Verify reconstructed winners by direct key scans of the entire
rank sequence in both endpoint modes.

The forward verifier tracks free bytes of the two unfinished
groups. Preserve componentwise nondominated prices subject to
an explicit 1,024-label stop. The reverse solver tracks a single
incoming-room threshold and price for a suffix. Preserve its
cheapest staircase, subject to the same cap, and check the
price-dependent bound. A bounded backpointer tape recovers a
witness, subject to 24 MiB. Zero-call prices use the exact
separable rule. Test small instances against all choices and
independently partition each key, including adversarial mixed and
overlapping boundary cases. Test all six public small journals
before the private replay.

## Public pilot before private exposure

The original forward implementation compared each candidate to
every retained state. All six control journals passed and all 60
plans had zero improvement over the local selector. The synthetic
V5 control reached 927 forward labels against one reverse label.
The remaining five controls had no active region. The first
implementation's SHA-256 was
`2da9f5766f05884ebb988a9cc0ecaa3416ced2d9c5c61a21598ade09e6f2e9b9`.

For the private replay keep both objectives, limits, price grid
and all controls. First discard a forward state at least one call
per endpoint worse than the current minimum. Only the leading
unfinished group at either endpoint can still help. The same
future choices with an empty group cost at most one extra call,
even for a very long remaining key. A tie cannot improve the
objective. Perform the remaining dominance comparisons by ordered
free-room coordinates. The same public pilot still has zero gaps,
now at two forward labels on synthetic V5. This changes work,
not the set of attainable minimum scores.

## First size refusal and bounded retry

Worker `578f6798f7e8c73e1924e19849cd00fdc4d6ed68` stopped after
all seven fixed counts and the first heavy case. The post-case
RSS check observed 140,951,552 B against 125,829,120 B, exit 1
with `ValueError: oracle memory limit`. Preserve the
[partial receipt](../bench/results/vldb-pos-wd-v1/cut-attempt.json).
Those results are already known for the retry. This is a resource
failure even if all common counters agree.

In a generated 4,896,750-word allocation control the first allocation
strategy reached 127,893,504 B by light transfer without solving
anything. For the retry reuse the 32-bit arrival array once the
inverse permutation is validated. Two bytes per frame hold the
comparison flags. The rest backs the witness tape with a shared
overflow array, subject to the unchanged 24 MiB tape limit. The
same-size generated geometry remained at 94,814,208 B through all
masks, 112,295,936 B after filling the entire tape. These process
observations are diagnostic, with no isolation of allocator effects.
Keep the original guard, cases, solver semantics and limits. Compare
every overlapping counter before accepting another receipt.
