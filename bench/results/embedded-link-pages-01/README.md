# Reusing complete postings in two-center joins

The P27 bridge in WDBench 137 and 138 repeatedly reaches a country
and requests its P1549 values. A larger table of entries limited to
four IDs cannot reuse longer postings. We tested separately how many
keys to remember, which posting lengths to admit and how to handle
hash collisions. The cache lives for a single embedded query.

## Same-build confirmation

On this selected panel, the reusable 8,192-ID pool completed 62 of
81 requests against 56 without long postings. Throughput rose 13.7%
while mean tracked peak rose 63.8%. Compared with fixed offsets it
saved 80.6% of mean tracked peak at the same completion count.
The largest tracked peak for reuse was 287,192 bytes. It finished
all 56 control successes with a median paired time ratio of 1.00348.
The remaining 19 timeouts keep the tail at the deadline.

**The target of six successes on 137 and 138 was missed.** Both
long-list arms timed out on 138 in pass three. The reusable pool
gained three completions on 137, two on 138 and one on 216. Fixed
offsets gained 126 instead of 216, so their equal totals hide a
difference in coverage. This
panel reused the same queries after tuning. It is a controlled
recheck with a common binary, not independent generalization
evidence. All 1,458 timed observations and two relaxed answer checks
are included. No public execution default changes.

## Scope

We ran the [same 27 connected trees](../embedded-link-compact-01/)
from the 2,658-query corpus against the local 1,253,567,798-edge
Wikidata graph. Each row below covers three rotated passes of 27
requests with a two-second deadline, 16 MiB tracked request budget
and 1,024-row binding batches. Throughput counts completions divided
by all request seconds, including timeouts. Mean peak is the average
of the tracked request high-water marks in bytes. It excludes the
reader and process overhead. Per-process RSS is in [the ledger](report.txt).
These panels ran sequentially. Each has its own control.

| Panel | Setting | Completed / 81 | Completions/s | Mean peak B |
| --- | --- | ---: | ---: | ---: |
| Short entries | 4,096 slots | 58 | 0.84425 | 101,576 |
| Short entries | 16,384 slots | 59 | 0.85449 | 309,107 |
| Short entries | 65,536 slots | 59 | 0.86636 | 1,139,229 |
| Posting length | 4,096 short slots | 57 | 0.81587 | 101,576 |
| Posting length | +32 direct pages | 58 | 0.82864 | 149,832 |
| Posting length | +512 direct pages | 64 | 0.95012 | 852,410 |
| Placement | 512 direct pages | 64 | 0.93172 | 852,397 |
| Placement | 32 pages, eight choices | 58 | 0.82119 | 149,832 |
| Placement | 128 pages, eight choices | 57 | 0.80743 | 290,335 |
| ID pool | Fixed offsets | 63 | 0.93353 | 855,292 |
| ID pool | 8,192 IDs | 58 | 0.83233 | 163,523 |
| ID pool | 32,768 IDs | 62 | 0.90816 | 301,877 |
| Reuse | Fixed offsets | 63 | 0.92751 | 858,174 |
| Reuse | 8,192 IDs | 63 | 0.93230 | 166,405 |
| Reuse | 32,768 IDs | 64 | 0.94356 | 304,759 |
| Same build | No long postings | 56 | 0.78838 | 101,576 |
| Same build | Fixed offsets | 62 | 0.89907 | 858,162 |
| Same build | Reuse 8,192 IDs | 62 | 0.89653 | 166,405 |

**Keep the experiment opt-in.** The 512-page control finished 137
and 138 on all three passes again. With eight neighboring choices,
128 pages delivered 6.15–7.41 million bindings per attempt on these
two queries. None finished. The 32-page variant also missed all six.
The placement panel tests two smaller alternatives against the large
control. It changes both capacity and placement. We then held the
directory size fixed and varied the space for payload IDs.

## Why the length limit matters

Increasing short-table capacity by 16× added one completion with
over 11× the mean tracked peak. Both target queries still timed out
on every pass. At 512 direct pages the two targets finished on all
six attempts. The seventh gain was query 126, which varied around
the cutoff. Among 57 common completions the median paired latency
ratio was 1.00568, a small regression. The benefit is concentrated.
The 95th and 99th percentiles still hit the deadline. No spill was
reported. There are no page hit counters in these runs, so the
observations cannot separate collision, reuse distance and key skew.

## Separating keys from payloads

The next two panels held the directory at 512 direct slots. The first
packed lists by length into a query-local ID pool. If a list would
cross the end, the writer retired every published key before restarting
at offset zero. With 32,768 IDs this saved 786,432 bytes on each of
57 requests and nothing on 24. Query 138 lost one completion. The
other 62 common successes had a median paired time ratio of 1.00769.
Mean peak reservations fell 64.7%, but throughput fell 2.7%.

The next version lets a replacement keep the previous extent when it
fits, even if the last list used less than the available capacity.
At wrap it clears every capacity along with every key. Otherwise a
later replacement could overwrite a different live posting. This
version adds one capacity field per slot including the fixed control.
Both panels use a separate descriptor and ID allocation even for the
fixed offsets. Their controls differ from the earlier inline pages.

With reusable extents the 8,192-ID pool and fixed offsets finished
exactly the same 63 requests. All six target requests finished. The
pool saved 983,040 bytes on 57 requests, with no difference on 24.
Mean tracked peak fell 80.6%. The median paired time ratio was
0.99755, too small a change to claim a speedup. The larger pool
added one completion on query 126. This is a new panel with its own
control. We did not measure the number of pool resets directly.

## Semantics and cost

The extra table applies to one free right arm. In the fixed layout each slot
reserves space for 256 IDs regardless of occupancy. Lengths 5 through 256
can be staged. The slot loses its old key before writing a new
list. Only the next contiguous rank advances the prefix. Publication
requires a finished point walk, one center and all expected ranks.
A hit replays IDs through the ordinary product in rank order and
reserves the scratch space required by the original walk. If that
fails the engine probes again. Each table independently checks one
eighth of remaining capacity at allocation. This is not a joint
one-eighth limit.

## Answer checks and limits

The earlier short-only executable with 4,096 slots and a relaxed
120-second deadline finished query 138 in 25.1046 s (11,966,170
rows) and 137 in 19.7918 s (9,468,982 rows). These are single
[answer controls](cap/reference.tsv). At 512 direct pages, 138 took
1.617–1.781 s and 137 took 1.456–1.634 s in the posting length
panel. All completed results match both the ordered digest and bag
digest from previous runs or those two controls. Independent
[HDT evaluation](../embedded-forest-01/) checks counts for all 27.
For 137 and 138 a separate [binding audit](lexical/matching.log)
also compared all 21,435,152 rows against a standalone HDT join.
Both sorted bags matched exactly, including lexical values and
multiplicity. The audit uses an instrumented sink and relaxed
deadline. Its binding digests match the timed runs.
Timed-out prefixes are retained and excluded from answer claims.

The [reproduction guide](reproduce.md) includes the patch sequence,
run controls and limitations. The last columns in each summary line
are nearest-rank p50/p95/p99 in ms over all observed times, including
interrupts. Negative entries in per-query tables denote partial row
counts. Zero can also mean a timeout before the first row. Use the
TSV state for classification. This is an opt-in ID-binding experiment
with uncontrolled file caches. It does not measure HTTP, serialized
RDF terms, ingestion, or full-corpus performance.
