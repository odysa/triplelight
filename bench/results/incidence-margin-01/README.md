# Whole-list prices and observed execution

Each of 8,604 predicate frames contributes one bag count for a three-edge alternating path. The 1,253,567,798 distinct edges yield a total of **1,992,292,179,814,548** across predicates. Mixed reads 445,625,548 original list entries (35.5486% of a full orientation). The additional savings from two-sided cuts total **0 entries** relative to local. The number of strictly improved frames is 0.

## Where the logical savings come from

| Added choice | Entries left | Entries saved at this step | Frames strictly better |
| --- | ---: | ---: | ---: |
| Scan one full orientation | 1,253,567,798 | — | — |
| Omit one degree class in the cheaper orientation | 445,625,670 | 807,942,128 | 8,604 |
| Partition at tight cuts, keep one orientation per frame (uniform) | 445,625,548 | 122 | 7 |
| Choose orientation per interval (local) | 445,625,548 | 0 | 0 |
| Allow a one-defect corner (mixed) | 445,625,548 | 0 | 0 |

The margins fix 524 edge occurrences via tight cuts. Mixed encounters 0 such entries inside paid lists, counting each direction separately. The count of high rectangles missing one edge is 0 of 0. The count of low rectangles containing one edge is 0 of 0. Mixed has zero list price in 4,987 frames. Setup and marginal decoding still apply.

## Observations in process order

The same compressed reader and setup run in all arms. Requested bytes include entire sparse-reader refills. They exclude headers and degree streams. Implicit inverse slots add entries without payload. The whole-frame single-class price above is analytical.

| Arm | Forward entries | Inverse slots | Implicit | Touched word bytes | Requested bytes | Peak lookup and cursors B |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| full-row | 1,253,567,798 | 0 | 0 | 3,126,846,904 | 3,126,846,904 | 70,419,162 |
| uniform | 193,190,177 | 252,435,371 | 0 | 1,537,737,712 | 2,304,839,392 | 70,419,162 |
| mixed | 193,190,177 | 252,435,371 | 0 | 1,537,737,712 | 2,304,839,392 | 70,419,162 |
| local | 193,190,177 | 252,435,371 | 0 | 1,537,737,712 | 2,304,839,392 | 70,419,162 |
| full-col | 0 | 1,253,567,798 | 555 | 3,264,087,648 | 3,264,087,648 | 70,419,162 |

| Round | Arm | Frame phases s | Worker wall s | CPU s | Peak RSS B |
| ---: | --- | ---: | ---: | ---: | ---: |
| 0 | full-row | 43.017669833 | 43.125080459 | 36.335466 | 114,229,248 |
| 0 | uniform | 40.194002150 | 40.410875625 | 34.337286 | 109,641,728 |
| 0 | mixed | 38.838889257 | 38.929699542 | 34.252152 | 109,264,896 |
| 0 | local | 40.746070376 | 40.853924958 | 34.540809 | 106,856,448 |
| 0 | full-col | 43.944474845 | 44.050591250 | 38.592895 | 110,739,456 |
| 1 | full-col | 44.755996477 | 44.838982416 | 38.286210 | 110,198,784 |
| 1 | local | 47.046914323 | 47.151451625 | 35.645001 | 105,349,120 |
| 1 | mixed | 36.758121473 | 36.880971500 | 34.055199 | 103,661,568 |
| 1 | uniform | 36.752904872 | 36.849137042 | 34.062424 | 105,250,816 |
| 1 | full-row | 37.229344984 | 37.318572542 | 35.115026 | 114,163,712 |

## Mixed minus each comparator

Positive deltas mean higher cost. The last two columns count frames where mixed reads fewer entries but requests more bytes or spends longer inside the five measured phases. Ties remain in the counts.

| Round | Comparator | Δ entries | Δ requested B | Δ phase s | Δ wall s | Δ CPU s | Phase lower / equal / higher | More B despite fewer entries | Longer despite fewer entries |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | full-row | -807,942,250 | -822,007,512 | -4.178780576 | -4.195380917 | -2.083314 | 7,911 / 13 / 680 | 158 | 680 |
| 0 | uniform | +0 | +0 | -1.355112893 | -1.481176083 | -0.085134 | 3,938 / 75 / 4,591 | 0 | 0 |
| 0 | local | +0 | +0 | -1.907181119 | -1.924225416 | -0.288657 | 5,313 / 53 / 3,238 | 0 | 0 |
| 0 | full-col | -807,942,250 | -959,248,256 | -5.105585588 | -5.120891708 | -4.340743 | 7,714 / 13 / 877 | 42 | 877 |
| 1 | full-row | -807,942,250 | -822,007,512 | -0.471223511 | -0.437601042 | -1.059827 | 7,783 / 8 / 813 | 158 | 813 |
| 1 | uniform | +0 | +0 | +0.005216601 | +0.031834458 | -0.007225 | 3,865 / 62 / 4,677 | 0 | 0 |
| 1 | local | +0 | +0 | -10.288792850 | -10.270480125 | -1.589802 | 4,369 / 46 / 4,189 | 0 | 0 |
| 1 | full-col | -807,942,250 | -959,248,256 | -7.997875004 | -7.958010916 | -4.231011 | 7,398 / 14 / 1,192 | 42 | 1,192 |

The next table compares the sign of each frame’s phase difference across the two orders. A tie in either order puts the frame in the final column.

| Comparator | Lower twice | Higher twice | Lower then higher | Higher then lower | Any tie |
| --- | ---: | ---: | ---: | ---: | ---: |
| full-row | 7,253 | 160 | 650 | 520 | 21 |
| uniform | 1,621 | 2,338 | 2,298 | 2,211 | 136 |
| local | 2,631 | 1,509 | 2,657 | 1,708 | 99 |
| full-col | 6,774 | 262 | 927 | 614 | 27 |

The separate histogram worker took 10.453990166 s wall and 10.083850 s CPU, with 4,243,456 B peak RSS. The planning tape contains no planner clock. Admission and rehash costs are recorded separately. These process observations omit external planning and cannot establish a full pipeline speedup. The two orders share one machine, one graph and uncontrolled cache state. Mixed runs in the middle of both orders. Tiny frame intervals can be noise dominated.

## Audit trail

Independent bounds from degrees alone coincide for 4,987 of 8,604 frames (65,448,659,424,718 of the total answer). All observations reproduce the enrolled per-frame answers. The other answers still depend on the external reference or graph. The number of supplied failed-stage commitments is 0. Unreported attempts cannot be ruled out.

Read the [replay and measurement notes](METHODS.md) and [original source packet](../incidence-margin-source-01/README.md). Download [predicate costs](frames.tsv.gz), [worker totals](runs.tsv.gz), [all paired observations](pairs.tsv.gz), [strict losses](losses.tsv.gz) or the [exact integer summary](summary.json).
