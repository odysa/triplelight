# POS successor walks with durable updates

The complete study covers 30 builds, 120 diagnostic checks and 1,440 timing processes. Each timing process performs one first walk and 20 repeated walks over the same synthetic fixture. All assignments passed the acquisition checks.

A is the original reader, B uses stack storage, C also bounds search by the next insertion and D also skips counts for groups without deletions. A smaller ratio favors the numerator. All values below come from the released rows.

## Primary comparison

The registered warm D/A screen **passed**. It requires a central ratio below 0.5 and 12 faster blocks at upper-1024, plus a central ratio at most 1.05 in the other 29 cells, including sparse-1024. This rule covers warm walks only. It provides no statistical noninferiority guarantee or deployment recommendation.

| Fixture | Endpoint | A median | D median | D/A | Sign interval | Lower / tie / higher |
|---|---|---:|---:|---:|---:|---:|
| upper-1024 | first_ns | 252,465,667 | 468,208 | 0.0018643 | 0.0018341–0.00191237 | 12 / 0 / 0 |
| upper-1024 | warm_ns | 249,712,864.75 | 448,750 | 0.00179886 | 0.00174951–0.00181861 | 12 / 0 / 0 |
| upper-1024 | open_ns | 5,415,458 | 5,316,604.5 | 0.999539 | 0.951126–1.03495 | 7 / 0 / 5 |
| upper-1024 | rss_B | 6,152,192 | 6,029,312 | 0.982648 | 0.960733–0.989247 | 12 / 0 / 0 |
| upper-1024 | wall_ns | 5,265,185,104 | 23,079,104.5 | 0.00435672 | 0.00422348–0.00456444 | 12 / 0 / 0 |
| sparse-1024 | first_ns | 376,833 | 238,625 | 0.635199 | 0.611322–0.661596 | 12 / 0 / 0 |
| sparse-1024 | warm_ns | 351,635.5 | 216,781.25 | 0.621127 | 0.613363–0.630925 | 12 / 0 / 0 |
| sparse-1024 | open_ns | 765,708.5 | 771,625.5 | 0.999577 | 0.955667–1.12665 | 6 / 0 / 6 |
| sparse-1024 | rss_B | 4,653,056 | 4,562,944 | 0.982363 | 0.965157–0.989399 | 12 / 0 / 0 |
| sparse-1024 | wall_ns | 15,987,187.5 | 13,659,459 | 0.845405 | 0.800241–0.895574 | 12 / 0 / 0 |

Durations are in ns and peak process RSS in bytes. The absolute columns are separate medians of process endpoints. The paired estimate is the geometric midpoint of ranks 6 and 7 among twelve within-block ratios. The sign interval uses ranks 2 and 11. Open includes replay. The first walk follows replay, dictionary preparation and file preloading. Storage residency was unverified.

## All 30 fixture and size combinations

The two A columns give absolute walk durations. The next four columns after A warm show the individual changes and the complete change. The last column counts higher D than A times among 12 pairs, first and warm.

