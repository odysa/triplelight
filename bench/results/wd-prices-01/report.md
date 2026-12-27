# Native pricing results

The assigned denominator is 576 sessions and 5,760 requests. Every arm has 120 attempts per panel. The two rates divide verified requests by the sum of driver seconds and the sum of outer bracket seconds respectively. Both include time spent on unsuccessful calls.

Each percentile and maximum uses that arm’s verified primary clocks in milliseconds. Peak is the largest worker cgroup charge in MiB. Timeouts combine engine and client deadlines here. [Failures](failures.tsv) separates them and includes every other call missing a match.

The primary ratio divides calibrated0-meeting time by calibrated-meeting time. Values above one favor calibrated-meeting. Each block compares sums on the stated queries. W/T/L counts strict wins, ties and losses across 12 blocks. The range drops one block at a time from the geometric mean. The last column counts individual candidate slowdowns beyond 1.5× and gives the number of paired calls in the cohort.

## Embedded Rust, cold

Common query numbers are 234, 129, 133, 125, 126, 124, 132, 127, 123. The primary arms both verified /143 in 12 of 12 blocks.

| Arm | Verified | Timeouts | Driver req/s | Outer req/s | p50 | p95 | p99 | Max | Peak |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| stock | 108/120 | 12 | 0.0844 | 0.0843 | 1299.4575 | 10451.0651 | 10636.9781 | 10880.3441 | 4226.2070 |
| main-meeting | 120/120 | 0 | 0.4284 | 0.4261 | 703.1216 | 2377.5141 | 2535.6013 | 2592.8879 | 7017.1055 |
| forward | 120/120 | 0 | 0.4338 | 0.4314 | 674.1071 | 2217.3281 | 2304.1280 | 2371.2141 | 6996.9180 |
| heuristic | 120/120 | 0 | 0.4318 | 0.4295 | 691.5251 | 2329.3051 | 2407.1985 | 2438.2314 | 7024.8633 |
| paired | 120/120 | 0 | 0.4279 | 0.4257 | 756.5145 | 2409.2990 | 2553.4232 | 2553.7691 | 7049.6602 |
| meeting | 120/120 | 0 | 0.4280 | 0.4258 | 686.4442 | 2430.2122 | 2582.5756 | 2641.8277 | 7035.1719 |
| calibrated0-paired | 120/120 | 0 | 0.4352 | 0.4329 | 668.7483 | 2201.6457 | 2330.3709 | 2627.1790 | 7014.7773 |
| calibrated0-meeting | 120/120 | 0 | 0.4348 | 0.4325 | 659.7938 | 2250.3743 | 2370.3404 | 2402.0701 | 7001.6328 |
| endpoint-paired | 120/120 | 0 | 0.4386 | 0.4361 | 745.5068 | 2122.7859 | 2188.3929 | 2204.8683 | 7040.8555 |
| endpoint-meeting | 120/120 | 0 | 0.4377 | 0.4352 | 647.8477 | 2105.6901 | 2226.1820 | 2361.7562 | 7012.5938 |
| calibrated-paired | 120/120 | 0 | 0.4380 | 0.4356 | 690.6452 | 2139.0949 | 2264.5209 | 2306.1179 | 7060.5273 |
| calibrated-meeting | 120/120 | 0 | 0.4348 | 0.4324 | 684.9799 | 2168.7031 | 2272.2782 | 2298.5111 | 7080.6875 |

| Primary cohort | Queries | Geo. mean | Median | W/T/L | Omit one | Slower / calls |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| Common | 9 | 0.9903 | 0.9809 | 4/0/8 | 0.9808–0.9948 | 1/108 |
| Pair | 10 | 1.0044 | 1.0025 | 6/0/6 | 0.9959–1.0093 | 1/120 |
| /143 | 1 | 1.0432 | 1.0702 | 9/0/3 | 1.0375–1.0520 | 0/12 |

Across all 120 available paired matches, including partial series, 1 crossed the slower threshold and 1 crossed the faster threshold. See [query details](cases.tsv) for zero clocks.

## Embedded Rust, repeat

Common query numbers are 234, 129, 133, 125, 126, 124, 132, 127, 123. The primary arms both verified /143 in 12 of 12 blocks.

