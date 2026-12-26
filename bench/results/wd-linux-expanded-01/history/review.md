# WDBench policy changes and the repeated P control

Each of eight runs scheduled 2,658 IDs, including 1,249 with isolated V3 references. All eight runs shared 1,236 verified IDs. Typed completions also count ungraded or mismatched bags. Memory and output refusals remain separate from missing attempts.

W1 compares stock A against P, changing both worker revision and requested controls. W4 compares P against X on the P worker. X adds support and bridge bits, component closure, bound selection, both path factors and the star guard. The same P worker binary and requested controls recur for each interface. The collectors differ and the timings contain no proof traces.

Collection order was A IDs, P IDs, P HTTP, A HTTP in W1 and P IDs, X IDs, X HTTP, P HTTP in W4. Boot match = True. Kernel match = True. Sweep-start residency does not determine query-level cache state. The repeated P difference includes order, time and collector effects. It cannot identify a correction to subtract from either policy comparison.

## Coverage changes

The repeated P row compares its W1 and W4 outcomes. Gains and losses are directional. The four count columns partition every scheduled ID.

| Interface | Comparison | Criterion | Both | Gained | Lost | Neither |
| --- | --- | --- | --- | --- | --- | --- |
| IDs | W1 A → P | verified | 1236 | 3 | 0 | 1419 |
| IDs | Repeated P | verified | 1239 | 0 | 0 | 1419 |
| IDs | W4 P → X | verified | 1239 | 7 | 0 | 1412 |
| IDs | W1 A → P | typed | 1252 | 3 | 0 | 1403 |
| IDs | Repeated P | typed | 1255 | 0 | 0 | 1403 |
| IDs | W4 P → X | typed | 1255 | 7 | 0 | 1396 |
| HTTP | W1 A → P | verified | 1236 | 3 | 0 | 1419 |
| HTTP | Repeated P | verified | 1239 | 0 | 0 | 1419 |
| HTTP | W4 P → X | verified | 1239 | 7 | 0 | 1412 |
| HTTP | W1 A → P | typed | 1252 | 3 | 0 | 1403 |
| HTTP | Repeated P | typed | 1255 | 0 | 0 | 1403 |
| HTTP | W4 P → X | typed | 1255 | 7 | 0 | 1396 |

The first two W1 columns describe selected subsets of the W1 gains. The four W4 columns split all verified gains and losses according to the repeated P status. A P miss means absence of a verified match. The underlying reason can differ between runs.

| Interface | W1 gains kept by P and X | W1 gains absent on repeat P | W4 gains after two P misses | W4 gains after P lost match | W4 losses after two P matches | W4 losses after P gained match |
| --- | --- | --- | --- | --- | --- | --- |
| IDs | 3 | 0 | 7 | 0 | 0 | 0 |
| HTTP | 3 | 0 | 7 | 0 | 0 | 0 |

## Paired changes on identical IDs

For each interface, all three rows use only the IDs verified in all four corresponding runs. The native clock ends before serialization for IDs and includes transfer for HTTP. Signed nanoseconds are P minus A within W1, later P minus earlier P for repeat drift, and X minus P within W4. Each quantile ranks the individual differences. Positive values mean longer elapsed time.

| Interface | Comparison | N | p50 | p95 | p99 | Negative | Tied | Positive |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| IDs | W1 A → P | 1236 | -20358 | 23667412 | 141213272 | 683 | 0 | 553 |
| IDs | Repeated P | 1236 | 5681 | 33313472 | 172150836 | 590 | 0 | 646 |
| IDs | W4 P → X | 1236 | -5209 | 37144165 | 532723475 | 635 | 0 | 601 |
| HTTP | W1 A → P | 1236 | 62188 | 31892054 | 197109393 | 563 | 0 | 673 |
| HTTP | Repeated P | 1236 | 46934 | 34134007 | 132512740 | 573 | 0 | 663 |
| HTTP | W4 P → X | 1236 | -31921 | 31957319 | 444513910 | 641 | 0 | 595 |

## Sensitivity to repeated observations and missing answers

The fourth column counts cases where the absolute policy difference is at most the absolute change between P runs on the same ID. This is a descriptive comparison of magnitudes. The last columns give the range of median paired native changes in ns after dropping each query family in turn. Each query has one observation per slot. These ranges describe workload composition and carry no run-to-run confidence level.

| Interface | Comparison | N | Within P drift | Min omitted-family p50 | Max omitted-family p50 |
| --- | --- | --- | --- | --- | --- |
| IDs | W1 A → P | 1236 | 580 | -29906 | -14777 |
| IDs | W4 P → X | 1236 | 542 | -14275 | 5957 |
| HTTP | W1 A → P | 1236 | 616 | 49946 | 76941 |
| HTTP | W4 P → X | 1236 | 550 | -54873 | -9826 |

For the next table cap request wall time at 62 seconds. Keep observed verified clocks up to the cap and allow any missing verified clock to range from zero to that cap. The resulting bounds describe hypothetical capped differences across the primary cohort. They cannot recover unfinished runtimes or grade a failed answer.

| Interface | Comparison | V3 N | Incomplete pairs | p50 low (ns) | p50 high (ns) | p99 low (ns) | p99 high (ns) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| IDs | W1 A → P | 1249 | 13 | -155509 | -125298 | 147309804 | 2859159537 |
| IDs | W4 P → X | 1249 | 10 | -3937 | 3776 | 532818743 | 749562725 |
| HTTP | W1 A → P | 1249 | 13 | 64134 | 73788 | 197080100 | 2558936680 |
| HTTP | W4 P → X | 1249 | 10 | -33925 | -24927 | 444524859 | 495421637 |

[Per-ID dispositions](membership.tsv) and [the full reduction](comparison.json) retain all assignment groups and changes. The two policy contrasts have different controls. No cross-campaign speedup or isolated effect of an individual option follows.
