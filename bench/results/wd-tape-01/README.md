# What the CRJ result and trace limits hide

Across 80 requests, **76 returned a matching typed answer and 76 had a matching operator transcript. Only 74 had both.** Two requests had only the answer, two had only the transcript and two had neither.

This untimed IDs diagnostic uses ten [registered WDBench requests](../../vldb/wdbench/paired_cases/crj.json) on the mapped 1,253,567,798-triple `derived-55-v1` store. Both policies ran at each combination of recorder and answer limit. The first combination had already returned nine answers per policy when the remaining grid was fixed. The plan preceded the tape audit. This is a controlled diagnostic of a selected panel, with no latency or corpus-wide claim.

## Coverage and cost

Each coverage row shows the result **per policy**. The second policy followed the first in a fresh worker. Primary limits are 100,000 rows and 32 MiB. High limits are 1,000,000 rows and 512 MiB. The standard recorder allows 4,096 distinct pairs and 65,536 events. The expanded recorder allows 524,288 pairs and 1,048,576 events.

The second table uses positions in the registered order. Paired accepts one-sided prefix proofs. Meeting also accepts compatible forward and reverse arrivals at a common vertex. Each fraction shows the paid count over the policy's exact historical optimum. E counts role-root deliveries, including repeated neighbor visits and list ends. U counts the first purchase of each distinct oriented posting cell within a request. A cell is identified by direction, posting list and resume position. These are two accounting rules for the recorded schedule. Neither measures memory or storage bytes.

<!-- begin verified tables -->
| Recorder | Result cap | First policy | Typed | Rows | Matched tapes | Both |
|---|---|---|---:|---:|---:|---:|
| standard | primary | paired | 9 | 22,082 | 9 | 9 |
| expanded | primary | meeting | 9 | 22,082 | 10 | 9 |
| expanded | high | paired | 10 | 732,075 | 10 | 10 |
| standard | high | meeting | 10 | 732,075 | 9 | 9 |

| Position | Paired E | Meeting E | Paired U | Meeting U |
|---|---:|---:|---:|---:|
| 1 | 358/179 | 358/179 | 358/179 | 358/179 |
| 2 | 3460/2206 | 3396/2129 | 333/171 | 333/171 |
| 3 | 3508/2234 | 3438/2155 | 339/173 | 339/173 |
| 4 | 3468/2210 | 3400/2133 | 334/171 | 334/171 |
| 5 | 978/522 | 904/488 | 259/124 | 256/124 |
| 6 | 648254/398750 | 647158/397758 | 215416/36790 | 215309/36790 |
| 7 | 1092/602 | 1092/602 | 202/98 | 202/98 |
| 8 | 3468/2210 | 3400/2133 | 334/171 | 334/171 |
| 9 | 1756/1007 | 1748/1007 | 260/136 | 262/136 |
| 10 | 1692/1009 | 1684/1009 | 262/136 | 262/136 |
| Nine | 19780/12179 | 19420/11835 | 2681/1359 | 2680/1359 |
| Ten | 668034/410929 | 666578/409593 | 218097/38149 | 217989/38149 |
<!-- end verified tables -->

**Position 6 explains the entire coverage gap.** Its 413,014 distinct demands exceeded the standard recorder while its 709,993 output rows exceeded the primary result cap. Raising just one limit left the other refusal intact. The worker can finish its operator trace before refusing the full answer. A reported row count alone provides no typed bag verification.

The nine-request sums exclude position 6. All ten operator prices apply only to expanded captures. All ten prices with matching answers apply only to expanded captures at the high cap. Never borrow a missing transcript or answer from another pass. The totals sum paid work and separate per-request optima before dividing. Positions 4 and 8 share an operator digest within each policy but have different demand multiplicities and answer bags. Position 4 also has one fixed-site decline, separate from its eligible batch.

Meeting used 1,456 fewer deliveries across all ten requests. Its own optimum also fell by 1,336, so its paid-to-optimum ratio rose slightly. At position 9, meeting saved eight deliveries but consumed two extra cells. The two schedules tie there at E + 4U, and meeting costs more at any larger cell weight.

For the nine-request aggregate, both pure ratios stay below two. For any common pair of nonnegative weights with at least one positive weight, the aggregate ratio therefore stays below two. The weighted optimum is at least the corresponding weighted sum of the pure optima. This aggregate hides individual failures at positions 5 and 7. Adding position 6 raises the distinct-cell ratio above five for both policies.

