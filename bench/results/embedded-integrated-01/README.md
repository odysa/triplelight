# What do bounded projections buy on the original WDBench workload?

Six additional completions, essentially flat throughput. Keep the routes opt-in.
This is one matched local embedded Rust pass over 1,253,567,798 Wikidata edges.
The control and treatment are two configurations of the same research binary.
This experiment does not measure a speedup over public main.

| All 2,658 original requests per arm | Off | Combined |
|---|---:|---:|
| Complete | 1,279 | 1,285 |
| Tracked memory refusal | 1,106 | 1,097 |
| Deadline exceeded | 273 | 276 |
| Total request seconds including failures | 943.454 | 947.661 |
| Completed per request-second | 1.3557 | 1.3560 |
| Success p50 / p95 / p99 in ms | 14.210 / 891.903 / 1591.483 | 13.886 / 877.626 / 1573.098 |
| Process peak RSS in bytes | 323,911,680 | 303,579,136 |

Warm OS cache, two persistent processes alternating first position, one outstanding
request, two seconds including the consumer, 16 MiB tracked operator budget and
128 MiB graph target per reader. Refusals are explicit budget decisions. Neither
the budget nor the zero spill counter covers all allocations or temporary I/O.
A single process high-water mark per arm cannot establish sustained savings.

## Which work changed?

Both arms use corrected scratch-term hashing and refusal accounting. Combined
adds a volume window for projected single edges and a packed reciprocal route.
No original query was replaced by a count. Of 40 changed routes, 39 are single
patterns. The reciprocal case multiple_bgps/656 returned 130 independently
checked bindings instead of refusing memory. The run does not isolate the effect
of packing. See the [separate reciprocal experiment](../embedded-reciprocal-01/).

| Changed routes | Requests | Off seconds | Combined seconds |
|---|---:|---:|---:|
| Completed in both | 26 | 13.721 | 8.779 |
| Newly completed | 6 | 2.007 | 6.407 |
| Failed in both | 8 | 10.035 | 16.001 |

Five memory refusals and one timeout became successes. Three other refusals
became timeouts. All eight remaining failures on changed routes delivered
partial results. None count as successes. The other 2,618 requests gained
multiple_bgps/282 and /283 but lost /126 and /289 at the deadline on unchanged
paths. The [time ledger](cost.txt) separates these effects. The next experiment
should measure scan and consumer time separately against projected row volume,
then test a fixed admission rule on held-out queries. Preserve the two-second
end-to-end deadline and charge every partial delivery.

## Verification and replay

All 1,277 shared successes agree on row count, additive bag screen and ordered
ID digest. Independent HDT counts cover 233 and 238 successful single patterns.
Each arm also matches 12 previously audited streams or constants. Other answers
lack an independent oracle. The [plan](plan.md), [report](report.txt),
[route audit](analysis.txt), [paired requests](full.tsv), both error logs and
[reproduction instructions](reproduce.md) retain failures and measurement scope.
CI replays the evidence checks. Rerunning the engine requires the private reader
base and graph described in the instructions.
