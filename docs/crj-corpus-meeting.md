# Full WDBench coverage with meeting enabled

**Both interfaces completed the same 1,211 of 2,658 queries.** On
the nine completed queries selected by the observer, main divided
by meeting was 5.305 for the sum of HTTP clocks and 5.366 for
embedded Rust. All nine improved on HTTP and seven on embedded.
Across the full typed intersection 728 HTTP responses and 541
embedded executions regressed. Job time fell by 107 s on HTTP
and 347 s on embedded. Large read-volume differences and faster
failures limit attribution. These data do not justify enabling
meeting by default.

## Design and controls

The [coverage ledger](../bench/results/crj-corpus/summary.json) joins
all 2,658 fixed WDBench slots per interface on the 1,253,567,798-triple
derived store. The frozen main control is 8627e703 and the candidate
is 83c9f768 with meeting enabled. The controls share a boot, kernel,
manifest, query order, memory limits and four Rayon threads. Every
policy passed its matching gate before the full run. Each request
gets 60 s of engine time plus a 2 s supervisor grace. A typed result
must fit both 100,000 rows and 32 MiB. A process gets a 6 GiB cache,
1 GiB query memory and a 12 GiB cgroup with swap disabled.

```mermaid
flowchart LR
    subgraph Before
      C[Frozen main control] --> A[Per-case outcomes]
      O[Observer] --> S[Ten active slots]
    end
    subgraph After
      M[Meeting candidate] --> B[Per-case outcomes]
      A --> J[Join by case and interface]
      B --> J
      S --> J
      H[Independent answers] --> J
      J --> D[Deadline and paired clocks]
      J --> R[Restarts and job residual]
    end
```

## Exchange and job clocks

Nearest-rank typed quantiles use complete answers. HTTP measures
through the last body byte. Embedded Rust measures through ID
visitation and exports typed bindings afterward. Request wall
times include incomplete attempts. Both clocks start after worker
readiness. Whole-job rates use the UTC envelope including launches,
checks, cleanup and archive creation. They measure one serial client.

| Measure | HTTP main | HTTP meeting |
|---|---:|---:|
| Complete typed answers | 1,211 | 1,211 |
| Typed p50 / p95 / p99 ms | 13.356 / 774.453 / 3,728.806 | 13.688 / 760.201 / 3,012.949 |
| All wall p50 / p95 / p99 ms | 53.063 / 3,756.847 / 13,947.126 | 53.337 / 3,710.780 / 13,386.118 |
| Typed clock sum s | 353.084 | 307.356 |
| All exchange sum s | 2,710.783 | 2,604.642 |
| Whole job s | 5,547 | 5,440 |
| Attempts / typed answers per job s | 0.479178 / 0.218316 | 0.488603 / 0.222610 |
| Starts / restarts | 532 / 531 | 533 / 532 |
| Maximum worker cgroup peak B | 8,144,588,800 | 8,087,900,160 |
| Worker OOM kills | 0 | 0 |

Across matched HTTP answers the main-to-meeting ratio of sums is
1.149. The median of the 1,211 individual ratios is 0.968 and the
geometric mean is 1.004. There were 483 faster responses, 728 slower
ones and no ties. Both p50 metrics increased. The [joined clocks
and worker ledger](../bench/results/crj-corpus/order/meeting.json)
reports a ratio of 0.992 for the third quarter of the original request
order. This is the only one of four quarters with a slower matched sum.

| Measure | Embedded main | Embedded meeting |
|---|---:|---:|
| Complete typed answers | 1,211 | 1,211 |
| Typed p50 / p95 / p99 ms | 2.235 / 669.096 / 5,117.980 | 1.543 / 606.985 / 3,259.173 |
| All wall p50 / p95 / p99 ms | 48.331 / 3,675.344 / 18,805.488 | 32.263 / 3,462.865 / 15,072.738 |
| Typed clock sum s | 330.417 | 262.584 |
| All exchange sum s | 2,700.084 | 2,350.559 |
| Whole job s | 2,796 | 2,449 |
| Attempts / typed answers per job s | 0.950644 / 0.433119 | 1.085341 / 0.494488 |
| Starts / restarts | 1 / 0 | 1 / 0 |
| Maximum worker cgroup peak B | 12,884,901,888 | 12,884,901,888 |
| Worker OOM kills | 0 | 0 |

For embedded Rust the ratio of matched sums is 1.258. The median
individual ratio is 1.023 and the geometric mean is 1.229. Of 1,211
matched cases 670 were faster, 541 slower and none tied. All four
quarters had a faster matched sum. Both single-worker jobs reached
the 12 GiB cgroup ceiling. Neither worker was killed.

## Answer and failure accounting

| Final HTTP outcome | Main | Meeting |
|---|---:|---:|
| Typed | 1,211 | 1,211 |
| Memory limit | 752 | 752 |
| Byte limit | 531 | 532 |
| Row limit | 116 | 116 |
| Unsupported blank nodes | 44 | 44 |
| Timeout | 4 | 3 |