| Fixture | A first ns | D/A first | A warm ns | B/A warm | C/B warm | D/C warm | D/A warm | D/A open | D/A RSS | D/A wall | Slower first / warm |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| upper-64 | 927,083.5 | 0.0313498 | 841,593.75 | 0.871672 | 0.027734 | 0.964579 | 0.0233352 | 1.00964 | 0.972665 | 0.249548 | 0 / 0 |
| upper-128 | 3,778,229 | 0.0141905 | 3,457,375.25 | 0.815406 | 0.015125 | 1.0237 | 0.0126609 | 1.02318 | 0.976502 | 0.0894103 | 0 / 0 |
| upper-256 | 14,399,646 | 0.00714393 | 14,141,177.25 | 0.831557 | 0.00784625 | 1.02328 | 0.00669086 | 0.978507 | 0.972603 | 0.0292149 | 0 / 0 |
| upper-257 | 14,988,770.5 | 0.00742828 | 14,646,833.5 | 0.83458 | 0.00815464 | 1.02258 | 0.00696666 | 1.00935 | 0.972868 | 0.0292256 | 0 / 0 |
| upper-512 | 62,999,292 | 0.00345458 | 62,419,531 | 0.787419 | 0.00407092 | 1.02279 | 0.00328432 | 1.00213 | 0.98464 | 0.0106347 | 0 / 0 |
| upper-1024 | 252,465,667 | 0.0018643 | 249,712,864.75 | 0.839959 | 0.0020937 | 1.03079 | 0.00179886 | 0.999539 | 0.982648 | 0.00435672 | 0 / 0 |
| lower-64 | 32,104 | 0.892978 | 22,854.5 | 0.882259 | 1.00776 | 0.961583 | 0.854631 | 1.0017 | 0.986175 | 0.985111 | 0 / 0 |
| lower-128 | 60,917 | 0.892595 | 50,802 | 0.847355 | 1.00859 | 1.0247 | 0.866844 | 0.988891 | 0.984884 | 0.966566 | 0 / 0 |
| lower-256 | 116,166.5 | 0.886813 | 105,750.25 | 0.862535 | 1.00308 | 1.02475 | 0.888844 | 1.01363 | 0.984221 | 0.973451 | 0 / 0 |
| lower-257 | 125,999.5 | 0.904814 | 112,281.25 | 0.871097 | 1.00411 | 1.02374 | 0.897793 | 1.00908 | 0.980582 | 0.963206 | 0 / 0 |
| lower-512 | 249,708.5 | 0.877912 | 233,687.25 | 0.852774 | 1.00132 | 1.02644 | 0.875789 | 1.00768 | 0.991396 | 0.946167 | 0 / 0 |
| lower-1024 | 519,021 | 0.911963 | 484,333.5 | 0.891745 | 1.01371 | 1.0281 | 0.926742 | 1.01002 | 0.982623 | 0.981528 | 0 / 0 |
| zip-128 | 1,967,500 | 0.0270232 | 1,762,021 | 0.816506 | 0.0293403 | 1.02113 | 0.0244628 | 1.01928 | 0.978541 | 0.157464 | 0 / 0 |
| zip-257 | 7,704,771 | 0.01427 | 7,346,385.5 | 0.835728 | 0.0158382 | 1.01732 | 0.0133332 | 0.98937 | 0.978725 | 0.0562226 | 0 / 0 |
| zip-1024 | 124,355,625 | 0.00371225 | 124,455,343.75 | 0.827519 | 0.00414883 | 1.025 | 0.00353677 | 1.00454 | 0.986577 | 0.0087382 | 0 / 0 |
| tie-128 | 1,902,979.5 | 0.0155947 | 1,713,895.5 | 0.821648 | 0.0147212 | 1.0005 | 0.0120797 | 0.994571 | 0.978587 | 0.145934 | 0 / 0 |
| tie-257 | 7,557,167 | 0.00817345 | 7,356,468.75 | 0.830563 | 0.00861562 | 1.00161 | 0.00708954 | 0.983096 | 0.974909 | 0.0514498 | 0 / 0 |
| tie-1024 | 124,010,395.5 | 0.00203872 | 123,835,510.5 | 0.832001 | 0.002259 | 1.00454 | 0.00188426 | 1.00577 | 0.987855 | 0.00710917 | 0 / 0 |
| pristine-128 | 16,125 | 0.995964 | 1,510.25 | 0.985501 | 0.972 | 1.06513 | 1.0281 | 1.00684 | 0.975124 | 1.04621 | 6 / 7 |
| pristine-257 | 19,812.5 | 0.997487 | 2,875 | 1.02538 | 0.982157 | 1.05056 | 1.0328 | 0.952502 | 0.97619 | 1.01858 | 6 / 9 |
| pristine-1024 | 35,979.5 | 0.985698 | 11,781.25 | 0.987744 | 1.00445 | 1.01074 | 0.997373 | 0.957552 | 0.990427 | 1.00332 | 5 / 6 |
| unrelated-128 | 20,354 | 1.13771 | 14,833 | 0.997235 | 1.00002 | 0.994512 | 0.991699 | 0.986448 | 0.987124 | 0.98095 | 12 / 4 |
| unrelated-257 | 46,687.5 | 1.06686 | 36,958.25 | 1.00002 | 1.00086 | 1.00196 | 1.00844 | 1.0334 | 0.988304 | 1.02699 | 10 / 10 |
| unrelated-1024 | 186,541.5 | 1.01338 | 170,385.75 | 0.999815 | 1.00306 | 0.992743 | 0.995842 | 1.01329 | 0.991935 | 1.00605 | 10 / 3 |
| sparse-128 | 42,896 | 0.577264 | 34,125 | 0.760952 | 0.901601 | 0.731383 | 0.497468 | 0.950675 | 0.978737 | 0.90124 | 0 / 0 |
| sparse-257 | 84,916.5 | 0.578505 | 73,500 | 0.780014 | 0.913299 | 0.758476 | 0.536125 | 0.982285 | 0.973154 | 0.909031 | 1 / 0 |
| sparse-1024 | 376,833 | 0.635199 | 351,635.5 | 0.818289 | 0.924879 | 0.814399 | 0.621127 | 0.999577 | 0.982363 | 0.845405 | 0 / 0 |
| skew-128 | 48,333 | 0.609802 | 33,521.25 | 0.759761 | 0.924959 | 0.726271 | 0.50966 | 0.990137 | 0.981308 | 0.94481 | 0 / 0 |
| skew-257 | 109,562.5 | 0.662506 | 82,635.5 | 0.763755 | 0.936377 | 0.791682 | 0.565275 | 0.983678 | 0.976253 | 0.900591 | 0 / 0 |
| skew-1024 | 411,583 | 0.683572 | 349,562.5 | 0.828564 | 0.936296 | 0.80357 | 0.624902 | 0.989317 | 0.982538 | 0.842074 | 0 / 0 |

