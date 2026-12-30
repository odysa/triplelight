# How much work does a bounded SELECT response avoid?

**Large-result refusals took less time in the complete Rust IDs comparison. Three of four bounded sweeps halted.** On the only layout and interface that reached all 2,658 positions in both campaigns, Rust IDs with V5, elapsed time fell from 2,830.26 to 2,314.07 seconds. One previously delivered answer timed out. The 1,251 common answers took **more** exchange time in aggregate, from 499.97 to 533.34 seconds. The evidence supports keeping this integration experimental.

## What ran

The [earlier campaign](../incidence-wd-01/README.md) (`wd`) and the [bounded collector](../incidence-caps-source-01/README.md) (`caps`) used the same 1,253,567,798-triple mapped graph, query hashes, reference identities, store digests, delivery limits and fixed order. The recorded Linux host and boot fields match in the holder replay. The worker binaries and collection protocol changed. This is a historical comparison of two builds. It cannot isolate any single code change.

The [design](evidence/design.json) assigns all 2,658 WDBench positions to each arm. Each case has at most one attempt per arm. V5 has four indexes and uses 26,451,598,094 bytes including its dictionary. SEG uses 11,090,626,964 bytes including the same dictionary. Both are fixed input stores. There is no six-index, ingestion or latest-main comparison here. The [roster](../incidence-wd-01/evidence/eligibility.csv) has no sliced queries. Pages were off. Each serial sweep began with zero observed resident pages in the enrolled store files. Startup and earlier queries can warm later requests. There is no warm-repeat series or claim of device-cache isolation.

The revised workers negotiate 100,000 rows and 33,554,432 bytes. A lower bound on multiplicity can reject a large bag without returning its bindings. The bounded ID worker reported 509 row thresholds and 522 exact oversized row counts. HTTP reported 227 row thresholds. Each API also reported one byte refusal. A threshold means at least 100,001 rows or 33,554,433 bytes, with no exact count implied. The HTTP response alone cannot distinguish an early proof from a late count. These [refusals](refusals.tsv) receive no credit as answers. No bounded refusal coincided with a delivered case in any of the eight arms. This check cannot verify all refused counts.

## Exposure and failure

The new [coverage ledger](coverage.tsv) accounts for 10,632 assignments. Workers attempted 3,989 exchanges, delivered 1,900 and failed to deliver 2,089. The other 6,643 positions were never issued. The earlier campaign attempted 8,111 and delivered 3,751. Comparing their pooled rates would conflate work with missing exposure.

| Bounded arm in launch order | Attempts | Unissued | Delivered | V3 + HDT | Query / client timeouts | Starts | Elapsed s | Delivered/s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Rust IDs V5 | 2,658 | 0 | 1,251 | 1,235 + 16 | 5 / 0 | 1 | 2,314.07 | 0.541 |
| Rust IDs SEG, halted | 596 | 2,062 | 281 | 278 + 3 | 2 / 27 | 28 | 2,333.28 | 0.120 |
| HTTP SEG, halted | 107 | 2,551 | 54 | 54 + 0 | 2 / 1 | 2 | 267.29 | 0.202 |
| HTTP V5, halted | 628 | 2,030 | 314 | 311 + 3 | 1 / 0 | 1 | 577.17 | 0.544 |

Each [halt](halts.tsv) combines a transport error, a worker exit of −6 (SIGABRT), a logged allocation failure, and a monitor error opening the descriptor directory (errno 13). The guard recorded a kill attempt and no accepted exit proof. These observations establish neither the order of concurrent events nor why an allocation failed. All suffixes retain `unissued` and `monitor_error` without clocks. The ordinary −15 worker exits include intentional retirements after client deadlines and final cleanup.

| Worker | Last position | Case | Failed allocation, bytes | Gap below address limit after previous request, bytes |
| --- | ---: | --- | ---: | ---: |
| Rust IDs SEG | 596 | `paths/557` | 1,038,444,064 | 2,056,704,000 |
| HTTP SEG | 107 | `c2rpqs/471` | 536,870,912 | 605,704,192 |
| HTTP V5 | 628 | `c2rpqs/432` | 1,610,612,736 | 1,143,492,608 |

The previous sample precedes the failing request. In particular, the last V5 HTTP request asked for more than the previous gap. That comparison alone cannot diagnose fragmentation, live memory during the request or a specific operator. The HTTP SEG halt lost a case with 40,599 rows delivered previously. The V5 HTTP and IDs SEG terminal cases both had `memory_limit` in the earlier V5 IDs run.

## What changed at the same positions

[Transitions](transitions.tsv) include every pair of statuses, even when only one side ran. [Overlaps](overlaps.tsv) separate answers gained or lost on common attempts from those with no opposing attempt. All seven gains or losses across the historical comparisons appear by case in [discordant.tsv](discordant.tsv), alongside within-campaign differences.

| Earlier → bounded, same arm | Joint attempts | Both delivered | Earlier only on joint attempts | Bounded only on joint attempts | Bounded answers beyond earlier exposure |
| --- | ---: | ---: | ---: | ---: | ---: |
| Rust IDs V5 | 2,658 | 1,251 | 1 | 0 | 0 |
| Rust IDs SEG | 137 | 66 | 3 | 0 | 215 |
| HTTP SEG | 107 | 52 | 1 | 2 | 0 |
| HTTP V5 | 628 | 314 | 0 | 0 | 0 |

