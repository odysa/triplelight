# WDBench subgroup tables

Source [verified report](summary.json) with SHA-256 `e82ffc14fc7b45d673efbb81e6a9e0fd9818e7eb7ce72e3fb479e1c770005c2f`.

HDT counts complete typed answers. Count-only observations remain failures. Peaks are maxima over cgroup lifetimes. Read B sums measured request deltas, with ? for missing samples. Wall s includes all requests, including failures. Outer rates include initialization, restarts, checking and teardown.

Diagnostic traversal totals include every eligible batch, even on a failed query. Each batch counts its own distinct pairs. Peak CRJ bytes are tracked reservations. Scheduler time is the instrumented interval after subtracting probe time. Other producers have different meters. An absent traversal row means no eligible batch was observed. Only a full prefix match can report Events/OPT.

Each timed pair uses only IDs with all calls complete on both arms. Nearest-rank percentiles use the embedded ID clock or HTTP exchange clock. Exchange/s uses those same calls and their request wall times. Ratios divide control by treatment, so values above one favor treatment. Ranges span all choices in both blocks, keeping one whole launch per arm or dropping one common query. They measure sensitivity. Losses list slower treatment medians in milliseconds. A dash indicates an empty set or an undefined ratio.

The transition table retains every assigned slot in each comparison. Δ is treatment minus control request wall time in seconds. Changed history counts differing process generations or request positions. The report retains exact nanoseconds and all IDs.

Wait Δ sums restricted waits, charging each failed slot the entire horizon. The two intervals allow the shared unmeasured job time to fall on restart recipients or on any first request. These are allocation bounds. The final column gives the earliest integer deadline from which one arm wins strictly for all longer deadlines through the horizon, under every allocation to first requests. A dash means the full horizon has no such winner. The report keeps earlier intervals of advantage for either arm.

## Matching embedded and HTTP slots

Only corresponding assignments are paired. A typed match requires both bags to match the independent result. The row sum counts repetitions. Status transitions run from embedded IDs to HTTP. Each interface retains its own timing denominator.

| Phase | Arm | Pairs | Typed matches | Rows | Changed | Transitions |
| --- | --- | --- | --- | --- | --- | --- |
| bridge | main | 1 | 0 | 0 | 0 | memory_limit→memory_limit 1 |
| bridge | disabled | 1 | 0 | 0 | 0 | memory_limit→memory_limit 1 |
| bridge | integrated | 1 | 0 | 0 | 0 | memory_limit→memory_limit 1 |
| bridge | bridge-scalar | 1 | 1 | 183 | 0 | ok→ok 1 |
| bridge | bridge-bits | 1 | 1 | 183 | 0 | ok→ok 1 |
| bridge | extended | 1 | 1 | 183 | 0 | ok→ok 1 |
| bridgeTime | main | 4 | 0 | 0 | 0 | memory_limit→memory_limit 4 |
| bridgeTime | disabled | 4 | 0 | 0 | 0 | memory_limit→memory_limit 4 |
| bridgeTime | integrated | 4 | 0 | 0 | 0 | memory_limit→memory_limit 4 |
| bridgeTime | bridge-scalar | 4 | 4 | 732 | 0 | ok→ok 4 |
| bridgeTime | bridge-bits | 4 | 4 | 732 | 0 | ok→ok 4 |
| bridgeTime | extended | 4 | 4 | 732 | 0 | ok→ok 4 |
| costs | main | 10 | 9 | 22082 | 0 | ok→ok 9, client_timeout→client_timeout 1 |
| costs | disabled | 10 | 9 | 22082 | 1 | ok→ok 9, client_timeout→ok 1 |
| costs | paired | 10 | 10 | 732075 | 0 | ok→ok 10 |
| costs | defer-direct | 10 | 10 | 732075 | 0 | ok→ok 10 |
| costs | meeting | 10 | 10 | 732075 | 0 | ok→ok 10 |
| costs | defer-forward | 10 | 10 | 732075 | 0 | ok→ok 10 |
| costs | defer-reverse | 10 | 10 | 732075 | 0 | ok→ok 10 |
| costs | defer-reuse | 10 | 10 | 732075 | 0 | ok→ok 10 |
| costs | defer-degree | 10 | 10 | 732075 | 0 | ok→ok 10 |
| costs | memo-paired | 10 | 10 | 732075 | 0 | ok→ok 10 |
| costs | union-paired | 10 | 10 | 732075 | 0 | ok→ok 10 |
| costs | seal-paired | 10 | 10 | 732075 | 0 | ok→ok 10 |
| costs | memo-meeting | 10 | 10 | 732075 | 0 | ok→ok 10 |
| costs | union-meeting | 10 | 10 | 732075 | 0 | ok→ok 10 |
| costs | seal-meeting | 10 | 10 | 732075 | 0 | ok→ok 10 |
| costs | weighted1-paired | 10 | 10 | 732075 | 0 | ok→ok 10 |
| costs | weighted4-paired | 10 | 10 | 732075 | 0 | ok→ok 10 |
| costs | weighted16-paired | 10 | 10 | 732075 | 0 | ok→ok 10 |
| costs | weighted1-meeting | 10 | 10 | 732075 | 0 | ok→ok 10 |
| costs | weighted4-meeting | 10 | 10 | 732075 | 0 | ok→ok 10 |
| costs | weighted16-meeting | 10 | 10 | 732075 | 0 | ok→ok 10 |
| labels | main | 3 | 3 | 621 | 0 | ok→ok 3 |
| labels | disabled | 3 | 3 | 621 | 0 | ok→ok 3 |
| labels | meeting | 3 | 3 | 621 | 0 | ok→ok 3 |
| labels | meeting_filter | 3 | 3 | 621 | 0 | ok→ok 3 |
| labels | domain-scalar | 3 | 3 | 621 | 0 | ok→ok 3 |
| labels | domain-bits | 3 | 3 | 621 | 0 | ok→ok 3 |
| labelsTime | main | 12 | 12 | 2484 | 0 | ok→ok 12 |
| labelsTime | disabled | 12 | 12 | 2484 | 0 | ok→ok 12 |
| labelsTime | meeting | 12 | 12 | 2484 | 0 | ok→ok 12 |
| labelsTime | meeting_filter | 12 | 12 | 2484 | 0 | ok→ok 12 |
| labelsTime | domain-scalar | 12 | 12 | 2484 | 0 | ok→ok 12 |
| labelsTime | domain-bits | 12 | 12 | 2484 | 0 | ok→ok 12 |

