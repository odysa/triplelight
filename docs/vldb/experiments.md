# TripleLight experiment ledger

Each section is a distinct campaign. No row combines the fastest observations from different binaries. In a full checkout with Python 3.11 or newer, run `python3 -B bench/vldb/system/ledger.py`. See the [research roadmap](roadmap.md) for the registration of new experiments.

## Billion-triple build

The [dictionary-coded import](../perf-vldb-wave48.md) processed 1,253,567,798 triples of `derived-55-v1` at 577,740 triples/s. The six files, including the dictionary and manifest, occupied 26,451,598,094 bytes (21.101 B/triple). Peak RSS was 7.154 GiB. CPU time was 2,065.23 s. This receipt lacks a sampled temporary-disk peak.

## Level 4 storage budgets

These are conditional budgets for the [registered comparison](roadmap.md), derived from the same import. Its 3,086,177,252-byte dictionary and 170-byte manifest leave 23,365,420,672 bytes of index (18.639 B/triple). Keeping those two files and SPO unchanged costs 10,802,506,248 bytes (8.617 B/triple). The last column gives the remaining budget for every other byte in that case. A negative entry rules out that particular reuse strategy.

| Goal | Total byte cap | B per triple | Reduction | After dictionary and manifest | After SPO too |
|---|---|---|---|---|---|
| 40% smaller | 15,870,958,856 | 12.661 | 40.00% | 12,784,781,434 | +5,068,452,608 |
| 12 B/triple | 15,042,813,576 | 12.000 | 43.13% | 11,956,636,154 | +4,240,307,328 |
| 60% smaller | 10,580,639,237 | 8.440 | 60.00% | 7,494,461,815 | -221,867,011 |
| 8 B/triple | 10,028,542,384 | 8.000 | 62.09% | 6,942,364,962 | -773,963,864 |

Doubling the historical coded-input rate would require 1,155,479.2 triples/s. A throughput comparison still needs a matched current control. The sorted-ID prototype boundary excludes input sorting and dictionary construction. These targets contain no prototype measurements.

## Which bytes disappear on YAGO?

The [file audit](role-components.md) adds one experimental relation image to the actual dictionary and manifest. Native includes all six original files. The delta is the packed component sum minus a twelve-byte budget per triple. Negative means it fits. These are file lengths in bytes on two projections. Temporary construction and worker memory are separate.

| Graph | Triples | Native | Manifest | Dictionary | Role index | Sum | B per triple | Delta |
|---|---|---|---|---|---|---|---|---|
| compact | 299,694 | 9,270,738 | 170 | 2,732,649 | 954,032 | 3,686,851 | 12.3021 | +90,523 |
| expanded | 1,001,790 | 26,520,489 | 170 | 9,082,558 | 2,599,320 | 11,682,048 | 11.6612 | -339,432 |

