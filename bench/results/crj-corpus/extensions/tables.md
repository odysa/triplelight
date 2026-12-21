# WDBench subgroup tables

Source [verified report](summary.json) with SHA-256 `ed28c5d839de0f16b9eb11f3cd8126e6cba7167306fdb05d74b4e10d67d49b71`.

HDT counts complete typed answers. Count-only observations remain failures. Peaks are maxima over cgroup lifetimes. Read B sums measured request deltas, with ? for missing samples. Wall s includes all requests, including failures. Outer rates include initialization, restarts, checking and teardown.

Diagnostic traversal totals include every eligible batch, even on a failed query. Each batch counts its own distinct pairs. Peak CRJ bytes are tracked reservations. Scheduler time is the instrumented interval after subtracting probe time. Other producers have different meters. An absent traversal row means no eligible batch was observed. Only a full prefix match can report Events/OPT.

Each timed pair uses only IDs with all calls complete on both arms. Nearest-rank percentiles use the embedded ID clock or HTTP exchange clock. Exchange/s uses those same calls and their request wall times. Ratios divide control by treatment, so values above one favor treatment. Ranges span all choices in both blocks, keeping one whole launch per arm or dropping one common query. They measure sensitivity. Losses list slower treatment medians in milliseconds. A dash indicates an empty set or an undefined ratio.

The transition table retains every assigned slot in each comparison. Δ is treatment minus control request wall time in seconds. Changed history counts differing process generations or request positions. The report retains exact nanoseconds and all IDs.

Wait Δ sums restricted waits, charging each failed slot the entire horizon. The two intervals allow the shared unmeasured job time to fall on restart recipients or on any first request. These are allocation bounds. The final column gives the earliest integer deadline from which one arm wins strictly for all longer deadlines through the horizon, under every allocation to first requests. A dash means the full horizon has no such winner. The report keeps earlier intervals of advantage for either arm.

## Matching embedded and HTTP slots

Only corresponding assignments are paired. A typed match requires both bags to match the independent result. The row sum counts repetitions. Status transitions run from embedded IDs to HTTP. Each interface retains its own timing denominator.

| Phase | Arm | Pairs | Typed matches | Rows | Changed | Transitions |
| --- | --- | --- | --- | --- | --- | --- |
| additional | main | 5 | 0 | 0 | 0 | memory_limit→memory_limit 5 |
| additional | disabled | 5 | 0 | 0 | 0 | memory_limit→memory_limit 5 |
| additional | support-scalar | 5 | 3 | 1445 | 0 | ok→ok 3, memory_limit→memory_limit 2 |
| additional | support-bits | 5 | 3 | 1445 | 0 | ok→ok 3, memory_limit→memory_limit 2 |
| additional | closed-domain | 5 | 1 | 92 | 0 | memory_limit→memory_limit 4, ok→ok 1 |
| additional | closed-vertices | 5 | 1 | 92 | 0 | memory_limit→memory_limit 4, ok→ok 1 |
| additional | closed-components | 5 | 1 | 92 | 0 | memory_limit→memory_limit 4, ok→ok 1 |
| additional | integrated | 5 | 4 | 1537 | 0 | ok→ok 4, memory_limit→memory_limit 1 |
| answers | main | 15 | 10 | 732075 | 0 | ok→ok 10, memory_limit→memory_limit 5 |
| answers | auto | 15 | 10 | 732075 | 0 | ok→ok 10, memory_limit→memory_limit 5 |
| answers | integrated | 15 | 14 | 733612 | 0 | ok→ok 14, memory_limit→memory_limit 1 |
| filtered | support-scalar | 20 | 12 | 5780 | 0 | ok→ok 12, memory_limit→memory_limit 8 |
| filtered | support-bits | 20 | 12 | 5780 | 0 | ok→ok 12, memory_limit→memory_limit 8 |
| filtered | closed-domain | 20 | 4 | 368 | 0 | memory_limit→memory_limit 16, ok→ok 4 |
| filtered | closed-vertices | 20 | 4 | 368 | 0 | memory_limit→memory_limit 16, ok→ok 4 |
| filtered | closed-components | 20 | 4 | 368 | 0 | memory_limit→memory_limit 16, ok→ok 4 |
| timing | main | 60 | 36 | 88328 | 0 | ok→ok 36, timeout→timeout 4, memory_limit→memory_limit 20 |
| timing | disabled | 60 | 36 | 88328 | 0 | ok→ok 36, timeout→timeout 4, memory_limit→memory_limit 20 |
| timing | auto | 60 | 36 | 88328 | 4 | ok→ok 36, oversized_rows→oversized_bytes 4, memory_limit→memory_limit 20 |
| timing | integrated | 60 | 52 | 94476 | 4 | ok→ok 52, oversized_rows→oversized_bytes 4, memory_limit→memory_limit 4 |

