# Live discovery storage under fixed event schedules

Native source `f2f824bd10980184544131a195ef94947328e865`. Every archive passed its independent checks.
Diagnostic timings include verification overhead. CPU and caches were shared.

| Archive | SHA-256 |
| --- | --- |
| units.json.gz | 1eafbf88abe7d65c811585ff407204b3f514f50be2a6873b4991089aaf24cfa6 |
| weighted.json.gz | d763f1ee70a824d36c81543d44616c83fdf18cacd5437b178e86cffa8f6df1bf |
| opening-pilot.json | ddd8430d47c51248e6357ecce172f273c6690c027e3737728bf4222e133743be |
| classes.json.gz | 673823ad655166be8baac8a03551c863ea8371dcaa59142fe482a9b965bba126 |
| degree-128.json.gz | 98fb970a7838fd0fbda5ffe91e2ffe4b74a952c4e787f48fb3129cb2bd1d64a7 |
| degree-64.json.gz | 3cefa4b9865306777d512ef10f98f7b4753e5db50d021797d84479b6538f862d |

## Exact synthetic controls

Recorded 228 complete traces and 12 interrupted prefixes.
Both digests match the independent formulas or small-graph replay, including
all refused prefixes at their recorded cut. The earlier pilot erroneously expected
a declined index at 18,568 bytes. Both pilot answers were correct and the
index was accepted. Both receipts precede the final implementation.

Peak columns are path charges in bytes. C and S are Compact and Saturate.
Marked counts retired arrival records. Read counts records scanned by compaction.
Early counts columns unlinked before exhaustion. These last three use Saturate.

| Directory | Case | n | d | Sweep | Events | C-calls | S-calls | Compact | Reclaim | Stream | Trim | Saturate | Marked | Read | Early |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| control | cycles | 7 | 17 | row | 8034 | 124 | 124 | 53500 | 28412 | 49244 | 24156 | 24396 | 1003 | 2112 | 0 |
| control | cycles | 7 | 17 | column | 8152 | 178 | 177 | 53892 | 28804 | 49636 | 24068 | 24308 | 1020 | 1977 | 1 |
| control | disjoint | 3 | 2 | row | 30 | 3 | 3 | 4516 | 4436 | 4516 | 4460 | 4460 | 6 | 9 | 0 |
| control | disjoint | 3 | 2 | column | 30 | 3 | 3 | 4516 | 4436 | 4516 | 4460 | 4460 | 6 | 9 | 0 |
| control | disjoint | 64 | 8 | row | 2176 | 64 | 64 | 40452 | 29700 | 35748 | 24900 | 25156 | 512 | 992 | 0 |
| control | disjoint | 64 | 8 | column | 2176 | 64 | 64 | 40452 | 29700 | 35748 | 24900 | 25156 | 512 | 992 | 0 |
| control | disjoint | 192 | 31 | row | 24192 | 192 | 192 | 307204 | 92164 | 289764 | 74724 | 75492 | 5952 | 9481 | 0 |
| control | disjoint | 192 | 31 | column | 24192 | 192 | 192 | 307204 | 92164 | 289764 | 74724 | 75492 | 5952 | 9481 | 0 |
| control | saturated | 3 | 0 | row | 18 | 5 | 3 | 4684 | 4684 | 4684 | 4684 | 4472 | 9 | 12 | 3 |
| control | saturated | 3 | 0 | column | 18 | 5 | 5 | 4488 | 4488 | 4488 | 4488 | 4500 | 0 | 0 | 0 |
| control | saturated | 32 | 0 | row | 2048 | 962 | 32 | 42400 | 42400 | 40832 | 40832 | 13952 | 1024 | 1520 | 32 |
| control | saturated | 32 | 0 | column | 2048 | 962 | 962 | 15548 | 15548 | 13852 | 13852 | 13980 | 0 | 0 | 0 |
| control | saturated | 127 | 0 | row | 32258 | 15877 | 127 | 504156 | 504156 | 497212 | 497212 | 45624 | 16129 | 24130 | 127 |
| control | saturated | 127 | 0 | column | 32258 | 15877 | 15877 | 52600 | 52600 | 45144 | 45144 | 45652 | 0 | 0 | 0 |
| limited | cycles | 7 | 17 | row | 8034 | 124 | 124 | 53116 | 27452 | 49244 | 23196 | 23436 | 1003 | 2112 | 0 |
| limited | cycles | 7 | 17 | column | 8152 | 178 | 177 | 53508 | 27844 | 49636 | 23588 | 23828 | 1020 | 1977 | 1 |
| limited | disjoint | 3 | 2 | row | 30 | 3 | 3 | 4484 | 4372 | 4484 | 4396 | 4396 | 6 | 9 | 0 |
| limited | disjoint | 3 | 2 | column | 30 | 3 | 3 | 4484 | 4372 | 4484 | 4396 | 4396 | 6 | 9 | 0 |
| limited | disjoint | 64 | 8 | row | 2176 | 64 | 64 | 39940 | 28708 | 35684 | 24388 | 24644 | 512 | 992 | 0 |
| limited | disjoint | 64 | 8 | column | 2176 | 64 | 64 | 39940 | 28708 | 35684 | 24388 | 24644 | 512 | 992 | 0 |
| limited | disjoint | 192 | 31 | row | 24192 | 192 | 192 | 306180 | 89604 | 289508 | 72932 | 73700 | 5952 | 9481 | 0 |
| limited | disjoint | 192 | 31 | column | 24192 | 192 | 192 | 306180 | 89604 | 289508 | 72932 | 73700 | 5952 | 9481 | 0 |
| limited | saturated | 3 | 0 | row | 18 | 5 | 3 | 4620 | 4620 | 4620 | 4620 | 4440 | 9 | 12 | 3 |
| limited | saturated | 3 | 0 | column | 18 | 5 | 5 | 4456 | 4456 | 4456 | 4456 | 4468 | 0 | 0 | 0 |
| limited | saturated | 32 | 0 | row | 2048 | 962 | 32 | 42144 | 42144 | 40576 | 40576 | 13440 | 1024 | 1520 | 32 |
| limited | saturated | 32 | 0 | column | 2048 | 962 | 962 | 15068 | 15068 | 13340 | 13340 | 13468 | 0 | 0 | 0 |
| limited | saturated | 127 | 0 | row | 32258 | 15877 | 127 | 503132 | 503132 | 496188 | 496188 | 43576 | 16129 | 24130 | 127 |
| limited | saturated | 127 | 0 | column | 32258 | 15877 | 15877 | 50584 | 50584 | 43096 | 43096 | 43604 | 0 | 0 | 0 |
| ordered | cycles | 7 | 17 | row | 8034 | 124 | 124 | 53116 | 27452 | 49244 | 23196 | 23436 | 1003 | 2112 | 0 |
| ordered | cycles | 7 | 17 | column | 8152 | 178 | 177 | 53508 | 27844 | 49636 | 23588 | 23828 | 1020 | 1977 | 1 |
| ordered | disjoint | 3 | 2 | row | 30 | 3 | 3 | 4484 | 4372 | 4484 | 4396 | 4396 | 6 | 9 | 0 |
| ordered | disjoint | 3 | 2 | column | 30 | 3 | 3 | 4484 | 4372 | 4484 | 4396 | 4396 | 6 | 9 | 0 |
| ordered | disjoint | 64 | 8 | row | 2176 | 64 | 64 | 39940 | 28708 | 35684 | 24388 | 24644 | 512 | 992 | 0 |
| ordered | disjoint | 64 | 8 | column | 2176 | 64 | 64 | 39940 | 28708 | 35684 | 24388 | 24644 | 512 | 992 | 0 |
| ordered | disjoint | 192 | 31 | row | 24192 | 192 | 192 | 306180 | 89604 | 289508 | 72932 | 73700 | 5952 | 9481 | 0 |
| ordered | disjoint | 192 | 31 | column | 24192 | 192 | 192 | 306180 | 89604 | 289508 | 72932 | 73700 | 5952 | 9481 | 0 |
| ordered | saturated | 3 | 0 | row | 18 | 5 | 3 | 4620 | 4620 | 4620 | 4620 | 4440 | 9 | 12 | 3 |
| ordered | saturated | 3 | 0 | column | 18 | 5 | 5 | 4456 | 4456 | 4456 | 4456 | 4468 | 0 | 0 | 0 |
| ordered | saturated | 32 | 0 | row | 2048 | 962 | 32 | 42144 | 42144 | 40576 | 40576 | 13440 | 1024 | 1520 | 32 |
| ordered | saturated | 32 | 0 | column | 2048 | 962 | 962 | 15068 | 15068 | 13340 | 13340 | 13468 | 0 | 0 | 0 |
| ordered | saturated | 127 | 0 | row | 32258 | 15877 | 127 | 503132 | 503132 | 496188 | 496188 | 43576 | 16129 | 24130 | 127 |
| ordered | saturated | 127 | 0 | column | 32258 | 15877 | 15877 | 50584 | 50584 | 43096 | 43096 | 43604 | 0 | 0 | 0 |

