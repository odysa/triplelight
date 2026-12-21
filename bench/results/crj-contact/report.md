# Weighted positive closure on synthetic disk bases

Worker source `1d9bef9b39bba6e0b33e040b4c4f2b7d94e40cd7`. Tree `42e451336debf24b220a5a7c0ab535c229067082`.

Receipt SHA-256 `e56d96a02be53bded794cb941354286e8d89f0ce7e80c75f8c7c307f9efc3724`.

All 760 checks returned the expected typed integer with no outer fallback.
All 168 case, policy and orientation groups agreed on logical work
across their measured layouts, frames, surfaces and repetitions.

| Policy | Baseline | Fully certified | Retained continuation |
| --- | --- | --- | --- |
| cells | 80 | 0 | 0 |
| cover | 80 | 0 | 0 |
| hub | 96 | 0 | 0 |
| matching | 96 | 0 | 0 |
| contact | 0 | 48 | 48 |
| contact-live | 0 | 56 | 40 |
| contact-groups | 0 | 56 | 160 |

## Events by policy

Each entry gives a single execution's logical events. Unequal row and column
results appear in that order. A dash means the policy was outside the design.
OPT allows arbitrary two-sided meetings in the retained private prefix model.

| Case | OPT | cells | cover | hub | matching | contact | contact-live | contact-groups |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| tall | 35 | 68 | 132 | 68 | 62 | 35 | 35 | 35 |
| wide | 35 | 68 | 132 | 68 | 62 | 35 | 35 | 35 |
| square | 254 | 506 | 16383 | 506 | 254 | 254 | 254 | 254 |
| empty | 254 | 506 | 16255 / 32385 | 506 | 254 | 254 | 254 | 254 |
| mixed | 5 | 10 | 5 | 10 | 10 | 10 | 10 | 10 |
| one-row | 256 | 510 | 16257 / 32385 | 510 | 258 | 258 | 258 | 258 |
| one-cell | 505 | 1008 | 16381 | 32762 | 17012 | 758 | 758 | 758 |
| trap | 205 | 410 | 205 | 410 | 410 | 410 | 410 | 410 |
| outlier | 380 | 756 | 16381 / 16383 | 756 | 504 | 506 | 506 | 506 |
| detour | 256 | 510 | 16385 / 32639 | 766 | 514 | 258 | 258 | 258 |
| long | 32772 | — | — | 65542 | 65536 | 32772 | 32772 | 32772 |
| billion | 65536 | — | — | 131070 | 65536 | 65536 | 65536 | 65536 |
| billion-row | 65538 | — | — | — | — | — | — | 65540 |
| billion-cell | 131069 | — | — | — | — | — | — | 196604 |
| billion-outlier | 98303 | — | — | — | — | — | — | 131070 |
| billion-detour | 65538 | — | — | — | — | — | — | 65540 |

## Grouped contacts

Explicit cells include the exceptions submitted to the continuation, even if
later evidence resolved them before their turn. Peak is the largest operator
charge in bytes across all measured variants of that case. The ratio is events / OPT.

| Case | Cells | COUNT | Explicit | Edges | Events | Ratio | Reserved | Redeemed | Peak |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| tall | 124 | 610 | 0 | 35 | 35 | 1.000000 | 27 | 0 | 14656 |
| wide | 124 | 637 | 0 | 35 | 35 | 1.000000 | 27 | 0 | 14656 |
| square | 16129 | 95634 | 0 | 254 | 254 | 1.000000 | 0 | 0 | 88576 |
| empty | 16129 | 95256 | 0 | 253 | 254 | 1.000000 | 0 | 0 | 88576 |
| mixed | 7 | 1 | 0 | 2 | 10 | 2.000000 | 0 | 0 | 5536 |
| one-row | 16129 | 95256 | 127 | 255 | 258 | 1.007812 | 0 | 0 | 100768 |
| one-cell | 16129 | 96768 | 1 | 504 | 758 | 1.500990 | 0 | 0 | 107936 |
| trap | 102 | 201 | 1 | 255 | 410 | 2.000000 | 100 | 100 | 47168 |
| outlier | 16129 | 16129 | 126 | 506 | 506 | 1.331579 | 0 | 0 | 107936 |
| detour | 16129 | 16129 | 127 | 256 | 258 | 1.007812 | 0 | 0 | 100768 |
| long | 131072 | 655350 | 0 | 32772 | 32772 | 1.000000 | 32764 | 0 | 11276096 |
| billion | 1073741824 | 6442156035 | 0 | 65536 | 65536 | 1.000000 | 0 | 0 | 22153728 |
| billion-row | 1073741824 | 6441959433 | 32768 | 65537 | 65540 | 1.000031 | 0 | 0 | 26217472 |
| billion-cell | 1073741824 | 6442450938 | 1 | 131068 | 196604 | 1.500004 | 0 | 0 | 27026892 |
| billion-outlier | 1073741824 | 1073741824 | 32767 | 131070 | 131070 | 1.333327 | 0 | 0 | 27003904 |
| billion-detour | 1073741824 | 1073741824 | 32768 | 65538 | 65540 | 1.000031 | 0 | 0 | 26741760 |

## Overlapping hub, 32,768 × 32,768 endpoint IDs

Store sizes count all regular files in each fresh base. Frame counts are
advances in the retained frame. Lanes count advances in compressed ID lanes.
Plain, gap and shared count projected frames. Fallback refers only to projection.
Each line represents eight observations with identical work and peak charges.

| Layout | Reader | Store bytes | Seeks | Frame | Lanes | Plain | Gap | Shared | Fallback | Peak |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| v5 | control | 2250844 | 196604 | 0 | 0 | 0 | 0 | 0 | 0 | 27003904 |
| v5 | carry | 2250844 | 131326 | 65278 | 64260 | 0 | 0 | 0 | 0 | 27008464 |
| v5 | project-carry | 2250844 | 131326 | 65278 | 64260 | 0 | 0 | 0 | 0 | 27008464 |
| v6 | control | 962211 | 196604 | 0 | 0 | 0 | 0 | 0 | 0 | 27003904 |
| v6 | carry | 962211 | 131326 | 65278 | 0 | 0 | 0 | 0 | 0 | 27003904 |
| v6 | project-carry | 962211 | 131326 | 65278 | 64260 | 0 | 252 | 0 | 0 | 27012502 |
| v5-shared | control | 1950002 | 196604 | 0 | 0 | 0 | 0 | 0 | 0 | 27003904 |
| v5-shared | carry | 1950002 | 131326 | 65278 | 32130 | 0 | 0 | 0 | 0 | 27006184 |
| v5-shared | project-carry | 1950002 | 131326 | 65278 | 64260 | 0 | 0 | 126 | 0 | 27024873 |
| v6-shared | control | 918387 | 196604 | 0 | 0 | 0 | 0 | 0 | 0 | 27003904 |
| v6-shared | carry | 918387 | 131326 | 65278 | 0 | 0 | 0 | 0 | 0 | 27003904 |
| v6-shared | project-carry | 918387 | 131326 | 65278 | 64260 | 0 | 126 | 126 | 0 | 27026892 |
