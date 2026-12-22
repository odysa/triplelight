# Extending suspended deadlines through checked bag bounds

Measured source `e5c5be1d645820dd58c37ca7b6edf196f9fc79e8`.

| File | SHA-256 |
| --- | --- |
| units.json.gz | 768c76c2dc870d7b9a9a985a832511b66a83c8bd539008e3795ab6bbebe59a32 |
| weighted.json.gz | 4f1597ad3a357511cda43c62a655e833e9a0204d902abb69f6e484634c1f6a93 |
| classes.json.gz | 369cdc78ec4feaf839aefa87d79d8d4a6d031c83d1b2fe3fd60103a32da70870 |
| degree-64.json.gz | 1bee1c3a5dc0387a45ac11e6c84e5950d0f9e1175aebbe67609a83529ef6fbc5 |
| degree-128.json.gz | 674e1bf7b29a1244eebca159670192aa126316e76fefb88ac8d3b1a1f5d9cfa8 |

## Native replay

The ordinary controls reproduce every earlier trace. The first breakpoint is
recorded independently in each directory. Complete and refused below refer
only to the separate high-weight matrix. Interrupted counts stay excluded.

| Scope | Records |
| --- | --- |
| small | 816 |
| first | 6 |
| complete | 20 |
| refused | 8 |

| Policy | Weighted | Shared |
| --- | --- | --- |
| contact-thread | 28 | 4 |
| contact-wide | 28 | 4 |

The matrix uses the ordinary hash directory. Each endpoint counts once except
for the final column. Its weight makes the full bag as large as u64 allows
at this width. Bits is zero on the explicit queue. Peak and Heap are charged
bytes. OPT measures all cells. A refusal retains the stopped prefix only.

