# Paired cover and projected adjacency measurements

Archive SHA-256 `5b2f12471f7a24f87d91e9558c21f139e918ab9f3794395dd5a46acaa124d01c`. Boot digest `22f265cc1622e4c37de545e5341ba6eb61931326921eefaabd077b8259a33984`.
Baseline `3277b5eb5cfcefe8a07dbd938090fbd392db7e01` and candidate `b7ce0ab2cc8c7d0e78b462b85eaecebd4783a729`.

46 jobs, 65,756 requests across HTTP and embedded IDs.
65,436 complete typed agreements, 320 memory limits,
0 timeouts. Totals include warmups.

## Store construction

One build per graph and variant. Store includes dictionary and metadata. Temporary
space is the sampled maximum on disk. Throughput excludes separate verification.

| Suite | Build | Bytes | B/triple | Triples/s | RSS-B | Temp-B | Verify-s |
|---|---|---|---|---|---|---|---|
| tiny | main | 1542 | 25.279 | 2972 | 68055040 | 12288 | 0.0042 |
| tiny | control | 1542 | 25.279 | 3034 | 68055040 | 12288 | 0.0050 |
| train | main | 127909 | 6.567 | 424127 | 68055040 | 339968 | 0.0081 |
| train | control | 127909 | 6.567 | 576173 | 68055040 | 339968 | 0.0082 |
| tradeoff | main | 35874 | 6.713 | 232378 | 68055040 | 102400 | 0.0050 |
| tradeoff | control | 35874 | 6.713 | 239789 | 68055040 | 102400 | 0.0050 |
| held | main | 451102 | 6.103 | 971498 | 68055040 | 1089536 | 0.0154 |
| held | control | 451102 | 6.103 | 975675 | 68055040 | 1089536 | 0.0159 |
| frames | main | 1578548 | 8.911 | 631062 | 123060224 | 11636736 | 0.0474 |
| frames | control | 1578548 | 8.911 | 771061 | 123060224 | 11636736 | 0.0473 |
| frames | adaptive | 1100220 | 6.211 | 795632 | 123060224 | 11636736 | 0.0454 |
| frames | shared | 1380848 | 7.795 | 784403 | 123060224 | 11636736 | 0.0501 |
| frames | combined | 1063712 | 6.005 | 808111 | 123060224 | 11636736 | 0.0485 |

## Failures and dispatch refusals

All nonempty categories, including warmups. A refused traversal can still return
a correct answer through fallback or consume memory before a request fails.

| Suite | Layout | Mode | Phase | MiB | Arm | Total | Memory | Timeout | Fallback |
|---|---|---|---|---|---|---|---|---|---|
| held | control | http | diagnostic | 1 | forward | 54 | 0 | 0 | 4 |
| held | control | http | diagnostic | 1 | reverse | 54 | 0 | 0 | 4 |
| held | control | http | diagnostic | 1 | heuristic | 54 | 0 | 0 | 4 |
| held | control | http | diagnostic | 1 | paired | 54 | 0 | 0 | 2 |
| held | control | http | diagnostic | 1 | meeting | 54 | 0 | 0 | 1 |
| held | control | http | diagnostic | 1 | cover | 54 | 0 | 0 | 2 |
| held | control | http | diagnostic | 1 | cover-reverse | 54 | 0 | 0 | 2 |
| held | control | http | diagnostic | 1 | matched | 54 | 0 | 0 | 1 |
| held | control | ids | diagnostic | 1 | forward | 54 | 0 | 0 | 4 |
| held | control | ids | diagnostic | 1 | reverse | 54 | 0 | 0 | 4 |
| held | control | ids | diagnostic | 1 | heuristic | 54 | 0 | 0 | 4 |
| held | control | ids | diagnostic | 1 | paired | 54 | 0 | 0 | 2 |
| held | control | ids | diagnostic | 1 | meeting | 54 | 0 | 0 | 1 |
| held | control | ids | diagnostic | 1 | cover | 54 | 0 | 0 | 2 |
| held | control | ids | diagnostic | 1 | cover-reverse | 54 | 0 | 0 | 2 |
| held | control | ids | diagnostic | 1 | matched | 54 | 0 | 0 | 1 |
| frames | control | http | diagnostic | 1 | main | 36 | 6 | 0 | 0 |
| frames | control | http | diagnostic | 1 | disabled | 36 | 6 | 0 | 0 |
| frames | control | http | diagnostic | 1 | meeting | 36 | 4 | 0 | 5 |
| frames | control | http | diagnostic | 1 | frame-control | 36 | 4 | 0 | 5 |
| frames | control | http | diagnostic | 1 | frame-meeting | 36 | 4 | 0 | 5 |
| frames | control | http | diagnostic | 1 | frame-packed | 36 | 4 | 0 | 5 |
| frames | control | http | diagnostic | 1 | frame-carry | 36 | 4 | 0 | 5 |
| frames | control | http | diagnostic | 1 | frame-project | 36 | 4 | 0 | 5 |
| frames | control | http | diagnostic | 1 | frame-project-carry | 36 | 4 | 0 | 5 |
| frames | control | ids | diagnostic | 1 | main | 36 | 6 | 0 | 0 |
| frames | control | ids | diagnostic | 1 | disabled | 36 | 6 | 0 | 0 |
| frames | control | ids | diagnostic | 1 | meeting | 36 | 4 | 0 | 5 |
| frames | control | ids | diagnostic | 1 | frame-control | 36 | 4 | 0 | 5 |
| frames | control | ids | diagnostic | 1 | frame-meeting | 36 | 4 | 0 | 5 |
| frames | control | ids | diagnostic | 1 | frame-packed | 36 | 4 | 0 | 5 |
| frames | control | ids | diagnostic | 1 | frame-carry | 36 | 4 | 0 | 5 |
| frames | control | ids | diagnostic | 1 | frame-project | 36 | 4 | 0 | 5 |
| frames | control | ids | diagnostic | 1 | frame-project-carry | 36 | 4 | 0 | 5 |
| frames | adaptive | ids | diagnostic | 1 | main | 36 | 6 | 0 | 0 |
| frames | adaptive | ids | diagnostic | 1 | disabled | 36 | 6 | 0 | 0 |
| frames | adaptive | ids | diagnostic | 1 | meeting | 36 | 4 | 0 | 5 |
| frames | adaptive | ids | diagnostic | 1 | frame-control | 36 | 4 | 0 | 5 |
| frames | adaptive | ids | diagnostic | 1 | frame-meeting | 36 | 4 | 0 | 5 |
| frames | adaptive | ids | diagnostic | 1 | frame-packed | 36 | 4 | 0 | 5 |
| frames | adaptive | ids | diagnostic | 1 | frame-carry | 36 | 4 | 0 | 5 |
| frames | adaptive | ids | diagnostic | 1 | frame-project | 36 | 4 | 0 | 5 |
| frames | adaptive | ids | diagnostic | 1 | frame-project-carry | 36 | 4 | 0 | 5 |
| frames | adaptive | http | diagnostic | 1 | main | 36 | 6 | 0 | 0 |
| frames | adaptive | http | diagnostic | 1 | disabled | 36 | 6 | 0 | 0 |
| frames | adaptive | http | diagnostic | 1 | meeting | 36 | 4 | 0 | 5 |
| frames | adaptive | http | diagnostic | 1 | frame-control | 36 | 4 | 0 | 5 |
| frames | adaptive | http | diagnostic | 1 | frame-meeting | 36 | 4 | 0 | 5 |
| frames | adaptive | http | diagnostic | 1 | frame-packed | 36 | 4 | 0 | 5 |
| frames | adaptive | http | diagnostic | 1 | frame-carry | 36 | 4 | 0 | 5 |
| frames | adaptive | http | diagnostic | 1 | frame-project | 36 | 4 | 0 | 5 |
| frames | adaptive | http | diagnostic | 1 | frame-project-carry | 36 | 4 | 0 | 5 |
| frames | shared | http | diagnostic | 1 | main | 36 | 6 | 0 | 0 |
| frames | shared | http | diagnostic | 1 | disabled | 36 | 6 | 0 | 0 |
| frames | shared | http | diagnostic | 1 | meeting | 36 | 4 | 0 | 5 |
| frames | shared | http | diagnostic | 1 | frame-control | 36 | 4 | 0 | 5 |
| frames | shared | http | diagnostic | 1 | frame-meeting | 36 | 4 | 0 | 5 |
| frames | shared | http | diagnostic | 1 | frame-packed | 36 | 4 | 0 | 5 |
| frames | shared | http | diagnostic | 1 | frame-carry | 36 | 4 | 0 | 5 |
| frames | shared | http | diagnostic | 1 | frame-project | 36 | 4 | 0 | 5 |
| frames | shared | http | diagnostic | 1 | frame-project-carry | 36 | 4 | 0 | 5 |
| frames | shared | ids | diagnostic | 1 | main | 36 | 6 | 0 | 0 |
| frames | shared | ids | diagnostic | 1 | disabled | 36 | 6 | 0 | 0 |
| frames | shared | ids | diagnostic | 1 | meeting | 36 | 4 | 0 | 5 |
| frames | shared | ids | diagnostic | 1 | frame-control | 36 | 4 | 0 | 5 |
| frames | shared | ids | diagnostic | 1 | frame-meeting | 36 | 4 | 0 | 5 |
| frames | shared | ids | diagnostic | 1 | frame-packed | 36 | 4 | 0 | 5 |
| frames | shared | ids | diagnostic | 1 | frame-carry | 36 | 4 | 0 | 5 |
| frames | shared | ids | diagnostic | 1 | frame-project | 36 | 4 | 0 | 5 |
| frames | shared | ids | diagnostic | 1 | frame-project-carry | 36 | 4 | 0 | 5 |
| frames | combined | ids | diagnostic | 1 | main | 36 | 6 | 0 | 0 |
| frames | combined | ids | diagnostic | 1 | disabled | 36 | 6 | 0 | 0 |
| frames | combined | ids | diagnostic | 1 | meeting | 36 | 4 | 0 | 5 |
| frames | combined | ids | diagnostic | 1 | frame-control | 36 | 4 | 0 | 5 |
| frames | combined | ids | diagnostic | 1 | frame-meeting | 36 | 4 | 0 | 5 |
| frames | combined | ids | diagnostic | 1 | frame-packed | 36 | 4 | 0 | 5 |
| frames | combined | ids | diagnostic | 1 | frame-carry | 36 | 4 | 0 | 5 |
| frames | combined | ids | diagnostic | 1 | frame-project | 36 | 4 | 0 | 5 |
| frames | combined | ids | diagnostic | 1 | frame-project-carry | 36 | 4 | 0 | 5 |
| frames | combined | http | diagnostic | 1 | main | 36 | 6 | 0 | 0 |
| frames | combined | http | diagnostic | 1 | disabled | 36 | 6 | 0 | 0 |
| frames | combined | http | diagnostic | 1 | meeting | 36 | 4 | 0 | 5 |
| frames | combined | http | diagnostic | 1 | frame-control | 36 | 4 | 0 | 5 |
| frames | combined | http | diagnostic | 1 | frame-meeting | 36 | 4 | 0 | 5 |
| frames | combined | http | diagnostic | 1 | frame-packed | 36 | 4 | 0 | 5 |
| frames | combined | http | diagnostic | 1 | frame-carry | 36 | 4 | 0 | 5 |
| frames | combined | http | diagnostic | 1 | frame-project | 36 | 4 | 0 | 5 |
| frames | combined | http | diagnostic | 1 | frame-project-carry | 36 | 4 | 0 | 5 |

