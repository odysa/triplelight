# What the real CRJ policies change

[Evidence and remaining runs](../bench/results/crj-corpus/cohorts/summary.json) ·
[Full WDBench controls](crj-corpus.md) ·
[Operator definitions](crj-execution.md) ·
[Independent prefix inspection](crj-prefix-inspection.md)

The lowest total traversal count in the ten observed batches came from
the degree heuristic. Among the nine batches that yielded complete typed
answers under the original limits, forward-only and competitive search with
meeting differed by just 12 events. The ten-query aggregate is dominated by
one large result that exceeds the answer caps.

## Evidence path

```mermaid
flowchart TD
    subgraph Before
        A[Frozen 28 queries] --> B[Diagnostic trial log]
        C[Full observer sweep] --> D[Ten observed queries]
        E[Offline prefix inspection] --> F[Local optimum]
    end
    subgraph After
        B --> G[Bind worker, boot, budget and every start]
        D --> G
        G --> H[Check shapes against the observer]
        H --> I[Compare HTTP and embedded events]
        F --> J[Match exact query work]
        I --> J
        K[Independent HDT typed bags] --> L[Check every completed arm]
        I --> L
        G --> M[Separate timed starts and larger caps]
    end
```

Each diagnostic arm executes all [28 frozen queries](../bench/vldb/crj/classification/cohort.json)
once in the same order. The control at `8627e703` and the disabled policy
on `83c9f768` use the ordinary executor. The other six arms use the same
`83c9f768` workers and selectable policies. The job holds the boot, release
hashes, 1,253,567,798-triple store, query order, query memory and worker
limits fixed as described in [the coverage protocol](crj-corpus.md).
Every arm starts a fresh worker. Aborted exchanges trigger another start.

## The aggregate depends on the denominator

Logical work below counts cursor events. Each event in this build took one
physical seek. Returned neighbors contribute the edge count, and an empty
or exhausted adjacency can cost an event. The heuristic also made 41,740
degree requests, of which 40,892 belonged to `c2rpqs/143`. These degree
requests are outside the event column. Every event, edge, round, seek and
degree count agreed between HTTP and embedded Rust on each individual case.

| Policy | Events across 10 | Edges across 10 | Events across 9 complete | Events on `/143` | Peak charged bytes |
|---|---:|---:|---:|---:|---:|
| Forward | 685,798 | 388,321 | 19,408 | 666,390 | 763,067,192 |
| Reverse | 16,727,432 | 8,757,473 | 10,715,124 | 6,012,308 | 853,834,552 |
| Degree heuristic | 607,655 | 340,681 | 25,593 | 582,062 | 759,831,352 |
| Independent two-sided | 16,763,884 | 10,849,924 | 289,444 | 16,474,440 | 754,564,920 |
| Shared paired | 668,034 | 414,635 | 19,780 | 648,254 | 764,115,768 |
| Shared with meeting | 666,578 | 413,589 | 19,420 | 647,158 | 764,115,768 |

The peak column is the largest charged operator peak across eligible
batches. The public report separately records process high-water marks and
cgroup peaks. All six arms reached precisely the same ten eligible batches
as the observer. The classifier agreed on row and endpoint counts, distinct
pairs, plus versus star, orientation and reason for each logged site.
There were no capacity fallbacks. No process was killed for memory.

The large reverse-only loss on `c2rpqs/234` illustrates the value of
hedging. Forward needed 179 events, reverse needed 10,692,218,
and both shared strategies spent 358. The heuristic also selected the
cheap direction here. For `/125`, `/129`, `/132` and `/133`, meeting
took fewer events than any other tested policy.

The diagnostic clocks below sum instrumented costs across the ten
batches. Scheduler time is the measured search interval less measured
probes. It includes the cost of instrumentation and excludes other
parts of the query. These sequential diagnostic arms support a work
comparison. A latency claim needs the separate mirrored trials.

| Policy | IDs scheduler ms | IDs probes ms | HTTP scheduler ms | HTTP probes ms |
|---|---:|---:|---:|---:|
| Forward | 196.24 | 224.15 | 177.83 | 202.52 |
| Reverse | 2,924.88 | 1,728.12 | 2,753.40 | 1,782.52 |
| Degree heuristic | 183.80 | 244.78 | 190.62 | 261.39 |
| Independent two-sided | 1,113.46 | 3,920.75 | 1,110.46 | 3,834.67 |
| Shared paired | 231.65 | 287.83 | 232.49 | 283.14 |
| Shared with meeting | 276.46 | 299.04 | 275.48 | 304.44 |

Meeting saved 1,456 events (0.22%) compared with paired traversal, while
the measured scheduler interval increased on both interfaces. At each of
the ten case IDs the event total also agreed with the independently
[certified traces](../bench/results/crj-prefixes/report.json). The ratio of
summed work to summed optimum is 668,034 / 410,929 = 1.626 for paired
certificates and 666,578 / 409,593 = 1.627 for meeting certificates.
The meeting certificate model also lowers the comparator cost. The
offline replay used different worker builds and private traces. This
cross-check verifies matching workloads and counters, with no independent
claim that the two binaries produce identical internal event sequences.

## Correctness and limits

Of 448 attempts, 224 yielded complete typed answers, 192 hit the query
memory budget, 14 hit the embedded row cap, 14 hit the HTTP byte cap,
and four timed out. Every arm completed the same 14 cases per interface.
All shared typed digests agreed with the control. The [independent HDT
evaluator](../bench/results/crj-reference/independent-v1.json) covers ten
eligible cases. Nine completed on every arm, giving 144 matching typed
digests across both interfaces. Main and disabled timed out on `/143`.
All six enabled policies reached a 709,993-row result in embedded mode
and exceeded the HTTP byte cap. The embedded cardinality matches the
independent evaluator. Only a larger-budget pass can check the entire
typed answer, and its result must stay separate. The other oversized
case was `paths/652`. This diagnostic pass produced no increase in typed
completion under the standard caps.

## Reproduction and checks

```sh
c=bench/vldb/crj
r=bench/results/crj-corpus
python3 -B -m unittest discover -s "$c" -p 'test_corpus*.py'
python3 -B "$c/corpus_cohort.py" "$r" --verify "$r/cohorts/summary.json"
```

`--complete` requires both interfaces in all three phases. The 28-case
audit above is followed by a ten-case timing phase with two mirrored
blocks, one attempt per query per fresh start and zero warmups. The
timing summary takes medians within block and query, reports paired
geometric means by block and lists every gain and loss relative to
main. It excludes a query from that comparison when any policy lacks
a complete answer. It retains those failures in the arm ledgers.
An additional ten-case diagnostic uses `acdd32fc`, one million rows,
512 MiB of answer bytes and a 180-second timeout to test full answers
and the matching policy. The summary lists outstanding phases.

To regenerate the first two archives from the private transfer directory
and an existing set of [control packs](crj-corpus.md), run

```sh
python3 -B "$c/corpus_cohort_pack.py" "$private" "$r" \
    audit-crjmain-crj1-ids audit-crjmain-crj1-http
python3 -B "$c/corpus_cohort.py" "$r" > "$r/cohorts/summary.json"
```

The packer compares installed executables, archive checksums, query
digests and the observer receipt. The sweep hashes the canonical Linux
boot UUID. The trial runner hashes the original file including its newline.
Both digests are derived from one private receipt during projection.
The replay checks the public bindings, the control and candidate worker
digests, phase order, nonoverlap, cgroup records and per-worker append
logs. Only allowlisted keys, counts, case labels, statuses and hashes
enter the public archives. Replies, query text and boot UUIDs stay private.
