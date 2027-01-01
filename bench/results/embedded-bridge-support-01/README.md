# Driving a guarded join from compressed positive weights

This is a local embedded Rust experiment on one 1,253,567,798-edge
Wikidata graph. It uses 29 derived grouped patterns. The main result
concerns one of them, multiple_bgps/151. All paths are opt-in on a
research branch. The public change adds evidence and a source archive.

## Why a second representation?

For a subject s, define w(s) as the sum of R degrees of all B neighbors.
For an unconstrained outgoing chain and COUNT(*) grouped by s, partition
solutions by the bridge neighbor. That gives exactly w(s) extensions.
Each independent left arm multiplies this number by its own degree.
A fixed guard contributes one or zero. Distinct, projected leaves,
right-side filters, correlated branches and overlays with changes are
outside this specialization.

A residual stores only w(s) different from degree_B(s). This saves
space when the predictor is accurate. It still needs the B degree
for missing entries. An independent stream stores every positive w(s)
and interprets absence as zero. The two representations have different
access costs even at the same byte size.

| B → R | Residual bytes | Positive bytes | Selected |
|---|---:|---:|---|
| P106 → P31 | 9,057,579 | 7,906,820 | Positive |
| P19 → P625 | 236,951 | 3,408,938 | Residual |

This manual selection uses 8,143,771 bytes versus 9,294,530 for both
residuals. These are retained buffer capacities, not graph file sizes.
Positive entries combine a strictly positive subject gap and a two-bit
tag for weights 1–3 into one unsigned varint. Tag zero introduces an
explicit weight. Code zero escapes to an unshifted gap and weight.
Thus a dense stream can be smaller even when it stores more entries.

## Which side should drive?

On 151, following the fixed P31/Q5 adjacency first examines 9,181,487
centers. Instead, decode 6,465,182 positive P106/P31 subjects in order,
compute their P31 subject ranks, and test the corresponding guard
membership. This avoids resolving P106 row boundaries and degrees.
The positive stream is independent of Q5. It contains no cached guard
answers. A subject qualifies exactly when it occurs in both supports.
The output preserves subject order with one count per qualifying key.

The first hit is delivered without filling a batch. Later probes
process at most 128 input entries per reader lease. Callbacks run
after the lease is released. Both input batches and output delivery
poll the cancellation path. A declined fast path cannot emit a prefix.
An unmodified overlay delegates the complete capability to the base.
Changed overlays decline before any precomputed data can be used.

## Four-way ablation on 151

Four rotated trials per mode use a relaxed 60 s deadline. Every full
answer had 6,443,894 groups and 15,860,639 solutions before grouping.
All 16 ordered digests match the historical reference.

| Output | Layout | Access | Median s | Tracked peak bytes |
|---|---|---|---:|---:|
| IDs | Residual | Original | 3.602 | 20,368 |
| IDs | Hybrid | Original | 3.508 | 20,368 |
| IDs | Hybrid | Probe guard | 1.164 | 18,640 |
| IRIs | Hybrid | Probe guard | 1.995 | 35,024 |

The ratio of ID medians for the same layout is 3.01×. All four
paired ID times improved. The layout change alone had mixed results.
IRI delivery ranged from 1.776 to 3.225 s. Two trials exceeded two
seconds. A median under two seconds cannot establish reliable deadline
completion. See [individual attempts](steps.tsv).

## Two-second decoded panel

Each process served two complete passes over the same 29 derived
queries. We rotated order per query and pass. Reported rates divide
completed queries by elapsed engine time across all attempts.
The last rate also charges both table builds once, excluding graph open.

| Mode | Completed | Engine s | Queries/s | Build s | With builds, queries/s | Peak RSS bytes |
|---|---:|---:|---:|---:|---:|---:|
| Residual | 55/58 | 29.767 | 1.848 | 14.314 | 1.248 | 241,926,144 |
| Hybrid | 57/58 | 28.928 | 1.970 | 14.843 | 1.302 | 242,188,288 |

All 112 successes matched the previous ordered digests. The 54 shared
successes took 21.899 and 21.449 s respectively. Both modes peaked at
407,432 tracked bytes and reported zero spill. Peak RSS increased a
little despite lower retained table capacity. There is no measured
peak-memory win on this panel.

151 finished in 1.860 and 1.810 s with the hybrid. The residual path
timed out at 3,761,433 and 3,721,818 groups. The hybrid also finished
144 on the second pass where residual stopped at 2,509,314. Conversely
it lost 435 on the first pass at 2,574,803. Neither 144 nor 435 used
the new probe, so do not attribute their timing swings to that operator.
All four timeouts remain in [the panel](panel.tsv) and stderr.

