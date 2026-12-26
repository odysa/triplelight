# Observations from the bundled capture

The 402 registered workers account for 864 requests. All 812 ordinary requests matched typed IRI answer bags, totaling 4,826 returned rows including duplicates. Eighteen successful requests returned empty bags. The 52 deliberate refusals comprise 26 zero-grant memory limits and 26 zero-timeout requests. Every refusal has zero result rows and no partial body. No missing or failed request was discarded.

| Inventory | Triples | Clock versions | Workers | Requests | Typed | Guards |
| --- | ---: | --- | ---: | ---: | ---: | ---: |
| Original | 995 | 7, 8, 10, 11 | 216 | 416 | 384 | 32 |
| Cap | 1,010 | 11, 13 | 60 | 136 | 128 | 8 |
| Online | 1,071 | 13, 14, 15 | 126 | 312 | 300 | 12 |

The 812 ordinary requests comprise 280 traced cases, their 280 meter-only counterparts, 226 OFF calls and 26 mixed-goal declines. Only the traced cases have event-level evidence. These panels deliberately reuse graphs and queries. Totals summarize the capture and should not be treated as independent samples.

## Physical trace totals

U sums per-request distinct selected cells. Across all 280 tapes, 29,098 delivered neighbors and 3,698 list ends account for 32,796 events. There were 168 free posting skips and 116 growing negative publications. Direct hits resolved 1,024 distinct pivots, meetings 148 and negative exhaustion 206, including 58 completed after skips.

| Inventory | Version | Tapes | F | U | R | F+R |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original | 7 | 36 | 2,828 | 1,140 | 2,828 | 5,656 |
| Original | 8 | 36 | 3,760 | 1,168 | 1,168 | 4,928 |
| Original | 10 | 36 | 3,446 | 1,158 | 1,516 | 4,962 |
| Original | 11 | 36 | 3,166 | 1,150 | 1,796 | 4,962 |
| Cap | 11 | 20 | 1,414 | 582 | 856 | 2,270 |
| Cap | 13 | 20 | 1,414 | 582 | 854 | 2,268 |
| Online | 13 | 32 | 1,584 | 714 | 1,002 | 2,586 |
| Online | 14 | 32 | 1,584 | 714 | 998 | 2,582 |
| Online | 15 | 32 | 1,584 | 714 | 998 | 2,582 |

All 70 repeated meeting cases matched on input, components, normalized trace, common counters and prices. Adding SCC moved dictionary IDs for both orientations of `threshold` and `tie`, leaving 14 of 18 v11 payloads numerically equal. The four changed payloads matched by IRI. Appended `zz_` terms preserved numeric IDs on all 20 v13 repeats. Versions 14 and 15 preserved all 32 numeric payloads after removing only version and strategy. The v15 worker reported 390 posting visits, 390 commits and 252 extensions across 1,584 selected deliveries (714 new and 870 repeated cells). These are recorded logical counters.

## Where the candidate factors fail

The replay distinguishes required checks from deliberately stronger diagnostics. All [required checks](MODEL.md) passed for these fixtures.

* **Uncapped Product.** In both SCC orientations the two roots reuse seven selected cells. Version 11 uses F=14, U=7, R=10, so the distinct price is 17 against an optimum of 7. The proposed factor 1+√2 fails exactly, since 10² > 2·7². Version 13 declines at F=13 and F=14, leaving R=9 and distinct price 16. Charged cost drops from 24 to 23 against fixed optimum 14.
* **Decoy and delayed roots.** A third demand already reached on the opposite side raises the offline optima to 8 distinct and 15 charged. It raises the declared count to three while only two selected roots pay. Version 13 buys ten opposite events and versions 14–15 buy nine. On `delayed` the third root eventually pays. The running cap still saves one event because its earlier decisions used only two paying roots.
* **One-price baselines.** Version 7 misses a hypothetical distinct 2-factor on 24 traces. Version 8 misses a hypothetical charged 2-factor on six. The v11 SCC failures add two more diagnostic misses. Every case appears in `summary.json`.
* **Reordering.** The stronger charged comparator can radically change a ratio. Version 15 on `late` costs 209 charged deliveries against reordered optimum 47 with six paying roots. This exceeds 1+√6. An order-specific charged guarantee cannot be transferred to freely reordered arrivals.

## Signed effects and regressions

These comparisons include both orientations. Positive work or byte differences are regressions. Exporting [the replay](README.md) produces all 332 clock comparisons and 72 direct-to-meeting comparisons, including ties.

* Original, v7 to v11, direct only. Charged work fell on 10 cases, tied on six and rose on two. The largest increase was 138 deliveries on `gap`. Distinct work also rose on two cases. With meetings, charged work rose on four cases despite a lower aggregate. The query peak grew on 10 of 18 cases for each witness rule, by up to 640 bytes.
* Original, v8 to v11. Direct charged work rose on 12 of 18 cases and tied on six. With meetings it fell on four cases, tied on six and rose on eight. Distinct work rose on 12 cases for each witness rule. Neither policy dominates.
* Cap, v11 to v13. Only the two SCC cases save work, one event each. Search and query peaks increase by 96 bytes on the four `early` and `late` cases and tie on the other 16.
* Online, v13 to v14. Four cases save one event each. The four `early` and `late` peaks drop by 96 bytes. Version 15 matches v14 on every reported work and peak comparison.
* Against OFF, 183 of 280 paired meter-only query peaks were higher and 97 lower. The maximum meter-only query peak was 16,688 bytes. Tracing raises the observed maximum to 94,768 bytes. Peak counters describe charged reservations.

These fixtures establish behavior for specific operator versions, graph shapes and inputs. The Product clocks use unit weighting. The capture has no sweep of alternative weights, no direct-only implementation of the capped controls and no maximum integer term sentinel. The results do not establish throughput, physical I/O savings, results on larger graphs or benefits for arbitrary property paths.
