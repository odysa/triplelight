# Sparse reverse witnesses and one promoted meeting

Worker revision `3ebbd05ed0fd5d7949d6c09d6bd1e1ab163ddc91`. Receipt SHA-256 `7d777f12db792640b6da354ce949eac0ca655b77e92ed190d1c8e7de7455c4b4`.

The panel preserves all 936 attempts. R denotes retirement, F sparse first-label
successors and P one promoted meeting. Every completion matched the typed reference.

| R | F | P | Matched requests |
| --- | --- | --- | --- |
| ok | ok | ok | 272 |
| timeout | ok | ok | 24 |
| timeout | timeout | ok | 8 |
| timeout | timeout | timeout | 8 |

## Request and scheduler diagnostics

The rate divides correct completions by summed supervisor request wall seconds,
including timeouts. Common identifies requests completed on all three plans.
Nearest-rank percentiles in milliseconds use only this common subset. The first
three percentiles use the worker surface timer. The last two use scheduler time.
Calls 1 and 2 share a worker. The OS cache was uncontrolled and disk builds ran
before querying. These pooled local measurements describe this fixed case mix.

| Mode | Call | Plan | Total | Correct | Timeout | Rate | Common | p50 | p95 | p99 | Sched p50 | Sched p95 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ids | 1 | contact-retire | 78 | 68 | 10 | 3.00 | 68 | 2.825 | 230.717 | 257.728 | 2.025 | 228.311 |
| ids | 1 | contact-frontier | 78 | 74 | 4 | 7.15 | 68 | 2.598 | 261.271 | 328.176 | 0.473 | 259.003 |
| ids | 1 | contact-pivot | 78 | 76 | 2 | 13.39 | 68 | 1.502 | 63.136 | 168.606 | 0.472 | 39.171 |
| ids | 2 | contact-retire | 78 | 68 | 10 | 3.02 | 68 | 2.514 | 235.164 | 253.994 | 1.954 | 233.257 |
| ids | 2 | contact-frontier | 78 | 74 | 4 | 7.24 | 68 | 2.061 | 261.260 | 325.031 | 0.456 | 259.344 |
| ids | 2 | contact-pivot | 78 | 76 | 2 | 13.65 | 68 | 1.249 | 60.328 | 168.088 | 0.460 | 39.132 |
| http | 1 | contact-retire | 78 | 68 | 10 | 3.00 | 68 | 3.146 | 235.145 | 294.747 | 1.910 | 232.177 |
| http | 1 | contact-frontier | 78 | 74 | 4 | 7.14 | 68 | 2.946 | 259.850 | 335.980 | 0.496 | 252.289 |
| http | 1 | contact-pivot | 78 | 76 | 2 | 13.25 | 68 | 2.810 | 65.773 | 170.254 | 0.478 | 40.620 |
| http | 2 | contact-retire | 78 | 68 | 10 | 3.00 | 68 | 2.994 | 226.313 | 328.945 | 1.869 | 217.925 |
| http | 2 | contact-frontier | 78 | 74 | 4 | 7.21 | 68 | 2.679 | 259.929 | 331.703 | 0.507 | 256.707 |
| http | 2 | contact-pivot | 78 | 76 | 2 | 13.53 | 68 | 2.735 | 63.465 | 165.471 | 0.546 | 41.365 |

## Explicit decisions and traversal work

Correct counts have denominator eight per plan. Unequal results appear in row / column
order. A dash indicates no completion. OPT is the minimum arbitrary-meeting prefix cost.
All matched completions had identical event and edge counts. Paid decisions bought at
least one residual event on each observed successor plan.