Identical exception lists are grouped below. Strata counts the observed
layout, mode and arm combinations. Some refusals also appear as failures.

| Suite | Phase | MiB | Strata | Layouts | Modes | Arms | Failed | Refused |
|---|---|---|---|---|---|---|---|---|
| held | diagnostic | 1 | 6 | control | http, ids | forward, heuristic, reverse | — | mixed-256, mixed-late-center-256, dense-256, long-inverse-256 |
| held | diagnostic | 1 | 6 | control | http, ids | cover, cover-reverse, paired | — | dense-256, long-inverse-256 |
| held | diagnostic | 1 | 4 | control | http, ids | matched, meeting | — | long-inverse-256 |
| frames | diagnostic | 1 | 16 | adaptive, combined, control, shared | http, ids | disabled, main | span-miss-16384 (memory_limit), span-meet-16384 (memory_limit), span-inverse-16384 (memory_limit), span-star-16384 (memory_limit), woven-miss-16384 (memory_limit), woven-hit-16384 (memory_limit) | — |
| frames | diagnostic | 1 | 56 | adaptive, combined, control, shared | http, ids | frame-carry, frame-control, frame-meeting, frame-packed, frame-project, frame-project-carry, meeting | span-miss-16384 (memory_limit), span-inverse-16384 (memory_limit), span-star-16384 (memory_limit), woven-miss-16384 (memory_limit) | span-miss-16384, span-inverse-16384, span-mixed-16384, span-star-16384, woven-miss-16384 |

## Warm requests

Percentiles in ms use complete cases common to all arms on that suite, layout
and surface. Rate divides the number of successes by timed wall seconds
including failed attempts. HWM is the largest observed worker high-water RSS
in bytes, including warmups. Neither rate nor percentiles include launches.

| Suite | Layout | Mode | Arm | Attempts | Common | Rate | p50 | p95 | p99 | HWM |
|---|---|---|---|---|---|---|---|---|---|---|
| held | control | http | main | 432 | 432 | 73.7 | 0.773 | 31.541 | 374.243 | 35717120 |
| held | control | http | disabled | 432 | 432 | 73.2 | 0.780 | 30.981 | 375.733 | 37830656 |
| held | control | http | forward | 432 | 432 | 31.6 | 0.643 | 20.559 | 1409.113 | 57462784 |
| held | control | http | reverse | 432 | 432 | 182.1 | 0.608 | 14.292 | 189.062 | 48644096 |
| held | control | http | heuristic | 432 | 432 | 172.7 | 0.642 | 14.555 | 190.378 | 50294784 |
| held | control | http | independent | 432 | 432 | 154.9 | 0.651 | 32.697 | 189.793 | 44060672 |
| held | control | http | paired | 432 | 432 | 178.9 | 0.638 | 26.245 | 190.138 | 53039104 |
| held | control | http | meeting | 432 | 432 | 206.8 | 0.618 | 4.952 | 188.462 | 50524160 |
| held | control | http | cover | 432 | 432 | 40.8 | 0.632 | 15.765 | 1058.530 | 56184832 |
| held | control | http | cover-reverse | 432 | 432 | 40.5 | 0.640 | 15.797 | 1057.596 | 56373248 |
| held | control | http | matched | 432 | 432 | 204.9 | 0.645 | 4.975 | 192.380 | 50253824 |
| held | control | ids | main | 432 | 432 | 76.2 | 0.360 | 31.016 | 370.671 | 25546752 |
| held | control | ids | disabled | 432 | 432 | 76.1 | 0.344 | 30.907 | 370.754 | 25784320 |
| held | control | ids | forward | 432 | 432 | 32.3 | 0.223 | 20.111 | 1382.391 | 34471936 |
| held | control | ids | reverse | 432 | 432 | 196.8 | 0.211 | 13.475 | 188.111 | 31600640 |
| held | control | ids | heuristic | 432 | 432 | 189.4 | 0.224 | 13.280 | 186.642 | 37117952 |
| held | control | ids | independent | 432 | 432 | 168.9 | 0.234 | 31.992 | 185.249 | 30539776 |
| held | control | ids | paired | 432 | 432 | 195.9 | 0.220 | 25.023 | 188.039 | 41824256 |
| held | control | ids | meeting | 432 | 432 | 227.2 | 0.218 | 3.966 | 188.302 | 36995072 |
| held | control | ids | cover | 432 | 432 | 42.7 | 0.220 | 14.502 | 1005.093 | 34283520 |
| held | control | ids | cover-reverse | 432 | 432 | 42.4 | 0.219 | 14.352 | 1022.117 | 35368960 |
| held | control | ids | matched | 432 | 432 | 226.6 | 0.226 | 4.000 | 187.730 | 35004416 |
| frames | control | http | main | 432 | 432 | 11.2 | 3.787 | 781.094 | 2108.401 | 44834816 |
| frames | control | http | disabled | 432 | 432 | 11.3 | 3.782 | 776.399 | 2092.279 | 44945408 |
| frames | control | http | meeting | 432 | 432 | 323.4 | 1.950 | 7.338 | 8.454 | 52125696 |
| frames | control | http | frame-control | 432 | 432 | 308.8 | 1.986 | 7.382 | 9.328 | 52150272 |
| frames | control | http | frame-meeting | 432 | 432 | 367.1 | 1.654 | 5.711 | 6.420 | 52076544 |
| frames | control | http | frame-packed | 432 | 432 | 219.8 | 2.739 | 12.807 | 13.076 | 43859968 |
| frames | control | http | frame-carry | 432 | 432 | 325.7 | 1.925 | 6.972 | 9.847 | 56320000 |
| frames | control | http | frame-project | 432 | 432 | 221.5 | 2.645 | 12.784 | 13.027 | 43782144 |
| frames | control | http | frame-project-carry | 432 | 432 | 336.0 | 1.909 | 6.652 | 6.925 | 56410112 |
| frames | control | ids | main | 432 | 432 | 11.2 | 3.235 | 774.923 | 2152.398 | 43823104 |
| frames | control | ids | disabled | 432 | 432 | 11.2 | 3.236 | 774.038 | 2131.071 | 44089344 |
| frames | control | ids | meeting | 432 | 432 | 338.9 | 1.556 | 6.850 | 16.938 | 40833024 |
| frames | control | ids | frame-control | 432 | 432 | 396.5 | 1.504 | 6.093 | 6.385 | 40726528 |
| frames | control | ids | frame-meeting | 432 | 432 | 431.3 | 1.292 | 5.355 | 6.444 | 40755200 |
| frames | control | ids | frame-packed | 432 | 432 | 249.8 | 1.971 | 11.873 | 12.820 | 32501760 |
| frames | control | ids | frame-carry | 432 | 432 | 408.1 | 1.456 | 5.773 | 6.320 | 36683776 |
| frames | control | ids | frame-project | 432 | 432 | 248.4 | 1.929 | 11.831 | 12.378 | 32440320 |
| frames | control | ids | frame-project-carry | 432 | 432 | 396.0 | 1.515 | 6.119 | 6.480 | 36671488 |
| frames | adaptive | ids | main | 432 | 432 | 11.3 | 3.234 | 778.868 | 2089.320 | 52076544 |
| frames | adaptive | ids | disabled | 432 | 432 | 11.2 | 3.286 | 776.356 | 2114.806 | 52183040 |
| frames | adaptive | ids | meeting | 432 | 432 | 387.4 | 1.505 | 6.283 | 6.872 | 40730624 |
| frames | adaptive | ids | frame-control | 432 | 432 | 396.0 | 1.523 | 6.205 | 6.495 | 40837120 |
| frames | adaptive | ids | frame-meeting | 432 | 432 | 442.8 | 1.242 | 5.125 | 5.606 | 40890368 |
| frames | adaptive | ids | frame-packed | 432 | 432 | 432.3 | 1.286 | 5.299 | 5.826 | 40738816 |
| frames | adaptive | ids | frame-carry | 432 | 432 | 444.9 | 1.241 | 5.040 | 5.440 | 40751104 |
| frames | adaptive | ids | frame-project | 432 | 432 | 396.3 | 1.461 | 5.843 | 6.207 | 38694912 |
| frames | adaptive | ids | frame-project-carry | 432 | 432 | 438.7 | 1.322 | 5.249 | 5.648 | 36581376 |
| frames | adaptive | http | main | 432 | 432 | 11.1 | 3.830 | 789.192 | 2132.157 | 54083584 |
| frames | adaptive | http | disabled | 432 | 432 | 11.2 | 3.840 | 775.979 | 2092.842 | 52887552 |
| frames | adaptive | http | meeting | 432 | 432 | 329.0 | 1.918 | 7.062 | 7.499 | 45907968 |
| frames | adaptive | http | frame-control | 432 | 432 | 326.5 | 1.965 | 6.986 | 7.358 | 45842432 |
| frames | adaptive | http | frame-meeting | 432 | 432 | 337.9 | 1.841 | 6.793 | 7.718 | 45891584 |
| frames | adaptive | http | frame-packed | 432 | 432 | 347.8 | 1.802 | 6.124 | 6.544 | 45928448 |
| frames | adaptive | http | frame-carry | 432 | 432 | 356.1 | 1.729 | 6.103 | 6.452 | 45879296 |
| frames | adaptive | http | frame-project | 432 | 432 | 325.0 | 1.928 | 6.781 | 7.201 | 52359168 |
| frames | adaptive | http | frame-project-carry | 432 | 432 | 346.7 | 1.739 | 6.312 | 7.592 | 54247424 |
| frames | shared | http | main | 432 | 432 | 11.0 | 3.886 | 783.570 | 2157.394 | 45752320 |
| frames | shared | http | disabled | 432 | 432 | 11.3 | 3.752 | 778.303 | 2101.306 | 45948928 |
| frames | shared | http | meeting | 432 | 432 | 333.7 | 1.895 | 6.874 | 7.784 | 45879296 |
| frames | shared | http | frame-control | 432 | 432 | 336.5 | 1.920 | 6.732 | 7.206 | 45928448 |
| frames | shared | http | frame-meeting | 432 | 432 | 362.2 | 1.742 | 5.934 | 6.199 | 45953024 |
| frames | shared | http | frame-packed | 432 | 432 | 279.2 | 2.021 | 8.977 | 9.329 | 52195328 |
| frames | shared | http | frame-carry | 432 | 432 | 354.0 | 1.739 | 6.077 | 6.402 | 48058368 |
| frames | shared | http | frame-project | 432 | 432 | 276.0 | 2.145 | 9.203 | 9.741 | 43859968 |
| frames | shared | http | frame-project-carry | 432 | 432 | 348.0 | 1.832 | 6.259 | 7.211 | 56397824 |
| frames | shared | ids | main | 432 | 432 | 11.2 | 3.297 | 780.921 | 2109.147 | 58281984 |
| frames | shared | ids | disabled | 432 | 432 | 11.2 | 3.261 | 774.813 | 2114.423 | 58535936 |
| frames | shared | ids | meeting | 432 | 432 | 378.9 | 1.490 | 6.688 | 8.224 | 34467840 |
| frames | shared | ids | frame-control | 432 | 432 | 381.1 | 1.509 | 6.597 | 7.932 | 34582528 |
| frames | shared | ids | frame-meeting | 432 | 432 | 432.8 | 1.282 | 5.267 | 5.963 | 34566144 |
| frames | shared | ids | frame-packed | 432 | 432 | 316.7 | 1.726 | 8.258 | 8.504 | 32505856 |
| frames | shared | ids | frame-carry | 432 | 432 | 399.6 | 1.477 | 5.809 | 7.548 | 36712448 |
| frames | shared | ids | frame-project | 432 | 432 | 312.2 | 1.525 | 8.389 | 8.861 | 34496512 |
| frames | shared | ids | frame-project-carry | 432 | 432 | 413.1 | 1.399 | 5.662 | 6.458 | 36687872 |
| frames | combined | ids | main | 432 | 432 | 11.1 | 3.273 | 790.075 | 2180.192 | 58294272 |
| frames | combined | ids | disabled | 432 | 432 | 11.1 | 3.300 | 779.207 | 2157.953 | 58572800 |
| frames | combined | ids | meeting | 432 | 432 | 401.9 | 1.467 | 5.864 | 6.424 | 42958848 |
| frames | combined | ids | frame-control | 432 | 432 | 399.5 | 1.505 | 6.052 | 6.457 | 42983424 |
| frames | combined | ids | frame-meeting | 432 | 432 | 432.5 | 1.270 | 5.366 | 5.726 | 42848256 |
| frames | combined | ids | frame-packed | 432 | 432 | 427.9 | 1.272 | 5.513 | 6.353 | 42983424 |
| frames | combined | ids | frame-carry | 432 | 432 | 427.1 | 1.318 | 5.376 | 5.924 | 42983424 |
| frames | combined | ids | frame-project | 432 | 432 | 390.4 | 1.503 | 5.941 | 7.008 | 38752256 |
| frames | combined | ids | frame-project-carry | 432 | 432 | 431.5 | 1.319 | 5.328 | 5.748 | 36540416 |
| frames | combined | http | main | 432 | 432 | 11.1 | 3.809 | 787.225 | 2136.098 | 56700928 |
| frames | combined | http | disabled | 432 | 432 | 11.2 | 3.725 | 778.387 | 2112.705 | 57257984 |
| frames | combined | http | meeting | 432 | 432 | 333.3 | 1.880 | 6.966 | 7.310 | 45985792 |
| frames | combined | http | frame-control | 432 | 432 | 336.0 | 1.884 | 6.895 | 7.363 | 45957120 |
| frames | combined | http | frame-meeting | 432 | 432 | 353.6 | 1.710 | 6.403 | 7.105 | 46055424 |
| frames | combined | http | frame-packed | 432 | 432 | 370.9 | 1.669 | 5.769 | 6.075 | 43900928 |
| frames | combined | http | frame-carry | 432 | 432 | 356.7 | 1.656 | 6.141 | 7.510 | 45989888 |
| frames | combined | http | frame-project | 432 | 432 | 326.5 | 1.916 | 6.902 | 7.223 | 52367360 |
| frames | combined | http | frame-project-carry | 432 | 432 | 365.0 | 1.734 | 6.037 | 6.697 | 54349824 |