The packed [executor check](role-components.md#g4--did-those-components-run-together) keeps its two query panels separate. Its inputs can overlap. The following build peaks come from a later grouping experiment on sorted coded rows, without RDF parsing or dictionary assignment. Ranges in decimal MB cover two reference builds and six rank builds per graph on a shared host.

| Graph | Triples | Image bytes | Reference RSS | Rank RSS |
|---|---|---|---|---|
| citations | 352,807 | 805,160 | 43.38–43.43 | 19.38–19.42 |
| compact | 299,694 | 954,032 | 37.18–39.17 | 20.38–27.08 |
| expanded | 1,001,790 | 2,599,320 | 118.73–120.16 | 73.22–82.31 |
| ontology | 71,496 | 188,616 | 11.68–11.75 | 7.93–8.22 |
| skew | 10,000,000 | 28,682,776 | 1,087.88–1,089.60 | 487.00–488.34 |

## Supplied endpoint products

These [weighted products](role-refinement.md) use two partitions of each graph and 17 occurrences on each side. Every completion passed the logical trace and weighted answer checks. All refusals were reverse-only scans of the skew input at a 4,194,304-record cap. The final row adds controls collected after the retirement runs. Neither membership tests nor process starts here measure a SPARQL dispatch rate.

| Campaign | Attempts | Completed | Refusals |
|---|---|---|---|
| First reader | 250 | 240 | 10 |
| Positional | 1,068 | 1,056 | 12 |
| One-way | 312 | 312 | 0 |
| Retire | 468 | 468 | 0 |
| Defer | 468 | 468 | 0 |
| Both | 468 | 468 | 0 |
| Later Early controls | 96 | 96 | 0 |

[Alias exposure](role-exposure.md) accounts for temporary records while decoding. The [retirement replay](role-retirement.md) also checks every predicted peak. Keep these logical records distinct from RSS, stored bytes and elapsed time.

## Positive-path count replays

Each trial used 55 weighted products. The two layouts each had 13 ordinary and ten supplemental products. Five alias and four hub controls used role only and stay outside those pools. Guard completed 165 calibration and 990 scored calls. Pages completed 550 and 5,500. Each of the six other runs completed 275 and 2,750.

Separate pilots contributed no timings. Memo passed 30 calls, pages passed 80 and gap, cover and links each passed 40. First rejected all 40 requests for reuse without pending support and passed all 40 corrected requests.

Each timing cell gives the median ratio of summed times within matched blocks. Above one favors the denominator. Parentheses count its strict wins. Count excludes image opening, reader preparation, parsing and factor generation. Arm names are local to each linked study.

| Run | Pair | Scope | Ordinary role | Ordinary joint | Supplemental role | Supplemental joint |
|---|---|---|---|---|---|---|
| [guard](../../bench/results/role-clock-01/README.md) | R/G | count | 0.8507 (0/6) | 0.8769 (0/6) | 1.0957 (6/6) | 1.1215 (6/6) |
| [stream](../../bench/results/role-clock-01/README.md) | G/SG | count | 0.9906 (3/10) | 0.9833 (1/10) | 0.9929 (3/10) | 0.9952 (2/10) |
| [stream](../../bench/results/role-clock-01/README.md) | G/SG | prepare + count | 8.3469 (10/10) | 0.9833 (1/10) | 0.9950 (3/10) | 0.9952 (2/10) |
| [memo](../../bench/results/role-memo-01/README.md) | SG/S | count | 1.1900 (10/10) | 1.1589 (10/10) | 1.0137 (8/10) | 1.0079 (7/10) |
| [gap](../../bench/results/role-gap-01/README.md) | SG/GX | count | 1.2071 (10/10) | 1.2766 (10/10) | 1.0068 (7/10) | 1.1372 (10/10) |
| [first](../../bench/results/role-first-01/README.md) | GX/FX | count | 1.0749 (10/10) | 1.0032 (7/10) | 2.4436 (10/10) | 2.2110 (10/10) |
| [first](../../bench/results/role-first-01/README.md) | IX/FX | count | 1.0596 (10/10) | 0.9899 (3/10) | 2.3040 (10/10) | 2.0885 (10/10) |
| [cover](../../bench/results/role-first-01/cover/README.md) | FX/CX | count | 0.3204 (0/10) | 0.3072 (0/10) | 0.4857 (0/10) | 0.4803 (0/10) |
| [links](../../bench/results/role-first-01/links/README.md) | FX/local | count | 1.1082 (10/10) | 1.1196 (10/10) | 0.9482 (0/10) | 0.9477 (0/10) |
| [links](../../bench/results/role-first-01/links/README.md) | local/both | count | 0.9256 (0/10) | 0.9253 (0/10) | 0.9726 (0/10) | 0.9764 (0/10) |
| [pages](../../bench/results/role-first-01/pages/README.md) | local/fill | count | 1.1514 (10/10) | 1.1630 (10/10) | 0.9881 (0/10) | 0.9969 (1/10) |
| [pages](../../bench/results/role-first-01/pages/README.md) | pin/fill | count | 1.0530 (10/10) | 1.0513 (10/10) | 0.9989 (3/10) | 0.9975 (3/10) |
| [pages](../../bench/results/role-first-01/pages/README.md) | replace/fill | count | 1.1047 (10/10) | 1.1112 (10/10) | 1.0039 (9/10) | 1.0045 (9/10) |

The table retains every scored block. The [page sensitivity checks](../../bench/results/role-first-01/pages/README.md#sensitivity-and-individual-losses) show how excluding citations reverses the ordinary local/fill result. The products informed tuning. Replay trusts the registered images and worker identities.

## Native weighted queries

The [first two registrations](example/README.md) compare two disk layouts. Each enabled query has independently checked arrival and decision traces. The eight shared-witness controls use explicit endpoint pairs. The remaining enabled texts use the product. The final column counts actual three-list admissions at the default posting floor among attempts at that floor.

| CLI study | Answers | Path enabled | Product | Events | Decisions | Accepted |
|---|---|---|---|---|---|---|
| Tiny | 48 | 32 | 24 | 584 | 140 | 0 of 8 |
| Threshold | 60 | 60 | 60 | 1,200 | 240 | 8 of 20 |

[Figure 4](attribution.md#figure-4-and-the-native-query) checks a separate pair of owned calls on each fresh process. The [mirrored comparison](attribution.md#the-integrated-held-out-comparison) uses a different worker pair and held-out synthetic inputs. Its assignment includes serial, burst and diagnostic calls with separate priming.

## Storage and execution on synthetic fixtures

The completed rerun contains 102 builds and 2,856 independently checked answers. The [stopped attempt](../shared-layout-study.md) retains another 12 builds. Each dataset name below identifies a generated fixture.

Frontier membership uses the unrounded point estimates for total bytes, build rate, peak RSS, sampled temporary disk and four sums of per-query medians. The last four columns give those sums in milliseconds with cold then warm measurements on each interface. The table includes the frozen control and every nondominated layout. Identical vectors may tie. Two builds cannot distinguish a small mean difference from machine variation.

| Fixture | Arm | Frontier | B per triple | Triples per s | RSS MiB | Temp ÷ store | ID cold | ID warm | HTTP cold | HTTP warm |
|---|---|---|---|---|---|---|---|---|---|---|
| watdiv | main | yes | 12.060 | 1,515,600 | 299.9 | 4.29× | 110.4 | 56.6 | 197.7 | 133.5 |
| watdiv | gap | yes | 9.581 | 1,555,532 | 289.7 | 5.40× | 103.3 | 59.5 | 187.8 | 123.7 |
| watdiv | dictionary | yes | 12.059 | 1,554,226 | 270.0 | 4.29× | 104.1 | 60.0 | 185.5 | 127.7 |
| watdiv | adaptive | yes | 9.581 | 1,545,027 | 304.2 | 5.40× | 106.0 | 60.6 | 187.4 | 127.9 |
| watdiv | combined | yes | 8.157 | 1,526,348 | 271.5 | 6.35× | 103.6 | 60.3 | 191.9 | 129.9 |
| watdiv | filtered | yes | 8.157 | 1,524,108 | 283.9 | 6.35× | 101.7 | 59.8 | 187.8 | 133.5 |
| watdiv | budget | yes | 9.538 | 1,511,215 | 269.9 | 5.43× | 102.9 | 60.7 | 190.2 | 131.5 |
| watdiv | balance | yes | 8.801 | 1,478,640 | 281.5 | 5.88× | 104.7 | 61.4 | 187.3 | 130.3 |
| watdiv | codec | yes | 12.060 | 1,554,919 | 336.4 | 4.29× | 101.4 | 57.6 | 195.3 | 134.8 |
| watdiv | codec_all | yes | 9.581 | 1,576,119 | 316.8 | 5.40× | 101.9 | 57.5 | 194.6 | 131.4 |
| watdiv | sliced_plain | yes | 10.139 | 1,503,545 | 305.2 | 5.11× | 107.3 | 59.7 | 183.0 | 131.2 |
| watdiv | sliced | yes | 8.389 | 1,515,580 | 301.7 | 6.17× | 106.6 | 58.9 | 185.5 | 127.1 |
| watdiv | coalesced | yes | 8.389 | 1,513,257 | 291.7 | 6.17× | 107.2 | 57.9 | 187.5 | 130.9 |
| watdiv | direct | yes | 8.389 | 1,514,698 | 318.0 | 6.17× | 103.7 | 57.7 | 187.2 | 130.4 |
| watdiv | direct_coalesced | yes | 8.389 | 1,497,375 | 285.9 | 6.17× | 104.1 | 57.7 | 188.4 | 130.1 |
| bsbm | main | yes | 13.353 | 1,561,476 | 291.5 | 4.49× | 478.3 | 182.5 | 446.6 | 181.8 |
| bsbm | gap | yes | 10.921 | 1,602,181 | 303.8 | 5.49× | 333.5 | 179.6 | 324.9 | 181.8 |
| bsbm | dictionary | yes | 12.914 | 1,574,697 | 293.7 | 4.65× | 478.5 | 180.5 | 455.7 | 185.5 |
| bsbm | adaptive | yes | 10.482 | 1,586,637 | 299.2 | 5.72× | 336.6 | 178.9 | 335.4 | 180.0 |
| bsbm | combined | yes | 9.616 | 1,560,652 | 295.9 | 4.99× | 372.7 | 180.3 | 360.0 | 182.3 |
| bsbm | filtered | yes | 9.380 | 1,570,481 | 294.8 | 5.12× | 363.8 | 179.3 | 369.0 | 181.4 |
| bsbm | budget | yes | 10.472 | 1,537,869 | 292.9 | 4.58× | 352.5 | 177.0 | 361.3 | 183.7 |
| bsbm | balance | yes | 9.953 | 1,516,049 | 287.6 | 4.82× | 363.4 | 180.2 | 359.4 | 178.4 |
| bsbm | codec | yes | 13.353 | 1,587,533 | 287.9 | 4.49× | 455.1 | 179.9 | 474.5 | 180.3 |
| bsbm | codec_all | yes | 10.482 | 1,603,011 | 307.1 | 5.72× | 335.2 | 178.5 | 343.1 | 181.0 |
| bsbm | unbuffered | yes | 9.953 | 1,483,719 | 292.1 | 4.82× | 360.3 | 176.0 | 371.8 | 185.9 |
| bsbm | buffered | yes | 9.953 | 1,483,527 | 284.1 | 4.82× | 362.0 | 175.3 | 375.2 | 181.1 |
| bsbm | sliced | yes | 9.580 | 1,541,315 | 298.4 | 5.01× | 385.7 | 171.7 | 360.4 | 179.7 |
| bsbm | coalesced | yes | 9.580 | 1,546,377 | 292.5 | 5.01× | 356.6 | 172.7 | 361.4 | 179.4 |
| bsbm | direct | yes | 9.580 | 1,552,215 | 298.4 | 5.01× | 348.7 | 175.2 | 354.8 | 182.4 |
| bsbm | direct_coalesced | yes | 9.580 | 1,547,374 | 286.3 | 5.01× | 354.6 | 179.3 | 350.9 | 182.8 |
| lubm | main | yes | 14.714 | 1,203,255 | 416.6 | 4.08× | 371.3 | 220.9 | 860.1 | 615.8 |
| lubm | gap | yes | 12.231 | 1,237,376 | 434.2 | 4.91× | 360.5 | 223.0 | 841.9 | 618.0 |
| lubm | dictionary | yes | 12.427 | 1,246,037 | 422.1 | 4.83× | 369.5 | 221.8 | 876.5 | 625.7 |
| lubm | adaptive | yes | 9.953 | 1,249,787 | 451.9 | 6.03× | 370.1 | 222.5 | 890.8 | 621.3 |
| lubm | combined | yes | 9.669 | 1,223,690 | 436.9 | 5.89× | 397.8 | 223.4 | 870.8 | 613.1 |
| lubm | filtered | yes | 9.305 | 1,231,243 | 415.7 | 6.12× | 394.3 | 220.7 | 901.2 | 626.5 |
| lubm | budget | yes | 9.931 | 1,217,279 | 432.5 | 5.73× | 374.9 | 224.5 | 850.3 | 623.5 |
| lubm | balance | yes | 9.559 | 1,194,127 | 408.1 | 5.96× | 388.2 | 218.7 | 883.6 | 631.6 |
| lubm | codec | yes | 14.714 | 1,240,278 | 427.3 | 4.08× | 366.7 | 217.9 | 867.9 | 627.8 |
| lubm | codec_all | yes | 9.953 | 1,259,922 | 455.0 | 6.03× | 357.5 | 218.5 | 845.0 | 624.0 |
| lubm | unbuffered | yes | 9.559 | 1,180,703 | 440.9 | 5.96× | 381.7 | 212.4 | 869.4 | 630.9 |
| lubm | buffered | yes | 9.559 | 1,183,247 | 450.6 | 5.96× | 382.5 | 215.2 | 884.2 | 617.6 |
| lubm | sliced_plain | yes | 13.642 | 1,203,768 | 414.6 | 4.17× | 388.4 | 214.5 | 887.9 | 599.9 |
| lubm | sliced | yes | 9.510 | 1,226,542 | 425.2 | 5.99× | 381.4 | 216.0 | 868.3 | 626.0 |
| lubm | coalesced | yes | 9.510 | 1,227,371 | 423.1 | 5.99× | 404.6 | 216.4 | 905.7 | 617.0 |
| lubm | direct_coalesced | yes | 9.510 | 1,215,542 | 416.6 | 5.99× | 390.7 | 218.4 | 870.3 | 608.8 |

## SP²Bench on four-order stores

The [campaign](../../bench/results/system-sp2-v1/README.md) ran 17 variants on a shared M1 Max, with two mirrored builds per release. Timings are exploratory. The primary arms compare `3264a034` and `55fd50c1`. These queries lack variable-length paths.

| Triples | Arm | B per triple | Build triples per s | Verified | Memory | Timeout | Unexpected |
|---|---|---|---|---|---|---|---|
| 10,303 | main | 21.2704 | 42,982 | 180 | 0 | 0 | 24 |
| 10,303 | system | 17.0211 | 96,085 | 180 | 0 | 0 | 24 |
| 100,019 | main | 19.8959 | 451,887 | 152 | 24 | 12 | 16 |
| 100,019 | system | 16.4616 | 346,427 | 152 | 24 | 12 | 16 |
| 1,000,206 | main | 20.4721 | 566,122 | 140 | 36 | 12 | 16 |
| 1,000,206 | system | 17.2302 | 531,888 | 140 | 36 | 12 | 16 |

Of 1,224 primary requests, 944 verified. Unexpected results retain ASK answers at SELECT-only embedded interfaces. The separate Boolean worker is excluded. Each repeat cell below shows the median of per-query system/main latency ratios with the number of verified pairs. A ratio above one means the system arm took longer.

| Triples | IDs | Owned | HTTP |
|---|---|---|---|
| 10,303 | 0.961 (14) | 1.058 (14) | 0.864 (17) |
| 100,019 | 0.781 (12) | 0.531 (12) | 0.715 (14) |
| 1,000,206 | 1.241 (11) | 0.994 (11) | 0.933 (13) |

### Attributing stored bytes on the largest graph

A is adaptive encoding, S is shared POS and T is term packing. The factorial experiment holds the system source fixed. Each contribution subtracts the savings of all its proper subsets.

| Contribution | Bytes saved |
|---|---|
| A | 2,687,520 |
| S | 0 |
| T | 482,487 |
| AS | 72,631 |
| AT | 0 |
| ST | 0 |
| AST | 0 |

With adaptive coding, sharing requested 198,675 additional donor bytes. At 64 nominal bytes per call the single-pass charge rose by 204,892 byte-equivalents. This model omits OS caching.

### Expression checks outside timing

Count scalar decisions once per release because all three interfaces agreed. The two external references disagreed on the split column. Differences from consensus require semantic review. The two later corrections add no timing data to the primary study.

| Release | Agree with consensus | Differ from consensus | Reference split |
|---|---|---|---|
| main | 336 | 208 | 68 |
| system | 336 | 208 | 68 |
| first | 432 | 112 | 68 |
| second | 468 | 76 | 68 |

## Ordered counts derived from Q4

The [ordered SP²Bench replay](../../bench/vldb/sp2/ordered/README.md) links all 4,192 slots to typed summaries. Process and slot counts are paired 96/768, cost 300/2,400, scalar 96/768 and peer 32/256. No missing calls or errors were recorded. These generator targets and query variants form a separate cohort from earlier SP²Bench controls. Only the HTTP peer run compares engines, with different stores and caches.

Cells give the median of matched block service ratios and the number of slower denominator calls over all paired slots. Above one favors the denominator. Cost uses ten blocks and each other study uses four. The first sweep may inherit caches. Repeat shares its process. Scalar uses bag and key queries. Public records cannot regrade the original bodies, verify graph equality or prove strategy activation. The [chart](../../bench/vldb/sp2/ordered/comparison.svg) uses ratios of sweep totals. These measurements predate the spill and empty-prefix checks.

| Study | Target | API | Pair | First | Repeat |
|---|---|---|---|---|---|
| paired | 100000 | ids | off/mirror | 70.671 (0/16) | 87.688 (0/16) |
| paired | 100000 | owned | off/mirror | 52.684 (0/16) | 66.251 (0/16) |
| paired | 100000 | http | off/mirror | 33.515 (0/16) | 45.063 (0/16) |
| paired | 1000000 | ids | off/mirror | 122.067 (0/16) | 148.879 (0/16) |
| paired | 1000000 | owned | off/mirror | 102.923 (0/16) | 123.859 (0/16) |
| paired | 1000000 | http | off/mirror | 77.287 (0/16) | 95.049 (0/16) |
| cost | 100000 | ids | replay/mirror | 1.321 (1/40) | 1.440 (1/40) |
| cost | 100000 | owned | replay/mirror | 1.245 (0/40) | 1.309 (0/40) |
| cost | 100000 | http | replay/mirror | 1.148 (5/40) | 1.186 (2/40) |
| cost | 1000000 | ids | replay/mirror | 1.465 (0/40) | 1.572 (0/40) |
| cost | 1000000 | owned | replay/mirror | 1.387 (0/40) | 1.486 (0/40) |
| cost | 1000000 | http | replay/mirror | 1.307 (0/40) | 1.422 (0/40) |
| scalar | 100000 | ids | off/sparse | 52.154 (0/16) | 64.742 (0/16) |
| scalar | 100000 | owned | off/sparse | 44.980 (0/16) | 56.022 (0/16) |
| scalar | 100000 | http | off/sparse | 31.884 (0/16) | 42.759 (0/16) |
| scalar | 1000000 | ids | off/sparse | 80.964 (0/16) | 91.639 (0/16) |
| scalar | 1000000 | owned | off/sparse | 79.587 (0/16) | 91.776 (0/16) |
| scalar | 1000000 | http | off/sparse | 62.769 (0/16) | 70.906 (0/16) |
| peer | 100000 | http | oxigraph/mirror | 483.650 (0/16) | 794.548 (0/16) |
| peer | 1000000 | http | oxigraph/mirror | 1193.917 (0/16) | 1518.550 (0/16) |

## All WDBench queries

These four historical runs precede the [seven-policy study](#wdbench-direction-policies). One attempt per query and arm limits causal interpretation. Latencies are nearest-rank percentiles of successful request clocks, in ms. The rate divides completed typed requests by total elapsed job time including failures. The arms use the same boot. See [the order and I/O analysis](../crj-corpus-meeting.md) before attributing changes to CRJ.

| Worker | Complete of 2,658 | Active complete | p50 | p95 | p99 | Typed per s | Starts | Cgroup GiB | Slower than control |
|---|---|---|---|---|---|---|---|---|---|
| crjmain-ids-base | 1,211 | 9/10 | 2.23 | 669.10 | 5117.98 | 0.433 | 1 | 12.00 | — |
| crj1-ids-meeting | 1,211 | 9/10 | 1.54 | 606.99 | 3259.17 | 0.494 | 1 | 12.00 | 541 |
| crjmain-http-base | 1,211 | 9/10 | 13.36 | 774.45 | 3728.81 | 0.218 | 532 | 7.59 | — |
| crj1-http-meeting | 1,211 | 9/10 | 13.69 | 760.20 | 3012.95 | 0.223 | 533 | 7.53 | 728 |

| Worker | Incomplete | All other outcomes |
|---|---|---|
| crjmain-ids-base | 1,447 | memory_limit 751, oversized_bytes 1, oversized_rows 645, timeout 6, unsupported_bnode 44 |
| crj1-ids-meeting | 1,447 | memory_limit 752, oversized_bytes 1, oversized_rows 646, timeout 4, unsupported_bnode 44 |
| crjmain-http-base | 1,447 | memory_limit 752, oversized_bytes 531, oversized_rows 116, timeout 4, unsupported_bnode 44 |
| crj1-http-meeting | 1,447 | memory_limit 752, oversized_bytes 532, oversized_rows 116, timeout 3, unsupported_bnode 44 |

The active column uses the earlier observer's frozen IDs. Agreement here compares two TripleLight builds. A [separate rescore](README.md#rescoring-the-four-full-wdbench-runs) checks each archived typed bag against the union of mapped-graph Jena and HDT references. It leaves the original failure and timing denominators unchanged.

## Fifteen selected producer queries

Four scheduled passes per arm repeat fifteen assignments per interface. The HTTP byte cap can force extra process starts. The selected timing panel is only part of the [850-assignment producer study](../crj-corpus-extensions-results.md). It excludes the interrupted prefix, replacement diagnostics and expanded output protocol. The full study retains them separately.

| API | Worker | Starts | HDT matches of 60 | Incomplete | Other outcomes | Peak RSS MiB |
|---|---|---|---|---|---|---|
| ids | main | 4 | 36 | 24 | memory_limit 20, timeout 4 | 4077.2 |
| ids | disabled | 4 | 36 | 24 | memory_limit 20, timeout 4 | 4146.5 |
| ids | auto | 4 | 36 | 24 | memory_limit 20, oversized_rows 4 | 4031.5 |
| ids | integrated | 4 | 52 | 8 | memory_limit 4, oversized_rows 4 | 4087.7 |
| http | main | 4 | 36 | 24 | memory_limit 20, timeout 4 | 4199.2 |
| http | disabled | 4 | 36 | 24 | memory_limit 20, timeout 4 | 4138.6 |
| http | auto | 8 | 36 | 24 | memory_limit 20, oversized_bytes 4 | 3700.5 |
| http | integrated | 8 | 52 | 8 | memory_limit 4, oversized_bytes 4 | 3704.4 |

## WDBench direction policies

The [seven-policy study](../../bench/results/wd-directions-01/README.md) attempted 37,212 requests. Each of 14 passes had the same 1,236 primary matches and 16 supplementary matches. The [outcome table](../../bench/results/wd-directions-01/tables.md) retains all 1,406 incomplete or unsupported assignments per pass.

Ranges span the six alternatives minus the baseline within each interface. Negative seconds indicate savings. Different settings can supply the extremes in each column. The last column counts individual requests over 1.5 times baseline. The four queries came from an earlier study. Only the primary matches enter these comparisons.

| API | Earlier four (s) | Other 1,232 (s) | All 1,236 (s) | Over 1.5× |
|---|---|---|---|---|
| Rust IDs | -38.552 to -37.869 | -10.269 to -4.038 | -48.536 to -41.952 | 87 to 119 |
| HTTP | -36.007 to -35.914 | +1.303 to +9.580 | -34.705 to -26.334 | 21 to 37 |

Each setting ran once per interface, without a dispatch trace. The ledger checks the published summaries and [figure](../experimental-evidence.md#seven-direction-policies). Use the [full replay](../../bench/results/wd-directions-01/replay.md) to check individual archives.

## Does saturation change measured response time?

[Eight policies](../../bench/results/wd-saturation-01/README.md) ran on ten path queries. All 2,560 calls matched their registered references. Arm 4 used cumulative reserve. Arm 5 saturated each posting at the same copy bound. We divide arm 4's sum by arm 5's sum per block and take the geometric mean over eight blocks. Above one favors arm 5.

| Interface and start | All ten | Omit query 143 | Blocks won by arm 5 on all ten |
|---|---|---|---|
| Embedded Rust IDs after eviction | 0.970519 | 0.966877 | 1/8 |
| Embedded Rust IDs on repeat | 0.972201 | 0.982505 | 1/8 |
| HTTP after eviction | 0.997560 | 1.001147 | 5/8 |
| HTTP on repeat | 0.997336 | 1.001010 | 5/8 |

The omission is a sensitivity check. Each session started a fresh process. Later calls in an evicted session could reuse pages. The [analysis](../../bench/results/wd-saturation-01/analysis/README.md) includes throughput, tails, memory and 4,480 comparisons. A [separate Jena pass](../../bench/results/wd-saturation-01/answers/README.md) confirmed all ten reference bags. The policies remain experimental.

## Saturated CRJ across all WDBench queries

[Six full sweeps](../../bench/results/wd-linux-crj-01/README.md) attempted 2,658 queries each. N and S use the same binary. S opts into CRJ with saturated meeting. Times sum verified native clocks in seconds. The second row per interface removes four historical cases. Large wins and losses use a strict 1.5× threshold.

| Interface | Matches | N seconds | S seconds | N divided by S | Large wins | Large losses |
|---|---|---|---|---|---|---|
| Rust IDs | 1236 | 392.209 | 350.858 | 1.11786 | 74 | 119 |
| Rust IDs | 1232 | 350.932 | 346.320 | 1.01332 | 70 | 119 |
| HTTP | 1236 | 361.183 | 319.742 | 1.12961 | 42 | 38 |
| HTTP | 1232 | 321.351 | 316.737 | 1.01457 | 38 | 38 |

Every sweep had 1,406 incomplete requests. The 16 additional answers with secondary checks stay outside the timings. Matched p95 increased on both interfaces. See [service cost](../../bench/results/wd-linux-crj-01/SERVICE.md) for driver time, restarts and timeout transitions.

## Skipping PSO blocks during a merge join

[Two synthetic acquisitions](../../bench/results/merge-sip-01/README.md) each verified 864 calls. Each ratio divides the sum of 24 off times by the sum with fence filtering requested in the same binary. Above one favors filtering. First follows worker startup without eviction. Repeat uses the same worker and rotation.

| Acquisition | Layout | Rust ID first | Rust ID repeat | HTTP first | HTTP repeat |
|---|---|---|---|---|---|
| Original | skew | 1.3917 | 1.5330 | 1.1113 | 1.0060 |
| Original | dense | 0.9992 | 0.9697 | 0.9650 | 0.9746 |
| Original | mixture | 1.0323 | 0.9573 | 0.9771 | 1.0112 |
| Rerun | skew | 1.3736 | 1.5843 | 1.0719 | 1.0708 |
| Rerun | dense | 1.0234 | 0.9594 | 1.0086 | 0.9812 |
| Rerun | mixture | 0.9740 | 1.0039 | 1.0361 | 0.9813 |

The skewed layout improved in both acquisitions. Its repeat HTTP maximum rose both times. Repeat time on dense data increased on both interfaces. Separate EXPLAIN calls reported skipped blocks only on skew. The [request tails](../../bench/results/merge-sip-01/calls.tsv) and [worker costs](../../bench/results/merge-sip-01/workers.tsv) use different clocks.

## Source manifests

| Campaign input | SHA-256 |
|---|---|
| [vldb-wave48/import.json](../../bench/results/vldb-wave48/import.json) | `c4df99edf8f82570daa1455b07926aa24bd4f4cd253d22097acbe29676551da4` |
| [unified-hybrid/component-check.json](../../bench/results/unified-hybrid/component-check.json) | `1d6c949aa370de1a5ccaf449a17935a7e1b48a63e813280a3298a2397354c074` |
| [role-prefix-panels/native-v1.json](../../bench/results/role-prefix-panels/native-v1.json) | `acc282d9e0a159271f6b950578f630ae03d22bedcc96a794dee1b288d7e70b56` |
| [role-prefix-panels/native-v2.json](../../bench/results/role-prefix-panels/native-v2.json) | `a26d316430cc091bacdb05caa557d67799ba6b97fed1a1e862d99e709510e63f` |
| [role-prefix-panels/retirement.json](../../bench/results/role-prefix-panels/retirement.json) | `76014fec0550d1b8b0eba6e46e696b5492afc50cefe49ce08af36633f4fd232f` |
| [role-prefix-panels/held-early.json](../../bench/results/role-prefix-panels/held-early.json) | `a44864313fa498189d4c6551df92f4795ad107ae7991d8bf3e89ae1d34c5b6d7` |
| [vldb-integrated-example/summary.json](../../bench/results/vldb-integrated-example/summary.json) | `2cb7f7a5c2bd849f6ee896cbb06c917cacacbd237d7ecc3c8de0149ffca64aff` |
| [shared-layout-v2/summary.json](../../bench/results/shared-layout-v2/summary.json) | `18316cdc27a1d257ccdb18d63bd7fbc55b9505fad9f7c8980f37555dad6ee0e7` |
| [system-sp2-v1/summary.json](../../bench/results/system-sp2-v1/summary.json) | `d49cc0cffd972cabfcd59249ef5c76319db7842f071f3c37b955b3085c2625ca` |
| [system-sp2-v1/factorial.json](../../bench/results/system-sp2-v1/factorial.json) | `f57f3a51b435984f90f5bc18cdc05e1f02092f2ff5da660b27fbe15a5a744be7` |
| [system-sp2-v1/requests.json](../../bench/results/system-sp2-v1/requests.json) | `7ce6611f8a6bfe5003a8363a88d83bb511430ccb4ae84b4f7c3456d168c9ad9c` |
| [system-sp2-v1/comparison.json](../../bench/results/system-sp2-v1/comparison.json) | `68e7f3e0078e87b788f5ca741b121bbc5499feec7cdf407fb8bdaa2f33cae39d` |
| [crj-corpus/summary.json](../../bench/results/crj-corpus/summary.json) | `0a6b3166f0e691b6ba06a88d427ccbc7ca7e1aaae7f5a4809f7dd851789eb7d6` |
| [crj-corpus/extensions/summary.json](../../bench/results/crj-corpus/extensions/summary.json) | `ed28c5d839de0f16b9eb11f3cd8126e6cba7167306fdb05d74b4e10d67d49b71` |
| [wd-directions-01/contrast.json](../../bench/results/wd-directions-01/contrast.json) | `9e3a6034ad834cb31f0f66c493a705c27ad6f179684a180e05f4166af7bf0b55` |
| [wd-saturation-01/replay/order.json](../../bench/results/wd-saturation-01/replay/order.json) | `aa6b8f42f09ea2507d72840e26af44620508102b25d3426e0153e1724695abdd` |
| [wd-linux-crj-01/sweeps.json.gz](../../bench/results/wd-linux-crj-01/sweeps.json.gz) | `78e89bf46a3542b12a06d66fec64399a6609d44eecd14a8bab099044e060307e` |
| [wd-linux-crj-01/secondary/secondary.json](../../bench/results/wd-linux-crj-01/secondary/secondary.json) | `9db6bcb69091fb12cec87be434925ea23862e3c0629f884758a49fc4bb141870` |
| [merge-sip-01/ledger.json](../../bench/results/merge-sip-01/ledger.json) | `b0ec1b27ae65245cb543b15d6f8d7ce1001c8b5c1f7a67814e3507887621b754` |
| [merge-sip-01/repeat-ledger.json](../../bench/results/merge-sip-01/repeat-ledger.json) | `673159c1d9407f5c26be2a921be7b054fd0d797edc054c71be525897adac9e5b` |