| Case | Reader | R ok | F ok | P ok | OPT | Events | Edges | R explicit | F explicit | P explicit | Paid |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| tall | control | 8 | 8 | 8 | 35 | 35 | 35 | 0 | 0 | 0 | 0 |
| wide | control | 8 | 8 | 8 | 35 | 35 | 35 | 0 | 0 | 0 | 0 |
| square | control | 8 | 8 | 8 | 254 | 254 | 254 | 0 | 0 | 0 | 0 |
| empty | control | 8 | 8 | 8 | 254 | 254 | 253 | 0 | 0 | 0 | 0 |
| mixed | control | 8 | 8 | 8 | 5 | 10 | 2 | 0 | 0 | 0 | 0 |
| one-row | control | 8 | 8 | 8 | 256 | 258 | 255 | 1 | 1 | 1 | 1 |
| one-cell | control | 8 | 8 | 8 | 505 | 758 | 504 | 1 | 1 | 1 | 1 |
| trap | control | 8 | 8 | 8 | 205 | 410 | 255 | 1 | 1 | 1 | 1 |
| outlier | control | 8 | 8 | 8 | 380 | 506 | 506 | 126 | 126 | 126 | 126 |
| detour | control | 8 | 8 | 8 | 256 | 258 | 256 | 127 | 1 | 1 | 1 |
| long | control | 8 | 8 | 8 | 32772 | 32772 | 32772 | 0 | 0 | 0 | 0 |
| billion | control | 8 | 8 | 8 | 65536 | 65536 | 65536 | 0 | 0 | 0 | 0 |
| billion-row | control | 8 | 8 | 8 | 65538 | 65540 | 65537 | 1 | 1 | 1 | 1 |
| billion-cell | control | 8 | 8 | 8 | 131069 | 196604 | 131068 | 1 | 1 | 1 | 1 |
| billion-cell | project-carry | 8 | 8 | 8 | 131069 | 196604 | 131068 | 1 | 1 | 1 | 1 |
| billion-outlier | control | 8 | 8 | 8 | 98303 | 131070 | 131070 | 32767 | 32767 | 32767 | 32767 |
| billion-detour | control | 8 | 8 | 8 | 65538 | 65540 | 65538 | 32768 | 1 | 1 | 1 |
| cap-row | control | 8 | 8 | 8 | 2402 | 2404 | 2401 | 1 | 1 | 1 | 1 |
| cap-runs | control | 8 | 8 | 8 | 2414 | 2428 | 2413 | 7 | 7 | 7 | 7 |
| billion-runs | control | 8 | 8 | 8 | 65550 | 65564 | 65549 | 7 | 7 | 7 | 7 |
| blocks | control | 8 | 8 | 8 | 1476 | 2744 / 2544 | 1338 / 1242 | 80 / 74 | 80 / 74 | 80 / 74 | 80 / 74 |
| forest | control | 8 | 8 | 8 | 633 | 1266 | 506 | 253 | 253 | 253 | 253 |
| cap-forest | control | 8 | 8 | 8 | 5998 | 11996 | 4798 | 2399 | 2399 | 2399 | 2399 |
| billion-forest | control | 8 | 8 | 8 | 163838 | 327676 | 131070 | 65535 | 65535 | 65535 | 65535 |
| lag | control | 8 | 8 | 8 | 508 | 762 | 633 | 16129 | 253 | 253 | 253 |
| cap-lag | control | 8 | 8 | 8 | 4800 | 7200 | 5998 | 1440000 | 2399 | 2399 | 2399 |
| billion-lag | control | 0 | 8 | 8 | 131072 | 196608 | 163838 | — | 65535 | 65535 | 65535 |
| bridge | control | 8 | 8 | 8 | 762 | 1266 | 760 | 16129 | 379 | 253 | 253 |
| cap-bridge | control | 8 | 8 | 8 | 7200 | 11996 | 7198 | 1440000 | 3598 | 2399 | 2399 |
| billion-bridge | control | 0 | 8 | 8 | 196608 | 327676 | 196606 | — | 98302 | 65535 | 65535 |
| private | control | 8 | 8 | 8 | 762 | 1266 | 1008 | 16129 | 16129 | 501 | 501 |
| cap-private | control | 8 | 8 | 8 | 7200 | 11996 | 9592 | 1440000 | 1440000 | 4793 | 4793 |
| billion-private | control | 0 | 0 | 8 | 196608 | 327676 | 262136 | — | — | 131065 | 131065 |
| barrier | control | 8 | 8 | 8 | 634 | 1014 | 886 | 16129 | 253 | 253 | 253 |
| cap-barrier | control | 8 | 8 | 8 | 5999 | 9598 | 8397 | 1440000 | 2399 | 2399 | 2399 |
| billion-barrier | control | 0 | 8 | 8 | 163839 | 262142 | 229373 | — | 65535 | 65535 | 65535 |
| split | control | 8 | 8 | 8 | 889 | 1516 | 1255 | 16129 | 16129 | 8375 | 624 |
| cap-split | control | 8 | 8 | 8 | 8400 | 14392 | 11985 | 1440000 | 1440000 | 723592 | 5989 |
| billion-split | control | 0 | 0 | 0 | 229376 | — | — | — | — | — | — |

## Roster work

Checks count returned live positions, including positive skips. Hops count local
reverse-arrival links traversed before compression. Jump bytes count the resulting
reserved link capacity across layers. Promotions count selected witnesses.