## Matched ratios

Each comparison uses cases complete for those two arms in both blocks. Divide
the left arm median by the right within case and block, across mirrored starts.
Block columns give geometric means. A value below one means the right arm was
slower. Losses are case-block regressions. Worst identifies the minimum ratio.
The held suite compares search policies. Frame rows ordinarily hold layout fixed.
A left arm beginning with control/ instead fixes the reader and varies layout.

| Suite | Layout | Mode | Left | Right | Cases | Block0 | Block1 | Losses | Worst | Case/block |
|---|---|---|---|---|---|---|---|---|---|---|
| held | control | http | main | disabled | 54 | 1.025 | 0.967 | 61 | 0.863 | geometric-64/1 |
| held | control | http | main | forward | 54 | 1.251 | 1.188 | 28 | 0.264 | dense-256/1 |
| held | control | http | main | reverse | 54 | 1.447 | 1.398 | 19 | 0.918 | absent-link-256/1 |
| held | control | http | main | heuristic | 54 | 1.395 | 1.311 | 32 | 0.689 | one-slot-16/1 |
| held | control | http | main | independent | 54 | 1.285 | 1.252 | 42 | 0.718 | one-slot-16/1 |
| held | control | http | main | paired | 54 | 1.520 | 1.454 | 32 | 0.881 | absent-link-256/1 |
| held | control | http | main | meeting | 54 | 1.647 | 1.609 | 25 | 0.694 | one-slot-16/1 |
| held | control | http | main | cover | 54 | 1.414 | 1.373 | 28 | 0.353 | dense-256/0 |
| held | control | http | main | cover-reverse | 54 | 1.376 | 1.382 | 31 | 0.351 | dense-256/0 |
| held | control | http | main | matched | 54 | 1.643 | 1.585 | 29 | 0.711 | one-slot-16/1 |
| held | control | http | meeting | cover | 54 | 0.858 | 0.853 | 51 | 0.002 | dense-256/0 |
| held | control | http | meeting | cover-reverse | 54 | 0.836 | 0.859 | 61 | 0.002 | dense-256/0 |
| held | control | http | meeting | matched | 54 | 0.997 | 0.985 | 63 | 0.768 | sorted-64/1 |
| held | control | http | paired | matched | 54 | 1.081 | 1.090 | 51 | 0.703 | one-slot-16/1 |
| held | control | ids | main | disabled | 54 | 1.012 | 1.027 | 37 | 0.811 | absent-link-64/0 |
| held | control | ids | main | forward | 54 | 1.529 | 1.497 | 21 | 0.262 | dense-256/1 |
| held | control | ids | main | reverse | 54 | 1.757 | 1.752 | 19 | 0.857 | absent-link-256/0 |
| held | control | ids | main | heuristic | 54 | 1.706 | 1.721 | 16 | 0.905 | absent-link-16/0 |
| held | control | ids | main | independent | 54 | 1.535 | 1.551 | 33 | 0.893 | direct-256/1 |
| held | control | ids | main | paired | 54 | 1.947 | 1.934 | 19 | 0.859 | disjoint-16/0 |
| held | control | ids | main | meeting | 54 | 2.149 | 2.176 | 24 | 0.782 | empty-column-256/1 |
| held | control | ids | main | cover | 54 | 1.789 | 1.772 | 21 | 0.361 | dense-256/0 |
| held | control | ids | main | cover-reverse | 54 | 1.825 | 1.780 | 20 | 0.359 | dense-256/1 |
| held | control | ids | main | matched | 54 | 2.079 | 2.079 | 31 | 0.748 | empty-column-256/0 |
| held | control | ids | meeting | cover | 54 | 0.832 | 0.814 | 51 | 0.002 | dense-256/1 |
| held | control | ids | meeting | cover-reverse | 54 | 0.849 | 0.818 | 42 | 0.002 | dense-256/1 |
| held | control | ids | meeting | matched | 54 | 0.967 | 0.955 | 86 | 0.744 | nonempty-return-256/1 |
| held | control | ids | paired | matched | 54 | 1.067 | 1.075 | 77 | 0.694 | empty-column-256/0 |
| frames | control | http | main | disabled | 36 | 0.983 | 0.987 | 53 | 0.825 | span-miss-512/1 |
| frames | control | http | main | meeting | 36 | 2.070 | 2.009 | 37 | 0.537 | woven-miss-16384/1 |
| frames | control | http | main | frame-control | 36 | 2.083 | 1.846 | 38 | 0.518 | span-miss-4096/1 |
| frames | control | http | main | frame-meeting | 36 | 2.263 | 2.267 | 29 | 0.650 | woven-miss-16384/0 |
| frames | control | http | main | frame-packed | 36 | 1.608 | 1.604 | 43 | 0.312 | short-ordered-16384/0 |
| frames | control | http | main | frame-carry | 36 | 2.118 | 2.047 | 30 | 0.497 | woven-miss-16384/1 |
| frames | control | http | main | frame-project | 36 | 1.610 | 1.629 | 41 | 0.312 | short-ordered-16384/1 |
| frames | control | http | main | frame-project-carry | 36 | 2.072 | 2.127 | 33 | 0.546 | woven-miss-16384/0 |
| frames | control | http | frame-packed | frame-project | 36 | 1.001 | 1.016 | 28 | 0.882 | span-empty-512/0 |
| frames | control | http | frame-carry | frame-project-carry | 36 | 0.978 | 1.039 | 44 | 0.920 | span-miss-512/0 |
| frames | control | http | frame-project | frame-project-carry | 36 | 1.287 | 1.306 | 24 | 0.867 | span-miss-16384/0 |
| frames | control | ids | main | disabled | 36 | 1.025 | 1.006 | 23 | 0.946 | span-empty-4096/1 |
| frames | control | ids | main | meeting | 36 | 1.966 | 2.223 | 37 | 0.330 | woven-miss-16384/0 |
| frames | control | ids | main | frame-control | 36 | 2.198 | 2.249 | 33 | 0.565 | span-miss-512/0 |
| frames | control | ids | main | frame-meeting | 36 | 2.434 | 2.488 | 29 | 0.526 | woven-miss-16384/0 |
| frames | control | ids | main | frame-packed | 36 | 1.653 | 1.663 | 42 | 0.269 | short-ordered-512/1 |
| frames | control | ids | main | frame-carry | 36 | 2.328 | 2.280 | 33 | 0.491 | woven-miss-16384/1 |
| frames | control | ids | main | frame-project | 36 | 1.669 | 1.644 | 42 | 0.277 | short-ordered-512/1 |
| frames | control | ids | main | frame-project-carry | 36 | 2.277 | 2.232 | 33 | 0.489 | woven-miss-16384/0 |
| frames | control | ids | frame-packed | frame-project | 36 | 1.009 | 0.989 | 43 | 0.885 | span-empty-16384/0 |
| frames | control | ids | frame-carry | frame-project-carry | 36 | 0.978 | 0.979 | 56 | 0.911 | span-meet-4096/1 |
| frames | control | ids | frame-project | frame-project-carry | 36 | 1.364 | 1.357 | 24 | 0.855 | span-miss-4096/1 |
| frames | adaptive | ids | main | disabled | 36 | 0.994 | 0.999 | 45 | 0.951 | span-empty-4096/0 |
| frames | adaptive | ids | main | meeting | 36 | 2.213 | 2.197 | 38 | 0.545 | woven-miss-16384/1 |
| frames | adaptive | ids | main | frame-control | 36 | 2.210 | 2.208 | 37 | 0.560 | woven-miss-4096/1 |
| frames | adaptive | ids | main | frame-meeting | 36 | 2.513 | 2.444 | 31 | 0.617 | woven-miss-16384/1 |
| frames | adaptive | ids | main | frame-packed | 36 | 2.461 | 2.397 | 32 | 0.625 | woven-miss-16384/0 |
| frames | adaptive | ids | main | frame-carry | 36 | 2.509 | 2.472 | 29 | 0.620 | woven-miss-16384/1 |
| frames | adaptive | ids | main | frame-project | 36 | 2.295 | 2.221 | 30 | 0.542 | woven-miss-4096/1 |
| frames | adaptive | ids | main | frame-project-carry | 36 | 2.489 | 2.430 | 29 | 0.654 | span-miss-16384/1 |
| frames | adaptive | ids | frame-packed | frame-project | 36 | 0.933 | 0.927 | 60 | 0.706 | span-interleaved-16384/1 |
| frames | adaptive | ids | frame-carry | frame-project-carry | 36 | 0.992 | 0.983 | 50 | 0.900 | span-star-4096/1 |
| frames | adaptive | ids | frame-project | frame-project-carry | 36 | 1.085 | 1.094 | 9 | 0.908 | woven-hit-4096/0 |
| frames | adaptive | ids | control/frame-carry | frame-carry | 36 | 1.099 | 1.087 | 8 | 0.930 | short-direct-512/0 |
| frames | adaptive | ids | control/frame-project-carry | frame-project-carry | 36 | 1.115 | 1.092 | 7 | 0.930 | span-meet-512/1 |
| frames | adaptive | http | main | disabled | 36 | 1.003 | 1.026 | 23 | 0.935 | span-meet-512/1 |
| frames | adaptive | http | main | meeting | 36 | 2.126 | 2.121 | 32 | 0.583 | woven-miss-16384/1 |
| frames | adaptive | http | main | frame-control | 36 | 2.062 | 2.092 | 34 | 0.603 | span-miss-16384/0 |
| frames | adaptive | http | main | frame-meeting | 36 | 2.163 | 2.189 | 31 | 0.573 | woven-miss-16384/1 |
| frames | adaptive | http | main | frame-packed | 36 | 2.201 | 2.177 | 35 | 0.621 | woven-miss-16384/0 |
| frames | adaptive | http | main | frame-carry | 36 | 2.265 | 2.291 | 30 | 0.629 | woven-miss-16384/1 |
| frames | adaptive | http | main | frame-project | 36 | 2.074 | 2.120 | 29 | 0.582 | woven-miss-16384/0 |
| frames | adaptive | http | main | frame-project-carry | 36 | 2.155 | 2.295 | 30 | 0.632 | woven-miss-16384/0 |
| frames | adaptive | http | frame-packed | frame-project | 36 | 0.942 | 0.974 | 51 | 0.742 | span-interleaved-16384/0 |
| frames | adaptive | http | frame-carry | frame-project-carry | 36 | 0.951 | 1.002 | 52 | 0.861 | span-inverse-4096/0 |
| frames | adaptive | http | frame-project | frame-project-carry | 36 | 1.039 | 1.083 | 16 | 0.839 | woven-hit-16384/0 |
| frames | adaptive | http | control/frame-carry | frame-carry | 36 | 1.043 | 1.104 | 12 | 0.847 | short-direct-512/0 |
| frames | adaptive | http | control/frame-project-carry | frame-project-carry | 36 | 1.015 | 1.064 | 27 | 0.931 | span-meet-16384/0 |
| frames | shared | http | main | disabled | 36 | 1.028 | 0.998 | 26 | 0.809 | span-miss-512/1 |
| frames | shared | http | main | meeting | 36 | 2.184 | 2.123 | 28 | 0.575 | span-miss-16384/1 |
| frames | shared | http | main | frame-control | 36 | 2.206 | 2.132 | 30 | 0.597 | span-miss-16384/1 |
| frames | shared | http | main | frame-meeting | 36 | 2.356 | 2.232 | 28 | 0.616 | woven-miss-16384/1 |
| frames | shared | http | main | frame-packed | 36 | 1.960 | 1.925 | 35 | 0.469 | short-strided-4096/0 |
| frames | shared | http | main | frame-carry | 36 | 2.316 | 2.232 | 28 | 0.631 | woven-miss-16384/1 |
| frames | shared | http | main | frame-project | 36 | 1.951 | 1.906 | 33 | 0.457 | short-ordered-16384/1 |
| frames | shared | http | main | frame-project-carry | 36 | 2.169 | 2.239 | 28 | 0.623 | woven-miss-4096/0 |
| frames | shared | http | frame-packed | frame-project | 36 | 0.996 | 0.991 | 48 | 0.905 | span-miss-16384/1 |
| frames | shared | http | frame-carry | frame-project-carry | 36 | 0.937 | 1.003 | 51 | 0.804 | span-inverse-4096/0 |
| frames | shared | http | frame-project | frame-project-carry | 36 | 1.112 | 1.174 | 29 | 0.826 | woven-hit-4096/0 |
| frames | shared | http | control/frame-carry | frame-carry | 36 | 1.046 | 1.083 | 18 | 0.895 | span-empty-16384/0 |
| frames | shared | http | control/frame-project-carry | frame-project-carry | 36 | 1.002 | 1.045 | 28 | 0.877 | span-miss-512/1 |
| frames | shared | ids | main | disabled | 36 | 0.997 | 1.014 | 31 | 0.945 | short-direct-512/1 |
| frames | shared | ids | main | meeting | 36 | 2.158 | 2.158 | 39 | 0.543 | span-miss-16384/1 |
| frames | shared | ids | main | frame-control | 36 | 2.194 | 2.119 | 38 | 0.487 | woven-miss-16384/1 |
| frames | shared | ids | main | frame-meeting | 36 | 2.422 | 2.408 | 33 | 0.594 | woven-miss-16384/0 |
| frames | shared | ids | main | frame-packed | 36 | 1.856 | 2.019 | 43 | 0.426 | short-ordered-16384/1 |
| frames | shared | ids | main | frame-carry | 36 | 2.205 | 2.296 | 35 | 0.540 | woven-miss-16384/0 |
| frames | shared | ids | main | frame-project | 36 | 1.947 | 1.913 | 36 | 0.415 | short-ordered-4096/0 |
| frames | shared | ids | main | frame-project-carry | 36 | 2.325 | 2.351 | 31 | 0.598 | woven-miss-4096/1 |
| frames | shared | ids | frame-packed | frame-project | 36 | 1.049 | 0.947 | 44 | 0.838 | span-star-512/1 |
| frames | shared | ids | frame-carry | frame-project-carry | 36 | 1.054 | 1.024 | 27 | 0.874 | span-empty-16384/0 |
| frames | shared | ids | frame-project | frame-project-carry | 36 | 1.194 | 1.229 | 18 | 0.852 | span-star-16384/0 |
| frames | shared | ids | control/frame-carry | frame-carry | 36 | 0.961 | 1.007 | 44 | 0.842 | span-empty-16384/0 |
| frames | shared | ids | control/frame-project-carry | frame-project-carry | 36 | 1.036 | 1.053 | 25 | 0.792 | span-empty-16384/0 |
| frames | combined | ids | main | disabled | 36 | 1.006 | 1.004 | 26 | 0.881 | span-inverse-16384/1 |
| frames | combined | ids | main | meeting | 36 | 2.274 | 2.273 | 35 | 0.603 | span-miss-16384/0 |
| frames | combined | ids | main | frame-control | 36 | 2.214 | 2.309 | 33 | 0.582 | span-miss-16384/0 |
| frames | combined | ids | main | frame-meeting | 36 | 2.416 | 2.527 | 32 | 0.589 | woven-miss-16384/0 |
| frames | combined | ids | main | frame-packed | 36 | 2.416 | 2.496 | 28 | 0.565 | woven-miss-16384/0 |
| frames | combined | ids | main | frame-carry | 36 | 2.420 | 2.427 | 31 | 0.576 | woven-miss-16384/1 |
| frames | combined | ids | main | frame-project | 36 | 2.254 | 2.269 | 28 | 0.549 | span-miss-16384/0 |
| frames | combined | ids | main | frame-project-carry | 36 | 2.361 | 2.521 | 30 | 0.629 | woven-miss-4096/0 |
| frames | combined | ids | frame-packed | frame-project | 36 | 0.933 | 0.909 | 60 | 0.700 | span-interleaved-4096/0 |
| frames | combined | ids | frame-carry | frame-project-carry | 36 | 0.976 | 1.039 | 31 | 0.863 | span-star-4096/0 |
| frames | combined | ids | frame-project | frame-project-carry | 36 | 1.047 | 1.111 | 10 | 0.873 | woven-hit-4096/0 |
| frames | combined | ids | control/frame-carry | frame-carry | 36 | 1.045 | 1.056 | 15 | 0.859 | span-empty-16384/0 |
| frames | combined | ids | control/frame-project-carry | frame-project-carry | 36 | 1.042 | 1.120 | 15 | 0.891 | span-empty-4096/0 |
| frames | combined | http | main | disabled | 36 | 1.009 | 1.010 | 24 | 0.907 | span-empty-16384/1 |
| frames | combined | http | main | meeting | 36 | 2.099 | 2.131 | 34 | 0.576 | woven-miss-16384/0 |
| frames | combined | http | main | frame-control | 36 | 2.098 | 2.136 | 31 | 0.612 | woven-miss-16384/1 |
| frames | combined | http | main | frame-meeting | 36 | 2.230 | 2.246 | 31 | 0.599 | woven-miss-16384/0 |
| frames | combined | http | main | frame-packed | 36 | 2.284 | 2.318 | 27 | 0.662 | woven-miss-16384/1 |
| frames | combined | http | main | frame-carry | 36 | 2.233 | 2.294 | 28 | 0.596 | woven-miss-16384/0 |
| frames | combined | http | main | frame-project | 36 | 2.081 | 2.089 | 27 | 0.583 | span-miss-16384/1 |
| frames | combined | http | main | frame-project-carry | 36 | 2.286 | 2.254 | 28 | 0.708 | woven-miss-16384/1 |
| frames | combined | http | frame-packed | frame-project | 36 | 0.911 | 0.901 | 60 | 0.714 | span-interleaved-16384/0 |
| frames | combined | http | frame-carry | frame-project-carry | 36 | 1.024 | 0.982 | 40 | 0.856 | span-miss-512/1 |
| frames | combined | http | frame-project | frame-project-carry | 36 | 1.098 | 1.079 | 10 | 0.914 | span-empty-4096/1 |
| frames | combined | http | control/frame-carry | frame-carry | 36 | 1.043 | 1.120 | 11 | 0.915 | woven-hit-512/1 |
| frames | combined | http | control/frame-project-carry | frame-project-carry | 36 | 1.092 | 1.058 | 11 | 0.927 | span-miss-512/1 |

