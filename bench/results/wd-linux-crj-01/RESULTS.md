# Six full WDBench sweeps

Generated with `python3 -IBS tables.py`. M is earlier stock, N is trial stock and S enables saturated CRJ on the same trial binary. Each arm ran once per API in fixed order. A positive saving favors the arm on the right.

## Response and service times

Native percentiles and sums cover the common verified answers. Wall percentiles cover all 2,658 attempts. All percentiles use nearest rank and milliseconds. Sums and driver intervals use seconds. Throughput counts verified answers per driver second.

| API | Arm | Verified | p50 | p95 | p99 | Wall50 | Wall95 | Wall99 | Sum | Driver | Throughput |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| ids | M | 1236 | 2.927 | 779.273 | 6802.697 | 64.208 | 3710.850 | 16881.613 | 398.806 | 3029.273 | 0.40802 |
| ids | N | 1236 | 2.996 | 758.120 | 6934.916 | 62.569 | 3670.974 | 16732.990 | 392.209 | 2936.632 | 0.42089 |
| ids | S | 1236 | 3.171 | 763.578 | 3939.945 | 61.702 | 3620.508 | 16827.652 | 350.858 | 2841.724 | 0.43495 |
| http | M | 1236 | 13.815 | 610.461 | 4675.389 | 51.427 | 3232.681 | 13127.080 | 352.207 | 3266.319 | 0.37841 |
| http | N | 1236 | 13.239 | 586.725 | 4524.618 | 51.898 | 3256.163 | 13494.481 | 361.183 | 3295.403 | 0.37507 |
| http | S | 1236 | 13.189 | 601.451 | 3182.011 | 51.619 | 3199.411 | 11974.033 | 319.742 | 3165.048 | 0.39052 |

## Gains and losses

Ratios divide the first arm's native sum by the second. Large wins and losses use a strict 1.5× threshold. Gross gain and gross loss give the two unsigned components of the net saving in seconds.

| API | Arms | Ratio | Saved | Wins | Losses | Ties | LargeWins | LargeLosses | Gain | Loss |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| ids | M→S | 1.13666 | +47.948 | 643 | 593 | 0 | 107 | 114 | 54.125 | 6.178 |
| ids | M→N | 1.01682 | +6.597 | 664 | 572 | 0 | 127 | 100 | 14.488 | 7.891 |
| ids | N→S | 1.11786 | +41.350 | 564 | 672 | 0 | 74 | 119 | 46.339 | 4.989 |
| http | M→S | 1.10154 | +32.465 | 683 | 553 | 0 | 50 | 42 | 46.750 | 14.284 |
| http | M→N | 0.97515 | -8.976 | 708 | 528 | 0 | 37 | 36 | 7.396 | 16.372 |
| http | N→S | 1.12961 | +41.442 | 610 | 626 | 0 | 42 | 38 | 48.327 | 6.885 |

## Sensitivity to query selection

Panels overlap. The four cases are the frozen intersection of the CRJ and tail panels. The other exclusions use each named panel's full membership. The compiled panel reflects a historical static screen. It cannot establish runtime dispatch.