| Directory | Input | n | Limit | Policy | Bits | Status | Count | Visits | Events | OPT | Peak | Heap | Due | Resumed | Skipped |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| control | missing | 65536 | full | thread | 0 | ok | 18446462598732775425 | 65537 | 393220 | 262148 | 32247012 | 1048576 | 65536 | 1 | 65535 |
| control | missing | 65536 | full | wide | 17 | ok | 18446462598732775425 | 65537 | 393220 | 262148 | 31198436 | 0 | 65536 | 1 | 65535 |
| limited | missing | 65536 | full | thread | 0 | ok | 18446462598732775425 | 65537 | 393220 | 262148 | 31198436 | 1048576 | 65536 | 1 | 65535 |
| limited | missing | 65536 | full | wide | 17 | ok | 18446462598732775425 | 65537 | 393220 | 262148 | 30149860 | 0 | 65536 | 1 | 65535 |
| ordered | missing | 65536 | full | thread | 0 | ok | 18446462598732775425 | 65537 | 393220 | 262148 | 31198436 | 1048576 | 65536 | 1 | 65535 |
| ordered | missing | 65536 | full | wide | 17 | ok | 18446462598732775425 | 65537 | 393220 | 262148 | 30149860 | 0 | 65536 | 1 | 65535 |
| matrix | missing | 65535 | full | thread | 16 | ok | 18446462594437808126 | 65536 | 393214 | 262144 | 28576768 | 0 | 65535 | 1 | 65534 |
| matrix | missing | 65535 | full | wide | 16 | ok | 18446462594437808126 | 65536 | 393214 | 262144 | 28576768 | 0 | 65535 | 1 | 65534 |
| matrix | deep | 65535 | full | thread | 16 | ok | 18446744073709551615 | 131070 | 393214 | 262144 | 28576768 | 0 | 65535 | 65535 | 0 |
| matrix | deep | 65535 | full | wide | 16 | ok | 18446744073709551615 | 131070 | 393214 | 262144 | 28576768 | 0 | 65535 | 65535 | 0 |
| matrix | missing | 65536 | full | thread | 0 | ok | 18446462598732775425 | 65537 | 393220 | 262148 | 32247012 | 1048576 | 65536 | 1 | 65535 |
| matrix | missing | 65536 | full | wide | 17 | ok | 18446462598732775425 | 65537 | 393220 | 262148 | 31198436 | 0 | 65536 | 1 | 65535 |
| matrix | missing | 65536 | 31198435 | thread | 0 | declined | – | 65535 | 393216 | 262148 | 29625572 | 1048576 | 65535 | 0 | 0 |
| matrix | missing | 65536 | 31198435 | wide | 17 | declined | – | 65535 | 393216 | 262148 | 28576996 | 0 | 65535 | 0 | 0 |
| matrix | missing | 65536 | 31198436 | thread | 0 | declined | – | 65535 | 393216 | 262148 | 29625572 | 1048576 | 65535 | 0 | 0 |
| matrix | missing | 65536 | 31198436 | wide | 17 | ok | 18446462598732775425 | 65537 | 393220 | 262148 | 31198436 | 0 | 65536 | 1 | 65535 |
| matrix | missing | 65536 | 32247011 | thread | 0 | declined | – | 65535 | 393216 | 262148 | 29625572 | 1048576 | 65535 | 0 | 0 |
| matrix | missing | 65536 | 32247011 | wide | 17 | ok | 18446462598732775425 | 65537 | 393220 | 262148 | 31198436 | 0 | 65536 | 1 | 65535 |
| matrix | missing | 65536 | 32247012 | thread | 0 | ok | 18446462598732775425 | 65537 | 393220 | 262148 | 32247012 | 1048576 | 65536 | 1 | 65535 |
| matrix | missing | 65536 | 32247012 | wide | 17 | ok | 18446462598732775425 | 65537 | 393220 | 262148 | 31198436 | 0 | 65536 | 1 | 65535 |
| matrix | deep | 65536 | full | thread | 0 | ok | 18446744073709486080 | 131072 | 393220 | 262148 | 32247012 | 1048576 | 65536 | 65536 | 0 |
| matrix | deep | 65536 | full | wide | 17 | ok | 18446744073709486080 | 131072 | 393220 | 262148 | 31198436 | 0 | 65536 | 65536 | 0 |
| matrix | deep | 65536 | 31198435 | thread | 0 | declined | – | 65535 | 393216 | 262148 | 29625572 | 1048576 | 65535 | 0 | 0 |
| matrix | deep | 65536 | 31198435 | wide | 17 | declined | – | 65535 | 393216 | 262148 | 28576996 | 0 | 65535 | 0 | 0 |
| matrix | deep | 65536 | 31198436 | thread | 0 | declined | – | 65535 | 393216 | 262148 | 29625572 | 1048576 | 65535 | 0 | 0 |
| matrix | deep | 65536 | 31198436 | wide | 17 | ok | 18446744073709486080 | 131072 | 393220 | 262148 | 31198436 | 0 | 65536 | 65536 | 0 |
| matrix | deep | 65536 | 32247011 | thread | 0 | declined | – | 65535 | 393216 | 262148 | 29625572 | 1048576 | 65535 | 0 | 0 |
| matrix | deep | 65536 | 32247011 | wide | 17 | ok | 18446744073709486080 | 131072 | 393220 | 262148 | 31198436 | 0 | 65536 | 65536 | 0 |
| matrix | deep | 65536 | 32247012 | thread | 0 | ok | 18446744073709486080 | 131072 | 393220 | 262148 | 32247012 | 1048576 | 65536 | 65536 | 0 |
| matrix | deep | 65536 | 32247012 | wide | 17 | ok | 18446744073709486080 | 131072 | 393220 | 262148 | 31198436 | 0 | 65536 | 65536 | 0 |
| matrix | missing | 65537 | full | thread | 0 | ok | 18446462603027742720 | 65538 | 393226 | 262152 | 36441560 | 1048592 | 65537 | 1 | 65536 |
| matrix | missing | 65537 | full | wide | 17 | ok | 18446462603027742720 | 65538 | 393226 | 262152 | 35392968 | 0 | 65537 | 1 | 65536 |
| matrix | deep | 65537 | full | thread | 0 | ok | 18446744073709551615 | 131074 | 393226 | 262152 | 36441560 | 1048592 | 65537 | 65537 | 0 |
| matrix | deep | 65537 | full | wide | 17 | ok | 18446744073709551615 | 131074 | 393226 | 262152 | 35392968 | 0 | 65537 | 65537 | 0 |

## Compact YAGO

Every request contributes to attempts, including memory and timeout failures.

| Panel | Plan | OK | Attempts | Memory | Timeouts |
| --- | --- | --- | --- | --- | --- |
| classes | contact-thread | 728 | 736 | 8 | 0 |
| classes | contact-wide | 728 | 736 | 8 | 0 |
| 64 | contact-thread | 64 | 64 | 0 | 0 |
| 64 | contact-wide | 64 | 64 | 0 | 0 |
| 128 | contact-thread | 64 | 64 | 0 | 0 |
| 128 | contact-wide | 64 | 64 | 0 | 0 |