| Case | Reader | F checks | P checks | F hops | P hops | F jump bytes | P jump bytes | Promotions |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| tall | control | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| wide | control | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| square | control | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| empty | control | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| mixed | control | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| one-row | control | 1 | 1 | 252 | 252 | 512 | 512 | 0 |
| one-cell | control | 1 | 1 | 251 | 251 | 512 | 512 | 0 |
| trap | control | 1 | 1 | 101 | 101 | 16 | 16 | 0 |
| outlier | control | 127 | 127 | 252 | 252 | 512 | 512 | 0 |
| detour | control | 2 / 1 | 2 / 1 | 252 / 253 | 252 / 253 | 512 | 512 | 0 |
| long | control | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| billion | control | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| billion-row | control | 1 | 1 | 65534 | 65534 | 131072 | 131072 | 0 |
| billion-cell | control | 1 | 1 | 65533 | 65533 | 131072 | 131072 | 0 |
| billion-cell | project-carry | 1 | 1 | 65533 | 65533 | 131072 | 131072 | 0 |
| billion-outlier | control | 32768 | 32768 | 65534 | 65534 | 131072 | 131072 | 0 |
| billion-detour | control | 2 / 1 | 2 / 1 | 65534 / 65535 | 65534 / 65535 | 131072 / 262144 | 131072 / 262144 | 0 |
| cap-row | control | 1 | 1 | 2398 | 2398 | 8192 | 8192 | 0 |
| cap-runs | control | 7 | 7 | 2392 | 2392 | 8192 | 8192 | 0 |
| billion-runs | control | 7 | 7 | 65528 | 65528 | 131072 | 131072 | 0 |
| blocks | control | 80 / 74 | 80 / 74 | 44 | 44 | 256 | 256 | 0 |
| forest | control | 253 | 253 | 0 | 0 | 0 | 0 | 0 |
| cap-forest | control | 2399 | 2399 | 0 | 0 | 0 | 0 | 0 |
| billion-forest | control | 65535 | 65535 | 0 | 0 | 0 | 0 | 0 |
| lag | control | 380 / 253 | 380 / 253 | 0 / 252 | 0 / 252 | 0 / 1024 | 0 / 1024 | 0 |
| cap-lag | control | 3599 / 2399 | 3599 / 2399 | 0 / 2398 | 0 / 2398 | 0 / 16384 | 0 / 16384 | 0 |
| billion-lag | control | 98303 / 65535 | 98303 / 65535 | 0 / 65534 | 0 / 65534 | 0 / 262144 | 0 / 262144 | 0 |
| bridge | control | 504 | 378 | 249 | 249 | 2048 | 2048 | 1 |
| cap-bridge | control | 4796 | 3597 | 2395 | 2395 | 16384 | 16384 | 1 |
| billion-bridge | control | 131068 | 98301 | 65531 | 65531 | 524288 | 524288 | 1 |
| private | control | 16129 | 501 | 0 | 0 | 0 | 0 | 1 |
| cap-private | control | 1440000 | 4793 | 0 | 0 | 0 | 0 | 1 |
| billion-private | control | — | 131065 | — | 0 | — | 0 | 1 |
| barrier | control | 253 / 379 | 253 / 379 | 251 / 0 | 251 / 0 | 1024 / 0 | 1024 / 0 | 0 |
| cap-barrier | control | 2399 / 3598 | 2399 / 3598 | 2397 / 0 | 2397 / 0 | 16384 / 0 | 16384 / 0 | 0 |
| billion-barrier | control | 65535 / 98302 | 65535 / 98302 | 65533 / 0 | 65533 / 0 | 262144 / 0 | 262144 / 0 | 0 |
| split | control | 16129 | 8375 | 0 | 0 | 0 | 0 | 1 |
| cap-split | control | 1440000 | 723592 | 0 | 0 | 0 | 0 | 1 |
| billion-split | control | — | — | — | — | — | — | — |

## Operator memory

Maximum charged bytes and the initial optional index reservation in bytes are shown
for completed attempts. The peak includes dynamic table growth. Index and peak
charges overlap. Neither measures whole-process resident memory.