| Arm | Verified | Timeouts | Driver req/s | Outer req/s | p50 | p95 | p99 | Max | Peak |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| stock | 108/120 | 12 | 0.0857 | 0.0856 | 1129.5593 | 10396.2633 | 10560.1796 | 10683.0470 | 3278.4609 |
| main-meeting | 120/120 | 0 | 0.4733 | 0.4705 | 691.1369 | 2110.0166 | 2316.1270 | 2330.9658 | 5655.4219 |
| forward | 120/120 | 0 | 0.4748 | 0.4720 | 698.1698 | 2019.1501 | 2168.7795 | 2191.7809 | 5648.9570 |
| heuristic | 120/120 | 0 | 0.4801 | 0.4772 | 674.9333 | 1972.2192 | 2058.1474 | 2063.2757 | 5644.1914 |
| paired | 120/120 | 0 | 0.4717 | 0.4689 | 671.4449 | 2151.5783 | 2195.5441 | 2337.2380 | 5694.4805 |
| meeting | 120/120 | 0 | 0.4717 | 0.4690 | 699.8628 | 2185.0336 | 2284.6969 | 2330.3795 | 5639.3203 |
| calibrated0-paired | 120/120 | 0 | 0.4783 | 0.4755 | 693.4430 | 1987.3570 | 2114.5154 | 2492.6951 | 5643.0703 |
| calibrated0-meeting | 120/120 | 0 | 0.4770 | 0.4742 | 673.5614 | 1990.4096 | 2123.6426 | 2169.4571 | 5668.0664 |
| endpoint-paired | 120/120 | 0 | 0.4756 | 0.4727 | 685.6896 | 1956.1682 | 2062.5137 | 2082.3712 | 5667.4922 |
| endpoint-meeting | 120/120 | 0 | 0.4764 | 0.4736 | 684.5836 | 1886.1039 | 2001.0281 | 2033.6922 | 5661.9375 |
| calibrated-paired | 120/120 | 0 | 0.4763 | 0.4733 | 678.9482 | 1913.4487 | 2018.1743 | 2040.4573 | 5707.6250 |
| calibrated-meeting | 120/120 | 0 | 0.4767 | 0.4738 | 675.4429 | 1944.1954 | 2032.7946 | 2089.2114 | 5646.1680 |

| Primary cohort | Queries | Geo. mean | Median | W/T/L | Omit one | Slower / calls |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| Common | 9 | 1.0067 | 0.9910 | 5/0/7 | 0.9930–1.0158 | 0/108 |
| Pair | 10 | 1.0117 | 1.0017 | 7/0/5 | 0.9999–1.0207 | 0/120 |
| /143 | 1 | 1.0262 | 1.0373 | 7/0/5 | 1.0146–1.0373 | 0/12 |

Across all 120 available paired matches, including partial series, 0 crossed the slower threshold and 0 crossed the faster threshold. See [query details](cases.tsv) for zero clocks.

## HTTP, cold

Common query numbers are 234, 129, 133, 125, 126, 124, 132, 127, 123. The primary arms both verified /143 in 12 of 12 blocks.

| Arm | Verified | Timeouts | Driver req/s | Outer req/s | p50 | p95 | p99 | Max | Peak |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| stock | 108/120 | 12 | 0.0848 | 0.0847 | 1638.7881 | 10319.7915 | 10502.6234 | 10807.8207 | 4234.1172 |
| main-meeting | 120/120 | 0 | 0.4374 | 0.4350 | 743.2240 | 3710.7226 | 3917.6978 | 4046.5853 | 7144.1875 |
| forward | 120/120 | 0 | 0.4427 | 0.4403 | 675.7670 | 3495.5929 | 3622.4124 | 3652.5846 | 7043.4844 |
| heuristic | 120/120 | 0 | 0.4375 | 0.4351 | 757.1440 | 3603.8084 | 3842.6832 | 3901.2350 | 7130.4531 |
| paired | 120/120 | 0 | 0.4397 | 0.4372 | 733.7485 | 3664.4969 | 3828.8463 | 3903.7116 | 7049.4297 |
| meeting | 120/120 | 0 | 0.4395 | 0.4370 | 681.6122 | 3750.9327 | 3853.0392 | 3918.4236 | 7076.9805 |
| calibrated0-paired | 120/120 | 0 | 0.4410 | 0.4387 | 723.5577 | 3527.9233 | 3832.8787 | 3841.3612 | 7091.0391 |
| calibrated0-meeting | 120/120 | 0 | 0.4430 | 0.4406 | 678.4117 | 3474.3619 | 3695.0035 | 3895.7958 | 7113.2734 |
| endpoint-paired | 120/120 | 0 | 0.4429 | 0.4404 | 770.4218 | 3445.3330 | 3556.6329 | 3573.3191 | 7061.5234 |
| endpoint-meeting | 120/120 | 0 | 0.4448 | 0.4424 | 656.1221 | 3402.5563 | 3593.6970 | 3683.3654 | 7056.1680 |
| calibrated-paired | 120/120 | 0 | 0.4429 | 0.4405 | 672.8414 | 3460.6138 | 3739.5133 | 3798.7288 | 7122.5859 |
| calibrated-meeting | 120/120 | 0 | 0.4456 | 0.4431 | 658.2688 | 3437.1055 | 3624.4975 | 3861.2597 | 7104.1328 |