### Weighted producer and exact cut

Each plan was replayed against the independently checked Compact factors,
explicit decisions, paid event tapes and weighted scalars from five fixtures.
OPT is the sum of per-query private meeting optima. All event sums are equal.

| Plan | Cases | Events | OPT | Early |
| --- | --- | --- | --- | --- |
| contact-compact | 28 | 316 | 204 | 0 |
| contact-reclaim | 28 | 316 | 204 | 0 |
| contact-saturate | 28 | 316 | 204 | 6 |
| contact-stream | 28 | 316 | 204 | 0 |
| contact-trim | 28 | 316 | 204 | 0 |

## Compact YAGO with 299,694 triples

The 92-label diagnostic retained 3,640 typed counts among 3,680 requests.
Matched active labels use the first embedded attempt in each sweep.
Ratios divide Compact's path reservation by the candidate's reservation.
Losses have a ratio below one. Coverage and release counts sum over active labels.

| Sweep | Plan | OK | Attempts | Memory | Timeouts | Matched | Median | Losses | Worst | Marked | Read | Early |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| row | contact-compact | 364 | 368 | 4 | 0 | 81 | 1.0000 | 0 | 1.0000 | 0 | 0 | 0 |
| row | contact-reclaim | 364 | 368 | 4 | 0 | 81 | 1.0000 | 0 | 1.0000 | 62450 | 66991 | 0 |
| row | contact-stream | 364 | 368 | 4 | 0 | 81 | 1.3468 | 0 | 1.0000 | 0 | 0 | 0 |
| row | contact-trim | 364 | 368 | 4 | 0 | 81 | 1.5382 | 0 | 1.0000 | 62450 | 66991 | 0 |
| row | contact-saturate | 364 | 368 | 4 | 0 | 81 | 1.5337 | 9 | 0.9984 | 63022 | 67752 | 1 |
| column | contact-compact | 364 | 368 | 4 | 0 | 81 | 1.0000 | 0 | 1.0000 | 0 | 0 | 0 |
| column | contact-reclaim | 364 | 368 | 4 | 0 | 81 | 1.0000 | 0 | 1.0000 | 62276 | 67712 | 0 |
| column | contact-stream | 364 | 368 | 4 | 0 | 81 | 1.3468 | 0 | 1.0000 | 0 | 0 | 0 |
| column | contact-trim | 364 | 368 | 4 | 0 | 81 | 1.5382 | 0 | 1.0000 | 62276 | 67712 | 0 |
| column | contact-saturate | 364 | 368 | 4 | 0 | 81 | 1.5337 | 9 | 0.9984 | 62848 | 68473 | 1 |

### Eight degree products, both surfaces

RSS is the worker child high-water mark in bytes for all 16 requests
of one plan, sweep, mode and limit, including database loading and
any replacement worker. Charge is the largest logged path reservation.
Rates divide typed counts by wall seconds across all attempts. Times
in ms use only attempts that succeeded on all five plans within the same
limit and sweep, including first calls. This short panel includes startup effects.