## bridge-crj467-domain3-ids

6 slots over 40 s, 0.1500 attempts/s, 0.0750 typed/s, 6 starts. Time outside requests was 31.097 s (±1 s).

| Arm | HDT / slots | Failures | Count only | Starts / restarts | OOM kills | Peak MiB | Read B | Wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| main | 0/1 | memory_limit 1 | 0 | 1/0 | 0 | 3406.7 | 0 | 2.908 |
| disabled | 0/1 | memory_limit 1 | 0 | 1/0 | 0 | 3308.2 | 0 | 2.875 |
| integrated | 0/1 | memory_limit 1 | 0 | 1/0 | 0 | 3559.7 | 0 | 2.806 |
| bridge-scalar | 1/1 | — | 0 | 1/0 | 0 | 1160.3 | 1306624 | 0.164 |
| bridge-bits | 1/1 | — | 0 | 1/0 | 0 | 1165.3 | 0 | 0.075 |
| extended | 1/1 | — | 0 | 1/0 | 0 | 1161.2 | 0 | 0.075 |

## labels-crj467-domain3-ids

18 slots over 105 s, 0.1714 attempts/s, 0.1714 typed/s, 6 starts. Time outside requests was 31.098 s (±1 s).

| Arm | HDT / slots | Failures | Count only | Starts / restarts | OOM kills | Peak MiB | Read B | Wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| main | 3/3 | — | 0 | 1/0 | 0 | 1924.9 | 0 | 32.673 |
| disabled | 3/3 | — | 0 | 1/0 | 0 | 1948.9 | 0 | 31.343 |
| meeting | 3/3 | — | 0 | 1/0 | 0 | 1882.6 | 0 | 3.118 |
| meeting_filter | 3/3 | — | 0 | 1/0 | 0 | 1910.9 | 0 | 2.713 |
| domain-scalar | 3/3 | — | 0 | 1/0 | 0 | 1290.2 | 0 | 2.111 |
| domain-bits | 3/3 | — | 0 | 1/0 | 0 | 1284.5 | 0 | 1.945 |

| Arm | Eligible | Fallback | Demands | Pairs | Events | Edges | Seeks | Rounds | Scheduler ms | Probe ms | CRJ peak MiB | Events/OPT |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| meeting | 3 | 0 | 8963348 | 1509 | 10234 | 5740 | 10234 | 5117 | 2.145 | 7.223 | 165.510 | — |
| meeting_filter | 3 | 0 | 8963348 | 1509 | 10234 | 5740 | 10234 | 5117 | 1.784 | 5.584 | 0.091 | — |
| domain-scalar | 3 | 0 | 8963348 | 1509 | 10234 | 5740 | 10234 | 5117 | 2.966 | 7.619 | 0.091 | — |
| domain-bits | 3 | 0 | 8963348 | 1509 | 10234 | 5740 | 10234 | 5117 | 2.733 | 6.814 | 0.091 | — |

## costs-crj467-price1-ids

210 slots over 1077 s, 0.1950 attempts/s, 0.1931 typed/s, 23 starts. Time outside requests was 351.844 s (±1 s).

| Arm | HDT / slots | Failures | Count only | Starts / restarts | OOM kills | Peak MiB | Read B | Wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| main | 9/10 | client_timeout 1 | 0 | 2/1 | 0 | 4966.5 | 0 | 229.114 |
| disabled | 9/10 | client_timeout 1 | 0 | 2/1 | 0 | 5347.0 | 0 | 228.828 |
| paired | 10/10 | — | 0 | 1/0 | 0 | 5621.2 | 0 | 15.729 |
| defer-direct | 10/10 | — | 0 | 1/0 | 0 | 5596.3 | 0 | 13.991 |
| meeting | 10/10 | — | 0 | 1/0 | 0 | 5608.9 | 0 | 14.431 |
| defer-forward | 10/10 | — | 0 | 1/0 | 0 | 5661.6 | 0 | 13.984 |
| defer-reverse | 10/10 | — | 0 | 1/0 | 0 | 5637.0 | 0 | 14.088 |
| defer-reuse | 10/10 | — | 0 | 1/0 | 0 | 5612.3 | 0 | 13.905 |
| defer-degree | 10/10 | — | 0 | 1/0 | 0 | 5543.0 | 0 | 14.156 |
| memo-paired | 10/10 | — | 0 | 1/0 | 0 | 5678.4 | 0 | 14.292 |
| union-paired | 10/10 | — | 0 | 1/0 | 0 | 5522.4 | 0 | 14.167 |
| seal-paired | 10/10 | — | 0 | 1/0 | 0 | 5535.6 | 0 | 14.031 |
| memo-meeting | 10/10 | — | 0 | 1/0 | 0 | 5656.3 | 0 | 13.959 |
| union-meeting | 10/10 | — | 0 | 1/0 | 0 | 5608.6 | 0 | 14.028 |
| seal-meeting | 10/10 | — | 0 | 1/0 | 0 | 5599.4 | 0 | 13.795 |
| weighted1-paired | 10/10 | — | 0 | 1/0 | 0 | 5641.1 | 0 | 13.753 |
| weighted4-paired | 10/10 | — | 0 | 1/0 | 0 | 5656.0 | 0 | 13.451 |
| weighted16-paired | 10/10 | — | 0 | 1/0 | 0 | 5615.2 | 0 | 14.036 |
| weighted1-meeting | 10/10 | — | 0 | 1/0 | 0 | 5598.0 | 0 | 14.147 |
| weighted4-meeting | 10/10 | — | 0 | 1/0 | 0 | 5623.9 | 0 | 13.617 |
| weighted16-meeting | 10/10 | — | 0 | 1/0 | 0 | 5625.7 | 0 | 13.655 |