| Primary cohort | Queries | Geo. mean | Median | W/T/L | Omit one | Slower / calls |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| Common | 9 | 0.9919 | 0.9909 | 5/0/7 | 0.9852–1.0040 | 0/108 |
| Pair | 10 | 1.0025 | 1.0084 | 6/0/6 | 0.9971–1.0124 | 0/120 |
| /143 | 1 | 1.0216 | 1.0452 | 8/0/4 | 1.0166–1.0293 | 0/12 |

Across all 120 available paired matches, including partial series, 0 crossed the slower threshold and 0 crossed the faster threshold. See [query details](cases.tsv) for zero clocks.

## HTTP, repeat

Common query numbers are 234, 129, 133, 125, 126, 124, 132, 127, 123. The primary arms both verified /143 in 12 of 12 blocks.

| Arm | Verified | Timeouts | Driver req/s | Outer req/s | p50 | p95 | p99 | Max | Peak |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| stock | 108/120 | 12 | 0.0861 | 0.0860 | 1231.5228 | 10332.8803 | 10428.7540 | 10610.7172 | 3281.8008 |
| main-meeting | 120/120 | 0 | 0.4824 | 0.4795 | 695.9964 | 3044.0921 | 3226.2879 | 3328.0763 | 5750.0352 |
| forward | 120/120 | 0 | 0.4812 | 0.4783 | 724.6054 | 3021.4801 | 3082.3378 | 3264.4247 | 5717.3867 |
| heuristic | 120/120 | 0 | 0.4852 | 0.4823 | 691.8891 | 2999.0945 | 3157.7264 | 3227.2636 | 5763.5234 |
| paired | 120/120 | 0 | 0.4853 | 0.4823 | 702.5112 | 3016.8829 | 3167.8211 | 3220.5876 | 5729.9453 |
| meeting | 120/120 | 0 | 0.4871 | 0.4839 | 656.5694 | 3071.7103 | 3259.6810 | 3288.7263 | 5716.1641 |
| calibrated0-paired | 120/120 | 0 | 0.4942 | 0.4911 | 660.6852 | 2786.6696 | 3187.0891 | 3224.1594 | 5768.7305 |
| calibrated0-meeting | 120/120 | 0 | 0.4870 | 0.4841 | 672.7853 | 2955.0230 | 3155.3473 | 3165.4716 | 5774.3867 |
| endpoint-paired | 120/120 | 0 | 0.4883 | 0.4855 | 666.8961 | 2848.5128 | 2997.1102 | 3205.2933 | 5740.0898 |
| endpoint-meeting | 120/120 | 0 | 0.4890 | 0.4860 | 694.4447 | 2967.2724 | 3057.0835 | 3213.1854 | 5692.6328 |
| calibrated-paired | 120/120 | 0 | 0.4881 | 0.4850 | 655.9726 | 2900.0940 | 3114.1851 | 3174.0756 | 5743.2188 |
| calibrated-meeting | 120/120 | 0 | 0.4907 | 0.4876 | 691.6507 | 2743.4096 | 2990.1415 | 3117.7531 | 5715.7188 |

| Primary cohort | Queries | Geo. mean | Median | W/T/L | Omit one | Slower / calls |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| Common | 9 | 0.9932 | 0.9891 | 6/0/6 | 0.9865–1.0056 | 0/108 |
| Pair | 10 | 1.0173 | 1.0185 | 10/0/2 | 1.0109–1.0302 | 0/120 |
| /143 | 1 | 1.0660 | 1.0753 | 10/0/2 | 1.0583–1.0801 | 0/12 |

Across all 120 available paired matches, including partial series, 0 crossed the slower threshold and 0 crossed the faster threshold. See [query details](cases.tsv) for zero clocks.