The next table uses only the first successful matched embedded call at index zero.
Lower counts labels with reduced charge. Delta sums per-query peak differences
in bytes. It is not a simultaneous resident measurement.

| Panel | Sweep | Bits | Labels | Jobs | Lower | Delta |
| --- | --- | --- | --- | --- | --- | --- |
| classes | column | 16 | 81 | 39 | 0 | 0 |
| classes | row | 16 | 81 | 34 | 0 | 0 |
| 64 | column | 16 | 6 | 0 | 0 | 0 |
| 64 | column | 18 | 2 | 1 | 2 | 1384416 |
| 64 | row | 16 | 6 | 1 | 0 | 0 |
| 64 | row | 18 | 2 | 1 | 1 | 651680 |
| 128 | column | 16 | 6 | 0 | 0 | 0 |
| 128 | column | 18 | 2 | 1 | 2 | 1384416 |
| 128 | row | 16 | 6 | 1 | 0 | 0 |
| 128 | row | 18 | 2 | 1 | 1 | 651680 |

All matched 128 MiB degree controls follow. Heap and peak are bytes, ordered
by 16-bit control then wider candidate. Both preserve the same ordered decisions.

| Label | Sweep | Bits | Opened | Columns | Events | Visits | Jobs | Thread-Heap | Wide-Heap | Thread-Peak | Wide-Peak |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| neighbors-in-in | column | 16 | 7729 | 7729 | 55602 | 4967 | 0 | 0 | 0 | 2202912 | 2202912 |
| neighbors-in-in | row | 16 | 642 | 7729 | 55602 | 4962 | 0 | 0 | 0 | 2520848 | 2520848 |
| neighbors-in-out | column | 16 | 504 | 1824 | 11556 | 642 | 0 | 0 | 0 | 918736 | 918736 |
| neighbors-in-out | row | 16 | 504 | 1824 | 11556 | 642 | 0 | 0 | 0 | 918736 | 918736 |
| neighbors-out-in | column | 16 | 7729 | 1824 | 66828 | 7179 | 0 | 0 | 0 | 1062516 | 1062516 |
| neighbors-out-in | row | 16 | 7729 | 1824 | 66828 | 7179 | 0 | 0 | 0 | 1062516 | 1062516 |
| neighbors-out-out | column | 16 | 642 | 1824 | 11556 | 855 | 0 | 0 | 0 | 646300 | 646300 |
| neighbors-out-out | row | 16 | 1824 | 1824 | 11556 | 866 | 0 | 0 | 0 | 559384 | 559384 |
| subClassOf-in-in | column | 16 | 40730 | 40730 | 2411736 | 78138 | 0 | 0 | 0 | 18296652 | 18296652 |
| subClassOf-in-in | row | 16 | 40729 | 40730 | 2411736 | 81630 | 1 | 0 | 0 | 19914928 | 19914928 |
| subClassOf-in-out | column | 16 | 40729 | 40730 | 2411736 | 53478 | 0 | 0 | 0 | 22146164 | 22146164 |
| subClassOf-in-out | row | 16 | 40729 | 40730 | 2411736 | 53478 | 0 | 0 | 0 | 22146164 | 22146164 |
| subClassOf-out-in | column | 18 | 132877 | 40730 | 7394258 | 294340 | 1 | 651680 | 0 | 25727352 | 25075672 |
| subClassOf-out-in | row | 18 | 132877 | 40730 | 7394258 | 294340 | 1 | 651680 | 0 | 25727352 | 25075672 |
| subClassOf-out-out | column | 18 | 40729 | 132877 | 7103362 | 165024 | 0 | 2126032 | 0 | 50384248 | 49651512 |
| subClassOf-out-out | row | 18 | 132877 | 132877 | 7103362 | 165228 | 0 | 2126032 | 0 | 47816504 | 47816504 |

RSS and charged bytes are distinct maxima. Rate counts verified requests
per elapsed second. Latency uses nearest-rank milliseconds for matched
successes with shared filesystem caches. This host was available to other processes.

Class workers have no separate RSS sample. Degree labels identify the memory limit in MiB.