| Arm | Eligible | Fallback | Demands | Pairs | Events | Edges | Seeks | Rounds | Scheduler ms | Probe ms | CRJ peak MiB | Events/OPT |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| paired | 10 | 0 | 27227058 | 416443 | 668034 | 414635 | 668034 | 334017 | 265.871 | 342.385 | 728.718 | 668034/410929 |
| defer-direct | 10 | 0 | 27227058 | 416443 | 662404 | 413923 | 662404 | 334017 | 265.216 | 319.438 | 728.720 | — |
| meeting | 10 | 0 | 27227058 | 416443 | 666578 | 413589 | 666578 | 333289 | 290.315 | 319.766 | 728.718 | 666578/409593 |
| defer-forward | 10 | 0 | 27227058 | 416443 | 660948 | 412880 | 660948 | 333289 | 294.989 | 320.212 | 728.720 | — |
| defer-reverse | 10 | 0 | 27227058 | 416443 | 657641 | 409394 | 657641 | 333289 | 281.486 | 310.095 | 728.720 | — |
| defer-reuse | 10 | 0 | 27227058 | 416443 | 661084 | 412957 | 661084 | 333289 | 299.866 | 333.419 | 728.721 | — |
| defer-degree | 10 | 0 | 27227058 | 416443 | 657415 | 409659 | 657415 | 333289 | 316.572 | 364.482 | 728.721 | — |
| memo-paired | 10 | 0 | 27227058 | 416443 | 668034 | 414635 | 218097 | 334017 | 326.908 | 160.199 | 736.718 | — |
| union-paired | 10 | 0 | 27227058 | 416443 | 605321 | 340921 | 71016 | 35508 | 260.193 | 126.103 | 728.468 | — |
| seal-paired | 10 | 0 | 27227058 | 416443 | 574451 | 324343 | 71016 | 35508 | 277.131 | 112.666 | 728.468 | — |
| memo-meeting | 10 | 0 | 27227058 | 416443 | 666578 | 413589 | 217989 | 333289 | 321.456 | 155.324 | 736.718 | — |
| union-meeting | 10 | 0 | 27227058 | 416443 | 602923 | 339527 | 70890 | 35445 | 275.318 | 117.161 | 728.468 | — |
| seal-meeting | 10 | 0 | 27227058 | 416443 | 571694 | 322721 | 70890 | 35445 | 328.652 | 118.235 | 727.468 | — |
| weighted1-paired | 10 | 0 | 27227058 | 416443 | 603524 | 360263 | 156666 | 362587 | 326.323 | 142.766 | 737.218 | — |
| weighted4-paired | 10 | 0 | 27227058 | 416443 | 571706 | 328018 | 111511 | 413836 | 318.615 | 126.460 | 732.718 | — |
| weighted16-paired | 10 | 0 | 27227058 | 416443 | 574732 | 323043 | 85312 | 495428 | 282.037 | 109.934 | 730.343 | — |
| weighted1-meeting | 10 | 0 | 27227058 | 416443 | 601519 | 359016 | 156365 | 361463 | 338.189 | 142.728 | 737.218 | — |
| weighted4-meeting | 10 | 0 | 27227058 | 416443 | 569530 | 326666 | 111341 | 412522 | 332.886 | 127.486 | 732.218 | — |
| weighted16-meeting | 10 | 0 | 27227058 | 416443 | 572040 | 321295 | 85111 | 493533 | 294.523 | 115.974 | 730.343 | — |

## bridge-crj467-domain3-http

6 slots over 40 s, 0.1500 attempts/s, 0.0750 typed/s, 6 starts. Time outside requests was 31.809 s (±1 s).

| Arm | HDT / slots | Failures | Count only | Starts / restarts | OOM kills | Peak MiB | Read B | Wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| main | 0/1 | memory_limit 1 | 0 | 1/0 | 0 | 3330.6 | 0 | 2.624 |
| disabled | 0/1 | memory_limit 1 | 0 | 1/0 | 0 | 3336.6 | 0 | 2.620 |
| integrated | 0/1 | memory_limit 1 | 0 | 1/0 | 0 | 3518.4 | 0 | 2.705 |
| bridge-scalar | 1/1 | — | 0 | 1/0 | 0 | 1164.0 | 0 | 0.084 |
| bridge-bits | 1/1 | — | 0 | 1/0 | 0 | 1164.5 | 0 | 0.076 |
| extended | 1/1 | — | 0 | 1/0 | 0 | 1163.0 | 0 | 0.082 |