## additional-crj6-crj9-ids

40 slots over 65 s, 0.6154 attempts/s, 0.2000 typed/s, 8 starts. Time outside requests was 41.237 s (±1 s).

| Arm | HDT / slots | Failures | Count only | Starts / restarts | OOM kills | Peak MiB | Read B | Wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| main | 0/5 | memory_limit 5 | 0 | 1/0 | 0 | 3305.0 | 0 | 2.893 |
| disabled | 0/5 | memory_limit 5 | 0 | 1/0 | 0 | 3497.4 | 0 | 2.672 |
| support-scalar | 3/5 | memory_limit 2 | 0 | 1/0 | 0 | 3493.7 | 0 | 2.722 |
| support-bits | 3/5 | memory_limit 2 | 0 | 1/0 | 0 | 3340.1 | 0 | 2.798 |
| closed-domain | 1/5 | memory_limit 4 | 0 | 1/0 | 0 | 3519.0 | 20480 | 3.142 |
| closed-vertices | 1/5 | memory_limit 4 | 0 | 1/0 | 0 | 3554.5 | 0 | 3.206 |
| closed-components | 1/5 | memory_limit 4 | 0 | 1/0 | 0 | 3530.0 | 0 | 3.114 |
| integrated | 4/5 | memory_limit 1 | 0 | 1/0 | 0 | 3543.2 | 0 | 3.215 |

| Arm | Eligible | Fallback | Demands | Pairs | Events | Edges | Seeks | Rounds | Scheduler ms | Probe ms | CRJ peak MiB | Events/OPT |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| closed-domain | 1 | 0 | 18587 | 18246 | 5398 | 3057 | 5398 | 2699 | 3.290 | 3.905 | 2.236 | — |
| closed-vertices | 1 | 0 | 92 | 92 | 204 | 200 | 204 | 102 | 0.054 | 0.189 | 0.024 | — |

## additional-crj6-crj9-http

40 slots over 65 s, 0.6154 attempts/s, 0.2000 typed/s, 8 starts. Time outside requests was 41.294 s (±1 s).

| Arm | HDT / slots | Failures | Count only | Starts / restarts | OOM kills | Peak MiB | Read B | Wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| main | 0/5 | memory_limit 5 | 0 | 1/0 | 0 | 3503.2 | 0 | 2.551 |
| disabled | 0/5 | memory_limit 5 | 0 | 1/0 | 0 | 3436.7 | 0 | 2.693 |
| support-scalar | 3/5 | memory_limit 2 | 0 | 1/0 | 0 | 3493.9 | 0 | 2.886 |
| support-bits | 3/5 | memory_limit 2 | 0 | 1/0 | 0 | 3511.5 | 0 | 2.820 |
| closed-domain | 1/5 | memory_limit 4 | 0 | 1/0 | 0 | 3406.2 | 0 | 3.241 |
| closed-vertices | 1/5 | memory_limit 4 | 0 | 1/0 | 0 | 3511.6 | 0 | 3.113 |
| closed-components | 1/5 | memory_limit 4 | 0 | 1/0 | 0 | 3495.4 | 0 | 3.203 |
| integrated | 4/5 | memory_limit 1 | 0 | 1/0 | 0 | 3446.3 | 0 | 3.200 |

