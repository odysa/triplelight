# Paired times, control costs and process resources

Each cell uses twelve matched blocks. Ratios divide trial time by control time. Below one favors the trial. Counts are blocks where the trial was slower. The [complete ledger](pairs.tsv) retains all 1,296 paired observations. The six comparisons reuse the same four observations per case, pass and block.

## Request and build controls

| Query | API | Pass | F/O | O/U | U/S | F/S | O/S | F/U |
|---|---|---|---|---|---|---|---|---|
| types4 | Rust IDs | First | 0.9777 (0) | 1.0011 (6) | 0.9921 (2) | 0.9710 (1) | 0.9932 (3) | 0.9788 (2) |
| types4 | Rust IDs | Repeat | 0.9803 (1) | 0.9932 (4) | 0.9928 (3) | 0.9667 (1) | 0.9860 (2) | 0.9737 (1) |
| types4 | Rust owned | First | 0.9765 (1) | 0.9985 (6) | 0.9898 (3) | 0.9651 (0) | 0.9883 (3) | 0.9750 (0) |
| types4 | Rust owned | Repeat | 0.9773 (2) | 1.0035 (8) | 1.0087 (10) | 0.9893 (3) | 1.0123 (11) | 0.9808 (2) |
| types4 | HTTP | First | 0.9725 (0) | 1.0048 (9) | 0.9919 (4) | 0.9693 (0) | 0.9967 (7) | 0.9772 (0) |
| types4 | HTTP | Repeat | 0.9773 (3) | 0.9967 (8) | 0.9924 (1) | 0.9668 (1) | 0.9892 (4) | 0.9742 (2) |
| feature7 | Rust IDs | First | 1.0713 (8) | 1.0098 (7) | 0.9411 (3) | 1.0182 (6) | 0.9504 (5) | 1.0819 (10) |
| feature7 | Rust IDs | Repeat | 1.1323 (9) | 0.9689 (5) | 0.9898 (6) | 1.0859 (7) | 0.9590 (1) | 1.0971 (7) |
| feature7 | Rust owned | First | 1.0990 (7) | 0.9912 (5) | 0.9326 (6) | 1.0159 (7) | 0.9244 (3) | 1.0893 (8) |
| feature7 | Rust owned | Repeat | 1.1457 (9) | 0.9669 (4) | 1.0175 (10) | 1.1272 (7) | 0.9838 (6) | 1.1078 (6) |
| feature7 | HTTP | First | 1.1520 (10) | 0.9744 (6) | 0.9736 (5) | 1.0929 (8) | 0.9487 (2) | 1.1225 (10) |
| feature7 | HTTP | Repeat | 1.1546 (8) | 1.0068 (8) | 0.9995 (5) | 1.1618 (10) | 1.0063 (6) | 1.1624 (9) |
| types3 | Rust IDs | First | 0.9886 (4) | 1.0053 (7) | 0.9952 (5) | 0.9891 (4) | 1.0005 (7) | 0.9939 (6) |
| types3 | Rust IDs | Repeat | 0.9713 (2) | 1.0102 (6) | 0.9929 (6) | 0.9743 (3) | 1.0030 (2) | 0.9812 (3) |
| types3 | Rust owned | First | 0.9937 (6) | 0.9997 (7) | 0.9955 (5) | 0.9890 (3) | 0.9952 (7) | 0.9934 (3) |
| types3 | Rust owned | Repeat | 0.9778 (3) | 0.9982 (4) | 1.0070 (8) | 0.9829 (4) | 1.0052 (9) | 0.9760 (2) |
| types3 | HTTP | First | 0.9913 (4) | 0.9990 (7) | 0.9968 (4) | 0.9871 (4) | 0.9958 (5) | 0.9903 (5) |
| types3 | HTTP | Repeat | 0.9872 (4) | 0.9922 (3) | 1.0012 (7) | 0.9806 (3) | 0.9934 (7) | 0.9795 (2) |

## API clocks for the fence request

Times are milliseconds. Each p50 is the sixth ordered time. With twelve observations, nearest-rank p95 and p99 both equal the maximum. The signed median difference uses all twelve matched differences, averaging the middle two. Worst is the largest individual F/O.