- On Rust IDs V5, 200 memory refusals became row refusals. Their summed exchange time fell from 204.60 to 0.48 seconds. Two earlier timeouts became row refusals, from 120.04 seconds in total to about 1.3 milliseconds. The 645 common row refusals fell from 991.37 to 750.63 seconds. These cells explain the net improvement despite regressions. `paths/213` lost a 9,786-row delivery. On common successes the native clock increased in 802 cases and decreased in 449.
- At position 137 (`multiple_bgps/224`), the original embedded SEG sweep halted. The bounded embedded SEG worker returned a row threshold and continued. The additional 215 deliveries arose after the old stopping point. Three earlier common-prefix answers now hit the client deadline.
- Across all eight arms, [107 positions](joint_window.tsv) were attempted by every arm. [Fifty-two](common.tsv) delivered in all eight. Over these 107 requests HTTP SEG starts fell from 28 to two and HTTP V5 starts from 22 to one. Bounded HTTP SEG delivered two former client timeouts but failed at position 107. Shorter exposure, different worker lifetimes and case selection make extrapolation unsafe.
- Within the bounded run, embedded SEG and V5 had 281 matched successes on 596 common attempts, with 17 more V5 successes. HTTP had 54 on 107 common attempts, with one more V5 success. In each comparison exactly one matched success had the same worker starting position on both sides. The [paired distributions](paired.tsv) describe selected cases, without a full-corpus speed estimate.

## Latency and memory

Each row below uses the bounded arm's own delivered responses. The [latency table](latency.tsv) also reports all attempts, each failure type and the exact base count for every clock. Percentiles use nearest rank, sorted value at one-based index `ceil(p n / 100)`. No missing clock is replaced by zero.

| Bounded arm | Delivered API p50 / p95 / p99, ms | Peak child RSS, bytes | Largest observed VmPeak, bytes |
| --- | ---: | ---: | ---: |
| Rust IDs V5 | 2.33 / 971.62 / 5,893.83 | 5,530,034,176 | 11,196,706,816 |
| Rust IDs SEG | 10.19 / 3,364.96 / 13,804.24 | 11,163,512,832 | 12,044,480,512 |
| HTTP SEG | 45.29 / 3,361.42 / 14,913.17 | 10,855,059,456 | 12,801,191,936 |
| HTTP V5 | 23.43 / 2,823.08 / 11,527.92 | 5,834,207,232 | 12,789,985,280 |

Embedded `native_ns` ends after ID visitation, before JSON serialization. HTTP measures the client request through the response read. `wall_ns` surrounds the exchange. `call_ns` can include launch, retirement and typed checking. Sweep rates include launch, failures, validation, logging and cleanup over the observed elapsed interval. The API clocks measure different work. TSV latency and paired differences are in nanoseconds. Paired deltas are right minus left per matched case before taking percentiles. A dash denotes an absent measurement.

The [resource table](resources.tsv) separates Linux child high-water RSS from snapshots at readiness, after exchanges and before shutdown where available. VmPeak measures virtual address space. A snapshot can miss the dying process. The 12 GiB address ceiling covers each worker including mappings. Query memory and cache settings were each 1,024 MiB. Neither setting bounds total residency. Scratch observations were zero with an 8 GiB guard and 2 GiB free-space floor. Sampling can miss short-lived files. The [protocol](../incidence-caps-source-01/PROTOCOL.md) specifies the 60-second execution budget, 62-second client deadline and monitor rules.

## Independent accounting and its limits

The bounded workers delivered 1,251 distinct cases. All 1,900 delivered observations carried a reference match, split into 1,878 V3 and 22 supplementary HDT checks. The [inventory](../incidence-wd-01/evidence/reference.json) covers 1,249 V3 cases from multiple sources, 16 supplementary HDT answers, one HDT refusal and 1,392 without references. The collector compares typed multiset commitments and restricts blank-node normalization. It does not supply an independent engine result for every query.

The public verifier independently reconstructs coverage, paired exposure, witness shape, resource arithmetic, worker boundaries, exits, deadlines by status and all eleven tables. It checks the authority of each grade and the cardinality and blank counts of delivered [published targets](../incidence-wd-01/evidence/targets.tsv). The released `answer` label denotes equality within a case only. Agreement across arms adds no independent reference. Public replay cannot reconstruct private bindings, regrade hashes against withheld answers, authenticate hardware isolation or prove that every rejected bag was oversized.

Run from this directory with the [earlier public evidence](../incidence-wd-01/README.md) next to it. Only the Python standard library is required.

```sh
PYTHON=python3.12 sh verify.sh
PYTHON=python3.14 sh verify.sh
```

The verifier checks [SHA256SUMS](SHA256SUMS), the [historical final receipt](evidence/final.json), all four original chained seals, the [design](evidence/design.json), [worker projection](evidence/workers.json) and [observations](evidence/observations.json.gz). It also rejects 27 in-memory mutations. The final receipt's post-hash flag records collection-time verification. Public replay reads no store files.

Holders of both original small-log directories can additionally run the following command, passing the directories that contain each `final.json`.

```sh
PYTHON=python3.12 sh verify.sh --source "$CAPS_DATA" --previous "$WD_DATA"
```

The [holder check](receipts.py) verifies each historical plan, seal and listed log hash, checks recorded launch switches, host-field equality and case hashes, reconstructs both public projections and compares typed digest groups across both campaigns. It never launches the workers. Use `--wd PATH` for a different location of the earlier public evidence. To reproduce collection with fresh inputs and new receipts, see the [source companion](../incidence-caps-source-01/README.md).