| Arm | Eligible | Fallback | Demands | Pairs | Events | Edges | Seeks | Rounds | Scheduler ms | Probe ms | CRJ peak MiB | Events/OPT |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| closed-domain | 1 | 0 | 18587 | 18246 | 5398 | 3057 | 5398 | 2699 | 6.852 | 4.250 | 2.236 | — |
| closed-vertices | 1 | 0 | 92 | 92 | 204 | 200 | 204 | 102 | 0.265 | 0.244 | 0.024 | — |

## answers-crj6-crj9-ids

45 slots over 311 s, 0.1447 attempts/s, 0.1093 typed/s, 3 starts. Time outside requests was 52.203 s (±1 s).

| Arm | HDT / slots | Failures | Count only | Starts / restarts | OOM kills | Peak MiB | Read B | Wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| main | 10/15 | memory_limit 5 | 0 | 1/0 | 0 | 7396.8 | 0 | 227.951 |
| auto | 10/15 | memory_limit 5 | 0 | 1/0 | 0 | 6808.9 | 0 | 14.824 |
| integrated | 14/15 | memory_limit 1 | 0 | 1/0 | 0 | 6854.9 | 126976 | 16.022 |

| Arm | Eligible | Fallback | Demands | Pairs | Events | Edges | Seeks | Rounds | Scheduler ms | Probe ms | CRJ peak MiB | Events/OPT |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| auto | 10 | 0 | 27227058 | 416443 | 666578 | 413589 | 666578 | 333289 | 316.235 | 349.268 | 30.750 | — |
| integrated | 9 | 0 | 27225828 | 415267 | 666220 | 413308 | 666220 | 333110 | 309.899 | 327.233 | 30.750 | — |

## timing-crj6-crj9-ids

240 slots over 1055 s, 0.2275 attempts/s, 0.1517 typed/s, 16 starts. Time outside requests was 88.136 s (±1 s).

| Arm | HDT / slots | Failures | Count only | Starts / restarts | OOM kills | Peak MiB | Read B | Wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| main | 36/60 | timeout 4, memory_limit 20 | 0 | 4/0 | 0 | 4201.9 | 0 | 434.482 |
| disabled | 36/60 | timeout 4, memory_limit 20 | 0 | 4/0 | 0 | 4283.7 | 0 | 436.059 |
| auto | 36/60 | oversized_rows 4, memory_limit 20 | 4 | 4/0 | 0 | 4172.2 | 0 | 47.525 |
| integrated | 52/60 | oversized_rows 4, memory_limit 4 | 4 | 4/0 | 0 | 4223.2 | 0 | 48.798 |

| Control/treatment | Common IDs | Block ratios | One launch | Drop one ID | Losses (ms) |
| --- | --- | --- | --- | --- | --- |
| main/disabled | 9 | 0.9911, 1.0010 | 0.969649–1.022083 | 0.984650–1.006971 | c2rpqs/129 (+76.101), c2rpqs/133 (+13.599), c2rpqs/125 (+49.238), c2rpqs/126 (+1.086), c2rpqs/124 (+11.191), c2rpqs/132 (+196.172), c2rpqs/123 (+20.570) |
| disabled/auto | 9 | 3.9809, 4.0823 | 3.942767–4.188766 | 3.366132–4.842518 | c2rpqs/127 (+5.916) |
| auto/integrated | 9 | 1.0611, 1.1456 | 1.027102–1.178512 | 0.992634–1.169100 | c2rpqs/129 (+9.161), c2rpqs/133 (+26.804), c2rpqs/124 (+15.533), c2rpqs/132 (+3.510) |
| main/integrated | 9 | 4.1865, 4.6816 | 4.005519–4.795333 | 3.468164–5.654047 | c2rpqs/124 (+6.593) |

| Control/treatment | Δ s | Changed history | Status transitions, count (Δ s) |
| --- | --- | --- | --- |
| main/disabled | +1.5768 | 0 | ok→ok 36 (+1.3504), timeout→timeout 4 (+0.0206), memory_limit→memory_limit 20 (+0.2057) |
| disabled/auto | -388.5344 | 0 | ok→ok 36 (-153.9379), timeout→oversized_rows 4 (-234.5930), memory_limit→memory_limit 20 (-0.0035) |
| auto/integrated | +1.2735 | 0 | ok→ok 36 (-0.3872), oversized_rows→oversized_rows 4 (+0.2670), memory_limit→ok 16 (+1.5708), memory_limit→memory_limit 4 (-0.1770) |
| main/integrated | -385.6841 | 0 | ok→ok 36 (-152.9747), timeout→oversized_rows 4 (-234.3054), memory_limit→ok 16 (+1.5728), memory_limit→memory_limit 4 (+0.0232) |