## labels-crj467-domain3-http

18 slots over 105 s, 0.1714 attempts/s, 0.1714 typed/s, 6 starts. Time outside requests was 31.916 s (±1 s).

| Arm | HDT / slots | Failures | Count only | Starts / restarts | OOM kills | Peak MiB | Read B | Wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| main | 3/3 | — | 0 | 1/0 | 0 | 1938.6 | 0 | 32.078 |
| disabled | 3/3 | — | 0 | 1/0 | 0 | 1825.7 | 0 | 31.491 |
| meeting | 3/3 | — | 0 | 1/0 | 0 | 1844.2 | 0 | 2.869 |
| meeting_filter | 3/3 | — | 0 | 1/0 | 0 | 1887.4 | 0 | 2.636 |
| domain-scalar | 3/3 | — | 0 | 1/0 | 0 | 1296.3 | 0 | 2.051 |
| domain-bits | 3/3 | — | 0 | 1/0 | 0 | 1293.5 | 0 | 1.959 |

| Arm | Eligible | Fallback | Demands | Pairs | Events | Edges | Seeks | Rounds | Scheduler ms | Probe ms | CRJ peak MiB | Events/OPT |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| meeting | 3 | 0 | 8963348 | 1509 | 10234 | 5740 | 10234 | 5117 | 1.806 | 5.740 | 165.510 | — |
| meeting_filter | 3 | 0 | 8963348 | 1509 | 10234 | 5740 | 10234 | 5117 | 4.655 | 5.143 | 0.091 | — |
| domain-scalar | 3 | 0 | 8963348 | 1509 | 10234 | 5740 | 10234 | 5117 | 2.944 | 6.750 | 0.091 | — |
| domain-bits | 3 | 0 | 8963348 | 1509 | 10234 | 5740 | 10234 | 5117 | 2.301 | 6.703 | 0.091 | — |

## costs-crj467-price1-http

210 slots over 1080 s, 0.1944 attempts/s, 0.1935 typed/s, 22 starts. Time outside requests was 363.530 s (±1 s).

| Arm | HDT / slots | Failures | Count only | Starts / restarts | OOM kills | Peak MiB | Read B | Wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| main | 9/10 | client_timeout 1 | 0 | 2/1 | 0 | 5413.4 | 0 | 229.256 |
| disabled | 10/10 | — | 0 | 1/0 | 0 | 5663.9 | 0 | 226.326 |
| paired | 10/10 | — | 0 | 1/0 | 0 | 5697.1 | 0 | 13.611 |
| defer-direct | 10/10 | — | 0 | 1/0 | 0 | 5624.8 | 0 | 13.632 |
| meeting | 10/10 | — | 0 | 1/0 | 0 | 5668.3 | 0 | 13.938 |
| defer-forward | 10/10 | — | 0 | 1/0 | 0 | 5676.7 | 0 | 13.414 |
| defer-reverse | 10/10 | — | 0 | 1/0 | 0 | 5642.9 | 0 | 13.752 |
| defer-reuse | 10/10 | — | 0 | 1/0 | 0 | 5686.1 | 0 | 13.793 |
| defer-degree | 10/10 | — | 0 | 1/0 | 0 | 5654.3 | 0 | 14.094 |
| memo-paired | 10/10 | — | 0 | 1/0 | 0 | 5682.0 | 0 | 14.139 |
| union-paired | 10/10 | — | 0 | 1/0 | 0 | 5658.6 | 0 | 13.440 |
| seal-paired | 10/10 | — | 0 | 1/0 | 0 | 5674.5 | 0 | 13.181 |
| memo-meeting | 10/10 | — | 0 | 1/0 | 0 | 5660.1 | 0 | 13.836 |
| union-meeting | 10/10 | — | 0 | 1/0 | 0 | 5721.0 | 0 | 13.818 |
| seal-meeting | 10/10 | — | 0 | 1/0 | 0 | 5688.9 | 0 | 13.625 |
| weighted1-paired | 10/10 | — | 0 | 1/0 | 0 | 5707.4 | 0 | 13.733 |
| weighted4-paired | 10/10 | — | 0 | 1/0 | 0 | 5643.1 | 0 | 13.356 |
| weighted16-paired | 10/10 | — | 0 | 1/0 | 0 | 5729.3 | 0 | 13.459 |
| weighted1-meeting | 10/10 | — | 0 | 1/0 | 0 | 5645.2 | 0 | 13.900 |
| weighted4-meeting | 10/10 | — | 0 | 1/0 | 0 | 5626.6 | 0 | 14.246 |
| weighted16-meeting | 10/10 | — | 0 | 1/0 | 0 | 5699.3 | 0 | 13.921 |

