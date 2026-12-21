# Ordered absence probes under shared cursor pressure

## Preregistered synthetic checks

This is a separate logical experiment following the
[mandatory path component](runtime-component.md) and its frozen worker.
The experiment does not use WDBench instances, infer missing WD outcomes
or modify engine defaults. The [plan](../bench/results/runtime-accounting/flow/plan.json)
commits the ordered inputs and source digests before any finite sweep.
The controls count requests under a unit price. No clock or speedup
claim follows from the model.

For each instance with `n` primary postings and `k` fixed spokes, the
support set is the intersection of the fixed postings with the union of
primary postings. Every routine starts each primary exactly once.
A cursor advances by a lower-bound seek, and a fixed posting supplies
either exact membership or its first successor at the minimum active
primary key. On an unbounded gap, all remaining primary advances are
free. A finite terminal miss costs one per moved cursor. There are no
off-center seeks and no precomputed cardinalities.

| Family | Instances | Matched groups | Construction |
|---|---:|---:|---|
| Exhaustive | 47,424 | 175,936 | All ordered list combinations with 1–3 fixed postings. One or two primary lists use a universe of size three, three use a universe of size two. Include every ordered composition of the fixed count. |
| Static | 5 | 5 | Even primaries, intervening odds, one empty posting. Lengths 1, 4, 16, 64, 1,024. |
| Serial | 189 | 189 | Every grouped cyclic order through six spokes, one through four primary copies in `{1,2,4}`. One absent posting per visited group. |
| Alternating | 310 | 310 | Every composition through six spokes ending in a nonsingleton group, with n in `{2,4}`. Two owners alternate for 1, 2, 4, 16, 64 blocks. |
| Sparse, mixed, dense | 96 each | 264 each | SHA-256 Bernoulli masks on 128 keys at fixed densities 1/8, 4/8, 7/8 before removing cyclic strips of width 1, 4, 16. |
| Support | 96 | 264 | Same primary masks as the density series but every fixed posting is complete. |

The last four families have n in `{1,2,4,8}`, k in `{2,3,5,8}` and six
deterministic replicates. Replicate index r uses primary density from
`[1,4,7][r%3]/8` and width from `[1,4,16][r//2]`. Reuse the same hash bytes
for each fixed posting across densities. Compare singleton, paired
(with a possible trailing singleton) and full groups, deduplicated.
No inference across supposedly independent trials.

## Tests fixed before exposure

* Compare first support against literal set membership. Keep every
  positive control in the ordinary sweeps. Skip negative-only bounds
  for any positive instance.
* Compare source-order exact counts and first misses. At each minimum
  both restart from posting one. Keep source-order failures visible.
* Compare aligned cyclic group probes with a matched cyclic scalar
  traversal. Both charge every member of a visited group, retain the
  next group pointer across advances and stop at first support. Check
  per-posting and per-cursor weak dominance, then report all aggregate
  request totals and all comparisons to first miss, including losses.
* On empty support, compute independently a clipped optimal partition
  and a whole-endpoint optimal partition. Check the fast clipped oracle
  against quadratic enumeration. Also check every possible cut pattern
  against both optima on exhaustive inputs.
* With m groups verify a ratio at most `(k+m+[n>1 and k>m])/2` relative
  to the clipped oracle, and the stated cost formulas in all trap
  families. Expect unbounded ratios for static first miss.
* On empty support compare exact expected costs of full exposure,
  always skipping when eligible, probability `1/(k+1)` and a
  theoretically calibrated probability. Only the latter is required
  to meet the improved inequality below. Evaluate its gains and losses
  against all three controls and source-order first miss. Use rational
  arithmetic, no Monte Carlo. Recheck the compressed state DAG against
  full branching with explicit cursors on exhaustive inputs.

An eligible skip omits the last winning posting only after a finite
advance consumed at least two distinct primary head values and at least
one other fixed posting currently misses. Expose all other postings,
even if a miss is already known. A fresh coin is independent of the
input and earlier choices. The highest exposed successor wins, ties
going to the smallest posting index.

| Setting | Calibrated skip p | Proposed expected ratio to clipped optimum |
|---|---:|---:|
| n = 1 or k = 1 | 0 | (k+1)/2 |
| n ≥ 2 and k = 2 | n/[2(n+1)] | 2−1/[2(n+1)] |
| n ≥ 2 and k ≥ 3 | k/(2k+3) | (k+2−p)/2 |

The proofs and any counterexamples will be reported alongside the
recorded results. This is a worst-case upper bound against an oblivious
input. It does not predict improvement on all data or minimax optimality.

## Evidence contract

Run from the repository root with Python 3.10 or newer. Write fresh
files on every attempt.

```sh
module=bench.vldb.component_flow.experiment
a=bench/results/runtime-accounting/flow
python3 -B -m "$module" plan /tmp/flow-plan.json
cmp "$a/plan.json" /tmp/flow-plan.json
python3 -B -m "$module" run "$a/plan.json" /tmp/flow.jsonl.gz > /tmp/flow-summary.json
python3 -B -m "$module" replay "$a/plan.json" /tmp/flow.jsonl.gz > /tmp/flow-replay.json
cmp /tmp/flow-summary.json /tmp/flow-replay.json
```

One gzip JSON line per input, in the registered generation order.
The [schema](../bench/results/runtime-accounting/flow/plan.json)
lists positional fields. Each matched entry gives a scalar and aligned
trace in that order. The raw cost vector for a positive case is empty
and both oracle values are null. Exact expected costs and extrema are
serialized as rational strings. The summary hashes the uncompressed
canonical JSON lines. Replay regenerates the input, rechecks every
inequality and requires byte identity after decompression. Summarize
is a convenience for reaggregation alone. Retain the partial prefix
and failure index for any aborted run.