| Query | API | Pass | O p50 | F p50 | O p95/p99 | F p95/p99 | Median F − O | Worst F/O |
|---|---|---|---|---|---|---|---|---|
| types4 | Rust IDs | First | 312.500 | 304.253 | 323.510 | 316.391 | -6.544 | 0.9944 |
| types4 | Rust IDs | Repeat | 308.341 | 300.113 | 316.109 | 317.325 | -6.861 | 1.0077 |
| types4 | Rust owned | First | 314.166 | 306.084 | 325.832 | 317.113 | -6.410 | 1.0018 |
| types4 | Rust owned | Repeat | 309.611 | 299.253 | 321.806 | 325.766 | -8.097 | 1.0291 |
| types4 | HTTP | First | 313.077 | 305.570 | 322.605 | 312.588 | -8.876 | 0.9984 |
| types4 | HTTP | Repeat | 313.514 | 302.405 | 320.009 | 315.937 | -8.768 | 1.0024 |
| feature7 | Rust IDs | First | 22.178 | 23.217 | 34.074 | 34.087 | +1.973 | 1.3498 |
| feature7 | Rust IDs | Repeat | 16.043 | 20.240 | 23.694 | 23.787 | +2.486 | 1.4161 |
| feature7 | Rust owned | First | 22.013 | 23.722 | 33.734 | 35.388 | +0.672 | 1.5527 |
| feature7 | Rust owned | Repeat | 16.170 | 20.722 | 22.516 | 22.914 | +2.688 | 1.4275 |
| feature7 | HTTP | First | 22.728 | 25.882 | 31.337 | 30.904 | +3.888 | 1.4033 |
| feature7 | HTTP | Repeat | 17.773 | 22.335 | 25.504 | 26.728 | +3.698 | 1.4727 |
| types3 | Rust IDs | First | 280.424 | 275.648 | 288.005 | 289.941 | -3.838 | 1.0427 |
| types3 | Rust IDs | Repeat | 280.714 | 270.438 | 307.008 | 283.728 | -7.386 | 1.0404 |
| types3 | Rust owned | First | 278.533 | 278.810 | 290.429 | 288.864 | -0.985 | 1.0330 |
| types3 | Rust owned | Repeat | 282.074 | 275.543 | 289.344 | 281.752 | -6.460 | 1.0125 |
| types3 | HTTP | First | 278.924 | 276.588 | 286.291 | 286.184 | -2.089 | 1.0205 |
| types3 | HTTP | Repeat | 282.650 | 280.426 | 289.124 | 289.874 | -1.771 | 1.0154 |

## Sensitivity checks

The first two columns of ratios split by which arm launched earlier within a block. Wall uses the caller clock. The last column divides each block's F/O by its paired no-merge F/O on types3, then takes their geometric mean. Brackets omit each adjacent mirrored pair in turn. This exploratory normalization asks how much of the shift is shared with a second query. Types3 has a different access path and input size, so it cannot establish a causal correction. See the [individual ratios](context.tsv).

| API | Pass | Query | F first | O first | Wall | Relative to types3 |
|---|---|---|---|---|---|---|
| Rust IDs | First | types4 | 0.9819 | 0.9735 | 0.9776 | 0.9890 [0.9826, 0.9960] |
| Rust IDs | First | feature7 | 1.0895 | 1.0534 | 1.0709 | 1.0837 [1.0562, 1.1313] |
| Rust IDs | First | types3 | 0.9934 | 0.9838 | 0.9886 | — |
| Rust IDs | Repeat | types4 | 0.9769 | 0.9838 | 0.9803 | 1.0093 [0.9986, 1.0167] |
| Rust IDs | Repeat | feature7 | 1.1120 | 1.1530 | 1.1308 | 1.1658 [1.1277, 1.2066] |
| Rust IDs | Repeat | types3 | 0.9874 | 0.9555 | 0.9713 | — |
| Rust owned | First | types4 | 0.9903 | 0.9629 | 0.9765 | 0.9827 [0.9773, 0.9857] |
| Rust owned | First | feature7 | 1.1485 | 1.0517 | 1.0983 | 1.1060 [1.0556, 1.1636] |
| Rust owned | First | types3 | 0.9956 | 0.9919 | 0.9937 | — |
| Rust owned | Repeat | types4 | 0.9705 | 0.9842 | 0.9774 | 0.9995 [0.9904, 1.0054] |
| Rust owned | Repeat | feature7 | 1.1521 | 1.1394 | 1.1454 | 1.1717 [1.1327, 1.2089] |
| Rust owned | Repeat | types3 | 0.9736 | 0.9821 | 0.9778 | — |
| HTTP | First | types4 | 0.9762 | 0.9687 | 0.9725 | 0.9810 [0.9753, 0.9856] |
| HTTP | First | feature7 | 1.1455 | 1.1586 | 1.1515 | 1.1621 [1.1210, 1.2026] |
| HTTP | First | types3 | 0.9979 | 0.9847 | 0.9913 | — |
| HTTP | Repeat | types4 | 0.9793 | 0.9754 | 0.9774 | 0.9900 [0.9850, 0.9977] |
| HTTP | Repeat | feature7 | 1.1282 | 1.1815 | 1.1542 | 1.1695 [1.1191, 1.2123] |
| HTTP | Repeat | types3 | 0.9928 | 0.9817 | 0.9872 | — |