## Cache pairs

Only confirmed zero-residency starts without worker restart count. Median ms
for process startup, first request and immediate repeat use positions valid for
every arm. Resident, restarted and incomplete record excluded positions by arm.

| Layout | Mode | Arm | Starts | Resident | Restarted | Incomplete | Common | Startup | First | Warm |
|---|---|---|---|---|---|---|---|---|---|---|
| control | http | main | 4 | 0 | 0 | 0 | 4 | 53.015 | 9.138 | 5.349 |
| control | http | disabled | 4 | 0 | 0 | 0 | 4 | 52.815 | 8.788 | 5.268 |
| control | http | meeting | 4 | 0 | 0 | 0 | 4 | 52.680 | 10.967 | 7.352 |
| control | http | frame-meeting | 4 | 0 | 0 | 0 | 4 | 52.886 | 11.108 | 7.458 |
| control | http | frame-project-carry | 4 | 0 | 0 | 0 | 4 | 52.846 | 11.495 | 8.185 |
| control | ids | main | 4 | 0 | 0 | 0 | 4 | 10.239 | 7.793 | 4.382 |
| control | ids | disabled | 4 | 0 | 0 | 0 | 4 | 10.111 | 8.024 | 4.360 |
| control | ids | meeting | 4 | 0 | 0 | 0 | 4 | 10.004 | 10.446 | 7.049 |
| control | ids | frame-meeting | 4 | 0 | 0 | 0 | 4 | 9.920 | 9.653 | 6.575 |
| control | ids | frame-project-carry | 4 | 0 | 0 | 0 | 4 | 9.934 | 10.814 | 7.862 |
| adaptive | ids | main | 4 | 0 | 0 | 0 | 4 | 9.492 | 7.093 | 4.279 |
| adaptive | ids | disabled | 4 | 0 | 0 | 0 | 4 | 9.341 | 6.986 | 4.269 |
| adaptive | ids | meeting | 4 | 0 | 0 | 0 | 4 | 9.584 | 9.979 | 5.810 |
| adaptive | ids | frame-meeting | 4 | 0 | 0 | 0 | 4 | 9.239 | 9.508 | 5.308 |
| adaptive | ids | frame-project-carry | 4 | 0 | 0 | 0 | 4 | 9.602 | 8.485 | 6.408 |
| adaptive | http | main | 4 | 0 | 0 | 0 | 4 | 52.795 | 7.227 | 5.584 |
| adaptive | http | disabled | 4 | 0 | 0 | 0 | 4 | 52.684 | 7.023 | 5.393 |
| adaptive | http | meeting | 4 | 0 | 0 | 0 | 4 | 52.676 | 10.109 | 7.467 |
| adaptive | http | frame-meeting | 4 | 0 | 0 | 0 | 4 | 52.710 | 9.768 | 7.069 |
| adaptive | http | frame-project-carry | 4 | 0 | 0 | 0 | 4 | 52.733 | 8.990 | 6.500 |
| shared | http | main | 4 | 0 | 0 | 0 | 4 | 52.930 | 8.960 | 5.269 |
| shared | http | disabled | 4 | 0 | 0 | 0 | 4 | 52.894 | 8.651 | 5.242 |
| shared | http | meeting | 4 | 0 | 0 | 0 | 4 | 52.841 | 11.038 | 7.745 |
| shared | http | frame-meeting | 4 | 0 | 0 | 0 | 4 | 52.772 | 10.893 | 7.490 |
| shared | http | frame-project-carry | 4 | 0 | 0 | 0 | 4 | 52.754 | 9.921 | 7.090 |
| shared | ids | main | 4 | 0 | 0 | 0 | 4 | 9.467 | 7.097 | 4.192 |
| shared | ids | disabled | 4 | 0 | 0 | 0 | 4 | 9.228 | 7.191 | 4.293 |
| shared | ids | meeting | 4 | 0 | 0 | 0 | 4 | 9.663 | 9.671 | 6.834 |
| shared | ids | frame-meeting | 4 | 0 | 0 | 0 | 4 | 8.848 | 9.231 | 6.869 |
| shared | ids | frame-project-carry | 4 | 0 | 0 | 0 | 4 | 9.256 | 8.770 | 6.544 |
| combined | ids | main | 4 | 0 | 0 | 0 | 4 | 9.208 | 6.738 | 4.265 |
| combined | ids | disabled | 4 | 0 | 0 | 0 | 4 | 9.372 | 6.988 | 4.323 |
| combined | ids | meeting | 4 | 0 | 0 | 0 | 4 | 8.950 | 9.859 | 5.913 |
| combined | ids | frame-meeting | 4 | 0 | 0 | 0 | 4 | 9.141 | 9.466 | 5.222 |
| combined | ids | frame-project-carry | 4 | 0 | 0 | 0 | 4 | 8.970 | 8.327 | 6.098 |
| combined | http | main | 4 | 0 | 0 | 0 | 4 | 52.763 | 7.074 | 5.411 |
| combined | http | disabled | 4 | 0 | 0 | 0 | 4 | 52.667 | 6.923 | 5.411 |
| combined | http | meeting | 4 | 0 | 0 | 0 | 4 | 52.725 | 10.823 | 7.584 |
| combined | http | frame-meeting | 4 | 0 | 0 | 0 | 4 | 52.715 | 10.180 | 7.147 |
| combined | http | frame-project-carry | 4 | 0 | 0 | 0 | 4 | 52.706 | 9.582 | 6.611 |