| Arm | Eligible | Fallback | Demands | Pairs | Events | Edges | Seeks | Rounds | Scheduler ms | Probe ms | CRJ peak MiB | Events/OPT |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| paired | 10 | 0 | 27227058 | 416443 | 668034 | 414635 | 668034 | 334017 | 258.612 | 308.366 | 728.718 | 668034/410929 |
| defer-direct | 10 | 0 | 27227058 | 416443 | 662404 | 413923 | 662404 | 334017 | 262.621 | 306.068 | 728.720 | — |
| meeting | 10 | 0 | 27227058 | 416443 | 666578 | 413589 | 666578 | 333289 | 307.701 | 313.547 | 728.718 | 666578/409593 |
| defer-forward | 10 | 0 | 27227058 | 416443 | 660948 | 412880 | 660948 | 333289 | 264.775 | 295.544 | 728.720 | — |
| defer-reverse | 10 | 0 | 27227058 | 416443 | 657641 | 409394 | 657641 | 333289 | 294.503 | 318.421 | 728.720 | — |
| defer-reuse | 10 | 0 | 27227058 | 416443 | 661084 | 412957 | 661084 | 333289 | 283.376 | 306.783 | 728.721 | — |
| defer-degree | 10 | 0 | 27227058 | 416443 | 657415 | 409659 | 657415 | 333289 | 297.716 | 344.144 | 728.721 | — |
| memo-paired | 10 | 0 | 27227058 | 416443 | 668034 | 414635 | 218097 | 334017 | 330.650 | 163.729 | 736.718 | — |
| union-paired | 10 | 0 | 27227058 | 416443 | 605321 | 340921 | 71016 | 35508 | 236.592 | 103.136 | 728.468 | — |
| seal-paired | 10 | 0 | 27227058 | 416443 | 574451 | 324343 | 71016 | 35508 | 256.177 | 102.421 | 728.468 | — |
| memo-meeting | 10 | 0 | 27227058 | 416443 | 666578 | 413589 | 217989 | 333289 | 332.731 | 157.403 | 736.718 | — |
| union-meeting | 10 | 0 | 27227058 | 416443 | 602923 | 339527 | 70890 | 35445 | 299.924 | 125.957 | 728.468 | — |
| seal-meeting | 10 | 0 | 27227058 | 416443 | 571694 | 322721 | 70890 | 35445 | 314.309 | 113.854 | 727.468 | — |
| weighted1-paired | 10 | 0 | 27227058 | 416443 | 603524 | 360263 | 156666 | 362587 | 330.537 | 150.533 | 737.218 | — |
| weighted4-paired | 10 | 0 | 27227058 | 416443 | 571706 | 328018 | 111511 | 413836 | 311.170 | 123.646 | 732.718 | — |
| weighted16-paired | 10 | 0 | 27227058 | 416443 | 574732 | 323043 | 85312 | 495428 | 269.081 | 110.435 | 730.343 | — |
| weighted1-meeting | 10 | 0 | 27227058 | 416443 | 601519 | 359016 | 156365 | 361463 | 346.996 | 133.518 | 737.218 | — |
| weighted4-meeting | 10 | 0 | 27227058 | 416443 | 569530 | 326666 | 111341 | 412522 | 308.560 | 126.236 | 732.218 | — |
| weighted16-meeting | 10 | 0 | 27227058 | 416443 | 572040 | 321295 | 85111 | 493533 | 321.245 | 124.887 | 730.343 | — |

## bridgeTime-crj467-domain3-http

24 slots over 157 s, 0.1529 attempts/s, 0.0764 typed/s, 24 starts. Time outside requests was 124.562 s (±1 s).

| Arm | HDT / slots | Failures | Count only | Starts / restarts | OOM kills | Peak MiB | Read B | Wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| main | 0/4 | memory_limit 4 | 0 | 4/0 | 0 | 3525.2 | 0 | 10.669 |
| disabled | 0/4 | memory_limit 4 | 0 | 4/0 | 0 | 3514.7 | 0 | 10.337 |
| integrated | 0/4 | memory_limit 4 | 0 | 4/0 | 0 | 3538.6 | 0 | 10.472 |
| bridge-scalar | 4/4 | — | 0 | 4/0 | 0 | 1164.4 | 0 | 0.331 |
| bridge-bits | 4/4 | — | 0 | 4/0 | 0 | 1163.8 | 0 | 0.318 |
| extended | 4/4 | — | 0 | 4/0 | 0 | 1168.3 | 0 | 0.311 |

| Control/treatment | Common IDs | Block ratios | One launch | Drop one ID | Losses (ms) |
| --- | --- | --- | --- | --- | --- |
| main/disabled | 0 | — | — | — | — |
| disabled/integrated | 0 | — | — | — | — |
| integrated/extended | 0 | — | — | — | — |
| bridge-scalar/bridge-bits | 1 | 1.0941, 0.9876 | 0.933003–1.120668 | — | — |
| bridge-bits/extended | 1 | 1.0369, 1.0094 | 0.968483–1.062799 | — | — |
| main/extended | 0 | — | — | — | — |

| Control/treatment | Δ s | Changed history | Status transitions, count (Δ s) |
| --- | --- | --- | --- |
| main/disabled | -0.3317 | 0 | memory_limit→memory_limit 4 (-0.3317) |
| disabled/integrated | +0.1344 | 0 | memory_limit→memory_limit 4 (+0.1344) |
| integrated/extended | -10.1605 | 0 | memory_limit→ok 4 (-10.1605) |
| bridge-scalar/bridge-bits | -0.0128 | 0 | ok→ok 4 (-0.0128) |
| bridge-bits/extended | -0.0070 | 0 | ok→ok 4 (-0.0070) |
| main/extended | -10.3578 | 0 | memory_limit→ok 4 (-10.3578) |