| MiB | Mode | Sweep | Plan | OK | Attempts | Memory | Timeouts | RSS | Charge | Matched | Rate | p50 | p95 | p99 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 128 | ids | row | contact-compact | 16 | 16 | 0 | 0 | 318898176 | 99417144 | 16 | 1.305 | 24.316 | 2923.830 | 2923.830 |
| 128 | http | row | contact-compact | 16 | 16 | 0 | 0 | 323371008 | 99417144 | 16 | 1.441 | 20.874 | 2193.060 | 2193.060 |
| 128 | http | column | contact-compact | 16 | 16 | 0 | 0 | 294748160 | 99389556 | 16 | 1.486 | 16.288 | 2053.672 | 2053.672 |
| 128 | ids | column | contact-compact | 16 | 16 | 0 | 0 | 295092224 | 99389556 | 16 | 1.505 | 15.067 | 2052.551 | 2052.551 |
| 128 | ids | row | contact-reclaim | 16 | 16 | 0 | 0 | 108085248 | 63530384 | 16 | 1.852 | 14.580 | 1730.093 | 1730.093 |
| 128 | http | row | contact-reclaim | 16 | 16 | 0 | 0 | 109969408 | 63530384 | 16 | 1.870 | 14.363 | 1676.144 | 1676.144 |
| 128 | http | column | contact-reclaim | 16 | 16 | 0 | 0 | 108724224 | 63530384 | 16 | 1.805 | 15.124 | 1760.189 | 1760.189 |
| 128 | ids | column | contact-reclaim | 16 | 16 | 0 | 0 | 104431616 | 63530384 | 16 | 1.723 | 13.917 | 1777.627 | 1777.627 |
| 128 | ids | row | contact-stream | 16 | 16 | 0 | 0 | 276414464 | 99417144 | 16 | 1.504 | 16.209 | 2249.371 | 2249.371 |
| 128 | http | row | contact-stream | 16 | 16 | 0 | 0 | 276545536 | 99417144 | 16 | 1.540 | 15.365 | 2073.785 | 2073.785 |
| 128 | http | column | contact-stream | 16 | 16 | 0 | 0 | 256262144 | 99389556 | 16 | 1.492 | 14.966 | 2135.743 | 2135.743 |
| 128 | ids | column | contact-stream | 16 | 16 | 0 | 0 | 253067264 | 99389556 | 16 | 1.566 | 14.727 | 1979.887 | 1979.887 |
| 128 | ids | row | contact-trim | 16 | 16 | 0 | 0 | 64356352 | 47816504 | 16 | 1.832 | 13.958 | 1820.071 | 1820.071 |
| 128 | http | row | contact-trim | 16 | 16 | 0 | 0 | 76742656 | 47816504 | 16 | 1.867 | 18.639 | 1729.577 | 1729.577 |
| 128 | http | column | contact-trim | 16 | 16 | 0 | 0 | 73515008 | 49651512 | 16 | 1.928 | 17.033 | 1593.055 | 1593.055 |
| 128 | ids | column | contact-trim | 16 | 16 | 0 | 0 | 60686336 | 49651512 | 16 | 1.841 | 14.203 | 1645.718 | 1645.718 |
| 128 | ids | row | contact-saturate | 16 | 16 | 0 | 0 | 63930368 | 47816504 | 16 | 1.809 | 14.409 | 1760.456 | 1760.456 |
| 128 | http | row | contact-saturate | 16 | 16 | 0 | 0 | 72040448 | 47816504 | 16 | 1.866 | 14.160 | 1724.273 | 1724.273 |
| 128 | http | column | contact-saturate | 16 | 16 | 0 | 0 | 70959104 | 49651512 | 16 | 1.812 | 14.919 | 1701.871 | 1701.871 |
| 128 | ids | column | contact-saturate | 16 | 16 | 0 | 0 | 72335360 | 49651512 | 16 | 1.750 | 14.382 | 1806.023 | 1806.023 |
| 64 | ids | row | contact-compact | 12 | 16 | 4 | 0 | 209747968 | 57238928 | 12 | 1.698 | 17.179 | 925.065 | 925.065 |
| 64 | http | row | contact-compact | 12 | 16 | 4 | 0 | 205946880 | 57238928 | 12 | 1.772 | 27.611 | 861.498 | 861.498 |
| 64 | http | column | contact-compact | 12 | 16 | 4 | 0 | 206176256 | 57238928 | 12 | 1.661 | 22.954 | 1042.405 | 1042.405 |
| 64 | ids | column | contact-compact | 12 | 16 | 4 | 0 | 202604544 | 57238928 | 12 | 1.651 | 22.646 | 905.725 | 905.725 |
| 64 | ids | row | contact-reclaim | 14 | 16 | 2 | 0 | 114180096 | 57238928 | 12 | 1.880 | 14.479 | 708.242 | 708.242 |
| 64 | http | row | contact-reclaim | 14 | 16 | 2 | 0 | 110854144 | 57238928 | 12 | 1.855 | 17.564 | 752.989 | 752.989 |
| 64 | http | column | contact-reclaim | 14 | 16 | 2 | 0 | 110493696 | 57238928 | 12 | 1.618 | 23.612 | 956.177 | 956.177 |
| 64 | ids | column | contact-reclaim | 14 | 16 | 2 | 0 | 114311168 | 57238928 | 12 | 1.078 | 17.652 | 823.338 | 823.338 |
| 64 | ids | row | contact-stream | 12 | 16 | 4 | 0 | 199180288 | 55376952 | 12 | 1.525 | 15.963 | 859.215 | 859.215 |
| 64 | http | row | contact-stream | 12 | 16 | 4 | 0 | 201277440 | 55376952 | 12 | 1.484 | 17.116 | 972.743 | 972.743 |
| 64 | http | column | contact-stream | 12 | 16 | 4 | 0 | 203358208 | 55492724 | 12 | 0.953 | 18.642 | 1789.057 | 1789.057 |
| 64 | ids | column | contact-stream | 12 | 16 | 4 | 0 | 198148096 | 55492724 | 12 | 1.465 | 15.005 | 886.948 | 886.948 |
| 64 | ids | row | contact-trim | 16 | 16 | 0 | 0 | 65404928 | 47816504 | 12 | 1.272 | 15.320 | 875.072 | 875.072 |
| 64 | http | row | contact-trim | 16 | 16 | 0 | 0 | 72007680 | 47816504 | 12 | 1.369 | 18.759 | 729.907 | 729.907 |
| 64 | http | column | contact-trim | 16 | 16 | 0 | 0 | 68993024 | 49651512 | 12 | 1.410 | 12.873 | 672.426 | 672.426 |
| 64 | ids | column | contact-trim | 16 | 16 | 0 | 0 | 59785216 | 49651512 | 12 | 1.712 | 12.342 | 588.625 | 588.625 |
| 64 | ids | row | contact-saturate | 16 | 16 | 0 | 0 | 72237056 | 47816504 | 12 | 1.449 | 11.974 | 596.536 | 596.536 |
| 64 | http | row | contact-saturate | 16 | 16 | 0 | 0 | 68075520 | 47816504 | 12 | 1.672 | 13.884 | 600.531 | 600.531 |
| 64 | http | column | contact-saturate | 16 | 16 | 0 | 0 | 70565888 | 49651512 | 12 | 1.636 | 13.851 | 687.054 | 687.054 |
| 64 | ids | column | contact-saturate | 16 | 16 | 0 | 0 | 66666496 | 49651512 | 12 | 1.487 | 11.592 | 720.885 | 720.885 |

### Outcome and work by product

The four attempts for a product here include two embedded requests
and two HTTP requests. All work counters describe the first embedded
attempt, including partial work when it failed. Pending records await
the next compaction. Slots are cleared during reindexing. Hits and
misses are membership checks for the remaining suffix.