## A check without the distinct-only ledger

The factor of two for event counts fails for distinct postings. Even **position 7**, which returned an empty bag and had 28 negative demands, used 202 distinct cells under both policies. The [mixed cuts](../crj-posting-oracle/mixed/wdbench.jsonl) alone give an upper bound of 98 on the distinct optimum. This failure occurs under both primary controls.

Write M(q) for the minimum of E + qU over the same legal prefixes. A certificate attaining an upper bound H at q = 16 has E + 16U ≤ H. A lower bound L at q = 4 gives E + 4U ≥ L for that same certificate. Hence the minimum U is at most floor((H − L)/12). Position 7 has H = 2,273 and L = 1,097. Applying the integer bound separately to each request and then summing gives these lower bounds for the expanded ten.

One additional price can be tested without a new cut. The minimum of affine costs is concave. For each request, M(2) therefore lies between ceil((2M(1) + M(4))/3) and 2M(1) − M(0). At the unmeasured price E + 2U both schedules cost more than twice even the upper bound for the ten requests.

| Policy | U ratio at least | Paid E + 2U | Bounds on total M(2) |
|---|---:|---:|---:|
| paired | 218097/44731 | 1104228 | 536234–545703 |
| meeting | 217989/44831 | 1102556 | 535056–544723 |

[The arithmetic check](mixed.py) constructs two finite sets of integer bills E ≥ U > 0 for each request and policy. Both reproduce the four sampled minima and the observed bill. They attain the stated upper bound on minimum U and opposite endpoints for M(2). Thus these summaries alone give no tighter interval in that model. The constructed bills need not describe realizable graphs.

## Reproduce the checks

From a full checkout, run the following with Python 3.10 or newer. The mixed-only command skips the pure posting ledger.

```sh
python3 -IB bench/results/wd-tape-01/replay.py
python3 -IB bench/results/wd-tape-01/replay.py --mixed-only
python3 -IB bench/results/wd-tape-01/selftest.py
```

The [receipt](receipt.json) commits to ordered answer outcomes by result cap and ordered operator observations by recorder and policy. A commitment is the SHA-256 of compact JSON for all ten positions. The export checked equality before combining repeated observations. The public replay reconstructs both sets from the [typed control](../crj-reference/independent-v1.json), [closed prefix receipts](../crj-prefixes) and [posting receipts](../crj-posting-oracle) using the [registered checkers](../../vldb/crj/prefixes/subset.md). It checks the historical cuts, anonymous commitments, coverage and both tables. It transfers prior optima only on the registered snapshot and matching historical event bytes. It computes no new flow.

Public replay checks consistency. The private collector attests to the raw event bytes, original answers, execution order and machine state. Both recording builds ran in one boot, with eight successful collector exits. All eight workers started with zero resident pages observed across the six tracked store files. Later requests could reuse pages. The cgroup ledgers show no out-of-memory kills and record SIGTERM during normal teardown after each completed run. This does not establish per-query cold-cache behavior. File commitments cannot authenticate a collector or reproduce the private store.

For private reproduction use the ordinary release IDs worker and a second build with `--features crj-expanded-trace` at the [pinned source](receipt.json), the [subset driver](../../vldb/crj/prefixes/subset.md) and the [isolated V3 comparison protocol](../../vldb/wdbench/gap_isolated.md). Each run uses `--case-list crj --crj-tape --isolated-bnodes --reference "$V3"` with `--ids` and one `--crj` policy. Use four Rayon threads, a 6,144 MiB cache, 1,024 MiB query budget, 12,288 MiB cgroup, 60-second deadline and two seconds of grace. Keep separate output folders and their sibling private event files. Pass the eight folders in table order with each row's first policy first.

```sh
python3 -IB bench/results/wd-tape-01/captures.py --v3 "$V3" --frozen-binaries \
  "$A1" "$A2" "$B1" "$B2" "$C1" "$C2" "$D1" "$D2"
```

The private check verifies complete byte ranges, V3 entries, worker and boot consistency, then both sets of commitments. Omit `--frozen-binaries` for independently rebuilt executables. A new capture cannot establish the original boot or initial page residency. Preserve failed attempts and never publish the event files.