| Control/treatment | Slots | Horizon s | Wait Δ s | With restarts s | All starts s | Advantage through horizon from ns |
| --- | --- | --- | --- | --- | --- | --- |
| main/disabled | 4 | 180 | +0.0000 | [+0.0000, +0.0000] | [+0.0000, +0.0000] | — |
| disabled/integrated | 4 | 180 | +0.0000 | [+0.0000, +0.0000] | [+0.0000, +0.0000] | — |
| integrated/extended | 4 | 180 | -719.6888 | [-719.6888, -719.6888] | [-719.6888, -594.1271] | treatment from 31,468,226,069 |
| bridge-scalar/bridge-bits | 4 | 180 | -0.0128 | [-0.0128, -0.0128] | [-125.5745, +125.5489] | — |
| bridge-bits/extended | 4 | 180 | -0.0070 | [-0.0070, -0.0070] | [-125.5687, +125.5547] | — |
| main/extended | 4 | 180 | -719.6888 | [-719.6888, -719.6888] | [-719.6888, -594.1271] | treatment from 31,468,226,069 |

| Pair | Arm | Calls | p50 ms | p95 ms | p99 ms | Exchange/s |
| --- | --- | --- | --- | --- | --- | --- |
| bridge-scalar/bridge-bits | bridge-scalar | 4 | 80.661 | 86.305 | 86.305 | 12.0849 |
| bridge-scalar/bridge-bits | bridge-bits | 4 | 77.056 | 83.504 | 83.504 | 12.5710 |
| bridge-bits/extended | bridge-bits | 4 | 77.056 | 83.504 | 83.504 | 12.5710 |
| bridge-bits/extended | extended | 4 | 76.158 | 79.563 | 79.563 | 12.8543 |

## labelsTime-crj467-domain3-http

72 slots over 421 s, 0.1710 attempts/s, 0.1710 typed/s, 24 starts. Time outside requests was 125.290 s (±1 s).

| Arm | HDT / slots | Failures | Count only | Starts / restarts | OOM kills | Peak MiB | Read B | Wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| main | 12/12 | — | 0 | 4/0 | 0 | 1893.2 | 0 | 128.692 |
| disabled | 12/12 | — | 0 | 4/0 | 0 | 1942.9 | 0 | 126.827 |
| meeting | 12/12 | — | 0 | 4/0 | 0 | 1923.7 | 0 | 12.301 |
| meeting_filter | 12/12 | — | 0 | 4/0 | 0 | 1913.2 | 0 | 11.286 |
| domain-scalar | 12/12 | — | 0 | 4/0 | 0 | 1295.5 | 0 | 8.620 |
| domain-bits | 12/12 | — | 0 | 4/0 | 0 | 1294.6 | 0 | 7.984 |

| Control/treatment | Common IDs | Block ratios | One launch | Drop one ID | Losses (ms) |
| --- | --- | --- | --- | --- | --- |
| main/disabled | 3 | 1.0154, 1.0131 | 0.982126–1.044941 | 1.002994–1.027745 | — |
| disabled/meeting | 3 | 10.4440, 10.2354 | 9.961721–10.527861 | 9.676852–11.102867 | — |
| meeting/meeting_filter | 3 | 1.0350, 1.1521 | 1.000043–1.190307 | 1.026039–1.163021 | — |
| meeting_filter/domain-scalar | 3 | 1.3458, 1.2664 | 1.207837–1.392929 | 1.154231–1.445375 | — |
| domain-scalar/domain-bits | 3 | 1.0712, 1.0875 | 1.040936–1.135582 | 1.047540–1.108156 | — |
| main/domain-bits | 3 | 15.8224, 16.4548 | 15.598036–16.994687 | 15.527066–16.612087 | — |

| Control/treatment | Δ s | Changed history | Status transitions, count (Δ s) |
| --- | --- | --- | --- |
| main/disabled | -1.8644 | 0 | ok→ok 12 (-1.8644) |
| disabled/meeting | -114.5261 | 0 | ok→ok 12 (-114.5261) |
| meeting/meeting_filter | -1.0151 | 0 | ok→ok 12 (-1.0151) |
| meeting_filter/domain-scalar | -2.6661 | 0 | ok→ok 12 (-2.6661) |
| domain-scalar/domain-bits | -0.6364 | 0 | ok→ok 12 (-0.6364) |
| main/domain-bits | -120.7081 | 0 | ok→ok 12 (-120.7081) |

| Control/treatment | Slots | Horizon s | Wait Δ s | With restarts s | All starts s | Advantage through horizon from ns |
| --- | --- | --- | --- | --- | --- | --- |
| main/disabled | 12 | 180 | -1.8644 | [-1.8644, -1.8644] | [-128.1548, +124.4260] | — |
| disabled/meeting | 12 | 180 | -114.5261 | [-114.5261, -114.5261] | [-240.8166, +11.7643] | — |
| meeting/meeting_filter | 12 | 180 | -1.0151 | [-1.0151, -1.0151] | [-127.3056, +125.2753] | — |
| meeting_filter/domain-scalar | 12 | 180 | -2.6661 | [-2.6661, -2.6661] | [-128.9565, +123.6243] | — |
| domain-scalar/domain-bits | 12 | 180 | -0.6364 | [-0.6364, -0.6364] | [-126.9268, +125.6541] | — |
| main/domain-bits | 12 | 180 | -120.7081 | [-120.7081, -120.7081] | [-246.9986, +5.5823] | — |