| MiB | Label | Sweep | Plan | OK | Attempts | Memory | Timeouts | First | Charge | Events | Calls | Marked | Pending | Read | Slots | Early | Hits | Misses |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 128 | neighbors-in-in | column | contact-compact | 4 | 4 | 0 | 0 | ok | 2796120 | 55602 | 4967 | — | — | — | — | — | — | — |
| 128 | neighbors-in-in | column | contact-reclaim | 4 | 4 | 0 | 0 | ok | 2796120 | 55602 | 4967 | 8759 | 42 | 19006 | 67584 | — | — | — |
| 128 | neighbors-in-in | column | contact-saturate | 4 | 4 | 0 | 0 | ok | 2202912 | 55602 | 4967 | 8759 | 42 | 19006 | 67584 | 0 | 0 | 4325 |
| 128 | neighbors-in-in | column | contact-stream | 4 | 4 | 0 | 0 | ok | 2471288 | 55602 | 4967 | — | — | — | — | — | — | — |
| 128 | neighbors-in-in | column | contact-trim | 4 | 4 | 0 | 0 | ok | 2202912 | 55602 | 4967 | 8759 | 42 | 19006 | 67584 | — | — | — |
| 128 | neighbors-in-in | row | contact-compact | 4 | 4 | 0 | 0 | ok | 2829692 | 55602 | 4962 | — | — | — | — | — | — | — |
| 128 | neighbors-in-in | row | contact-reclaim | 4 | 4 | 0 | 0 | ok | 2829692 | 55602 | 4962 | 8265 | 69 | 16994 | 32768 | — | — | — |
| 128 | neighbors-in-in | row | contact-saturate | 4 | 4 | 0 | 0 | ok | 2520848 | 55602 | 4962 | 8265 | 69 | 16994 | 32768 | 0 | 0 | 532 |
| 128 | neighbors-in-in | row | contact-stream | 4 | 4 | 0 | 0 | ok | 2489932 | 55602 | 4962 | — | — | — | — | — | — | — |
| 128 | neighbors-in-in | row | contact-trim | 4 | 4 | 0 | 0 | ok | 2489932 | 55602 | 4962 | 8265 | 69 | 16994 | 32768 | — | — | — |
| 128 | neighbors-in-out | column | contact-compact | 4 | 4 | 0 | 0 | ok | 1334768 | 11556 | 642 | — | — | — | — | — | — | — |
| 128 | neighbors-in-out | column | contact-reclaim | 4 | 4 | 0 | 0 | ok | 1334768 | 11556 | 642 | 1869 | 328 | 4069 | 12288 | — | — | — |
| 128 | neighbors-in-out | column | contact-saturate | 4 | 4 | 0 | 0 | ok | 918736 | 11556 | 642 | 1869 | 328 | 4069 | 12288 | 0 | 0 | 0 |
| 128 | neighbors-in-out | column | contact-stream | 4 | 4 | 0 | 0 | ok | 918736 | 11556 | 642 | — | — | — | — | — | — | — |
| 128 | neighbors-in-out | column | contact-trim | 4 | 4 | 0 | 0 | ok | 918736 | 11556 | 642 | 1869 | 328 | 4069 | 12288 | — | — | — |
| 128 | neighbors-in-out | row | contact-compact | 4 | 4 | 0 | 0 | ok | 1334768 | 11556 | 642 | — | — | — | — | — | — | — |
| 128 | neighbors-in-out | row | contact-reclaim | 4 | 4 | 0 | 0 | ok | 1334768 | 11556 | 642 | 1869 | 328 | 4069 | 12288 | — | — | — |
| 128 | neighbors-in-out | row | contact-saturate | 4 | 4 | 0 | 0 | ok | 918736 | 11556 | 642 | 1869 | 328 | 4069 | 12288 | 0 | 0 | 0 |
| 128 | neighbors-in-out | row | contact-stream | 4 | 4 | 0 | 0 | ok | 918736 | 11556 | 642 | — | — | — | — | — | — | — |
| 128 | neighbors-in-out | row | contact-trim | 4 | 4 | 0 | 0 | ok | 918736 | 11556 | 642 | 1869 | 328 | 4069 | 12288 | — | — | — |
| 128 | neighbors-out-in | column | contact-compact | 4 | 4 | 0 | 0 | ok | 1673780 | 66828 | 7179 | — | — | — | — | — | — | — |
| 128 | neighbors-out-in | column | contact-reclaim | 4 | 4 | 0 | 0 | ok | 1673780 | 66828 | 7179 | 14509 | 149 | 21037 | 57344 | — | — | — |
| 128 | neighbors-out-in | column | contact-saturate | 4 | 4 | 0 | 0 | ok | 1062516 | 66828 | 7179 | 14509 | 149 | 21037 | 57344 | 0 | 1 | 5355 |
| 128 | neighbors-out-in | column | contact-stream | 4 | 4 | 0 | 0 | ok | 1314196 | 66828 | 7179 | — | — | — | — | — | — | — |
| 128 | neighbors-out-in | column | contact-trim | 4 | 4 | 0 | 0 | ok | 1062516 | 66828 | 7179 | 14509 | 149 | 21037 | 57344 | — | — | — |
| 128 | neighbors-out-in | row | contact-compact | 4 | 4 | 0 | 0 | ok | 1673780 | 66828 | 7179 | — | — | — | — | — | — | — |
| 128 | neighbors-out-in | row | contact-reclaim | 4 | 4 | 0 | 0 | ok | 1673780 | 66828 | 7179 | 14509 | 149 | 21037 | 57344 | — | — | — |
| 128 | neighbors-out-in | row | contact-saturate | 4 | 4 | 0 | 0 | ok | 1062516 | 66828 | 7179 | 14509 | 149 | 21037 | 57344 | 0 | 1 | 5355 |
| 128 | neighbors-out-in | row | contact-stream | 4 | 4 | 0 | 0 | ok | 1314196 | 66828 | 7179 | — | — | — | — | — | — | — |
| 128 | neighbors-out-in | row | contact-trim | 4 | 4 | 0 | 0 | ok | 1062516 | 66828 | 7179 | 14509 | 149 | 21037 | 57344 | — | — | — |
| 128 | neighbors-out-out | column | contact-compact | 4 | 4 | 0 | 0 | ok | 737404 | 11556 | 855 | — | — | — | — | — | — | — |
| 128 | neighbors-out-out | column | contact-reclaim | 4 | 4 | 0 | 0 | ok | 737404 | 11556 | 855 | 1792 | 762 | 2719 | 4096 | — | — | — |
| 128 | neighbors-out-out | column | contact-saturate | 4 | 4 | 0 | 0 | ok | 646300 | 11556 | 855 | 1792 | 762 | 2719 | 4096 | 0 | 0 | 603 |
| 128 | neighbors-out-out | column | contact-stream | 4 | 4 | 0 | 0 | ok | 639004 | 11556 | 855 | — | — | — | — | — | — | — |
| 128 | neighbors-out-out | column | contact-trim | 4 | 4 | 0 | 0 | ok | 639004 | 11556 | 855 | 1792 | 762 | 2719 | 4096 | — | — | — |
| 128 | neighbors-out-out | row | contact-compact | 4 | 4 | 0 | 0 | ok | 708312 | 11556 | 866 | — | — | — | — | — | — | — |
| 128 | neighbors-out-out | row | contact-reclaim | 4 | 4 | 0 | 0 | ok | 708312 | 11556 | 866 | 1869 | 69 | 3893 | 14336 | — | — | — |
| 128 | neighbors-out-out | row | contact-saturate | 4 | 4 | 0 | 0 | ok | 559384 | 11556 | 866 | 1869 | 69 | 3893 | 14336 | 0 | 0 | 224 |
| 128 | neighbors-out-out | row | contact-stream | 4 | 4 | 0 | 0 | ok | 559384 | 11556 | 866 | — | — | — | — | — | — | — |
| 128 | neighbors-out-out | row | contact-trim | 4 | 4 | 0 | 0 | ok | 559384 | 11556 | 866 | 1869 | 69 | 3893 | 14336 | — | — | — |
| 128 | subClassOf-in-in | column | contact-compact | 4 | 4 | 0 | 0 | ok | 29143780 | 2411736 | 78138 | — | — | — | — | — | — | — |
| 128 | subClassOf-in-in | column | contact-reclaim | 4 | 4 | 0 | 0 | ok | 18523044 | 2411736 | 78138 | 523653 | 31971 | 1270208 | 3932160 | — | — | — |
| 128 | subClassOf-in-in | column | contact-saturate | 4 | 4 | 0 | 0 | ok | 18296652 | 2411736 | 78138 | 523653 | 31971 | 1270208 | 3932160 | 0 | 0 | 37409 |
| 128 | subClassOf-in-in | column | contact-stream | 4 | 4 | 0 | 0 | ok | 29143780 | 2411736 | 78138 | — | — | — | — | — | — | — |
| 128 | subClassOf-in-in | column | contact-trim | 4 | 4 | 0 | 0 | ok | 18133732 | 2411736 | 78138 | 523653 | 31971 | 1270208 | 3932160 | — | — | — |
| 128 | subClassOf-in-in | row | contact-compact | 4 | 4 | 0 | 0 | ok | 41772104 | 2411736 | 81634 | — | — | — | — | — | — | — |
| 128 | subClassOf-in-in | row | contact-reclaim | 4 | 4 | 0 | 0 | ok | 19752008 | 2411736 | 81634 | 463062 | 7712 | 1208946 | 2490368 | — | — | — |
| 128 | subClassOf-in-in | row | contact-saturate | 4 | 4 | 0 | 0 | ok | 19914928 | 2411736 | 81634 | 463062 | 7712 | 1208946 | 2490368 | 0 | 2 | 74837 |
| 128 | subClassOf-in-in | row | contact-stream | 4 | 4 | 0 | 0 | ok | 41772104 | 2411736 | 81634 | — | — | — | — | — | — | — |
| 128 | subClassOf-in-in | row | contact-trim | 4 | 4 | 0 | 0 | ok | 19752008 | 2411736 | 81634 | 463062 | 7712 | 1208946 | 2490368 | — | — | — |
| 128 | subClassOf-in-out | column | contact-compact | 4 | 4 | 0 | 0 | ok | 38038960 | 2411736 | 53478 | — | — | — | — | — | — | — |
| 128 | subClassOf-in-out | column | contact-reclaim | 4 | 4 | 0 | 0 | ok | 38038960 | 2411736 | 53478 | 523653 | 32071 | 839687 | 3932160 | — | — | — |
| 128 | subClassOf-in-out | column | contact-saturate | 4 | 4 | 0 | 0 | ok | 22146164 | 2411736 | 53478 | 523653 | 32071 | 839687 | 3932160 | 0 | 0 | 12749 |
| 128 | subClassOf-in-out | column | contact-stream | 4 | 4 | 0 | 0 | ok | 32075788 | 2411736 | 53478 | — | — | — | — | — | — | — |
| 128 | subClassOf-in-out | column | contact-trim | 4 | 4 | 0 | 0 | ok | 21983244 | 2411736 | 53478 | 523653 | 32071 | 839687 | 3932160 | — | — | — |
| 128 | subClassOf-in-out | row | contact-compact | 4 | 4 | 0 | 0 | ok | 38038960 | 2411736 | 53478 | — | — | — | — | — | — | — |
| 128 | subClassOf-in-out | row | contact-reclaim | 4 | 4 | 0 | 0 | ok | 38038960 | 2411736 | 53478 | 523653 | 32071 | 839687 | 3932160 | — | — | — |
| 128 | subClassOf-in-out | row | contact-saturate | 4 | 4 | 0 | 0 | ok | 22146164 | 2411736 | 53478 | 523653 | 32071 | 839687 | 3932160 | 0 | 0 | 12749 |
| 128 | subClassOf-in-out | row | contact-stream | 4 | 4 | 0 | 0 | ok | 32075788 | 2411736 | 53478 | — | — | — | — | — | — | — |
| 128 | subClassOf-in-out | row | contact-trim | 4 | 4 | 0 | 0 | ok | 21983244 | 2411736 | 53478 | 523653 | 32071 | 839687 | 3932160 | — | — | — |
| 128 | subClassOf-out-in | column | contact-compact | 4 | 4 | 0 | 0 | ok | 76292976 | 7394258 | 294535 | — | — | — | — | — | — | — |
| 128 | subClassOf-out-in | column | contact-reclaim | 4 | 4 | 0 | 0 | ok | 39873968 | 7394258 | 294535 | 1584715 | 22947 | 4154727 | 6684672 | — | — | — |
| 128 | subClassOf-out-in | column | contact-saturate | 4 | 4 | 0 | 0 | ok | 25075672 | 7394258 | 294496 | 1696756 | 0 | 4289715 | 6946816 | 1 | 45 | 253766 |
| 128 | subClassOf-out-in | column | contact-stream | 4 | 4 | 0 | 0 | ok | 76292976 | 7394258 | 294535 | — | — | — | — | — | — | — |
| 128 | subClassOf-out-in | column | contact-trim | 4 | 4 | 0 | 0 | ok | 24912752 | 7394258 | 294535 | 1584715 | 22947 | 4154727 | 6684672 | — | — | — |
| 128 | subClassOf-out-in | row | contact-compact | 4 | 4 | 0 | 0 | ok | 76292976 | 7394258 | 294535 | — | — | — | — | — | — | — |
| 128 | subClassOf-out-in | row | contact-reclaim | 4 | 4 | 0 | 0 | ok | 39873968 | 7394258 | 294535 | 1584715 | 22947 | 4154727 | 6684672 | — | — | — |
| 128 | subClassOf-out-in | row | contact-saturate | 4 | 4 | 0 | 0 | ok | 25075672 | 7394258 | 294496 | 1696756 | 0 | 4289715 | 6946816 | 1 | 45 | 253766 |
| 128 | subClassOf-out-in | row | contact-stream | 4 | 4 | 0 | 0 | ok | 76292976 | 7394258 | 294535 | — | — | — | — | — | — | — |
| 128 | subClassOf-out-in | row | contact-trim | 4 | 4 | 0 | 0 | ok | 24912752 | 7394258 | 294535 | 1584715 | 22947 | 4154727 | 6684672 | — | — | — |
| 128 | subClassOf-out-out | column | contact-compact | 4 | 4 | 0 | 0 | ok | 99389556 | 7103362 | 165024 | — | — | — | — | — | — | — |
| 128 | subClassOf-out-out | column | contact-reclaim | 4 | 4 | 0 | 0 | ok | 63530384 | 7103362 | 165024 | 1542532 | 35049 | 3104276 | 6029312 | — | — | — |
| 128 | subClassOf-out-out | column | contact-saturate | 4 | 4 | 0 | 0 | ok | 49651512 | 7103362 | 165024 | 1542532 | 35049 | 3104276 | 6029312 | 0 | 0 | 43694 |
| 128 | subClassOf-out-out | column | contact-stream | 4 | 4 | 0 | 0 | ok | 99389556 | 7103362 | 165024 | — | — | — | — | — | — | — |
| 128 | subClassOf-out-out | column | contact-trim | 4 | 4 | 0 | 0 | ok | 49651512 | 7103362 | 165024 | 1542532 | 35049 | 3104276 | 6029312 | — | — | — |
| 128 | subClassOf-out-out | row | contact-compact | 4 | 4 | 0 | 0 | ok | 99417144 | 7103362 | 165228 | — | — | — | — | — | — | — |
| 128 | subClassOf-out-out | row | contact-reclaim | 4 | 4 | 0 | 0 | ok | 63530384 | 7103362 | 165228 | 1584715 | 30948 | 2594576 | 11141120 | — | — | — |
| 128 | subClassOf-out-out | row | contact-saturate | 4 | 4 | 0 | 0 | ok | 47816504 | 7103362 | 165228 | 1584715 | 30948 | 2594576 | 11141120 | 0 | 7 | 124499 |
| 128 | subClassOf-out-out | row | contact-stream | 4 | 4 | 0 | 0 | ok | 99417144 | 7103362 | 165228 | — | — | — | — | — | — | — |
| 128 | subClassOf-out-out | row | contact-trim | 4 | 4 | 0 | 0 | ok | 47816504 | 7103362 | 165228 | 1584715 | 30948 | 2594576 | 11141120 | — | — | — |
| 64 | neighbors-in-in | column | contact-compact | 4 | 4 | 0 | 0 | ok | 2796120 | 55602 | 4967 | — | — | — | — | — | — | — |
| 64 | neighbors-in-in | column | contact-reclaim | 4 | 4 | 0 | 0 | ok | 2796120 | 55602 | 4967 | 8759 | 42 | 19006 | 67584 | — | — | — |
| 64 | neighbors-in-in | column | contact-saturate | 4 | 4 | 0 | 0 | ok | 2202912 | 55602 | 4967 | 8759 | 42 | 19006 | 67584 | 0 | 0 | 4325 |
| 64 | neighbors-in-in | column | contact-stream | 4 | 4 | 0 | 0 | ok | 2471288 | 55602 | 4967 | — | — | — | — | — | — | — |
| 64 | neighbors-in-in | column | contact-trim | 4 | 4 | 0 | 0 | ok | 2202912 | 55602 | 4967 | 8759 | 42 | 19006 | 67584 | — | — | — |
| 64 | neighbors-in-in | row | contact-compact | 4 | 4 | 0 | 0 | ok | 2829692 | 55602 | 4962 | — | — | — | — | — | — | — |
| 64 | neighbors-in-in | row | contact-reclaim | 4 | 4 | 0 | 0 | ok | 2829692 | 55602 | 4962 | 8265 | 69 | 16994 | 32768 | — | — | — |
| 64 | neighbors-in-in | row | contact-saturate | 4 | 4 | 0 | 0 | ok | 2520848 | 55602 | 4962 | 8265 | 69 | 16994 | 32768 | 0 | 0 | 532 |
| 64 | neighbors-in-in | row | contact-stream | 4 | 4 | 0 | 0 | ok | 2489932 | 55602 | 4962 | — | — | — | — | — | — | — |
| 64 | neighbors-in-in | row | contact-trim | 4 | 4 | 0 | 0 | ok | 2489932 | 55602 | 4962 | 8265 | 69 | 16994 | 32768 | — | — | — |
| 64 | neighbors-in-out | column | contact-compact | 4 | 4 | 0 | 0 | ok | 1334768 | 11556 | 642 | — | — | — | — | — | — | — |
| 64 | neighbors-in-out | column | contact-reclaim | 4 | 4 | 0 | 0 | ok | 1334768 | 11556 | 642 | 1869 | 328 | 4069 | 12288 | — | — | — |
| 64 | neighbors-in-out | column | contact-saturate | 4 | 4 | 0 | 0 | ok | 918736 | 11556 | 642 | 1869 | 328 | 4069 | 12288 | 0 | 0 | 0 |
| 64 | neighbors-in-out | column | contact-stream | 4 | 4 | 0 | 0 | ok | 918736 | 11556 | 642 | — | — | — | — | — | — | — |
| 64 | neighbors-in-out | column | contact-trim | 4 | 4 | 0 | 0 | ok | 918736 | 11556 | 642 | 1869 | 328 | 4069 | 12288 | — | — | — |
| 64 | neighbors-in-out | row | contact-compact | 4 | 4 | 0 | 0 | ok | 1334768 | 11556 | 642 | — | — | — | — | — | — | — |
| 64 | neighbors-in-out | row | contact-reclaim | 4 | 4 | 0 | 0 | ok | 1334768 | 11556 | 642 | 1869 | 328 | 4069 | 12288 | — | — | — |
| 64 | neighbors-in-out | row | contact-saturate | 4 | 4 | 0 | 0 | ok | 918736 | 11556 | 642 | 1869 | 328 | 4069 | 12288 | 0 | 0 | 0 |
| 64 | neighbors-in-out | row | contact-stream | 4 | 4 | 0 | 0 | ok | 918736 | 11556 | 642 | — | — | — | — | — | — | — |
| 64 | neighbors-in-out | row | contact-trim | 4 | 4 | 0 | 0 | ok | 918736 | 11556 | 642 | 1869 | 328 | 4069 | 12288 | — | — | — |
| 64 | neighbors-out-in | column | contact-compact | 4 | 4 | 0 | 0 | ok | 1673780 | 66828 | 7179 | — | — | — | — | — | — | — |
| 64 | neighbors-out-in | column | contact-reclaim | 4 | 4 | 0 | 0 | ok | 1673780 | 66828 | 7179 | 14509 | 149 | 21037 | 57344 | — | — | — |
| 64 | neighbors-out-in | column | contact-saturate | 4 | 4 | 0 | 0 | ok | 1062516 | 66828 | 7179 | 14509 | 149 | 21037 | 57344 | 0 | 1 | 5355 |
| 64 | neighbors-out-in | column | contact-stream | 4 | 4 | 0 | 0 | ok | 1314196 | 66828 | 7179 | — | — | — | — | — | — | — |
| 64 | neighbors-out-in | column | contact-trim | 4 | 4 | 0 | 0 | ok | 1062516 | 66828 | 7179 | 14509 | 149 | 21037 | 57344 | — | — | — |
| 64 | neighbors-out-in | row | contact-compact | 4 | 4 | 0 | 0 | ok | 1673780 | 66828 | 7179 | — | — | — | — | — | — | — |
| 64 | neighbors-out-in | row | contact-reclaim | 4 | 4 | 0 | 0 | ok | 1673780 | 66828 | 7179 | 14509 | 149 | 21037 | 57344 | — | — | — |
| 64 | neighbors-out-in | row | contact-saturate | 4 | 4 | 0 | 0 | ok | 1062516 | 66828 | 7179 | 14509 | 149 | 21037 | 57344 | 0 | 1 | 5355 |
| 64 | neighbors-out-in | row | contact-stream | 4 | 4 | 0 | 0 | ok | 1314196 | 66828 | 7179 | — | — | — | — | — | — | — |
| 64 | neighbors-out-in | row | contact-trim | 4 | 4 | 0 | 0 | ok | 1062516 | 66828 | 7179 | 14509 | 149 | 21037 | 57344 | — | — | — |
| 64 | neighbors-out-out | column | contact-compact | 4 | 4 | 0 | 0 | ok | 737404 | 11556 | 855 | — | — | — | — | — | — | — |
| 64 | neighbors-out-out | column | contact-reclaim | 4 | 4 | 0 | 0 | ok | 737404 | 11556 | 855 | 1792 | 762 | 2719 | 4096 | — | — | — |
| 64 | neighbors-out-out | column | contact-saturate | 4 | 4 | 0 | 0 | ok | 646300 | 11556 | 855 | 1792 | 762 | 2719 | 4096 | 0 | 0 | 603 |
| 64 | neighbors-out-out | column | contact-stream | 4 | 4 | 0 | 0 | ok | 639004 | 11556 | 855 | — | — | — | — | — | — | — |
| 64 | neighbors-out-out | column | contact-trim | 4 | 4 | 0 | 0 | ok | 639004 | 11556 | 855 | 1792 | 762 | 2719 | 4096 | — | — | — |
| 64 | neighbors-out-out | row | contact-compact | 4 | 4 | 0 | 0 | ok | 708312 | 11556 | 866 | — | — | — | — | — | — | — |
| 64 | neighbors-out-out | row | contact-reclaim | 4 | 4 | 0 | 0 | ok | 708312 | 11556 | 866 | 1869 | 69 | 3893 | 14336 | — | — | — |
| 64 | neighbors-out-out | row | contact-saturate | 4 | 4 | 0 | 0 | ok | 559384 | 11556 | 866 | 1869 | 69 | 3893 | 14336 | 0 | 0 | 224 |
| 64 | neighbors-out-out | row | contact-stream | 4 | 4 | 0 | 0 | ok | 559384 | 11556 | 866 | — | — | — | — | — | — | — |
| 64 | neighbors-out-out | row | contact-trim | 4 | 4 | 0 | 0 | ok | 559384 | 11556 | 866 | 1869 | 69 | 3893 | 14336 | — | — | — |
| 64 | subClassOf-in-in | column | contact-compact | 4 | 4 | 0 | 0 | ok | 29143780 | 2411736 | 78138 | — | — | — | — | — | — | — |
| 64 | subClassOf-in-in | column | contact-reclaim | 4 | 4 | 0 | 0 | ok | 18523044 | 2411736 | 78138 | 523653 | 31971 | 1270208 | 3932160 | — | — | — |
| 64 | subClassOf-in-in | column | contact-saturate | 4 | 4 | 0 | 0 | ok | 18296652 | 2411736 | 78138 | 523653 | 31971 | 1270208 | 3932160 | 0 | 0 | 37409 |
| 64 | subClassOf-in-in | column | contact-stream | 4 | 4 | 0 | 0 | ok | 29143780 | 2411736 | 78138 | — | — | — | — | — | — | — |
| 64 | subClassOf-in-in | column | contact-trim | 4 | 4 | 0 | 0 | ok | 18133732 | 2411736 | 78138 | 523653 | 31971 | 1270208 | 3932160 | — | — | — |
| 64 | subClassOf-in-in | row | contact-compact | 4 | 4 | 0 | 0 | ok | 41772104 | 2411736 | 81634 | — | — | — | — | — | — | — |
| 64 | subClassOf-in-in | row | contact-reclaim | 4 | 4 | 0 | 0 | ok | 19752008 | 2411736 | 81634 | 463062 | 7712 | 1208946 | 2490368 | — | — | — |
| 64 | subClassOf-in-in | row | contact-saturate | 4 | 4 | 0 | 0 | ok | 19914928 | 2411736 | 81634 | 463062 | 7712 | 1208946 | 2490368 | 0 | 2 | 74837 |
| 64 | subClassOf-in-in | row | contact-stream | 4 | 4 | 0 | 0 | ok | 41772104 | 2411736 | 81634 | — | — | — | — | — | — | — |
| 64 | subClassOf-in-in | row | contact-trim | 4 | 4 | 0 | 0 | ok | 19752008 | 2411736 | 81634 | 463062 | 7712 | 1208946 | 2490368 | — | — | — |
| 64 | subClassOf-in-out | column | contact-compact | 4 | 4 | 0 | 0 | ok | 38038960 | 2411736 | 53478 | — | — | — | — | — | — | — |
| 64 | subClassOf-in-out | column | contact-reclaim | 4 | 4 | 0 | 0 | ok | 38038960 | 2411736 | 53478 | 523653 | 32071 | 839687 | 3932160 | — | — | — |
| 64 | subClassOf-in-out | column | contact-saturate | 4 | 4 | 0 | 0 | ok | 22146164 | 2411736 | 53478 | 523653 | 32071 | 839687 | 3932160 | 0 | 0 | 12749 |
| 64 | subClassOf-in-out | column | contact-stream | 4 | 4 | 0 | 0 | ok | 32075788 | 2411736 | 53478 | — | — | — | — | — | — | — |
| 64 | subClassOf-in-out | column | contact-trim | 4 | 4 | 0 | 0 | ok | 21983244 | 2411736 | 53478 | 523653 | 32071 | 839687 | 3932160 | — | — | — |
| 64 | subClassOf-in-out | row | contact-compact | 4 | 4 | 0 | 0 | ok | 38038960 | 2411736 | 53478 | — | — | — | — | — | — | — |
| 64 | subClassOf-in-out | row | contact-reclaim | 4 | 4 | 0 | 0 | ok | 38038960 | 2411736 | 53478 | 523653 | 32071 | 839687 | 3932160 | — | — | — |
| 64 | subClassOf-in-out | row | contact-saturate | 4 | 4 | 0 | 0 | ok | 22146164 | 2411736 | 53478 | 523653 | 32071 | 839687 | 3932160 | 0 | 0 | 12749 |
| 64 | subClassOf-in-out | row | contact-stream | 4 | 4 | 0 | 0 | ok | 32075788 | 2411736 | 53478 | — | — | — | — | — | — | — |
| 64 | subClassOf-in-out | row | contact-trim | 4 | 4 | 0 | 0 | ok | 21983244 | 2411736 | 53478 | 523653 | 32071 | 839687 | 3932160 | — | — | — |
| 64 | subClassOf-out-in | column | contact-compact | 0 | 4 | 4 | 0 | memory_limit | 46932848 | 4519425 | 165934 | — | — | — | — | — | — | — |
| 64 | subClassOf-out-in | column | contact-reclaim | 4 | 4 | 0 | 0 | ok | 39873968 | 7394258 | 294535 | 1584715 | 22947 | 4154727 | 6684672 | — | — | — |
| 64 | subClassOf-out-in | column | contact-saturate | 4 | 4 | 0 | 0 | ok | 25075672 | 7394258 | 294496 | 1696756 | 0 | 4289715 | 6946816 | 1 | 45 | 253766 |
| 64 | subClassOf-out-in | column | contact-stream | 0 | 4 | 4 | 0 | memory_limit | 46932848 | 4519425 | 165934 | — | — | — | — | — | — | — |
| 64 | subClassOf-out-in | column | contact-trim | 4 | 4 | 0 | 0 | ok | 24912752 | 7394258 | 294535 | 1584715 | 22947 | 4154727 | 6684672 | — | — | — |
| 64 | subClassOf-out-in | row | contact-compact | 0 | 4 | 4 | 0 | memory_limit | 46932848 | 4519425 | 165934 | — | — | — | — | — | — | — |
| 64 | subClassOf-out-in | row | contact-reclaim | 4 | 4 | 0 | 0 | ok | 39873968 | 7394258 | 294535 | 1584715 | 22947 | 4154727 | 6684672 | — | — | — |
| 64 | subClassOf-out-in | row | contact-saturate | 4 | 4 | 0 | 0 | ok | 25075672 | 7394258 | 294496 | 1696756 | 0 | 4289715 | 6946816 | 1 | 45 | 253766 |
| 64 | subClassOf-out-in | row | contact-stream | 0 | 4 | 4 | 0 | memory_limit | 46932848 | 4519425 | 165934 | — | — | — | — | — | — | — |
| 64 | subClassOf-out-in | row | contact-trim | 4 | 4 | 0 | 0 | ok | 24912752 | 7394258 | 294535 | 1584715 | 22947 | 4154727 | 6684672 | — | — | — |
| 64 | subClassOf-out-out | column | contact-compact | 0 | 4 | 4 | 0 | memory_limit | 57238928 | 262144 | 0 | — | — | — | — | — | — | — |
| 64 | subClassOf-out-out | column | contact-reclaim | 0 | 4 | 4 | 0 | memory_limit | 57238928 | 262144 | 0 | 0 | 0 | 0 | 0 | — | — | — |
| 64 | subClassOf-out-out | column | contact-saturate | 4 | 4 | 0 | 0 | ok | 49651512 | 7103362 | 165024 | 1542532 | 35049 | 3104276 | 6029312 | 0 | 0 | 43694 |
| 64 | subClassOf-out-out | column | contact-stream | 0 | 4 | 4 | 0 | memory_limit | 55492724 | 2152141 | 41621 | — | — | — | — | — | — | — |
| 64 | subClassOf-out-out | column | contact-trim | 4 | 4 | 0 | 0 | ok | 49651512 | 7103362 | 165024 | 1542532 | 35049 | 3104276 | 6029312 | — | — | — |
| 64 | subClassOf-out-out | row | contact-compact | 0 | 4 | 4 | 0 | memory_limit | 57238928 | 262144 | 0 | — | — | — | — | — | — | — |
| 64 | subClassOf-out-out | row | contact-reclaim | 0 | 4 | 4 | 0 | memory_limit | 57238928 | 262144 | 0 | 0 | 0 | 0 | 0 | — | — | — |
| 64 | subClassOf-out-out | row | contact-saturate | 4 | 4 | 0 | 0 | ok | 47816504 | 7103362 | 165228 | 1584715 | 30948 | 2594576 | 11141120 | 0 | 7 | 124499 |
| 64 | subClassOf-out-out | row | contact-stream | 0 | 4 | 4 | 0 | memory_limit | 55376952 | 2423981 | 48413 | — | — | — | — | — | — | — |
| 64 | subClassOf-out-out | row | contact-trim | 4 | 4 | 0 | 0 | ok | 47816504 | 7103362 | 165228 | 1584715 | 30948 | 2594576 | 11141120 | — | — | — |