| Control/treatment | Slots | Horizon s | Wait Δ s | With restarts s | All starts s | Advantage through horizon from ns |
| --- | --- | --- | --- | --- | --- | --- |
| main/disabled | 60 | 60 | +1.3504 | [+1.3504, +1.3504] | [-87.7855, +90.4863] | — |
| disabled/auto | 60 | 60 | -153.9379 | [-153.9379, -153.9379] | [-243.0738, -64.8020] | treatment from 1,124,367,423 |
| auto/integrated | 60 | 60 | -958.7589 | [-958.7589, -958.7589] | [-1047.8948, -869.6230] | treatment from 463,814 |
| main/integrated | 60 | 60 | -1111.3464 | [-1111.3464, -1111.3464] | [-1200.4823, -1022.2105] | treatment from 463,814 |

| Pair | Arm | Calls | p50 ms | p95 ms | p99 ms | Exchange/s |
| --- | --- | --- | --- | --- | --- | --- |
| main/disabled | main | 36 | 1625.734 | 10845.036 | 10892.327 | 0.1959 |
| main/disabled | disabled | 36 | 1594.382 | 10889.839 | 10972.278 | 0.1945 |
| disabled/auto | disabled | 36 | 1594.382 | 10889.839 | 10972.278 | 0.1945 |
| disabled/auto | auto | 36 | 766.113 | 1603.141 | 1674.233 | 1.1556 |
| auto/integrated | auto | 36 | 766.113 | 1603.141 | 1674.233 | 1.1556 |
| auto/integrated | integrated | 36 | 768.745 | 1553.693 | 1650.092 | 1.1702 |
| main/integrated | main | 36 | 1625.734 | 10845.036 | 10892.327 | 0.1959 |
| main/integrated | integrated | 36 | 768.745 | 1553.693 | 1650.092 | 1.1702 |

## filtered-crj6-crj9-ids

100 slots over 159 s, 0.6289 attempts/s, 0.2264 typed/s, 20 starts. Time outside requests was 100.917 s (±1 s).

| Arm | HDT / slots | Failures | Count only | Starts / restarts | OOM kills | Peak MiB | Read B | Wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| support-scalar | 12/20 | memory_limit 8 | 0 | 4/0 | 0 | 3514.3 | 0 | 10.922 |
| support-bits | 12/20 | memory_limit 8 | 0 | 4/0 | 0 | 3522.3 | 0 | 10.589 |
| closed-domain | 4/20 | memory_limit 16 | 0 | 4/0 | 0 | 3481.2 | 0 | 12.316 |
| closed-vertices | 4/20 | memory_limit 16 | 0 | 4/0 | 0 | 3503.3 | 0 | 12.104 |
| closed-components | 4/20 | memory_limit 16 | 0 | 4/0 | 0 | 3500.0 | 0 | 12.153 |

| Control/treatment | Common IDs | Block ratios | One launch | Drop one ID | Losses (ms) |
| --- | --- | --- | --- | --- | --- |
| support-scalar/support-bits | 3 | 0.9169, 0.9621 | 0.872429–0.975535 | 0.858161–0.989074 | c2rpqs/152 (+0.606), c2rpqs/273 (+0.344), c2rpqs/6 (+0.037) |
| closed-domain/closed-vertices | 1 | 1.0296, 1.0147 | 0.984416–1.046783 | — | — |
| closed-vertices/closed-components | 1 | 1.0114, 1.0174 | 0.981441–1.053780 | — | — |
| closed-domain/closed-components | 1 | 1.0414, 1.0323 | 1.024545–1.058741 | — | — |