| API | Panel | Assigned | Verified | M/S | N/S | N−S(s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ids | all | 2658 | 1236 | 1.13666 | 1.11786 | +41.350 |
| ids | largest_four | 4 | 4 | 9.27023 | 9.09529 | +36.739 |
| ids | without_four | 2654 | 1232 | 1.03007 | 1.01332 | +4.612 |
| ids | without_crj | 2648 | 1227 | 1.02715 | 1.01086 | +3.707 |
| ids | outside_prior | 2421 | 1119 | 1.02446 | 1.00419 | +1.273 |
| ids | compiled | 37 | 10 | 1.01821 | 1.07743 | +0.142 |
| ids | outside_diagnostic | 2576 | 1199 | 1.02745 | 1.01082 | +3.665 |
| ids | without_gate | 2628 | 1223 | 1.13679 | 1.11792 | +41.353 |
| http | all | 2658 | 1236 | 1.10154 | 1.12961 | +41.442 |
| http | largest_four | 4 | 4 | 13.36229 | 13.25821 | +36.828 |
| http | without_four | 2654 | 1232 | 0.98524 | 1.01457 | +4.614 |
| http | without_crj | 2648 | 1227 | 0.98410 | 1.01406 | +4.407 |
| http | outside_prior | 2421 | 1119 | 0.98671 | 1.01320 | +3.616 |
| http | compiled | 37 | 10 | 0.82417 | 0.94414 | -0.137 |
| http | outside_diagnostic | 2576 | 1199 | 0.98526 | 1.01407 | +4.366 |
| http | without_gate | 2628 | 1223 | 1.10193 | 1.12999 | +41.443 |

## Request cost across all attempts

The first three savings columns split request wall time by grade. Same and changed split the very same wall time by outcome transition. Outside counts the rest of the driver interval. All differences are seconds. Paired counts attempts with both native clocks. Native reports their aggregate saving. Left0 and Right0 count strict matches with only that clock equal to zero.

| API | Arms | Matched | Unverified | Incomplete | Same | Changed | Outside | Driver | Paired | Native | Left0 | Right0 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| ids | M→S | +52.675 | +1.881 | +133.027 | +130.280 | +57.303 | -0.034 | +187.549 | 2658 | +182.246 | 0 | 0 |
| ids | M→N | +10.357 | +1.989 | +79.456 | +79.898 | +11.903 | +0.839 | +92.640 | 2658 | +87.248 | 0 | 0 |
| ids | N→S | +42.318 | -0.109 | +53.571 | +50.384 | +45.396 | -0.872 | +94.908 | 2658 | +94.998 | 0 | 0 |
| http | M→S | +32.468 | -2.587 | +69.250 | +50.650 | +48.481 | +2.141 | +101.271 | 2127 | +33.095 | 0 | 0 |
| http | M→N | -8.974 | -2.410 | -17.678 | -19.628 | -9.434 | -0.022 | -29.084 | 2128 | -28.676 | 0 | 0 |
| http | N→S | +41.441 | -0.177 | +86.928 | +70.276 | +57.917 | +2.162 | +130.355 | 2127 | +61.771 | 0 | 0 |

### All transitions between outcomes

Wall savings from a timeout that became a refusal still describe a failed query.

| API | Arms | Slot | Case | From | To | Saved(s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ids | M→S | 1775 | c2rpqs/143 | timeout | oversized_rows | +57.302832 |
| ids | M→N | 1818 | multiple_bgps/272 | timeout | memory_limit | +11.903323 |
| ids | N→S | 1775 | c2rpqs/143 | timeout | oversized_rows | +57.305468 |
| ids | N→S | 1818 | multiple_bgps/272 | memory_limit | timeout | -11.909246 |
| http | M→S | 1716 | paths/366 | memory_limit | timeout | -2.030100 |
| http | M→S | 1775 | c2rpqs/143 | timeout | oversized_bytes | +57.917314 |
| http | M→S | 1818 | multiple_bgps/272 | memory_limit | timeout | -7.406355 |
| http | M→N | 1716 | paths/366 | memory_limit | timeout | -2.030252 |
| http | M→N | 1818 | multiple_bgps/272 | memory_limit | timeout | -7.404141 |
| http | N→S | 1775 | c2rpqs/143 | timeout | oversized_bytes | +57.916840 |

## Failures and memory

Other counts completed answers lacking a registered reference. Peak is the largest worker cgroup memory peak in GiB, including charged file pages.

| Sweep | Assigned | Verified | Other | Memory | Timeout | Bytes | Rows | Blanks | Segments | Peak |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| full-M-ids | 2658 | 1236 | 16 | 752 | 6 | 1 | 644 | 3 | 1 | 12.000 |
| full-S-ids | 2658 | 1236 | 16 | 752 | 5 | 1 | 645 | 3 | 1 | 12.000 |
| full-N-ids | 2658 | 1236 | 16 | 753 | 5 | 1 | 644 | 3 | 1 | 12.000 |
| full-N-http | 2658 | 1236 | 16 | 752 | 5 | 530 | 116 | 3 | 531 | 8.784 |
| full-S-http | 2658 | 1236 | 16 | 752 | 4 | 531 | 116 | 3 | 532 | 8.540 |
| full-M-http | 2658 | 1236 | 16 | 754 | 3 | 530 | 116 | 3 | 531 | 8.816 |

## Separate diagnostic sessions

Dispatch counts cases with any reported batch. Active counts cases with positive eligible work. The final columns partition eligible events by registered match. These sessions do not contribute to the timings.

| Sweep | Assigned | Dispatch | Active | Events | VerifiedEvents | OtherEvents |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| diagnostic-S-ids | 82 | 15 | 10 | 605223 | 17595 | 587628 |
| diagnostic-S-http | 82 | 15 | 10 | 605223 | 17595 | 587628 |