## Did types4 already run?

This exploratory split uses the first pass only. Each stratum has six blocks from three mirrored pairs. Omit one pair gives the range of geometric means after dropping each pair in turn. Each query ordering occurs once per mirror pair. Position, sequence and time can vary together. The second pass always follows a types4 request.

| API | Query | Relative to types4 | Blocks | F/O | Omit one pair | Losses |
|---|---|---|---|---|---|---|
| Rust IDs | types3 | Before | 6, 7, 8, 9, 10, 11 | 1.0000 | 0.9916–1.0105 | 2 |
| Rust IDs | types3 | After | 0, 1, 2, 3, 4, 5 | 0.9773 | 0.9633–0.9858 | 2 |
| Rust IDs | feature7 | Before | 4, 5, 6, 7, 10, 11 | 1.0062 | 0.9278–1.0774 | 3 |
| Rust IDs | feature7 | After | 0, 1, 2, 3, 8, 9 | 1.1406 | 1.1077–1.1986 | 5 |
| Rust owned | types3 | Before | 2, 3, 4, 5, 6, 7 | 1.0058 | 1.0001–1.0158 | 5 |
| Rust owned | types3 | After | 0, 1, 8, 9, 10, 11 | 0.9818 | 0.9731–0.9890 | 1 |
| Rust owned | feature7 | Before | 0, 1, 2, 3, 6, 7 | 1.0211 | 0.9340–1.1044 | 3 |
| Rust owned | feature7 | After | 4, 5, 8, 9, 10, 11 | 1.1829 | 1.0965–1.3297 | 4 |
| HTTP | types3 | Before | 0, 1, 2, 3, 10, 11 | 1.0014 | 0.9931–1.0085 | 4 |
| HTTP | types3 | After | 4, 5, 6, 7, 8, 9 | 0.9813 | 0.9748–0.9906 | 0 |
| HTTP | feature7 | Before | 2, 3, 8, 9, 10, 11 | 1.0652 | 1.0220–1.1321 | 4 |
| HTTP | feature7 | After | 0, 1, 4, 5, 6, 7 | 1.2459 | 1.1823–1.3307 | 6 |

## Whole processes

Each row covers twelve timed starts. API rates use 36 calls per pass divided by their summed API durations. Elapsed rates divide all 72 calls by the sum of worker lifetimes including startup, both passes, export and teardown. CPU seconds sum user and kernel times from individual wait records. High-water RSS values use MiB. The median RSS averages the two middle peaks. See [all process cells](processes.tsv) and [all 168 workers](workers.tsv).

| API | Arm | Open p50 ms | Median RSS | Peak RSS | CPU s | First q/s | Repeat q/s | Elapsed q/s |
|---|---|---|---|---|---|---|---|---|
| Rust IDs | S | 83.14 | 368.98 | 374.81 | 15.677 | 4.840 | 4.885 | 4.488 |
| Rust IDs | U | 75.39 | 369.05 | 373.94 | 15.583 | 4.884 | 4.921 | 4.543 |
| Rust IDs | O | 74.42 | 368.98 | 374.95 | 15.578 | 4.869 | 4.920 | 4.544 |
| Rust IDs | F | 75.02 | 368.91 | 374.86 | 15.354 | 4.939 | 5.019 | 4.614 |
| Rust owned | S | 81.45 | 369.02 | 373.31 | 15.678 | 4.808 | 4.932 | 4.503 |
| Rust owned | U | 75.24 | 368.80 | 375.08 | 15.650 | 4.858 | 4.892 | 4.526 |
| Rust owned | O | 76.23 | 368.20 | 374.05 | 15.656 | 4.866 | 4.893 | 4.530 |
| Rust owned | F | 75.77 | 368.42 | 375.00 | 15.470 | 4.922 | 4.980 | 4.589 |
| HTTP | S | 127.21 | 371.48 | 377.56 | 15.743 | 4.832 | 4.836 | 4.342 |
| HTTP | U | 122.09 | 371.38 | 378.62 | 15.638 | 4.865 | 4.851 | 4.372 |
| HTTP | O | 118.56 | 371.35 | 377.72 | 15.626 | 4.861 | 4.877 | 4.388 |
| HTTP | F | 123.26 | 371.57 | 377.77 | 15.465 | 4.924 | 4.940 | 4.428 |
