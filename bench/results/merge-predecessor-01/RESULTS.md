# Immediate predecessors in the recorded order

Each ratio is the geometric mean of matched trial/control API times. Parentheses count losses for the numerator. A pair uses the ratio of two consecutive sums. See the [original comparisons](../merge-request-01/pairs.tsv) for every clock and loss.

4 denotes types4, 7 denotes feature7 and 3 denotes types3. A dash indicates the first workload call in a process. Each row groups the current query by the immediately preceding query. The two passes share one process. Comparison windows can overlap.

| Prior → current | n | Current F/O | Prior F/O | Pair F/O | Current U/S | Current O/U |
|---|---:|---:|---:|---:|---:|---:|
| - → 3 | 12 | 1.00222 (7) | – | – | 0.98288 (3) | 1.00146 (7) |
| - → 4 | 12 | 0.97355 (1) | – | – | 0.99331 (2) | 0.99834 (5) |
| - → 7 | 12 | 1.03191 (6) | – | – | 0.90084 (4) | 0.95111 (3) |
| 3 → 4 | 30 | 0.97569 (1) | 0.99685 (13) | 0.98579 (3) | 0.99489 (10) | 1.00084 (17) |
| 3 → 7 | 30 | 0.99972 (15) | 0.97796 (6) | 0.97969 (7) | 0.99238 (16) | 0.97746 (13) |
| 4 → 3 | 30 | 0.96494 (2) | 0.97443 (2) | 0.96991 (1) | 1.00023 (15) | 1.00018 (14) |
| 4 → 7 | 30 | 1.31162 (30) | 0.97523 (1) | 0.99288 (9) | 0.98924 (15) | 1.00948 (19) |
| 7 → 3 | 30 | 0.99842 (14) | 1.23687 (26) | 1.01230 (24) | 1.00214 (17) | 1.00101 (13) |
| 7 → 4 | 30 | 0.97959 (5) | 1.02880 (17) | 0.98339 (8) | 0.99484 (11) | 0.99895 (19) |

## Consecutive 4 → 7 requests

F minus O sums the matched differences in milliseconds. Positive is slower with F. The pass label belongs to 7. Subgroups overlap.

| Group | n | F/O on 4 | F/O on 7 | Pair F/O | F minus O on 4 | On 7 | Pair |
|---|---:|---:|---:|---:|---:|---:|---:|
| ids | 10 | 0.97607 (0) | 1.26590 (10) | 0.99088 (4) | -74.295 | +44.048 | -30.247 |
| owned | 10 | 0.97672 (0) | 1.33464 (10) | 0.99526 (3) | -71.851 | +56.390 | -15.461 |
| http | 10 | 0.97292 (1) | 1.33554 (10) | 0.99249 (2) | -83.578 | +59.290 | -24.288 |
| First pass | 12 | 0.97280 (0) | 1.28479 (12) | 0.99020 (3) | -102.077 | +63.190 | -38.887 |
| Second pass | 18 | 0.97686 (1) | 1.32981 (18) | 0.99466 (6) | -127.647 | +96.538 | -31.109 |
| Within pass | 24 | 0.97364 (1) | 1.29056 (24) | 0.99040 (6) | -196.069 | +120.567 | -75.502 |
| Across passes | 6 | 0.98162 (0) | 1.39935 (6) | 1.00285 (3) | -33.655 | +39.161 | +5.505 |
| F launched earlier | 15 | 0.97828 (1) | 1.31823 (15) | 0.99615 (6) | -100.321 | +81.861 | -18.460 |
| O launched earlier | 15 | 0.97220 (0) | 1.30504 (15) | 0.98961 (3) | -129.403 | +77.866 | -51.537 |
| All | 30 | 0.97523 (1) | 1.31162 (30) | 0.99288 (9) | -229.724 | +159.728 | -69.996 |

## Matched positions for feature7

Compare latency after 4 with latency after 3 within each arm. Each row has equal representation by API and launch direction. Each API and ordinal has two blocks per history. Histories occur in different blocks.