Observed p50, p95 and p99 using nearest rank on all 58 attempts were
248.64 / 2000.13 / 2000.42 ms for residual and 241.99 / 1917.82 /
2000.15 ms for hybrid. These are censored at a cooperative deadline,
not estimates of the latency needed to finish all answers.

## Moving the bottleneck to delivery

Four additional alternating trials on 151 kept both processes on
the hybrid layout and changed the delivery batch size only.

| Batch | Complete | Range of successful times | Tracked peak bytes |
|---|---:|---:|---:|
| 1,024 | 3/4 | 1.745–1.927 s | 35,024 |
| 8,192 | 4/4 | 1.530–1.615 s | 264,400 |

The smaller batch timed out just 537 groups short on the third pass.
The partial stream counts as failure. The probe success marker is
written after traversal returns, so that interruption has no success
marker. The larger batch won all three jointly successful trials but
cost an additional 229,376 tracked bytes. This does not justify an
unconditional batch increase or a deterministic deadline guarantee.
A future policy could reserve a larger batch only for high-output
streams with spare budget. Keep both layout and batch changes opt-in.

## Reuse across guards

Keep P106/P31 fixed and substitute each guard below for P31/Q5.
These are constructed correctness tests after seeing 151. They are
not additional original WDBench cases. One resident process used
the same precomputed table and probe path for all three.
The independent HDT extraction and direct degree evaluator produced
the same counts and sorted IRI/count SHA-256 hashes in every case.
This checks answer reuse, not speed on a different distribution.

| Guard | Groups | Sum of counts |
|---|---:|---:|
| P27/Q30 | 437,174 | 1,177,159 |
| P19/Q90 | 23,921 | 72,936 |
| P106/Q82955 | 666,738 | 1,848,314 |

The last guard constrains a second occurrence of the bridge predicate.
It must not restrict the independent bridge variable to Q82955.
P19/Q90 selects relatively few groups. A full positive scan can be
expensive there. The following experiment tests a smaller adjacency before
selecting the probe automatically.

See [checks, source dependencies and limitations](replay.md).
No automatic admission rule or broader speedup is established.

## Counterexample to unconditional probing

The [four-pass guard experiment](reuse.tsv) found regressions in all
12 paired comparisons. Use the same positive support layout and fully
decoded output in both modes. Times below are medians in milliseconds.

| Guard | Original traversal | Forced probe | Ratio |
|---|---:|---:|---:|
| P27/Q30 | 597.936 | 1054.351 | 1.76× |
| P19/Q90 | 89.377 | 979.441 | 10.96× |
| P106/Q82955 | 775.266 | 1343.732 | 1.73× |

An exact precomputed weight does not automatically make its support
a good driver. For P19/Q90 there are only 26,740 subjects with that
guard, versus 6,465,182 entries in the positive stream. Even successful
reuse of the table can amplify the number of candidates visited.

The follow-up compares the number of encoded positive entries with
the exact size of the fixed reverse adjacency. Probe from the positive
stream only when it is no larger. Otherwise decline the probe before
output and retain the usual traversal. This gives no bound on physical
work, cache traffic or elapsed time. It also does not amortize builds.

## Does the entry-count rule avoid the known regression?

The [three-way follow-up](choice.tsv) uses the same binary and the
same table choices for all modes, rotating order over three trials.
The table shows medians in ms for full decoded output. The 60 s
deadline is diagnostic. All 36 answers matched the prior references.

| Pattern | Guard subjects | Existing traversal | Forced probe | Entry-count rule |
|---|---:|---:|---:|---:|
| 151 | 9,181,487 | 3551.219 | 2154.813 | 1890.101 |
| P27/Q30 | 453,874 | 619.729 | 1091.414 | 642.213 |
| P19/Q90 | 26,740 | 95.330 | 988.140 | 96.074 |
| P106/Q82955 | 666,738 | 842.175 | 1540.126 | 875.995 |

The rule chose the positive scan only for 151. Its time difference
from the forced probe on that case cannot be credited to routing.
Small guards were 0.8–4.0% slower than the original traversal on
medians. The rule avoided the large observed penalties but did not
eliminate all regressions. Across 12 requests per mode the total
times were 15.380, 17.200 and 11.095 s respectively. Adding each
process's table construction lowered the rates from 0.780, 0.698,
1.082 to 0.405, 0.384, 0.475 successful queries/s. These four patterns
informed the rule. A separate evaluation on unseen predicates and a
cost model including physical locality are still needed.
