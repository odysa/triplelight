# WDBench on one x86-64 Linux boot

The experimental configuration matched **three more typed references** on
both HTTP and embedded Rust. It also increased HTTP p95 on the common
verified queries. Four path requests account for more than the entire
reduction in total verified time.

## Replay

Run from the repository root with Bash and Python 3.11 or newer.

```sh
bash bench/vldb/wdbench/w1_replay.sh
```

The [roster](roster.json) pins the four compressed archives, workers,
collector, reference, graph, query order and boot. The script recomputes
[the schedule and campaign statistics](compare.json),
[the four-way intersection](four.json),
[the shape breakdown](shapes.json),
[the supplementary comparison](regrade.json) and
[the follow-up selection](ids-tail.json).
It verifies recorded counts, typed digests and timings. Re-execution
requires the graph and the queries. See the
[collection instructions](../../vldb/wdbench/gap_pack.md)
and [verified import](../wd-linux-import-01/README.md).

## Inputs and limits

Both workers read the same 1,253,567,798-triple four-index base,
including the declared 55-object mapping. It occupies 26,451,598,094
logical bytes (21.1011 bytes per triple). This experiment did not change
its representation. The import took 1,787.28 s at 701,384 triples/s.
Peak importer RSS was 2,976,681,984 bytes. The largest sampled temporary
footprint was 38,439,225,724 bytes.

* A used the main engine at `e7110ab72614d89283e0318f4a3519232be670b6`.
* P used `83eafe4243f60b9a3620b5d4ee3261bd68a6db89`, with
  `--chain paid-pivots --product anchors --sip auto --anchor frontier --crj meeting`.
  This comparison measures the bundle. A flag alone cannot prove activation.
* The collector used `5a491dde106e8357455ea61f57ec193e1d8e1477`.
  One x86-64 Linux host exposed eight CPUs. Workers used four Rayon threads,
  a 12 GiB cgroup with swap disabled, 6 GiB cache, 1 GiB query budget,
  60 s engine limit and 2 s grace. Output limits were 100,000 rows and
  33,554,432 bytes. The full runs followed separate gates.
* Run order was A Rust, P Rust, P HTTP, A HTTP. Each pass started with
  zero resident pages across the six store files after file-specific
  eviction. Subsequent requests inherited cache state. Device cache,
  unrelated host activity and order effects remain uncontrolled. Each
  interface has a single A/P pair. HTTP reversed the order.

## Outcomes

Each row accounts for 2,658 attempted requests. Matched and ungraded
are complete typed bags. Memory means a query-level refusal. No worker
OOM kills, conflicting answers, malformed replies or skipped requests
were observed. Blocked blank-node cases lack a supported typed check.

| Worker | Matched | Ungraded | Memory | Byte cap | Row cap | Timeout | Blank node |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A Rust | 1,236 | 16 | 752 | 1 | 644 | 6 | 3 |
| P Rust | 1,239 | 16 | 747 | 1 | 647 | 5 | 3 |
| P HTTP | 1,239 | 16 | 749 | 533 | 116 | 2 | 3 |
| A HTTP | 1,236 | 16 | 753 | 530 | 116 | 4 | 3 |

Both interfaces gained `c2rpqs/462`, `paths/128` and `c2rpqs/176`
with no lost matches. The primary pool has 1,249 independent references.
All four workers returned the same complete bags on 1,252 queries.
The 16 ungraded bags also agree with a separate, later HDT comparison.
They remain outside all primary timings. Of 17 supplementary targets,
one exceeded the independent answer cap. The four runs leave 1,403
queries without a complete typed bag anywhere. Equal counts alone receive
no credit. These WDBench references have separate provenance from the
Jena analytical suite.

The ten historical CRJ cases retained nine matches. The 182 reverse-star
candidates retained 89 matches and their ten forced controls retained
zero. These are overlapping structural panels. The full shape report
keeps the distinction between a query and individual path sites.

## Common verified latency

The 1,236 equal primary matches contributed 9,338,171 rows per run.
Only these requests enter nearest-rank percentiles. The embedded clock
stops before serialization. HTTP includes response transfer.

| Worker | p50 ms | p95 ms | p99 ms | Total s |
| --- | ---: | ---: | ---: | ---: |
| A Rust | 2.951 | 747.709 | 6,991.881 | 386.154 |
| P Rust | 2.857 | 720.129 | 3,938.314 | 355.390 |
| A HTTP | 13.717 | 559.884 | 4,150.260 | 352.327 |
| P HTTP | 13.583 | 608.305 | 3,090.291 | 330.501 |

P was faster on 683 Rust requests and slower on 553 (104 above 1.5×).
It was faster on 563 HTTP requests and slower on 673 (38 above 1.5×).
Median paired P minus A was −20,358 ns in Rust and +62,188 ns in HTTP.
Both interfaces had their four largest reductions on `c2rpqs/133`,
`c2rpqs/125`, `c2rpqs/132` and `c2rpqs/129`. After removing those
four **post hoc**, P takes 6.36 s longer in Rust and 14.73 s longer in
HTTP. The full table above keeps them. The retained tail panel selects
these four gains, six losses and three new matches using Rust only.

## Full schedule

Rates divide all attempts or primary matches by the elapsed campaign
interval, including failed attempts, process setup and recycling.
Peak bytes are the maximum worker cgroup peak, including file cache.
Each HTTP byte-cap stop starts a new process for subsequent work.

| Worker | Seconds | Attempts/s | Matches/s | Peak bytes | Worker segments |
| --- | ---: | ---: | ---: | ---: | ---: |
| A Rust | 2,876.918 | 0.924 | 0.430 | 12,884,901,888 | 1 |
| P Rust | 2,779.390 | 0.956 | 0.446 | 12,884,901,888 | 1 |
| P HTTP | 3,201.493 | 0.830 | 0.387 | 10,871,877,632 | 534 |
| A HTTP | 3,259.470 | 0.815 | 0.379 | 10,978,627,584 | 531 |

The observed gains apply to this schedule. These runs cannot establish
repeatability, isolated CRJ effects, or uncapped latency for excluded
queries. No default engine setting changes.