| Case | Reader | R peak | F peak | P peak | R index | F index | P index |
| --- | --- | --- | --- | --- | --- | --- | --- |
| tall | control | 14656 | 14656 | 14656 | 0 | 0 | 0 |
| wide | control | 14656 | 14656 | 14656 | 0 | 0 | 0 |
| square | control | 88576 | 88576 | 88576 | 0 | 0 | 0 |
| empty | control | 88576 | 88576 | 88576 | 0 | 0 | 0 |
| mixed | control | 5536 | 5536 | 5536 | 0 | 0 | 0 |
| one-row | control | 91148 / 91176 | 95188 / 95196 | 96712 / 96720 | 3084 / 3112 | 7124 / 7132 | 8648 / 8656 |
| one-cell | control | 95296 | 99316 | 100840 | 3112 | 7132 | 8656 |
| trap | control | 48716 | 48740 | 48752 | 2180 | 2188 | 2200 |
| outlier | control | 95268 / 95296 | 99820 / 99828 | 101344 / 101352 | 3084 / 3112 | 7124 / 7132 | 8648 / 8656 |
| detour | control | 91148 / 91176 | 95188 / 95196 | 96712 / 96720 | 3084 / 3112 | 7124 / 7132 | 8648 / 8656 |
| long | control | 11276096 | 11276096 | 11276096 | 0 | 0 | 0 |
| billion | control | 22153728 | 22153728 | 22153728 | 0 | 0 | 0 |
| billion-row | control | 23071232 | 24120328 / 24120336 | 24513544 / 24513552 | 655904 / 655932 | 1704456 / 1704464 | 2097672 / 2097680 |
| billion-cell | control | 23857664 | 24775696 | 25168912 | 655932 | 1704464 | 2097680 |
| billion-cell | project-carry | 23880652 | 24798684 | 25191900 | 655932 | 1704464 | 2097680 |
| billion-outlier | control | 23857664 | 24906760 / 24906768 | 25299976 / 25299984 | 655904 / 655932 | 1704456 / 1704464 | 2097672 / 2097680 |
| billion-detour | control | 23595520 | 24644616 / 24644624 | 25037832 / 25037840 | 655904 / 655932 | 1704456 / 1704464 | 2097672 / 2097680 |
| cap-row | control | 936416 / 936444 | 974792 / 974800 | 989192 / 989200 | 24544 / 24572 | 62920 / 62928 | 77320 / 77328 |
| cap-runs | control | 936612 / 936416 | 974848 / 974792 | 989248 / 989192 | 24740 / 24544 | 62976 / 62920 | 77376 / 77320 |
| billion-runs | control | 23071232 | 24120384 / 24120328 | 24513600 / 24513544 | 656100 / 655904 | 1704512 / 1704456 | 2097728 / 2097672 |
| blocks | control | 83352 | 84736 / 85080 | 85240 / 85656 | 1560 | 2816 / 3032 | 3320 / 3608 |
| forest | control | 98796 | 100316 | 101840 | 6612 | 8132 | 9656 |
| cap-forest | control | 1055876 | 1070272 | 1084672 | 58116 | 72512 | 86912 |
| billion-forest | control | 24644612 | 25037824 | 25431040 | 1573380 | 1966592 | 2359808 |
| lag | control | 101412 / 104940 | 105452 / 106972 | 106976 / 108496 | 3084 / 6612 | 7124 / 8132 | 8648 / 9656 |
| cap-lag | control | 1026560 / 1072260 | 1060680 / 1094848 | 1075080 / 1109248 | 24544 / 58116 | 62920 / 72512 | 77320 / 86912 |
| billion-lag | control | — | 26610696 / 26872832 | 27003912 / 27266048 | — | 1704456 / 1966592 | 2097672 / 2359808 |
| bridge | control | 106532 | 111596 | 113120 | 3084 | 7124 | 8648 |
| cap-bridge | control | 1042944 | 1093448 | 1107848 | 24544 | 62920 | 77320 |
| billion-bridge | control | — | 27921416 | 28314632 | — | 1704456 | 2097672 |
| private | control | 112108 | 113628 | 115152 | 6612 | 8132 | 9656 |
| cap-private | control | 1252484 | 1266880 | 1281280 | 58116 | 72512 | 86912 |
| billion-private | control | — | — | 28838912 | — | — | 2359808 |
| barrier | control | 106560 / 106532 | 111604 / 110572 | 113128 / 112096 | 3112 / 3084 | 7132 / 7124 | 8656 / 8648 |
| cap-barrier | control | 1157632 / 1141248 | 1208144 / 1175368 | 1222544 / 1189768 | 24572 / 24544 | 62928 / 62920 | 77328 / 77320 |
| billion-barrier | control | — | 27921424 / 27659272 | 28314640 / 28052488 | — | 1704464 / 1704456 | 2097680 / 2097672 |
| split | control | 134636 | 136156 | 137680 | 6612 | 8132 | 9656 |
| cap-split | control | 1252484 | 1266880 | 1281280 | 58116 | 72512 | 86912 |
| billion-split | control | — | — | — | — | — | — |