| Control/treatment | Δ s | Changed history | Status transitions, count (Δ s) |
| --- | --- | --- | --- |
| support-scalar/support-bits | +0.0048 | 0 | ok→ok 12 (+0.0048) |
| closed-domain/closed-vertices | -0.0329 | 0 | ok→ok 4 (-0.0329) |
| closed-vertices/closed-components | -0.0212 | 0 | ok→ok 4 (-0.0212) |
| closed-domain/closed-components | -0.0541 | 0 | ok→ok 4 (-0.0541) |

| Control/treatment | Slots | Horizon s | Wait Δ s | With restarts s | All starts s | Advantage through horizon from ns |
| --- | --- | --- | --- | --- | --- | --- |
| support-scalar/support-bits | 12 | 60 | +0.0048 | [+0.0048, +0.0048] | [-101.9123, +101.9218] | — |
| closed-domain/closed-vertices | 4 | 60 | -0.0329 | [-0.0329, -0.0329] | [-0.0329, -0.0329] | treatment from 360,326,091 |
| closed-vertices/closed-components | 4 | 60 | -0.0212 | [-0.0212, -0.0212] | [-0.0212, -0.0212] | treatment from 365,928,142 |
| closed-domain/closed-components | 4 | 60 | -0.0541 | [-0.0541, -0.0541] | [-0.0541, -0.0541] | treatment from 363,031,364 |

| Pair | Arm | Calls | p50 ms | p95 ms | p99 ms | Exchange/s |
| --- | --- | --- | --- | --- | --- | --- |
| support-scalar/support-bits | support-scalar | 12 | 11.414 | 14.781 | 14.781 | 104.1145 |
| support-scalar/support-bits | support-bits | 12 | 11.760 | 15.637 | 15.637 | 99.9770 |
| closed-domain/closed-vertices | closed-domain | 4 | 374.321 | 381.629 | 381.629 | 2.6315 |
| closed-domain/closed-vertices | closed-vertices | 4 | 368.395 | 379.711 | 379.711 | 2.6898 |
| closed-vertices/closed-components | closed-vertices | 4 | 368.395 | 379.711 | 379.711 | 2.6898 |
| closed-vertices/closed-components | closed-components | 4 | 360.455 | 369.651 | 369.651 | 2.7286 |
| closed-domain/closed-components | closed-domain | 4 | 374.321 | 381.629 | 381.629 | 2.6315 |
| closed-domain/closed-components | closed-components | 4 | 360.455 | 369.651 | 369.651 | 2.7286 |

## answers-crj6-crj9-http

45 slots over 306 s, 0.1471 attempts/s, 0.1111 typed/s, 3 starts. Time outside requests was 52.962 s (±1 s).

| Arm | HDT / slots | Failures | Count only | Starts / restarts | OOM kills | Peak MiB | Read B | Wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| main | 10/15 | memory_limit 5 | 0 | 1/0 | 0 | 7336.5 | 0 | 224.381 |
| auto | 10/15 | memory_limit 5 | 0 | 1/0 | 0 | 6959.9 | 0 | 14.130 |
| integrated | 14/15 | memory_limit 1 | 0 | 1/0 | 0 | 6919.4 | 0 | 14.526 |

| Arm | Eligible | Fallback | Demands | Pairs | Events | Edges | Seeks | Rounds | Scheduler ms | Probe ms | CRJ peak MiB | Events/OPT |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| auto | 10 | 0 | 27227058 | 416443 | 666578 | 413589 | 666578 | 333289 | 291.380 | 319.013 | 30.750 | — |
| integrated | 9 | 0 | 27225828 | 415267 | 666220 | 413308 | 666220 | 333110 | 280.224 | 292.543 | 30.750 | — |

## timing-crj6-crj9-http

240 slots over 1127 s, 0.2130 attempts/s, 0.1420 typed/s, 24 starts. Time outside requests was 135.319 s (±1 s).

| Arm | HDT / slots | Failures | Count only | Starts / restarts | OOM kills | Peak MiB | Read B | Wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| main | 36/60 | timeout 4, memory_limit 20 | 0 | 4/0 | 0 | 4337.9 | 0 | 442.213 |
| disabled | 36/60 | timeout 4, memory_limit 20 | 0 | 4/0 | 0 | 4286.1 | 0 | 441.632 |
| auto | 36/60 | oversized_bytes 4, memory_limit 20 | 0 | 8/4 | 0 | 3925.9 | 0 | 53.222 |
| integrated | 52/60 | oversized_bytes 4, memory_limit 4 | 0 | 8/4 | 0 | 3917.3 | 0 | 54.615 |