Both workers returned identical typed bags on the same 1,211 queries,
including 110 empty answers and 8,880,047 rows. All observed row
counts agree where available. Thirteen jointly completed cases match
the independent Jena gate. All nine completed active cases match the
independent HDT bags, including 22,082 rows. Neither source verifies
every answer in this release.

Only c2rpqs/143 changed disposition. It took 60.067 s to time out on
main and 2.906 s to encounter the HTTP byte limit with meeting.
The independent answer has 709,993 rows and also exceeds the standard
row limit. It stays incomplete in both jobs. The additional restart
put paths/550 in the first slot of a fresh worker. That query still hit
the row cap. No typed answer changed restart exposure.

| Final embedded outcome | Main | Meeting |
|---|---:|---:|
| Typed | 1,211 | 1,211 |
| Memory limit | 751 | 752 |
| Byte limit | 1 | 1 |
| Row limit | 645 | 646 |
| Unsupported blank nodes | 44 | 44 |
| Timeout | 6 | 4 |

The same 1,211 queries matched on both interfaces in both builds,
including 8,880,047 result rows. Embedded main timed out on
c2rpqs/143 after 60.063 s. Meeting reported 709,993 rows after
2.625 s, agreeing with the independent count but exceeding the cap.
On multiple_bgps/273 a 60.004 s timeout became a 50.930 s memory
failure. Neither change adds a typed result.

## What changed on the selected queries?

| Case | HTTP main ms | HTTP meeting ms |
|---|---:|---:|
| c2rpqs/234 | 51.928 | 2.732 |
| c2rpqs/129 | 10,000.363 | 1,179.532 |
| c2rpqs/133 | 10,707.705 | 884.577 |
| c2rpqs/125 | 10,578.723 | 1,356.003 |
| c2rpqs/126 | 1,674.990 | 1,531.441 |
| c2rpqs/143 | Timeout | Byte cap |
| c2rpqs/124 | 593.456 | 552.714 |
| c2rpqs/132 | 10,078.160 | 944.098 |
| c2rpqs/127 | 1,826.198 | 1,623.841 |
| c2rpqs/123 | 814.335 | 656.803 |

For the nine matched active answers, typed clock sums fell from
46.326 to 8.732 s, a ratio of 5.305. Four cases account for 37.001
of the 37.594 s reduction. They are c2rpqs/129, /133, /125 and /132.
All nine improved, with a geometric mean ratio of 4.007.

| Case | Embedded main ms | Embedded meeting ms |
|---|---:|---:|
| c2rpqs/234 | 51.944 | 1.543 |
| c2rpqs/129 | 9,966.647 | 1,107.486 |
| c2rpqs/133 | 10,822.082 | 857.412 |
| c2rpqs/125 | 10,350.495 | 1,214.962 |
| c2rpqs/126 | 1,574.474 | 1,529.460 |
| c2rpqs/143 | Timeout | Row limit |
| c2rpqs/124 | 529.388 | 531.146 |
| c2rpqs/132 | 10,026.763 | 914.502 |
| c2rpqs/127 | 1,730.431 | 1,742.984 |
| c2rpqs/123 | 874.456 | 658.820 |

The nine matched embedded clocks totaled 45.927 s on main and
8.558 s on meeting. The two regressions were 1.758 ms on /124
and 12.553 ms on /127. Taking the geometric mean of the two
interfaces’ ratios of sums gives 5.336 on these nine, 1.073 on
the other 1,202 and 1.202 overall. The interface order was
embedded first on main and HTTP first on meeting.

The cohort is fixed by the earlier embedded observer. The timing
binary ran without diagnostic recording. The ten selected cases are
a measured subgroup. They do not establish the precise set of
branches taken inside every timed worker.

## Order, deadlines and interpretation

The [fixed-denominator report](../bench/results/crj-corpus/order/deadline-meeting.json)
attributes 94.756 s of the HTTP job reduction to active exchanges,
11.385 s to all other exchanges and 0.859 s to time outside the
request clocks. Whole-job differences have up to 2 s of rounding
uncertainty. The mean restricted wait at a 60 s horizon falls by
17.204 ms over all 2,658 slots when failures receive no completion
credit. The number of typed responses within 100 ms falls from 864
to 855, while the count within one second rises from 1,165 to 1,167.
The empirical completion curves cross. Across all deadlines through
60 s the candidate's largest deficit is 20 completions, first seen
at 151.949 ms.

The HTTP clocks omit launches. If the unassigned job time is allowed
to fall on requests after restarts, the one-second completion count
can lie anywhere from 929 to 1,165 on main and 931 to 1,167 with
meeting. Both jobs had 97 workers serving only a single request and
248 typed answers immediately following a restart. No active query
immediately followed a restart. The pointwise bounds on p50, p95 and
p99 for all candidate exchanges plus potential restart delays are
53.337–245.172 ms, 3.711–26.165 s and 13.386–114.535 s.

### A large read-volume difference

The [I/O audit](../bench/results/crj-corpus/io/meeting.json) binds
per-request cgroup counters to the same archives as the clock ledger.
Packing checks both source hashes and replays the source archive.
The public checker requires the sum of each worker's request deltas
plus its readiness snapshot to fit inside that worker's final value.
It leaves differences unassigned. The audit covers read bytes, major
faults, memory.max events, OOM and OOM kills.