## Dense separation

The exact meeting-prefix price on this held family is 2n+2. The ratio uses
events including end-of-list tokens. See [the proof](../../../docs/crj-native-cover.md).

| Mode | Arm | n | Events | OPT | Ratio |
|---|---|---|---|---|---|
| http | meeting | 16 | 36 | 34 | 18/17 |
| http | meeting | 64 | 132 | 130 | 66/65 |
| http | meeting | 256 | 516 | 514 | 258/257 |
| http | cover | 16 | 4096 | 34 | 2048/17 |
| http | cover | 64 | 262144 | 130 | 131072/65 |
| http | cover | 256 | 16777216 | 514 | 8388608/257 |
| http | cover-reverse | 16 | 4096 | 34 | 2048/17 |
| http | cover-reverse | 64 | 262144 | 130 | 131072/65 |
| http | cover-reverse | 256 | 16777216 | 514 | 8388608/257 |
| http | matched | 16 | 36 | 34 | 18/17 |
| http | matched | 64 | 132 | 130 | 66/65 |
| http | matched | 256 | 516 | 514 | 258/257 |
| ids | meeting | 16 | 36 | 34 | 18/17 |
| ids | meeting | 64 | 132 | 130 | 66/65 |
| ids | meeting | 256 | 516 | 514 | 258/257 |
| ids | cover | 16 | 4096 | 34 | 2048/17 |
| ids | cover | 64 | 262144 | 130 | 131072/65 |
| ids | cover | 256 | 16777216 | 514 | 8388608/257 |
| ids | cover-reverse | 16 | 4096 | 34 | 2048/17 |
| ids | cover-reverse | 64 | 262144 | 130 | 131072/65 |
| ids | cover-reverse | 256 | 16777216 | 514 | 8388608/257 |
| ids | matched | 16 | 36 | 34 | 18/17 |
| ids | matched | 64 | 132 | 130 | 66/65 |
| ids | matched | 256 | 516 | 514 | 258/257 |

## Instrumented work

Successful eligible batches without fallback. Clock fields are total nanoseconds.
Reads are lane frame reads. Probes count enabled reader directions. Read
attempts can end with a Plain, Gap, Shared or Declined projection. Peak is
the maximum charged operator memory in bytes. See the archive for rejected work.

