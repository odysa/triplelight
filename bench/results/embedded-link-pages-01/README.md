# Reusing complete postings in two-center joins

The P27 bridge in WDBench 137 and 138 repeatedly reaches a country
and requests its P1549 values. A larger table of entries limited to
four IDs cannot reuse longer postings. We tested separately how many
keys to remember, which posting lengths to admit and how to handle
hash collisions. The cache lives for a single embedded query.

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

**Keep the experiment opt-in.** The 512-page control finished 137
and 138 on all three passes again. With eight neighboring choices,
128 pages delivered 6.15–7.41 million bindings per attempt on these
two queries. None finished. The 32-page variant also missed all six.
The placement panel tests two smaller alternatives against the large
control. It changes both capacity and placement. A follow-up should
hold directory size fixed while varying the space for payload IDs.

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

## Semantics and cost

The extra table applies to one free right arm. Each slot reserves
space for 256 IDs regardless of occupancy. Lengths 5 through 256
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
[HDT evaluation](../embedded-forest-01/) checks counts only.
Timed-out prefixes are retained and excluded from answer claims.

The [reproduction guide](reproduce.md) includes the patch sequence,
run controls and limitations. The last columns in each summary line
are nearest-rank p50/p95/p99 in ms over all observed times, including
interrupts. Negative entries in per-query tables denote partial row
counts. Zero can also mean a timeout before the first row. Use the
TSV state for classification. This is an opt-in ID-binding experiment
with uncontrolled file caches. It does not measure HTTP, serialized
RDF terms, ingestion, or full-corpus performance.