| Ordinal | n per history | F/O after 4 | F/O after 3 | S | U | O | F |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | 6 | 1.29057 (6) | 1.02783 (4) | 0.74217 | 0.80423 | 0.78856 | 0.99014 |
| 2 | 6 | 1.27904 (6) | 1.01839 (3) | 0.81009 | 0.75607 | 0.81521 | 1.02386 |
| 3 | 6 | 1.39935 (6) | 1.02161 (4) | 0.70003 | 0.68633 | 0.73251 | 1.00336 |
| 4 | 6 | 1.30464 (6) | 0.97228 (2) | 0.71368 | 0.71212 | 0.71350 | 0.95740 |
| 5 | 6 | 1.28812 (6) | 0.96046 (2) | 0.69635 | 0.69275 | 0.71991 | 0.96550 |
| all | 30 | 1.31162 (30) | 0.99972 (15) | 0.73130 | 0.72899 | 0.75287 | 0.98775 |

## Disjoint six-call workloads

Each worker contributes a single sum of six API durations, excluding startup and shutdown.

| API | Blocks | F/O | U/S | O/U |
|---|---:|---:|---:|---:|
| ids | 12 | 0.98317 (1) | 0.99190 (2) | 1.00168 (9) |
| owned | 12 | 0.98558 (1) | 0.99891 (7) | 0.99907 (5) |
| http | 12 | 0.98737 (2) | 0.99501 (3) | 0.99775 (6) |

## All 4 → 7 windows

Block, pass and position use zero-based indices. Order is the three-query permutation repeated twice. Bold marks every joint loss. Each 7 lost individually.

| API | Block | Order | Pass of 7 | Position of 7 | 4 F/O | 7 F/O | Pair F/O |
|---|---:|---|---:|---:|---:|---:|---:|
| ids | 0 | 473 | 0 | 1 | 0.96766 | 1.22292 | 0.98136 |
| ids | 0 | 473 | 1 | 1 | 0.95980 | 1.28798 | 0.97549 |
| http | 0 | 347 | 0 | 2 | 0.96502 | 1.29489 | 0.98316 |
| http | 0 | 347 | 1 | 2 | 1.00199 | 1.26176 | **1.01584** |
| ids | 1 | 473 | 0 | 1 | 0.95304 | 1.19629 | 0.96681 |
| ids | 1 | 473 | 1 | 1 | 0.98735 | 1.35903 | **1.00487** |
| http | 1 | 347 | 0 | 2 | 0.97136 | 1.26502 | 0.98912 |
| http | 1 | 347 | 1 | 2 | 0.96026 | 1.32954 | 0.97941 |
| owned | 2 | 734 | 1 | 0 | 0.99831 | 1.38962 | **1.01809** |
| owned | 3 | 734 | 1 | 0 | 0.97943 | 1.35741 | 0.99834 |
| owned | 4 | 347 | 0 | 2 | 0.98303 | 1.55268 | **1.01350** |
| owned | 4 | 347 | 1 | 2 | 0.98283 | 1.25879 | 0.99666 |
| http | 4 | 473 | 0 | 1 | 0.96903 | 1.36395 | 0.99106 |
| http | 4 | 473 | 1 | 1 | 0.96450 | 1.23120 | 0.97826 |
| owned | 5 | 347 | 0 | 2 | 0.95498 | 1.22036 | 0.96914 |
| owned | 5 | 347 | 1 | 2 | 0.97720 | 1.42745 | 0.99962 |
| http | 5 | 473 | 0 | 1 | 0.99844 | 1.40333 | **1.02055** |
| http | 5 | 473 | 1 | 1 | 0.95302 | 1.35210 | 0.97304 |
| ids | 6 | 734 | 1 | 0 | 0.98344 | 1.36332 | **1.00161** |
| ids | 7 | 734 | 1 | 0 | 0.98210 | 1.41608 | **1.00366** |
| ids | 8 | 347 | 0 | 2 | 0.98796 | 1.17481 | 0.99886 |
| ids | 8 | 347 | 1 | 2 | 0.96881 | 1.23677 | 0.98192 |
| owned | 8 | 473 | 0 | 1 | 0.95422 | 1.33100 | 0.97420 |
| owned | 8 | 473 | 1 | 1 | 0.98280 | 1.28669 | 0.99780 |
| ids | 9 | 347 | 0 | 2 | 0.97363 | 1.20072 | 0.98595 |
| ids | 9 | 347 | 1 | 2 | 0.99782 | 1.22532 | **1.00923** |
| owned | 9 | 473 | 0 | 1 | 0.99661 | 1.23970 | **1.01040** |
| owned | 9 | 473 | 1 | 1 | 0.95893 | 1.31520 | 0.97616 |
| http | 10 | 734 | 1 | 0 | 0.97644 | 1.40009 | 0.99796 |
| http | 11 | 734 | 1 | 0 | 0.97025 | 1.47271 | 0.99760 |