HTTP main workers recorded 3,756,150,784 bytes of cgroup reads.
Meeting workers recorded 7,917,568 bytes. Request intervals account
for 3,301,302,272 and 7,897,088 bytes respectively. The number of
requests with positive reads fell from 646 to 11. Zero recorded reads
does not establish a particular cache state. Reads can be delayed,
prefetched or charged to another cgroup.

| Matched HTTP slots | Pairs | Faster | Slower | Ratio of sums | Geometric mean |
|---|---:|---:|---:|---:|---:|
| Active, neither records reads | 6 | 6 | 0 | 4.149 | 2.441 |
| Active, only main records reads | 3 | 3 | 0 | 8.128 | 10.793 |
| Outside, neither records reads | 954 | 301 | 653 | 0.972 | 0.937 |
| Outside, only main records reads | 248 | 173 | 75 | 1.088 | 1.245 |

No matched typed candidate slot recorded positive reads. The table
partitions by observations made during the runs. This post hoc split
is descriptive and could itself be affected by the policy.
The 954 outside cases with no reads on either side **lost 4.364 s**
in aggregate. The 248 other outside pairs saved 12.498 s.
The largest gains outside the cohort were 6.745 s on c2rpqs/320
and 2.827 s on c2rpqs/222. Their main requests recorded 202,006,528
and 95,903,744 bytes of reads. The largest loss was 1.495 s on
paths/216, followed by 0.155 s on paths/566 and 0.151 s on paths/150.
The observer recorded a fixed-endpoint batch on paths/216 and no
eligible CRJ batch. Its 149-row typed answer matched.

### Embedded reads and memory pressure

The embedded main worker recorded 27,552,772,096 bytes read over
1,928 requests with positive deltas. Meeting recorded 5,632,462,848
bytes over 1,303 such requests. Memory.max events fell from 9,949
over 76 requests to 2,324 over 25. Major faults fell from 25 to 14.

| Embedded reads on typed slots | Pairs | Faster | Slower | Ratio of sums | Geometric mean |
|---|---:|---:|---:|---:|---:|
| Active, main only | 2 | 1 | 1 | 1.091 | 5.793 |
| Active, both | 7 | 6 | 1 | 5.650 | 3.927 |
| Outside, neither | 247 | 77 | 170 | 0.984 | 0.917 |
| Outside, main only | 275 | 172 | 103 | 1.017 | 1.583 |
| Outside, meeting only | 5 | 2 | 3 | 1.042 | 1.260 |
| Outside, both | 675 | 412 | 263 | 1.139 | 1.213 |

All ten active embedded main requests recorded positive reads.
Among the 247 outside typed cases with zero reads in both jobs,
170 were slower. The largest regression overall was on paths/216
again, at 2.300 s. The largest gain was 12.575 s on c2rpqs/222.
The number of completed responses inside 100 ms rose from 844 to
936, and inside 1 s from 1,153 to 1,163. Average restricted wait
through 60 s fell by 39.157 ms over all slots. The candidate had
30 fewer completions at 0.398 ms and 98 more at 102.362 ms.

The [slot analysis](crj-corpus-meeting-effects.md) reconciles every
measured clock and bounds the influence of /143, reads and restarts.

There is one serial execution per query and policy in each full job.
Selection and timing order are fixed. No randomized replications or
cold-cache resets identify a causal engine effect. The
[order analysis](crj-corpus-order.md) explains the restart model.
The [deadline analysis](crj-corpus-completion.md) derives the
fixed-denominator completion fraction, including capped answers as
failures. Threshold envelopes are sensitivity bounds.

## Reproduce

```sh
c=bench/vldb/crj
b=bench/results/crj-corpus
python3 -B "$c/corpus.py" "$b" --verify "$b/summary.json"
python3 -B "$c/corpus_order.py" "$b" --policy meeting --complete --verify "$b/order/meeting.json"
python3 -B "$c/corpus_completion.py" "$b" --policy meeting --complete --verify "$b/order/deadline-meeting.json"
python3 -B "$c/corpus_io.py" "$b" --policy meeting --complete --verify "$b/io/meeting.json"
python3 -B "$c/corpus_influence.py" "$b" --policy meeting --complete --verify "$b/influence/meeting.json"
python3 -B -m unittest discover -s "$c" -p 'test_corpus*.py'
```

The full joined ledger preserves every regression, failure and
status transition, including cases outside the active cohort.
The report records its SHA-256 for each available interface.

```sh
python3 -B "$c/corpus_completion.py" "$b" --policy meeting --rows http > meeting-http.tsv
python3 -B "$c/corpus_io.py" "$b" --policy meeting --rows http > meeting-http-io.tsv
python3 -B "$c/corpus_completion.py" "$b" --policy meeting --rows ids > meeting-ids.tsv
python3 -B "$c/corpus_io.py" "$b" --policy meeting --rows ids > meeting-ids-io.tsv
```