| Pair | Arm | Calls | p50 ms | p95 ms | p99 ms | Exchange/s |
| --- | --- | --- | --- | --- | --- | --- |
| main/disabled | main | 12 | 10456.230 | 11686.498 | 11686.498 | 0.0932 |
| main/disabled | disabled | 12 | 10414.362 | 11175.680 | 11175.680 | 0.0946 |
| disabled/meeting | disabled | 12 | 10414.362 | 11175.680 | 11175.680 | 0.0946 |
| disabled/meeting | meeting | 12 | 985.634 | 1188.702 | 1188.702 | 0.9755 |
| meeting/meeting_filter | meeting | 12 | 985.634 | 1188.702 | 1188.702 | 0.9755 |
| meeting/meeting_filter | meeting_filter | 12 | 903.115 | 1170.771 | 1170.771 | 1.0633 |
| meeting_filter/domain-scalar | meeting_filter | 12 | 903.115 | 1170.771 | 1170.771 | 1.0633 |
| meeting_filter/domain-scalar | domain-scalar | 12 | 713.291 | 796.430 | 796.430 | 1.3921 |
| domain-scalar/domain-bits | domain-scalar | 12 | 713.291 | 796.430 | 796.430 | 1.3921 |
| domain-scalar/domain-bits | domain-bits | 12 | 648.422 | 719.874 | 719.874 | 1.5031 |
| main/domain-bits | main | 12 | 10456.230 | 11686.498 | 11686.498 | 0.0932 |
| main/domain-bits | domain-bits | 12 | 648.422 | 719.874 | 719.874 | 1.5031 |

## bridgeTime-crj467-domain3-ids

24 slots over 156 s, 0.1538 attempts/s, 0.0769 typed/s, 24 starts. Time outside requests was 121.937 s (±1 s).

| Arm | HDT / slots | Failures | Count only | Starts / restarts | OOM kills | Peak MiB | Read B | Wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| main | 0/4 | memory_limit 4 | 0 | 4/0 | 0 | 3552.2 | 0 | 11.311 |
| disabled | 0/4 | memory_limit 4 | 0 | 4/0 | 0 | 3558.7 | 0 | 10.959 |
| integrated | 0/4 | memory_limit 4 | 0 | 4/0 | 0 | 3516.8 | 0 | 10.841 |
| bridge-scalar | 4/4 | — | 0 | 4/0 | 0 | 1174.3 | 0 | 0.328 |
| bridge-bits | 4/4 | — | 0 | 4/0 | 0 | 1163.2 | 0 | 0.307 |
| extended | 4/4 | — | 0 | 4/0 | 0 | 1165.2 | 0 | 0.317 |

| Control/treatment | Common IDs | Block ratios | One launch | Drop one ID | Losses (ms) |
| --- | --- | --- | --- | --- | --- |
| main/disabled | 0 | — | — | — | — |
| disabled/integrated | 0 | — | — | — | — |
| integrated/extended | 0 | — | — | — | — |
| bridge-scalar/bridge-bits | 1 | 1.0619, 1.0736 | 0.973107–1.179119 | — | — |
| bridge-bits/extended | 1 | 0.9619, 0.9763 | 0.919153–1.037672 | — | c2rpqs/217 (+2.347) |
| main/extended | 0 | — | — | — | — |

| Control/treatment | Δ s | Changed history | Status transitions, count (Δ s) |
| --- | --- | --- | --- |
| main/disabled | -0.3521 | 0 | memory_limit→memory_limit 4 (-0.3521) |
| disabled/integrated | -0.1177 | 0 | memory_limit→memory_limit 4 (-0.1177) |
| integrated/extended | -10.5244 | 0 | memory_limit→ok 4 (-10.5244) |
| bridge-scalar/bridge-bits | -0.0204 | 0 | ok→ok 4 (-0.0204) |
| bridge-bits/extended | +0.0095 | 0 | ok→ok 4 (+0.0095) |
| main/extended | -10.9942 | 0 | memory_limit→ok 4 (-10.9942) |

| Control/treatment | Slots | Horizon s | Wait Δ s | With restarts s | All starts s | Advantage through horizon from ns |
| --- | --- | --- | --- | --- | --- | --- |
| main/disabled | 4 | 180 | +0.0000 | [+0.0000, +0.0000] | [+0.0000, +0.0000] | — |
| disabled/integrated | 4 | 180 | +0.0000 | [+0.0000, +0.0000] | [+0.0000, +0.0000] | — |
| integrated/extended | 4 | 180 | -719.6833 | [-719.6833, -719.6833] | [-719.6833, -596.7459] | treatment from 30,813,532,615 |
| bridge-scalar/bridge-bits | 4 | 180 | -0.0204 | [-0.0204, -0.0204] | [-122.9578, +122.9170] | — |
| bridge-bits/extended | 4 | 180 | +0.0095 | [+0.0095, +0.0095] | [-122.9279, +122.9469] | — |
| main/extended | 4 | 180 | -719.6833 | [-719.6833, -719.6833] | [-719.6833, -596.7459] | treatment from 30,813,532,615 |

| Pair | Arm | Calls | p50 ms | p95 ms | p99 ms | Exchange/s |
| --- | --- | --- | --- | --- | --- | --- |
| bridge-scalar/bridge-bits | bridge-scalar | 4 | 76.213 | 86.646 | 86.646 | 12.2078 |
| bridge-scalar/bridge-bits | bridge-bits | 4 | 73.483 | 77.188 | 77.188 | 13.0181 |
| bridge-bits/extended | bridge-bits | 4 | 73.483 | 77.188 | 77.188 | 13.0181 |
| bridge-bits/extended | extended | 4 | 75.141 | 79.947 | 79.947 | 12.6289 |