## Losses and control sensitivity

Each contrast has 360 process pairs per endpoint. Each fixture size supplies 12 of those pairs. The table includes positive, tied and adverse effects. The largest ratio is taken across the 30 paired central estimates.

| Contrast | Endpoint | Lower | Tied | Higher | Higher medians / 30 | Largest ratio | Fixture |
|---|---|---:|---:|---:|---:|---:|---|
| B/A | first_ns | 317 | 0 | 43 | 3 | 1.01886 | unrelated-128 |
| B/A | warm_ns | 324 | 5 | 31 | 2 | 1.02538 | pristine-257 |
| B/A | open_ns | 191 | 0 | 169 | 11 | 1.02468 | sparse-128 |
| B/A | rss_B | 235 | 64 | 61 | 2 | 1.00237 | pristine-257 |
| B/A | wall_ns | 281 | 0 | 79 | 5 | 1.03516 | pristine-257 |
| C/B | first_ns | 259 | 0 | 101 | 11 | 1.0882 | unrelated-128 |
| C/B | warm_ns | 263 | 5 | 92 | 10 | 1.01371 | lower-1024 |
| C/B | open_ns | 185 | 0 | 175 | 14 | 1.03108 | sparse-257 |
| C/B | rss_B | 309 | 19 | 32 | 1 | 1.00217 | upper-128 |
| C/B | wall_ns | 263 | 0 | 97 | 8 | 1.04051 | lower-256 |
| D/C | first_ns | 170 | 0 | 190 | 16 | 1.05726 | upper-128 |
| D/C | warm_ns | 164 | 0 | 196 | 20 | 1.06513 | pristine-128 |
| D/C | open_ns | 166 | 0 | 194 | 20 | 1.03789 | pristine-128 |
| D/C | rss_B | 195 | 61 | 104 | 8 | 1.01028 | pristine-128 |
| D/C | wall_ns | 205 | 0 | 155 | 10 | 1.04985 | upper-512 |
| C/A | first_ns | 307 | 0 | 53 | 5 | 1.09641 | unrelated-128 |
| C/A | warm_ns | 322 | 8 | 30 | 2 | 1.00318 | unrelated-1024 |
| C/A | open_ns | 204 | 0 | 156 | 12 | 1.03334 | lower-512 |
| C/A | rss_B | 342 | 7 | 11 | 0 | 0.997308 | unrelated-1024 |
| C/A | wall_ns | 285 | 0 | 75 | 7 | 1.02435 | pristine-128 |
| D/B | first_ns | 244 | 0 | 116 | 11 | 1.08672 | lower-64 |
| D/B | warm_ns | 260 | 1 | 99 | 9 | 1.0413 | lower-1024 |
| D/B | open_ns | 184 | 0 | 176 | 14 | 1.02481 | skew-128 |
| D/B | rss_B | 332 | 17 | 11 | 0 | 0.995643 | upper-128 |
| D/B | wall_ns | 283 | 0 | 77 | 5 | 1.0227 | lower-512 |
| D/A | first_ns | 310 | 0 | 50 | 3 | 1.13771 | unrelated-128 |
| D/A | warm_ns | 320 | 1 | 39 | 3 | 1.0328 | pristine-257 |
| D/A | open_ns | 182 | 0 | 178 | 15 | 1.0334 | unrelated-257 |
| D/A | rss_B | 350 | 5 | 5 | 0 | 0.991935 | unrelated-1024 |
| D/A | wall_ns | 289 | 0 | 71 | 5 | 1.04621 | pristine-128 |