| Panel | MiB | Mode | Sweep | Plan | OK | Attempts | Memory | Timeouts | RSS | Charge | Matched | Rate | p50 | p95 | p99 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| classes | 128 | http | column | contact-thread | 182 | 184 | 2 | 0 | — | 5508048 | 182 | 172.316 | 1.288 | 22.139 | 162.644 |
| classes | 128 | http | row | contact-thread | 182 | 184 | 2 | 0 | — | 5508048 | 182 | 174.031 | 1.316 | 22.377 | 156.639 |
| classes | 128 | http | column | contact-wide | 182 | 184 | 2 | 0 | — | 5508048 | 182 | 156.435 | 1.352 | 23.111 | 154.689 |
| classes | 128 | http | row | contact-wide | 182 | 184 | 2 | 0 | — | 5508048 | 182 | 163.844 | 1.483 | 25.556 | 159.248 |
| classes | 128 | ids | column | contact-thread | 182 | 184 | 2 | 0 | — | 5508048 | 182 | 185.122 | 0.913 | 21.292 | 158.796 |
| classes | 128 | ids | row | contact-thread | 182 | 184 | 2 | 0 | — | 5508048 | 182 | 190.856 | 0.737 | 21.558 | 157.113 |
| classes | 128 | ids | column | contact-wide | 182 | 184 | 2 | 0 | — | 5508048 | 182 | 205.936 | 0.649 | 19.067 | 157.579 |
| classes | 128 | ids | row | contact-wide | 182 | 184 | 2 | 0 | — | 5508048 | 182 | 192.805 | 0.788 | 21.259 | 156.490 |
| 64 | 64 | ids | row | contact-thread | 16 | 16 | 0 | 0 | 72138752 | 47816504 | 16 | 1.292 | 21.880 | 2419.000 | 2419.000 |
| 64 | 64 | http | row | contact-thread | 16 | 16 | 0 | 0 | 73629696 | 47816504 | 16 | 1.330 | 22.708 | 2380.058 | 2380.058 |
| 64 | 64 | http | column | contact-thread | 16 | 16 | 0 | 0 | 75563008 | 50384248 | 16 | 1.192 | 30.719 | 2600.205 | 2600.205 |
| 64 | 64 | ids | column | contact-thread | 16 | 16 | 0 | 0 | 66502656 | 50384248 | 16 | 1.318 | 25.165 | 2420.644 | 2420.644 |
| 64 | 64 | ids | row | contact-wide | 16 | 16 | 0 | 0 | 67928064 | 47816504 | 16 | 1.186 | 24.304 | 2876.017 | 2876.017 |
| 64 | 64 | http | row | contact-wide | 16 | 16 | 0 | 0 | 78659584 | 47816504 | 16 | 1.091 | 35.239 | 2924.259 | 2924.259 |
| 64 | 64 | http | column | contact-wide | 16 | 16 | 0 | 0 | 73793536 | 49651512 | 16 | 1.179 | 21.125 | 2715.241 | 2715.241 |
| 64 | 64 | ids | column | contact-wide | 16 | 16 | 0 | 0 | 66912256 | 49651512 | 16 | 1.294 | 20.309 | 2384.871 | 2384.871 |
| 128 | 128 | ids | row | contact-thread | 16 | 16 | 0 | 0 | 75382784 | 47816504 | 16 | 1.328 | 21.800 | 2466.771 | 2466.771 |
| 128 | 128 | http | row | contact-thread | 16 | 16 | 0 | 0 | 71729152 | 47816504 | 16 | 1.314 | 22.369 | 2654.485 | 2654.485 |
| 128 | 128 | http | column | contact-thread | 16 | 16 | 0 | 0 | 72417280 | 50384248 | 16 | 1.293 | 19.856 | 2548.063 | 2548.063 |
| 128 | 128 | ids | column | contact-thread | 16 | 16 | 0 | 0 | 70123520 | 50384248 | 16 | 1.400 | 18.456 | 2249.428 | 2249.428 |
| 128 | 128 | ids | row | contact-wide | 16 | 16 | 0 | 0 | 65781760 | 47816504 | 16 | 1.362 | 21.394 | 2510.785 | 2510.785 |
| 128 | 128 | http | row | contact-wide | 16 | 16 | 0 | 0 | 68157440 | 47816504 | 16 | 1.167 | 28.273 | 3166.698 | 3166.698 |
| 128 | 128 | http | column | contact-wide | 16 | 16 | 0 | 0 | 69877760 | 49651512 | 16 | 1.455 | 17.411 | 2299.099 | 2299.099 |
| 128 | 128 | ids | column | contact-wide | 16 | 16 | 0 | 0 | 67452928 | 49651512 | 16 | 1.556 | 16.822 | 2033.093 | 2033.093 |