## labelsTime-crj467-domain3-ids

72 slots over 411 s, 0.1752 attempts/s, 0.1752 typed/s, 24 starts. Time outside requests was 122.516 s (±1 s).

| Arm | HDT / slots | Failures | Count only | Starts / restarts | OOM kills | Peak MiB | Read B | Wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| main | 12/12 | — | 0 | 4/0 | 0 | 1948.1 | 0 | 125.042 |
| disabled | 12/12 | — | 0 | 4/0 | 0 | 1929.9 | 0 | 125.160 |
| meeting | 12/12 | — | 0 | 4/0 | 0 | 1917.2 | 0 | 11.580 |
| meeting_filter | 12/12 | — | 0 | 4/0 | 0 | 1922.9 | 0 | 10.766 |
| domain-scalar | 12/12 | — | 0 | 4/0 | 0 | 1290.0 | 0 | 8.263 |
| domain-bits | 12/12 | — | 0 | 4/0 | 0 | 1290.2 | 0 | 7.674 |

| Control/treatment | Common IDs | Block ratios | One launch | Drop one ID | Losses (ms) |
| --- | --- | --- | --- | --- | --- |
| main/disabled | 3 | 1.0027, 0.9952 | 0.990601–1.005943 | 0.993707–1.005596 | c2rpqs/132 (+57.275) |
| disabled/meeting | 3 | 10.9292, 10.8144 | 10.743295–10.984075 | 10.247408–11.679651 | — |
| meeting/meeting_filter | 3 | 1.0604, 1.0943 | 1.040761–1.108625 | 1.046379–1.096840 | — |
| meeting_filter/domain-scalar | 3 | 1.2969, 1.3060 | 1.252931–1.362033 | 1.173226–1.383244 | — |
| domain-scalar/domain-bits | 3 | 1.0606, 1.0938 | 1.034077–1.140960 | 1.043391–1.102930 | — |
| main/domain-bits | 3 | 15.9847, 16.8228 | 15.772825–17.022166 | 15.792115–17.114281 | — |

| Control/treatment | Δ s | Changed history | Status transitions, count (Δ s) |
| --- | --- | --- | --- |
| main/disabled | +0.1173 | 0 | ok→ok 12 (+0.1173) |
| disabled/meeting | -113.5795 | 0 | ok→ok 12 (-113.5795) |
| meeting/meeting_filter | -0.8138 | 0 | ok→ok 12 (-0.8138) |
| meeting_filter/domain-scalar | -2.5034 | 0 | ok→ok 12 (-2.5034) |
| domain-scalar/domain-bits | -0.5893 | 0 | ok→ok 12 (-0.5893) |
| main/domain-bits | -117.3687 | 0 | ok→ok 12 (-117.3687) |

| Control/treatment | Slots | Horizon s | Wait Δ s | With restarts s | All starts s | Advantage through horizon from ns |
| --- | --- | --- | --- | --- | --- | --- |
| main/disabled | 12 | 180 | +0.1173 | [+0.1173, +0.1173] | [-123.3983, +123.6328] | — |
| disabled/meeting | 12 | 180 | -113.5795 | [-113.5795, -113.5795] | [-237.0950, +9.9361] | — |
| meeting/meeting_filter | 12 | 180 | -0.8138 | [-0.8138, -0.8138] | [-124.3293, +122.7018] | — |
| meeting_filter/domain-scalar | 12 | 180 | -2.5034 | [-2.5034, -2.5034] | [-126.0190, +121.0121] | — |
| domain-scalar/domain-bits | 12 | 180 | -0.5893 | [-0.5893, -0.5893] | [-124.1049, +122.9262] | — |
| main/domain-bits | 12 | 180 | -117.3687 | [-117.3687, -117.3687] | [-240.8843, +6.1468] | — |

| Pair | Arm | Calls | p50 ms | p95 ms | p99 ms | Exchange/s |
| --- | --- | --- | --- | --- | --- | --- |
| main/disabled | main | 12 | 10179.920 | 11103.742 | 11103.742 | 0.0960 |
| main/disabled | disabled | 12 | 10218.230 | 11045.244 | 11045.244 | 0.0959 |
| disabled/meeting | disabled | 12 | 10218.230 | 11045.244 | 11045.244 | 0.0959 |
| disabled/meeting | meeting | 12 | 906.167 | 1109.149 | 1109.149 | 1.0363 |
| meeting/meeting_filter | meeting | 12 | 906.167 | 1109.149 | 1109.149 | 1.0363 |
| meeting/meeting_filter | meeting_filter | 12 | 834.802 | 1055.205 | 1055.205 | 1.1146 |
| meeting_filter/domain-scalar | meeting_filter | 12 | 834.802 | 1055.205 | 1055.205 | 1.1146 |
| meeting_filter/domain-scalar | domain-scalar | 12 | 681.903 | 766.950 | 766.950 | 1.4523 |
| domain-scalar/domain-bits | domain-scalar | 12 | 681.903 | 766.950 | 766.950 | 1.4523 |
| domain-scalar/domain-bits | domain-bits | 12 | 630.251 | 680.897 | 680.897 | 1.5638 |
| main/domain-bits | main | 12 | 10179.920 | 11103.742 | 11103.742 | 0.0960 |
| main/domain-bits | domain-bits | 12 | 630.251 | 680.897 | 680.897 | 1.5638 |
