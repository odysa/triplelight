# Sparse replay across all 2,658 original WDBench requests

**No overall completion gain.** Both configurations completed 1,296
requests. Moving 16 MiB from the graph cache to sparse replay gained
one completion through the star path and lost one through the general
path. The [repeated-panel benefit](../embedded-demand-replay-01/) did
not carry over to this one-pass workload. Keep the feature opt-in.

One local embedded Rust comparison on 1,253,567,798 Wikidata triples.
Two persistent readers alternate first position, with one active
request at a time. Both run the same experimental binary, short
physical merge rows, directed statistics, 16 MiB tracked query budget
and a two-second deadline including ID binding delivery. The short
arm has 128 MiB of graph budget. The cap arm has 112 MiB plus 16 MiB
for sparse replay with degree lanes and a per-predicate directory
limit. Common dictionary, process and query memory are separate.
The comparison includes the effect of shrinking the graph cache.

| Full roster | Short | Cap |
| --- | ---: | ---: |
| Completed | 1,296 | 1,296 |
| Memory refusals | 1,096 | 1,094 |
| Timeouts | 266 | 268 |
| Request seconds including failures | 935.646 | 941.866 |
| Completions/s | 1.3851 | 1.3760 |
| Successful p50 / p95 / p99 ms | 15.326 / 867.914 / 1587.491 | 15.467 / 870.263 / 1579.267 |
| Reader peak RSS bytes | 297,058,304 | 287,621,120 |
| Star completions out of 279 | 212 | 213 |
| General completions out of 2,379 | 1,084 | 1,083 |

The star label covers multiple execution strategies. It does not
prove that a request used sparse replay. The experiment logged ten
predicate admissions from nine requests, 515,525 directory blocks
and 2,914,544 claimed value slots. These figures do not measure hits.
No tracked spill was recorded. RSS is a single pair of process peaks.
Cache state was uncontrolled. No inference about HTTP, cold starts,
competitors or the performance of public main follows from this run.

## Memory failures dominate

All 1,094 treatment memory refusals used the general path. Among
them, 394 were multiple BGP queries, 377 optional queries, 213
C2RPQs, 77 paths and 33 single BGP queries. In 820 cases both the
reported tracked peak and recorded materialization counters were zero.
The denied amount was at least 1 GiB in 559 cases, including 146 at
or above 1 TiB. These are requested reservations. They cannot be
interpreted as RSS, actual intermediates or proof the answers require
that much memory. The current counters cannot identify the exact
operator or separate estimates from computed cardinalities. That
requires tracing the reservation site before changing admission.

## Verification

The 1,295 common completions match on row count, ordered SHA-256
and bag digest. Each arm has 1,293 successful comparisons with a
prior [full run](../embedded-band-full-01/) and 246 independent
single-edge counts plus 12 prior audited cases. These sets overlap.
There is no independent binding-level oracle for all answers.

## Rechecking the eight changed statuses

Two fresh readers repeated those eight requests six times in the
original relative order, alternating first policy. The earlier loss
on opts/344 did not recur (6/6 in both arms). The gain on
multiple_bgps/431 was 4/6 versus 6/6. Six other queries never
completed under either policy. Their timeouts and memory refusals
are preserved in [boundary.tsv](boundary.tsv). Fresh reader history
differs from the full pass. These selected observations cannot
establish a reliable speedup or isolate replay from cache sizing.

See [report](report.txt) and [reproduction](reproduce.md).