Each worker receives two consecutive calls per label. The next table
keeps labels completed on both calls without a restart under every arm.
The first call can benefit from earlier labels and filesystem caches.
Values are milliseconds. F and R denote first and repeated calls.

| Panel | Mode | Sweep | Plan | Labels | F50 | F95 | F99 | R50 | R95 | R99 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| classes | ids | row | contact-thread | 91 | 0.872 | 23.369 | 166.879 | 0.693 | 21.558 | 157.113 |
| classes | ids | row | contact-wide | 91 | 0.880 | 22.958 | 161.264 | 0.754 | 21.259 | 156.490 |
| classes | ids | column | contact-thread | 91 | 0.995 | 23.154 | 158.875 | 0.789 | 21.292 | 158.796 |
| classes | ids | column | contact-wide | 91 | 0.735 | 20.279 | 160.734 | 0.639 | 19.067 | 157.579 |
| classes | http | row | contact-thread | 91 | 1.386 | 23.914 | 161.168 | 1.224 | 22.377 | 156.639 |
| classes | http | row | contact-wide | 91 | 1.558 | 26.640 | 161.779 | 1.470 | 25.556 | 159.248 |
| classes | http | column | contact-thread | 91 | 1.407 | 23.811 | 162.644 | 1.269 | 22.139 | 165.203 |
| classes | http | column | contact-wide | 91 | 1.492 | 25.017 | 182.072 | 1.274 | 23.111 | 154.689 |
| 64 | ids | row | contact-thread | 8 | 21.076 | 2396.940 | 2396.940 | 21.880 | 2419.000 | 2419.000 |
| 64 | ids | row | contact-wide | 8 | 22.664 | 2555.249 | 2555.249 | 24.304 | 2876.017 | 2876.017 |
| 64 | ids | column | contact-thread | 8 | 21.211 | 2376.836 | 2376.836 | 25.165 | 2420.644 | 2420.644 |
| 64 | ids | column | contact-wide | 8 | 20.309 | 2384.871 | 2384.871 | 20.250 | 2373.173 | 2373.173 |
| 64 | http | row | contact-thread | 8 | 22.708 | 2367.730 | 2367.730 | 21.896 | 2380.058 | 2380.058 |
| 64 | http | row | contact-wide | 8 | 30.982 | 2924.259 | 2924.259 | 35.239 | 2835.451 | 2835.451 |
| 64 | http | column | contact-thread | 8 | 29.705 | 2587.869 | 2587.869 | 30.719 | 2600.205 | 2600.205 |
| 64 | http | column | contact-wide | 8 | 20.819 | 2715.241 | 2715.241 | 21.125 | 2708.471 | 2708.471 |
| 128 | ids | row | contact-thread | 8 | 21.800 | 2466.771 | 2466.771 | 20.241 | 2381.077 | 2381.077 |
| 128 | ids | row | contact-wide | 8 | 20.161 | 2209.593 | 2209.593 | 21.394 | 2510.785 | 2510.785 |
| 128 | ids | column | contact-thread | 8 | 18.448 | 2249.428 | 2249.428 | 18.456 | 2152.565 | 2152.565 |
| 128 | ids | column | contact-wide | 8 | 16.784 | 2033.093 | 2033.093 | 16.822 | 1939.025 | 1939.025 |
| 128 | http | row | contact-thread | 8 | 22.369 | 2654.485 | 2654.485 | 21.439 | 2407.988 | 2407.988 |
| 128 | http | row | contact-wide | 8 | 22.756 | 2943.099 | 2943.099 | 28.273 | 3166.698 | 3166.698 |
| 128 | http | column | contact-thread | 8 | 19.856 | 2399.441 | 2399.441 | 18.651 | 2548.063 | 2548.063 |
| 128 | http | column | contact-wide | 8 | 17.411 | 2299.099 | 2299.099 | 17.186 | 2077.709 | 2077.709 |