| Control/treatment | Common IDs | Block ratios | One launch | Drop one ID | Losses (ms) |
| --- | --- | --- | --- | --- | --- |
| main/disabled | 9 | 1.0146, 0.9971 | 0.971736–1.054223 | 0.988216–1.022528 | c2rpqs/133 (+205.468), c2rpqs/125 (+31.063), c2rpqs/126 (+10.207), c2rpqs/124 (+25.514), c2rpqs/132 (+84.630), c2rpqs/123 (+14.698) |
| disabled/auto | 9 | 3.7547, 3.8654 | 3.634777–3.952646 | 3.165541–4.682152 | c2rpqs/124 (+115.358), c2rpqs/127 (+75.701) |
| auto/integrated | 9 | 1.1082, 1.0270 | 0.987616–1.148679 | 0.971666–1.125941 | c2rpqs/125 (+30.760), c2rpqs/123 (+28.189) |
| main/integrated | 9 | 4.2220, 3.9582 | 3.810983–4.401585 | 3.305142–5.204904 | c2rpqs/124 (+138.096) |

| Control/treatment | Δ s | Changed history | Status transitions, count (Δ s) |
| --- | --- | --- | --- |
| main/disabled | -0.5813 | 0 | ok→ok 36 (+0.1058), timeout→timeout 4 (-0.0021), memory_limit→memory_limit 20 (-0.6850) |
| disabled/auto | -388.4099 | 36 | ok→ok 36 (-155.9678), timeout→oversized_bytes 4 (-232.0887), memory_limit→memory_limit 20 (-0.3534) |
| auto/integrated | +1.3931 | 0 | ok→ok 36 (-0.5392), oversized_bytes→oversized_bytes 4 (+0.1554), memory_limit→ok 16 (+1.6674), memory_limit→memory_limit 4 (+0.1095) |
| main/integrated | -387.5980 | 36 | ok→ok 36 (-156.4011), timeout→oversized_bytes 4 (-231.9354), memory_limit→ok 16 (+1.6005), memory_limit→memory_limit 4 (-0.8620) |

| Control/treatment | Slots | Horizon s | Wait Δ s | With restarts s | All starts s | Advantage through horizon from ns |
| --- | --- | --- | --- | --- | --- | --- |
| main/disabled | 60 | 60 | +0.1058 | [+0.1058, +0.1058] | [-136.2134, +136.4251] | — |
| disabled/auto | 60 | 60 | -155.9678 | [-155.9678, -19.6485] | [-292.2870, -19.6485] | treatment from 1,590,857,763 |
| auto/integrated | 60 | 60 | -958.8012 | [-1095.1204, -822.4819] | [-1095.1204, -822.4819] | treatment from 1,052,123 |
| main/integrated | 60 | 60 | -1114.6631 | [-1114.6631, -978.3439] | [-1250.9824, -978.3439] | treatment from 1,052,123 |

| Pair | Arm | Calls | p50 ms | p95 ms | p99 ms | Exchange/s |
| --- | --- | --- | --- | --- | --- | --- |
| main/disabled | main | 36 | 1861.893 | 11193.332 | 11772.626 | 0.1896 |
| main/disabled | disabled | 36 | 1855.908 | 11270.548 | 11392.225 | 0.1895 |
| disabled/auto | disabled | 36 | 1855.908 | 11270.548 | 11392.225 | 0.1895 |
| disabled/auto | auto | 36 | 808.198 | 1829.924 | 1963.569 | 1.0572 |
| auto/integrated | auto | 36 | 808.198 | 1829.924 | 1963.569 | 1.0572 |
| auto/integrated | integrated | 36 | 823.453 | 1795.715 | 1825.553 | 1.0742 |
| main/integrated | main | 36 | 1861.893 | 11193.332 | 11772.626 | 0.1896 |
| main/integrated | integrated | 36 | 823.453 | 1795.715 | 1825.553 | 1.0742 |

## filtered-crj6-crj9-http