| Suite | Layout | Mode | MiB | Arm | Batches | Events | Edges | Scheduler | Matching | Seeks | Advances | Reads | Probes | Plain | Gap | Shared | Declined | Peak |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tiny | control | http | 32 | forward | 16 | 262 | 141 | 62523 | 0 | 262 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2216 |
| tiny | control | http | 32 | reverse | 16 | 215 | 113 | 56893 | 0 | 215 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2216 |
| tiny | control | http | 32 | heuristic | 16 | 240 | 123 | 77743 | 0 | 240 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2216 |
| tiny | control | http | 32 | independent | 16 | 590 | 304 | 86348 | 0 | 590 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2312 |
| tiny | control | http | 32 | paired | 16 | 296 | 167 | 65365 | 0 | 296 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2568 |
| tiny | control | http | 32 | meeting | 16 | 202 | 108 | 58866 | 0 | 202 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2312 |
| tiny | control | http | 32 | cover | 16 | 217 | 122 | 99492 | 31433 | 217 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2000 |
| tiny | control | http | 32 | cover-reverse | 16 | 217 | 122 | 96713 | 45237 | 217 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2000 |
| tiny | control | http | 32 | matched | 16 | 224 | 118 | 106376 | 33346 | 224 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2320 |
| train | control | http | 32 | forward | 48 | 2238993 | 2167071 | 182808854 | 0 | 2238993 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 942096 |
| train | control | http | 32 | reverse | 48 | 134202 | 79917 | 13280946 | 0 | 134202 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 958496 |
| train | control | http | 32 | heuristic | 48 | 168969 | 97215 | 15913557 | 0 | 168969 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 942096 |
| train | control | http | 32 | independent | 48 | 410130 | 230232 | 26111337 | 0 | 410130 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 53280 |
| train | control | http | 32 | paired | 48 | 127848 | 90117 | 12496349 | 0 | 127848 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1597456 |
| train | control | http | 32 | meeting | 48 | 39978 | 20406 | 4340964 | 0 | 39978 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 811024 |
| train | control | http | 32 | cover | 48 | 2169483 | 2132634 | 156501400 | 302003 | 2169483 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 934944 |
| train | control | http | 32 | cover-reverse | 48 | 2169483 | 2132634 | 139407865 | 290765 | 2169483 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 934944 |
| train | control | http | 32 | matched | 48 | 40716 | 20769 | 4636992 | 279179 | 40716 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 811040 |
| tradeoff | control | http | 32 | forward | 6 | 150464 | 74896 | 14863237 | 0 | 150464 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3719200 |
| tradeoff | control | http | 32 | reverse | 6 | 150464 | 74896 | 15203649 | 0 | 150464 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3719200 |
| tradeoff | control | http | 32 | heuristic | 6 | 281568 | 140448 | 26265094 | 0 | 281568 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3719200 |
| tradeoff | control | http | 32 | independent | 6 | 38720 | 28032 | 2830795 | 0 | 38720 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 53408 |
| tradeoff | control | http | 32 | paired | 6 | 38720 | 28032 | 4045825 | 0 | 38720 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 376864 |
| tradeoff | control | http | 32 | meeting | 6 | 38720 | 28032 | 4700930 | 0 | 38720 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 376864 |
| tradeoff | control | http | 32 | cover | 6 | 150464 | 74896 | 11661844 | 99211 | 150464 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3704896 |
| tradeoff | control | http | 32 | cover-reverse | 6 | 150464 | 74896 | 11934684 | 98825 | 150464 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3704896 |
| tradeoff | control | http | 32 | matched | 6 | 38720 | 28032 | 5136591 | 93915 | 38720 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 376896 |
| held | control | http | 32 | forward | 48 | 17470206 | 17186607 | 1489412942 | 0 | 17470206 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3719200 |
| held | control | http | 32 | reverse | 48 | 530427 | 317049 | 51937753 | 0 | 530427 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3752000 |
| held | control | http | 32 | heuristic | 48 | 669858 | 386595 | 65206328 | 0 | 669858 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3719200 |
| held | control | http | 32 | independent | 48 | 1623918 | 914664 | 116123254 | 0 | 1623918 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 106560 |
| held | control | http | 32 | paired | 48 | 500136 | 354885 | 50971113 | 0 | 500136 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 6340640 |
| held | control | http | 32 | meeting | 48 | 149682 | 75678 | 16633553 | 0 | 149682 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3194912 |
| held | control | http | 32 | cover | 48 | 17191371 | 17047842 | 1146586115 | 452204 | 17191371 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3704896 |
| held | control | http | 32 | cover-reverse | 48 | 17191371 | 17047842 | 1220283462 | 530382 | 17191371 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3704896 |
| held | control | http | 32 | matched | 48 | 151152 | 76410 | 17581008 | 461614 | 151152 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3194944 |
| held | control | http | 1 | forward | 44 | 299006 | 278063 | 25311288 | 0 | 299006 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 241672 |
| held | control | http | 1 | reverse | 44 | 38264 | 22263 | 4429937 | 0 | 38264 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 249872 |
| held | control | http | 1 | heuristic | 44 | 46880 | 26529 | 5172667 | 0 | 46880 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 241672 |
| held | control | http | 1 | independent | 48 | 1623918 | 914664 | 102742166 | 0 | 1623918 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 106560 |
| held | control | http | 1 | paired | 46 | 41122 | 27456 | 4466123 | 0 | 41122 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 405512 |
| held | control | http | 1 | meeting | 47 | 18610 | 9886 | 2464471 | 0 | 18610 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 208904 |
| held | control | http | 1 | cover | 46 | 282827 | 270370 | 20780778 | 385280 | 282827 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 238096 |
| held | control | http | 1 | cover-reverse | 46 | 282827 | 270370 | 18822823 | 413109 | 282827 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 238096 |
| held | control | http | 1 | matched | 47 | 20080 | 10618 | 3030333 | 431659 | 20080 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 208912 |
| joint | combined | http | 32 | cover+control | 36 | 405564 | 202773 | 86431014 | 964744 | 405564 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 999904 |
| joint | combined | http | 32 | cover+project-carry | 36 | 405564 | 202773 | 85998339 | 949529 | 205875 | 199689 | 711 | 72 | 0 | 711 | 0 | 0 | 1022892 |
| joint | combined | http | 32 | cover-reverse+control | 36 | 382259 | 200463 | 83692312 | 979581 | 382259 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 999904 |
| joint | combined | http | 32 | cover-reverse+project-carry | 36 | 382259 | 200463 | 82146228 | 986020 | 184880 | 197379 | 711 | 72 | 0 | 395 | 316 | 0 | 1022892 |
| joint | combined | http | 32 | matched+control | 36 | 577608 | 374847 | 146009496 | 949620 | 577608 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1705296 |
| joint | combined | http | 32 | matched+project-carry | 36 | 577608 | 374847 | 136933226 | 1028911 | 211113 | 366495 | 1298 | 72 | 0 | 587 | 711 | 0 | 1728284 |
| tiny | control | ids | 32 | forward | 16 | 262 | 141 | 65483 | 0 | 262 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2216 |
| tiny | control | ids | 32 | reverse | 16 | 215 | 113 | 54649 | 0 | 215 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2216 |
| tiny | control | ids | 32 | heuristic | 16 | 240 | 123 | 67234 | 0 | 240 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2216 |
| tiny | control | ids | 32 | independent | 16 | 590 | 304 | 125390 | 0 | 590 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2312 |
| tiny | control | ids | 32 | paired | 16 | 296 | 167 | 67727 | 0 | 296 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2568 |
| tiny | control | ids | 32 | meeting | 16 | 202 | 108 | 56617 | 0 | 202 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2312 |
| tiny | control | ids | 32 | cover | 16 | 217 | 122 | 83928 | 37021 | 217 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2000 |
| tiny | control | ids | 32 | cover-reverse | 16 | 217 | 122 | 78921 | 30753 | 217 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2000 |
| tiny | control | ids | 32 | matched | 16 | 224 | 118 | 103058 | 29527 | 224 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2320 |
| train | control | ids | 32 | forward | 48 | 2238993 | 2167071 | 191051172 | 0 | 2238993 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 942096 |
| train | control | ids | 32 | reverse | 48 | 134202 | 79917 | 14942683 | 0 | 134202 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 958496 |
| train | control | ids | 32 | heuristic | 48 | 168969 | 97215 | 15728965 | 0 | 168969 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 942096 |
| train | control | ids | 32 | independent | 48 | 410130 | 230232 | 28584698 | 0 | 410130 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 53280 |
| train | control | ids | 32 | paired | 48 | 127848 | 90117 | 13388176 | 0 | 127848 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1597456 |
| train | control | ids | 32 | meeting | 48 | 39978 | 20406 | 4272734 | 0 | 39978 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 811024 |
| train | control | ids | 32 | cover | 48 | 2169483 | 2132634 | 142095574 | 319118 | 2169483 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 934944 |
| train | control | ids | 32 | cover-reverse | 48 | 2169483 | 2132634 | 147113019 | 297850 | 2169483 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 934944 |
| train | control | ids | 32 | matched | 48 | 40716 | 20769 | 5126573 | 283251 | 40716 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 811040 |
| tradeoff | control | ids | 32 | forward | 6 | 150464 | 74896 | 35612584 | 0 | 150464 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3719200 |
| tradeoff | control | ids | 32 | reverse | 6 | 150464 | 74896 | 15038065 | 0 | 150464 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3719200 |
| tradeoff | control | ids | 32 | heuristic | 6 | 281568 | 140448 | 26863340 | 0 | 281568 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3719200 |
| tradeoff | control | ids | 32 | independent | 6 | 38720 | 28032 | 2846878 | 0 | 38720 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 53408 |
| tradeoff | control | ids | 32 | paired | 6 | 38720 | 28032 | 4209716 | 0 | 38720 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 376864 |
| tradeoff | control | ids | 32 | meeting | 6 | 38720 | 28032 | 4765234 | 0 | 38720 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 376864 |
| tradeoff | control | ids | 32 | cover | 6 | 150464 | 74896 | 11912165 | 127725 | 150464 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3704896 |
| tradeoff | control | ids | 32 | cover-reverse | 6 | 150464 | 74896 | 12436019 | 92874 | 150464 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3704896 |
| tradeoff | control | ids | 32 | matched | 6 | 38720 | 28032 | 5771524 | 86955 | 38720 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 376896 |
| held | control | ids | 32 | forward | 48 | 17470206 | 17186607 | 1543917976 | 0 | 17470206 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3719200 |
| held | control | ids | 32 | reverse | 48 | 530427 | 317049 | 53127546 | 0 | 530427 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3752000 |
| held | control | ids | 32 | heuristic | 48 | 669858 | 386595 | 66336973 | 0 | 669858 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3719200 |
| held | control | ids | 32 | independent | 48 | 1623918 | 914664 | 100413746 | 0 | 1623918 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 106560 |
| held | control | ids | 32 | paired | 48 | 500136 | 354885 | 51700880 | 0 | 500136 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 6340640 |
| held | control | ids | 32 | meeting | 48 | 149682 | 75678 | 15851226 | 0 | 149682 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3194912 |
| held | control | ids | 32 | cover | 48 | 17191371 | 17047842 | 1185875787 | 473368 | 17191371 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3704896 |
| held | control | ids | 32 | cover-reverse | 48 | 17191371 | 17047842 | 1174841940 | 509022 | 17191371 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3704896 |
| held | control | ids | 32 | matched | 48 | 151152 | 76410 | 16170889 | 513339 | 151152 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3194944 |
| held | control | ids | 1 | forward | 44 | 299006 | 278063 | 24949663 | 0 | 299006 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 241672 |
| held | control | ids | 1 | reverse | 44 | 38264 | 22263 | 4324043 | 0 | 38264 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 249872 |
| held | control | ids | 1 | heuristic | 44 | 46880 | 26529 | 4705569 | 0 | 46880 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 241672 |
| held | control | ids | 1 | independent | 48 | 1623918 | 914664 | 100545556 | 0 | 1623918 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 106560 |
| held | control | ids | 1 | paired | 46 | 41122 | 27456 | 4682735 | 0 | 41122 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 405512 |
| held | control | ids | 1 | meeting | 47 | 18610 | 9886 | 2504928 | 0 | 18610 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 208904 |
| held | control | ids | 1 | cover | 46 | 282827 | 270370 | 18708863 | 374238 | 282827 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 238096 |
| held | control | ids | 1 | cover-reverse | 46 | 282827 | 270370 | 18633130 | 439067 | 282827 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 238096 |
| held | control | ids | 1 | matched | 47 | 20080 | 10618 | 3038205 | 492246 | 20080 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 208912 |
| joint | combined | ids | 32 | cover+control | 36 | 405564 | 202773 | 86069657 | 938898 | 405564 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 999904 |
| joint | combined | ids | 32 | cover+project-carry | 36 | 405564 | 202773 | 85150617 | 943726 | 205875 | 199689 | 711 | 72 | 0 | 711 | 0 | 0 | 1022892 |
| joint | combined | ids | 32 | cover-reverse+control | 36 | 382259 | 200463 | 81574116 | 1055721 | 382259 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 999904 |
| joint | combined | ids | 32 | cover-reverse+project-carry | 36 | 382259 | 200463 | 80962981 | 996056 | 184880 | 197379 | 711 | 72 | 0 | 395 | 316 | 0 | 1022892 |
| joint | combined | ids | 32 | matched+control | 36 | 577608 | 374847 | 140489043 | 929876 | 577608 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1705296 |
| joint | combined | ids | 32 | matched+project-carry | 36 | 577608 | 374847 | 134489071 | 928542 | 211113 | 366495 | 1298 | 72 | 0 | 587 | 711 | 0 | 1728284 |
| frames | control | http | 1 | meeting | 31 | 249906 | 178218 | 25682494 | 0 | 249906 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | control | http | 1 | frame-control | 31 | 249906 | 178218 | 62163585 | 0 | 249906 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | control | http | 1 | frame-meeting | 31 | 249906 | 178218 | 61518322 | 0 | 79254 | 170652 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | control | http | 1 | frame-packed | 31 | 249906 | 178218 | 64486132 | 0 | 79254 | 170652 | 30679 | 0 | 0 | 0 | 0 | 0 | 857880 |
| frames | control | http | 1 | frame-carry | 31 | 249906 | 178218 | 62676283 | 0 | 79254 | 170652 | 542 | 0 | 0 | 0 | 0 | 0 | 857880 |
| frames | control | http | 1 | frame-project | 31 | 249906 | 178218 | 64553822 | 0 | 79254 | 170652 | 30679 | 0 | 0 | 0 | 0 | 0 | 857880 |
| frames | control | http | 1 | frame-project-carry | 31 | 249906 | 178218 | 62669617 | 0 | 79254 | 170652 | 542 | 0 | 0 | 0 | 0 | 0 | 857880 |
| frames | control | http | 32 | meeting | 36 | 577608 | 374847 | 54662598 | 0 | 577608 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | control | http | 32 | frame-control | 36 | 577608 | 374847 | 139442311 | 0 | 577608 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | control | http | 32 | frame-meeting | 36 | 577608 | 374847 | 137932816 | 0 | 211113 | 366495 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | control | http | 32 | frame-packed | 36 | 577608 | 374847 | 140104433 | 0 | 211113 | 366495 | 31685 | 0 | 0 | 0 | 0 | 0 | 1709848 |
| frames | control | http | 32 | frame-carry | 36 | 577608 | 374847 | 137754690 | 0 | 211113 | 366495 | 1298 | 0 | 0 | 0 | 0 | 0 | 1709848 |
| frames | control | http | 32 | frame-project | 36 | 577608 | 374847 | 139841758 | 0 | 211113 | 366495 | 31685 | 0 | 0 | 0 | 0 | 0 | 1709848 |
| frames | control | http | 32 | frame-project-carry | 36 | 577608 | 374847 | 138202458 | 0 | 211113 | 366495 | 1298 | 0 | 0 | 0 | 0 | 0 | 1709848 |
| frames | control | ids | 1 | meeting | 31 | 249906 | 178218 | 26722270 | 0 | 249906 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | control | ids | 1 | frame-control | 31 | 249906 | 178218 | 62142711 | 0 | 249906 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | control | ids | 1 | frame-meeting | 31 | 249906 | 178218 | 65039005 | 0 | 79254 | 170652 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | control | ids | 1 | frame-packed | 31 | 249906 | 178218 | 63361251 | 0 | 79254 | 170652 | 30679 | 0 | 0 | 0 | 0 | 0 | 857880 |
| frames | control | ids | 1 | frame-carry | 31 | 249906 | 178218 | 62734192 | 0 | 79254 | 170652 | 542 | 0 | 0 | 0 | 0 | 0 | 857880 |
| frames | control | ids | 1 | frame-project | 31 | 249906 | 178218 | 74366210 | 0 | 79254 | 170652 | 30679 | 0 | 0 | 0 | 0 | 0 | 857880 |
| frames | control | ids | 1 | frame-project-carry | 31 | 249906 | 178218 | 72330549 | 0 | 79254 | 170652 | 542 | 0 | 0 | 0 | 0 | 0 | 857880 |
| frames | control | ids | 32 | meeting | 36 | 577608 | 374847 | 54693421 | 0 | 577608 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | control | ids | 32 | frame-control | 36 | 577608 | 374847 | 140343311 | 0 | 577608 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | control | ids | 32 | frame-meeting | 36 | 577608 | 374847 | 136749848 | 0 | 211113 | 366495 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | control | ids | 32 | frame-packed | 36 | 577608 | 374847 | 137728182 | 0 | 211113 | 366495 | 31685 | 0 | 0 | 0 | 0 | 0 | 1709848 |
| frames | control | ids | 32 | frame-carry | 36 | 577608 | 374847 | 151268899 | 0 | 211113 | 366495 | 1298 | 0 | 0 | 0 | 0 | 0 | 1709848 |
| frames | control | ids | 32 | frame-project | 36 | 577608 | 374847 | 139261710 | 0 | 211113 | 366495 | 31685 | 0 | 0 | 0 | 0 | 0 | 1709848 |
| frames | control | ids | 32 | frame-project-carry | 36 | 577608 | 374847 | 136842865 | 0 | 211113 | 366495 | 1298 | 0 | 0 | 0 | 0 | 0 | 1709848 |
| frames | adaptive | ids | 1 | meeting | 31 | 249906 | 178218 | 25357574 | 0 | 249906 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | adaptive | ids | 1 | frame-control | 31 | 249906 | 178218 | 63069890 | 0 | 249906 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | adaptive | ids | 1 | frame-meeting | 31 | 249906 | 178218 | 62962483 | 0 | 79254 | 170652 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | adaptive | ids | 1 | frame-packed | 31 | 249906 | 178218 | 62778376 | 0 | 79254 | 170652 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | adaptive | ids | 1 | frame-carry | 31 | 249906 | 178218 | 62097727 | 0 | 79254 | 170652 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | adaptive | ids | 1 | frame-project | 31 | 249906 | 178218 | 61690726 | 0 | 79254 | 170652 | 2958 | 62 | 0 | 2832 | 0 | 126 | 861918 |
| frames | adaptive | ids | 1 | frame-project-carry | 31 | 249906 | 178218 | 61448448 | 0 | 79254 | 170652 | 542 | 62 | 0 | 542 | 0 | 0 | 861918 |
| frames | adaptive | ids | 32 | meeting | 36 | 577608 | 374847 | 54287931 | 0 | 577608 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | adaptive | ids | 32 | frame-control | 36 | 577608 | 374847 | 142759844 | 0 | 577608 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | adaptive | ids | 32 | frame-meeting | 36 | 577608 | 374847 | 139277701 | 0 | 211113 | 366495 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | adaptive | ids | 32 | frame-packed | 36 | 577608 | 374847 | 140433611 | 0 | 211113 | 366495 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | adaptive | ids | 32 | frame-carry | 36 | 577608 | 374847 | 140677767 | 0 | 211113 | 366495 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | adaptive | ids | 32 | frame-project | 36 | 577608 | 374847 | 137368101 | 0 | 211113 | 366495 | 3726 | 72 | 0 | 3600 | 0 | 126 | 1713886 |
| frames | adaptive | ids | 32 | frame-project-carry | 36 | 577608 | 374847 | 135886496 | 0 | 211113 | 366495 | 1298 | 72 | 0 | 1298 | 0 | 0 | 1713886 |
| frames | adaptive | http | 1 | meeting | 31 | 249906 | 178218 | 25512434 | 0 | 249906 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | adaptive | http | 1 | frame-control | 31 | 249906 | 178218 | 62732670 | 0 | 249906 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | adaptive | http | 1 | frame-meeting | 31 | 249906 | 178218 | 62795116 | 0 | 79254 | 170652 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | adaptive | http | 1 | frame-packed | 31 | 249906 | 178218 | 61185234 | 0 | 79254 | 170652 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | adaptive | http | 1 | frame-carry | 31 | 249906 | 178218 | 62368764 | 0 | 79254 | 170652 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | adaptive | http | 1 | frame-project | 31 | 249906 | 178218 | 61074266 | 0 | 79254 | 170652 | 2958 | 62 | 0 | 2832 | 0 | 126 | 861918 |
| frames | adaptive | http | 1 | frame-project-carry | 31 | 249906 | 178218 | 61135492 | 0 | 79254 | 170652 | 542 | 62 | 0 | 542 | 0 | 0 | 861918 |
| frames | adaptive | http | 32 | meeting | 36 | 577608 | 374847 | 55550448 | 0 | 577608 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | adaptive | http | 32 | frame-control | 36 | 577608 | 374847 | 145686078 | 0 | 577608 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | adaptive | http | 32 | frame-meeting | 36 | 577608 | 374847 | 138990498 | 0 | 211113 | 366495 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | adaptive | http | 32 | frame-packed | 36 | 577608 | 374847 | 140260829 | 0 | 211113 | 366495 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | adaptive | http | 32 | frame-carry | 36 | 577608 | 374847 | 138281073 | 0 | 211113 | 366495 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | adaptive | http | 32 | frame-project | 36 | 577608 | 374847 | 141584599 | 0 | 211113 | 366495 | 3726 | 72 | 0 | 3600 | 0 | 126 | 1713886 |
| frames | adaptive | http | 32 | frame-project-carry | 36 | 577608 | 374847 | 137828679 | 0 | 211113 | 366495 | 1298 | 72 | 0 | 1298 | 0 | 0 | 1713886 |
| frames | shared | http | 1 | meeting | 31 | 249906 | 178218 | 26970056 | 0 | 249906 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | shared | http | 1 | frame-control | 31 | 249906 | 178218 | 64667446 | 0 | 249906 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | shared | http | 1 | frame-meeting | 31 | 249906 | 178218 | 61437171 | 0 | 79254 | 170652 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | shared | http | 1 | frame-packed | 31 | 249906 | 178218 | 63107991 | 0 | 79254 | 170652 | 14125 | 0 | 0 | 0 | 0 | 0 | 855600 |
| frames | shared | http | 1 | frame-carry | 31 | 249906 | 178218 | 61920818 | 0 | 79254 | 170652 | 272 | 0 | 0 | 0 | 0 | 0 | 855600 |
| frames | shared | http | 1 | frame-project | 31 | 249906 | 178218 | 61428463 | 0 | 79254 | 170652 | 14487 | 31 | 0 | 0 | 290 | 72 | 874289 |
| frames | shared | http | 1 | frame-project-carry | 31 | 249906 | 178218 | 60907611 | 0 | 79254 | 170652 | 542 | 31 | 0 | 0 | 270 | 0 | 874289 |
| frames | shared | http | 32 | meeting | 36 | 577608 | 374847 | 57582196 | 0 | 577608 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | shared | http | 32 | frame-control | 36 | 577608 | 374847 | 141099126 | 0 | 577608 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | shared | http | 32 | frame-meeting | 36 | 577608 | 374847 | 140255405 | 0 | 211113 | 366495 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | shared | http | 32 | frame-packed | 36 | 577608 | 374847 | 141813301 | 0 | 211113 | 366495 | 14577 | 0 | 0 | 0 | 0 | 0 | 1707568 |
| frames | shared | http | 32 | frame-carry | 36 | 577608 | 374847 | 141856532 | 0 | 211113 | 366495 | 587 | 0 | 0 | 0 | 0 | 0 | 1707568 |
| frames | shared | http | 32 | frame-project | 36 | 577608 | 374847 | 138196712 | 0 | 211113 | 366495 | 15387 | 36 | 0 | 0 | 738 | 72 | 1726257 |
| frames | shared | http | 32 | frame-project-carry | 36 | 577608 | 374847 | 137025765 | 0 | 211113 | 366495 | 1298 | 36 | 0 | 0 | 711 | 0 | 1726257 |
| frames | shared | ids | 1 | meeting | 31 | 249906 | 178218 | 26698509 | 0 | 249906 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | shared | ids | 1 | frame-control | 31 | 249906 | 178218 | 62332062 | 0 | 249906 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | shared | ids | 1 | frame-meeting | 31 | 249906 | 178218 | 60879015 | 0 | 79254 | 170652 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | shared | ids | 1 | frame-packed | 31 | 249906 | 178218 | 62506967 | 0 | 79254 | 170652 | 14125 | 0 | 0 | 0 | 0 | 0 | 855600 |
| frames | shared | ids | 1 | frame-carry | 31 | 249906 | 178218 | 61394289 | 0 | 79254 | 170652 | 272 | 0 | 0 | 0 | 0 | 0 | 855600 |
| frames | shared | ids | 1 | frame-project | 31 | 249906 | 178218 | 67721656 | 0 | 79254 | 170652 | 14487 | 31 | 0 | 0 | 290 | 72 | 874289 |
| frames | shared | ids | 1 | frame-project-carry | 31 | 249906 | 178218 | 60907168 | 0 | 79254 | 170652 | 542 | 31 | 0 | 0 | 270 | 0 | 874289 |
| frames | shared | ids | 32 | meeting | 36 | 577608 | 374847 | 60012958 | 0 | 577608 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | shared | ids | 32 | frame-control | 36 | 577608 | 374847 | 141554790 | 0 | 577608 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | shared | ids | 32 | frame-meeting | 36 | 577608 | 374847 | 141582393 | 0 | 211113 | 366495 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | shared | ids | 32 | frame-packed | 36 | 577608 | 374847 | 141256489 | 0 | 211113 | 366495 | 14577 | 0 | 0 | 0 | 0 | 0 | 1707568 |
| frames | shared | ids | 32 | frame-carry | 36 | 577608 | 374847 | 138495746 | 0 | 211113 | 366495 | 587 | 0 | 0 | 0 | 0 | 0 | 1707568 |
| frames | shared | ids | 32 | frame-project | 36 | 577608 | 374847 | 135441139 | 0 | 211113 | 366495 | 15387 | 36 | 0 | 0 | 738 | 72 | 1726257 |
| frames | shared | ids | 32 | frame-project-carry | 36 | 577608 | 374847 | 135826079 | 0 | 211113 | 366495 | 1298 | 36 | 0 | 0 | 711 | 0 | 1726257 |
| frames | combined | ids | 1 | meeting | 31 | 249906 | 178218 | 25679087 | 0 | 249906 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | combined | ids | 1 | frame-control | 31 | 249906 | 178218 | 63880648 | 0 | 249906 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | combined | ids | 1 | frame-meeting | 31 | 249906 | 178218 | 62087369 | 0 | 79254 | 170652 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | combined | ids | 1 | frame-packed | 31 | 249906 | 178218 | 63938277 | 0 | 79254 | 170652 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | combined | ids | 1 | frame-carry | 31 | 249906 | 178218 | 61793853 | 0 | 79254 | 170652 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | combined | ids | 1 | frame-project | 31 | 249906 | 178218 | 60458457 | 0 | 79254 | 170652 | 2958 | 62 | 0 | 2542 | 290 | 126 | 876308 |
| frames | combined | ids | 1 | frame-project-carry | 31 | 249906 | 178218 | 60748043 | 0 | 79254 | 170652 | 542 | 62 | 0 | 272 | 270 | 0 | 876308 |
| frames | combined | ids | 32 | meeting | 36 | 577608 | 374847 | 55877498 | 0 | 577608 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | combined | ids | 32 | frame-control | 36 | 577608 | 374847 | 150036107 | 0 | 577608 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | combined | ids | 32 | frame-meeting | 36 | 577608 | 374847 | 143951022 | 0 | 211113 | 366495 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | combined | ids | 32 | frame-packed | 36 | 577608 | 374847 | 137539617 | 0 | 211113 | 366495 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | combined | ids | 32 | frame-carry | 36 | 577608 | 374847 | 139093188 | 0 | 211113 | 366495 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | combined | ids | 32 | frame-project | 36 | 577608 | 374847 | 135258765 | 0 | 211113 | 366495 | 3726 | 72 | 0 | 2862 | 738 | 126 | 1728276 |
| frames | combined | ids | 32 | frame-project-carry | 36 | 577608 | 374847 | 134034334 | 0 | 211113 | 366495 | 1298 | 72 | 0 | 587 | 711 | 0 | 1728276 |
| frames | combined | http | 1 | meeting | 31 | 249906 | 178218 | 24847990 | 0 | 249906 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | combined | http | 1 | frame-control | 31 | 249906 | 178218 | 63262056 | 0 | 249906 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | combined | http | 1 | frame-meeting | 31 | 249906 | 178218 | 62664177 | 0 | 79254 | 170652 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | combined | http | 1 | frame-packed | 31 | 249906 | 178218 | 61599207 | 0 | 79254 | 170652 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | combined | http | 1 | frame-carry | 31 | 249906 | 178218 | 63335372 | 0 | 79254 | 170652 | 0 | 0 | 0 | 0 | 0 | 0 | 853320 |
| frames | combined | http | 1 | frame-project | 31 | 249906 | 178218 | 63838421 | 0 | 79254 | 170652 | 2958 | 62 | 0 | 2542 | 290 | 126 | 876308 |
| frames | combined | http | 1 | frame-project-carry | 31 | 249906 | 178218 | 61171892 | 0 | 79254 | 170652 | 542 | 62 | 0 | 272 | 270 | 0 | 876308 |
| frames | combined | http | 32 | meeting | 36 | 577608 | 374847 | 58565577 | 0 | 577608 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | combined | http | 32 | frame-control | 36 | 577608 | 374847 | 140056804 | 0 | 577608 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | combined | http | 32 | frame-meeting | 36 | 577608 | 374847 | 139601129 | 0 | 211113 | 366495 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | combined | http | 32 | frame-packed | 36 | 577608 | 374847 | 138821990 | 0 | 211113 | 366495 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | combined | http | 32 | frame-carry | 36 | 577608 | 374847 | 138545993 | 0 | 211113 | 366495 | 0 | 0 | 0 | 0 | 0 | 0 | 1705288 |
| frames | combined | http | 32 | frame-project | 36 | 577608 | 374847 | 139375944 | 0 | 211113 | 366495 | 3726 | 72 | 0 | 2862 | 738 | 126 | 1728276 |
| frames | combined | http | 32 | frame-project-carry | 36 | 577608 | 374847 | 135730825 | 0 | 211113 | 366495 | 1298 | 72 | 0 | 587 | 711 | 0 | 1728276 |