Among the 29 cells subject to the 1.05 limit, the following warm D/A diagnostics crossed that limit. These are descriptive sensitivity checks outside the decision rule.

* After one block was omitted — none.
* Within either relative order — pristine-257.
* Within a four-block cycle — pristine-257.
* At the upper sign interval endpoint — pristine-128, pristine-257, unrelated-257.

Both primaries and every flagged warm fixture are detailed below. The order columns use six pairs each. The omission range covers all 12 single-block deletions. Each cycle uses four consecutive blocks.

| Fixture | D before A | A before D | Omission range | Cycles 1 / 2 / 3 | Sign interval |
|---|---:|---:|---:|---:|---:|
| upper-1024 | 0.00180577 | 0.00178591 | 0.00179664–0.00180108 | 0.00180613 / 0.00176482 / 0.00180726 | 0.00174951–0.00181861 |
| pristine-128 | 0.984194 | 1.0281 | 1.01414–1.04224 | 1.03453 / 0.983857 / 0.890638 | 0.761085–1.40267 |
| pristine-257 | 1.0328 | 1.20575 | 1.02901–1.03661 | 1.20583 / 1.22575 / 1.01365 | 0.999831–1.44939 |
| unrelated-257 | 1.01735 | 1.00366 | 1.00508–1.0118 | 1.00086 / 1.02459 / 1.00701 | 0.999451–1.06734 |
| sparse-1024 | 0.621127 | 0.621607 | 0.620632–0.621623 | 0.624817 / 0.618049 / 0.621607 | 0.613363–0.630925 |

## Which fixtures saved base operations?

This retrospective split uses only the diagnostic walk to group fixtures. Fewer means a reduction in seeks or counts with neither increasing. Same means both totals matched. Lower / tie / higher counts are within-block comparisons of walk duration. The final column counts cells with a warm central ratio above one.

| Contrast | Base calls | Cells | Pairs | First lower / tie / higher | Warm lower / tie / higher | Higher warm medians |
|---|---|---:|---:|---:|---:|---:|
| B/A | same | 30 | 360 | 317 / 0 / 43 | 324 / 5 / 31 | 2 |
| C/B | fewer | 18 | 216 | 212 / 0 / 4 | 216 / 0 / 0 | 0 |
| C/B | same | 12 | 144 | 47 / 0 / 97 | 47 / 5 / 92 | 10 |
| D/C | fewer | 6 | 72 | 70 / 0 / 2 | 72 / 0 / 0 | 0 |
| D/C | same | 24 | 288 | 100 / 0 / 188 | 92 / 0 / 196 | 20 |
| D/A | fewer | 18 | 216 | 215 / 0 / 1 | 216 / 0 / 0 | 0 |
| D/A | same | 12 | 144 | 95 / 0 / 49 | 104 / 1 / 39 | 3 |

Only sparse and skew fixtures reduce the count total from C to D. Equal totals do not imply equal execution costs. Fixture construction, allocation and code layout can covary with the groups. The split is descriptive and was outside the decision rule.

## Mechanism checks at 1,024 visible ranks

Each diagnostic walk includes 1,025 requests. Each entry in the final three columns gives base seeks / base counts for that walk. A and B coincide. Counts describe logical work. Physical device reads are outside this measurement.

| Fixture | Base rows | Update records | A and B | C | D |
|---|---:|---:|---:|---:|---:|
| upper | 6,402 | 2,048 | 1,050,625 / 1,049,600 | 2,049 / 1,024 | 2,049 / 1,024 |
| lower | 6,402 | 2,048 | 2,049 / 1,024 | 2,049 / 1,024 | 2,049 / 1,024 |
| zip | 6,402 | 2,048 | 526,849 / 525,824 | 2,049 / 1,024 | 2,049 / 1,024 |
| tie | 6,402 | 2,048 | 525,825 / 524,800 | 1,025 / 0 | 1,025 / 0 |
| pristine | 6,402 | 0 | 1,025 / 0 | 1,025 / 0 | 1,025 / 0 |
| unrelated | 6,402 | 2,048 | 1,025 / 0 | 1,025 / 0 | 1,025 / 0 |
| sparse | 6,402 | 128 | 1,121 / 1,120 | 1,057 / 992 | 1,057 / 32 |
| skew | 10,738 | 128 | 1,089 / 1,088 | 1,057 / 992 | 1,057 / 32 |

A single study of constructed operator inputs cannot estimate prevalence, ingestion performance, concurrent service throughput or SPARQL latency. Changes in paths that bypass the modified code deserve scrutiny. See the README for the measurement boundary and replay limitations.