100 slots over 164 s, 0.6098 attempts/s, 0.2195 typed/s, 20 starts. Time outside requests was 103.694 s (±1 s).

| Arm | HDT / slots | Failures | Count only | Starts / restarts | OOM kills | Peak MiB | Read B | Wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| support-scalar | 12/20 | memory_limit 8 | 0 | 4/0 | 0 | 3537.4 | 0 | 11.214 |
| support-bits | 12/20 | memory_limit 8 | 0 | 4/0 | 0 | 3530.9 | 0 | 11.064 |
| closed-domain | 4/20 | memory_limit 16 | 0 | 4/0 | 0 | 3543.1 | 0 | 12.696 |
| closed-vertices | 4/20 | memory_limit 16 | 0 | 4/0 | 0 | 3548.9 | 0 | 12.674 |
| closed-components | 4/20 | memory_limit 16 | 0 | 4/0 | 0 | 3558.0 | 0 | 12.658 |

| Control/treatment | Common IDs | Block ratios | One launch | Drop one ID | Losses (ms) |
| --- | --- | --- | --- | --- | --- |
| support-scalar/support-bits | 3 | 0.9009, 1.0513 | 0.793579–1.090919 | 0.875362–1.082854 | c2rpqs/6 (+0.131) |
| closed-domain/closed-vertices | 1 | 1.0677, 0.9791 | 0.948520–1.136706 | — | — |
| closed-vertices/closed-components | 1 | 0.9966, 1.0594 | 0.935718–1.182841 | — | — |
| closed-domain/closed-components | 1 | 1.0641, 1.0372 | 0.957180–1.131097 | — | — |

| Control/treatment | Δ s | Changed history | Status transitions, count (Δ s) |
| --- | --- | --- | --- |
| support-scalar/support-bits | -0.0015 | 0 | ok→ok 12 (-0.0015) |
| closed-domain/closed-vertices | -0.0346 | 0 | ok→ok 4 (-0.0346) |
| closed-vertices/closed-components | -0.0413 | 0 | ok→ok 4 (-0.0413) |
| closed-domain/closed-components | -0.0758 | 0 | ok→ok 4 (-0.0758) |

| Control/treatment | Slots | Horizon s | Wait Δ s | With restarts s | All starts s | Advantage through horizon from ns |
| --- | --- | --- | --- | --- | --- | --- |
| support-scalar/support-bits | 12 | 60 | -0.0015 | [-0.0015, -0.0015] | [-104.6954, +104.6925] | — |
| closed-domain/closed-vertices | 4 | 60 | -0.0346 | [-0.0346, -0.0346] | [-0.0346, -0.0346] | treatment from 357,791,791 |
| closed-vertices/closed-components | 4 | 60 | -0.0413 | [-0.0413, -0.0413] | [-0.0413, -0.0413] | treatment from 339,688,005 |
| closed-domain/closed-components | 4 | 60 | -0.0758 | [-0.0758, -0.0758] | [-0.0758, -0.0758] | treatment from 339,688,005 |

| Pair | Arm | Calls | p50 ms | p95 ms | p99 ms | Exchange/s |
| --- | --- | --- | --- | --- | --- | --- |
| support-scalar/support-bits | support-scalar | 12 | 12.345 | 17.372 | 17.372 | 98.3072 |
| support-scalar/support-bits | support-bits | 12 | 12.083 | 17.039 | 17.039 | 99.4893 |
| closed-domain/closed-vertices | closed-domain | 4 | 384.052 | 406.555 | 406.555 | 2.5511 |
| closed-domain/closed-vertices | closed-vertices | 4 | 379.723 | 401.621 | 401.621 | 2.6087 |
| closed-vertices/closed-components | closed-vertices | 4 | 379.723 | 401.621 | 401.621 | 2.6087 |
| closed-vertices/closed-components | closed-components | 4 | 371.731 | 397.987 | 397.987 | 2.6808 |
| closed-domain/closed-components | closed-domain | 4 | 384.052 | 406.555 | 406.555 | 2.5511 |
| closed-domain/closed-components | closed-components | 4 | 371.731 | 397.987 | 397.987 | 2.6808 |
