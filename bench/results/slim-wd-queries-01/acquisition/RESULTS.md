# WDBench no-statistics acquisition tables

The [study guide](README.md) defines the arms, timers, populations and limitations. All comparisons use S for stock, O for compact offsets and R for compact offsets with range reuse. GM is the geometric mean of six block time ratios. Each numerator and denominator is a sum of request times on exactly the same ordered roster. Pooled percentiles use nearest ranks. The [method](METHOD.md) describes the independent audit and anonymization.

## Mini, 36 original SELECTs

### Process lifecycle

Each row contains six processes, each executing two complete passes. Both the p95 and p99 select the maximum at this sample size. Readiness is inside wall time. RSS is the child peak from the operating system.

| Start | API | Arm | Ready p50 / p95 / p99 ms | Wall p50 / p95 / p99 ms | Max RSS MiB | Lifecycle QPS |
|---|---|---|---|---|---|---|
| cold | embedded | S | 2191.4075 / 2232.3345 / 2232.3345 | 8873.1157 / 9225.3060 / 9225.3060 | 2700.17 | 8.015 |
| cold | embedded | O | 1414.9305 / 1611.8873 / 1611.8873 | 8259.8431 / 9011.2979 / 9011.2979 | 2696.76 | 8.568 |
| cold | embedded | R | 1395.7595 / 1437.3642 / 1437.3642 | 8188.3916 / 8613.1423 / 8613.1423 | 2675.01 | 8.729 |
| cold | http | S | 2188.9473 / 2227.1580 / 2227.1580 | 9014.9328 / 9151.6843 / 9151.6843 | 2720.21 | 8.042 |
| cold | http | O | 1430.5981 / 1470.0273 / 1470.0273 | 8406.3315 / 8591.5633 / 8591.5633 | 2745.61 | 8.573 |
| cold | http | R | 1412.7169 / 1517.0317 / 1517.0317 | 8612.8072 / 8900.3068 / 8900.3068 | 2725.35 | 8.456 |
| reopen | embedded | S | 1168.9254 / 1218.1723 / 1218.1723 | 5634.6578 / 6202.7955 / 6202.7955 | 2701.05 | 12.562 |
| reopen | embedded | O | 1088.1889 / 1107.6657 / 1107.6657 | 5710.7221 / 5894.7299 / 5894.7299 | 2672.74 | 12.716 |
| reopen | embedded | R | 1111.5664 / 1165.8018 / 1165.8018 | 5770.3451 / 6103.6592 / 6103.6592 | 2685.03 | 12.327 |
| reopen | http | S | 1177.9774 / 1210.2633 / 1210.2633 | 5846.4938 / 6108.3784 / 6108.3784 | 2735.68 | 12.137 |
| reopen | http | O | 1090.7486 / 1166.5706 / 1166.5706 | 6029.2312 / 6112.6248 / 6112.6248 | 2733.98 | 12.077 |
| reopen | http | R | 1097.7222 / 1259.6268 / 1259.6268 | 5849.9319 / 6075.3935 / 6075.3935 | 2734.74 | 12.412 |

### Service scope

The inner sum includes cache preparation and all four processes per service. The outer sum runs from the launch record to the receipt, including the surrounding checks. The memory column takes the maximum of the service peaks and can include file cache.

| Arm | Services | Inner sum s | Outer sum s | Peak bytes |
|---|---|---|---|---|
| S | 6 | 262.401 | 270.080 | 3,950,108,672 |
| O | 6 | 249.481 | 257.377 | 3,576,823,808 |
| R | 6 | 248.963 | 256.695 | 3,562,008,576 |

### Request clocks

| Process, API, pass | Arm | Calls | p50 / p95 / p99 ms | Total s | Serial QPS |
|---|---|---|---|---|---|
| cold embedded fresh | S | 216 | 21.5432 / 1201.6191 / 1511.4511 | 27.5973 | 7.827 |
| cold embedded fresh | O | 216 | 21.7441 / 1172.9910 / 1483.5962 | 27.9791 | 7.720 |
| cold embedded fresh | R | 216 | 19.8849 / 1180.5205 / 1489.1197 | 27.6654 | 7.808 |
| cold embedded repeat | S | 216 | 0.4399 / 619.0788 / 1385.9331 | 12.7821 | 16.899 |
| cold embedded repeat | O | 216 | 0.4212 / 613.3723 / 1478.5980 | 13.4000 | 16.119 |
| cold embedded repeat | R | 216 | 0.4147 / 617.5029 / 1362.7305 | 13.0598 | 16.539 |
| cold http fresh | S | 216 | 21.8416 / 1167.9247 / 1494.9616 | 27.6165 | 7.821 |
| cold http fresh | O | 216 | 21.6844 / 1151.1204 / 1539.6966 | 28.0349 | 7.705 |
| cold http fresh | R | 216 | 21.7732 / 1170.9423 / 1587.4336 | 28.6542 | 7.538 |
| cold http repeat | S | 216 | 0.9054 / 599.8718 / 1353.8879 | 12.6104 | 17.129 |
| cold http repeat | O | 216 | 0.9663 / 625.2227 / 1414.0788 | 13.3795 | 16.144 |
| cold http repeat | R | 216 | 1.0211 / 638.9659 / 1451.0663 | 13.3994 | 16.120 |
| reopen embedded fresh | S | 216 | 2.2330 / 589.9120 / 1385.5185 | 13.9257 | 15.511 |
| reopen embedded fresh | O | 216 | 2.1872 / 602.5817 / 1412.1271 | 14.1518 | 15.263 |
| reopen embedded fresh | R | 216 | 2.4280 / 630.4319 / 1437.2801 | 14.5696 | 14.825 |
| reopen embedded repeat | S | 216 | 0.4071 / 606.6969 / 1380.9008 | 13.0929 | 16.497 |
| reopen embedded repeat | O | 216 | 0.3850 / 618.5193 / 1394.8590 | 12.9170 | 16.722 |
| reopen embedded repeat | R | 216 | 0.4012 / 616.6520 / 1429.7985 | 13.3418 | 16.190 |
| reopen http fresh | S | 216 | 3.4185 / 605.5903 / 1459.5432 | 14.8127 | 14.582 |
| reopen http fresh | O | 216 | 3.6278 / 622.1115 / 1518.7100 | 15.0242 | 14.377 |
| reopen http fresh | R | 216 | 4.0327 / 621.9336 / 1430.8192 | 14.4489 | 14.949 |
| reopen http repeat | S | 216 | 0.9923 / 600.0369 / 1425.8051 | 13.2975 | 16.244 |
| reopen http repeat | O | 216 | 0.9683 / 632.4642 / 1431.4434 | 13.6933 | 15.774 |
| reopen http repeat | R | 216 | 0.9427 / 631.4054 / 1491.9634 | 13.2554 | 16.295 |

### Matched contrasts

Ratios above one indicate more time. Block losses count slower total times. Case losses sum the six signed time differences for each anonymous label before counting positive sums.

| Process, API, pass | Ratio | GM | p50 / p95 / p99 ratios | Blocks lost | Calls slower / tied / faster | Cases lost |
|---|---|---|---|---|---|---|
| cold embedded fresh | O/S | 1.0130 | 1.0093 / 0.9762 / 0.9816 | 4 | 117 / 0 / 99 | 26 |
| cold embedded fresh | R/O | 0.9893 | 0.9145 / 1.0064 / 1.0037 | 3 | 77 / 0 / 139 | 6 |
| cold embedded fresh | R/S | 1.0022 | 0.9230 / 0.9824 / 0.9852 | 2 | 83 / 0 / 133 | 9 |
| cold embedded repeat | O/S | 1.0483 | 0.9573 / 0.9908 / 1.0669 | 6 | 110 / 0 / 106 | 17 |
| cold embedded repeat | R/O | 0.9751 | 0.9846 / 1.0067 / 0.9216 | 2 | 92 / 0 / 124 | 12 |
| cold embedded repeat | R/S | 1.0223 | 0.9425 / 0.9975 / 0.9833 | 3 | 92 / 0 / 124 | 12 |
| cold http fresh | O/S | 1.0152 | 0.9928 / 0.9856 / 1.0299 | 3 | 109 / 0 / 107 | 17 |
| cold http fresh | R/O | 1.0205 | 1.0041 / 1.0172 / 1.0310 | 4 | 122 / 0 / 94 | 21 |
| cold http fresh | R/S | 1.0360 | 0.9969 / 1.0026 / 1.0619 | 4 | 122 / 0 / 94 | 21 |
| cold http repeat | O/S | 1.0604 | 1.0673 / 1.0423 / 1.0445 | 5 | 149 / 0 / 67 | 33 |
| cold http repeat | R/O | 1.0010 | 1.0567 / 1.0220 / 1.0262 | 3 | 111 / 0 / 105 | 17 |
| cold http repeat | R/S | 1.0614 | 1.1278 / 1.0652 / 1.0718 | 5 | 149 / 0 / 67 | 33 |
| reopen embedded fresh | O/S | 1.0177 | 0.9795 / 1.0215 / 1.0192 | 4 | 108 / 0 / 108 | 17 |
| reopen embedded fresh | R/O | 1.0296 | 1.1101 / 1.0462 / 1.0178 | 5 | 112 / 0 / 104 | 17 |
| reopen embedded fresh | R/S | 1.0478 | 1.0873 / 1.0687 / 1.0374 | 4 | 112 / 0 / 104 | 21 |
| reopen embedded repeat | O/S | 0.9870 | 0.9458 / 1.0195 / 1.0101 | 3 | 109 / 0 / 107 | 18 |
| reopen embedded repeat | R/O | 1.0337 | 1.0420 / 0.9970 / 1.0250 | 5 | 115 / 0 / 101 | 20 |
| reopen embedded repeat | R/S | 1.0202 | 0.9855 / 1.0164 / 1.0354 | 3 | 111 / 0 / 105 | 17 |
| reopen http fresh | O/S | 1.0139 | 1.0612 / 1.0273 / 1.0405 | 4 | 100 / 0 / 116 | 13 |
| reopen http fresh | R/O | 0.9608 | 1.1116 / 0.9997 / 0.9421 | 1 | 126 / 0 / 90 | 22 |
| reopen http fresh | R/S | 0.9742 | 1.1797 / 1.0270 / 0.9803 | 2 | 112 / 0 / 104 | 18 |
| reopen http repeat | O/S | 1.0299 | 0.9758 / 1.0540 / 1.0040 | 5 | 115 / 0 / 101 | 21 |
| reopen http repeat | R/O | 0.9654 | 0.9735 / 0.9983 / 1.0423 | 2 | 82 / 0 / 134 | 8 |
| reopen http repeat | R/S | 0.9943 | 0.9500 / 1.0523 / 1.0464 | 3 | 100 / 0 / 116 | 9 |

### Reversal and omission checks

Pair means follow blocks 0–1, 2–3, 4–5. Leading API means compare the three blocks per lead. The omission range drops one whole block at a time.

| Process, API, pass | Ratio | Pair means | Embedded / HTTP lead | Omit one, min / max |
|---|---|---|---|---|
| cold embedded fresh | O/S | 1.0636 / 0.9801 / 0.9973 | 1.0282 / 0.9981 | 0.9983 / 1.0253 |
| cold embedded fresh | R/O | 0.9231 / 1.0594 / 0.9901 | 0.9812 / 0.9974 | 0.9711 / 1.0068 |
| cold embedded fresh | R/S | 0.9818 / 1.0383 / 0.9874 | 1.0089 / 0.9955 | 0.9946 / 1.0075 |
| cold embedded repeat | O/S | 1.0557 / 1.0180 / 1.0720 | 1.0537 / 1.0430 | 1.0358 / 1.0555 |
| cold embedded repeat | R/O | 0.9109 / 1.0663 / 0.9546 | 0.9880 / 0.9624 | 0.9565 / 0.9896 |
| cold embedded repeat | R/S | 0.9617 / 1.0855 / 1.0233 | 1.0411 / 1.0037 | 1.0067 / 1.0397 |
| cold http fresh | O/S | 1.0307 / 1.0328 / 0.9829 | 1.0043 / 1.0262 | 1.0049 / 1.0238 |
| cold http fresh | R/O | 0.9351 / 1.0685 / 1.0636 | 0.9962 / 1.0454 | 1.0040 / 1.0413 |
| cold http fresh | R/S | 0.9638 / 1.1035 / 1.0455 | 1.0005 / 1.0727 | 1.0089 / 1.0556 |
| cold http repeat | O/S | 1.1172 / 1.0557 / 1.0110 | 1.0581 / 1.0627 | 1.0277 / 1.0959 |
| cold http repeat | R/O | 0.8890 / 1.0322 / 1.0929 | 1.0000 / 1.0019 | 0.9701 / 1.0317 |
| cold http repeat | R/S | 0.9932 / 1.0896 / 1.1050 | 1.0581 / 1.0648 | 1.0427 / 1.0913 |
| reopen embedded fresh | O/S | 1.0107 / 1.0505 / 0.9928 | 1.0045 / 1.0311 | 1.0057 / 1.0306 |
| reopen embedded fresh | R/O | 1.0244 / 1.0579 / 1.0072 | 1.0198 / 1.0395 | 1.0173 / 1.0380 |
| reopen embedded fresh | R/S | 1.0354 / 1.1113 / 0.9999 | 1.0244 / 1.0718 | 1.0344 / 1.0619 |
| reopen embedded repeat | O/S | 0.9086 / 1.0625 / 0.9960 | 1.0019 / 0.9723 | 0.9681 / 1.0092 |
| reopen embedded repeat | R/O | 1.0215 / 1.0633 / 1.0168 | 1.0032 / 1.0651 | 1.0184 / 1.0542 |
| reopen embedded repeat | R/S | 0.9282 / 1.1297 / 1.0128 | 1.0051 / 1.0357 | 0.9942 / 1.0518 |
| reopen http fresh | O/S | 1.0405 / 1.0164 / 0.9856 | 1.0110 / 1.0169 | 1.0051 / 1.0255 |
| reopen http fresh | R/O | 0.8817 / 0.9703 / 1.0369 | 0.9447 / 0.9773 | 0.9361 / 0.9815 |
| reopen http fresh | R/S | 0.9174 / 0.9862 / 1.0220 | 0.9551 / 0.9938 | 0.9599 / 0.9865 |
| reopen http repeat | O/S | 1.1137 / 1.0339 / 0.9488 | 1.0588 / 1.0019 | 1.0092 / 1.0614 |
| reopen http repeat | R/O | 0.8712 / 1.0584 / 0.9758 | 0.9652 / 0.9657 | 0.9453 / 0.9854 |
| reopen http repeat | R/S | 0.9703 / 1.0942 / 0.9259 | 1.0219 / 0.9674 | 0.9711 / 1.0251 |

### Exploratory checks and worst regressions

Exposure groups use written predicate–object terms and historical posting bounds. The position split uses whether the numerator arm ran before or after the denominator arm. The last column reports the largest increase in six-block total time.

| Process, API, pass | Ratio | None / short / long | Earlier / later | Label (+ms) |
|---|---|---|---|---|
| cold embedded fresh | O/S | 1.0196 / 1.0207 / 1.0102 | 0.9936 / 1.0329 | 22 (+127.8832) |
| cold embedded fresh | R/O | 0.9693 / 0.9857 / 0.9909 | 0.9814 / 0.9973 | 10 (+4.2003) |
| cold embedded fresh | R/S | 0.9883 / 1.0061 / 1.0010 | 1.0048 / 0.9995 | 22 (+122.6331) |
| cold embedded repeat | O/S | 0.9697 / 0.9900 / 1.0731 | 1.0695 / 1.0276 | 22 (+692.1229) |
| cold embedded repeat | R/O | 0.9706 / 1.0302 / 0.9543 | 0.9670 / 0.9833 | 16 (+117.8252) |
| cold embedded repeat | R/S | 0.9413 / 1.0200 / 1.0240 | 1.0575 / 0.9882 | 22 (+212.4477) |
| cold http fresh | O/S | 1.0337 / 1.0053 / 1.0188 | 1.0328 / 0.9979 | 22 (+264.9296) |
| cold http fresh | R/O | 0.9807 / 1.0414 / 1.0148 | 1.0210 / 1.0199 | 22 (+344.5662) |
| cold http fresh | R/S | 1.0138 / 1.0469 / 1.0339 | 1.0151 / 1.0573 | 22 (+609.4958) |
| cold http repeat | O/S | 1.0825 / 1.0560 / 1.0627 | 1.1490 / 0.9786 | 22 (+523.2414) |
| cold http repeat | R/O | 1.0194 / 1.0144 / 0.9951 | 1.0244 / 0.9781 | 16 (+54.7940) |
| cold http repeat | R/S | 1.1035 / 1.0712 / 1.0576 | 1.1103 / 1.0148 | 22 (+438.8320) |
| reopen embedded fresh | O/S | 0.9634 / 0.9979 / 1.0268 | 1.0052 / 1.0304 | 22 (+226.8593) |
| reopen embedded fresh | R/O | 1.0417 / 1.0175 / 1.0341 | 1.0169 / 1.0425 | 22 (+347.8537) |
| reopen embedded fresh | R/S | 1.0036 / 1.0154 / 1.0619 | 1.0539 / 1.0418 | 22 (+574.7130) |
| reopen embedded repeat | O/S | 0.9838 / 1.0093 / 0.9777 | 0.9681 / 1.0062 | 16 (+34.3880) |
| reopen embedded repeat | R/O | 1.0291 / 1.0130 / 1.0424 | 1.0683 / 1.0002 | 22 (+362.1119) |
| reopen embedded repeat | R/S | 1.0124 / 1.0225 / 1.0192 | 1.0445 / 0.9966 | 22 (+180.9572) |
| reopen http fresh | O/S | 1.0329 / 0.9991 / 1.0189 | 1.0363 / 0.9920 | 22 (+138.5369) |
| reopen http fresh | R/O | 1.0036 / 1.0296 / 0.9347 | 0.9663 / 0.9554 | 16 (+101.8909) |
| reopen http fresh | R/S | 1.0366 / 1.0286 / 0.9523 | 0.9534 / 0.9955 | 16 (+114.8256) |
| reopen http repeat | O/S | 1.0051 / 1.0344 / 1.0282 | 1.0486 / 1.0116 | 22 (+267.7240) |
| reopen http repeat | R/O | 0.9624 / 0.9879 / 0.9543 | 0.9571 / 0.9737 | 34 (+3.0383) |
| reopen http repeat | R/S | 0.9673 / 1.0219 / 0.9812 | 1.0059 / 0.9828 | 16 (+84.4934) |

### Time spent on cases with no written direct POS

Each range gives the smallest and largest share across the six full passes of the indicated type. The last column gives a conditional lower bound on the time ratio if only directly exposed requests could improve, with all other times fixed. It takes the geometric mean of the six shares separately for each arm. These are exploratory bounds.

| Process, API, pass | S % | O % | R % | Floors S / O / R |
|---|---|---|---|---|
| cold embedded fresh | 2.344–2.710 | 2.197–2.879 | 2.260–2.748 | 0.0249 / 0.0251 / 0.0246 |
| cold embedded repeat | 0.061–0.075 | 0.058–0.069 | 0.055–0.067 | 0.0007 / 0.0006 / 0.0006 |
| cold http fresh | 2.322–2.937 | 2.494–2.968 | 2.410–2.757 | 0.0260 / 0.0265 / 0.0254 |
| cold http repeat | 0.154–0.190 | 0.156–0.193 | 0.146–0.193 | 0.0017 / 0.0017 / 0.0018 |
| reopen embedded fresh | 0.631–0.808 | 0.620–0.734 | 0.631–0.741 | 0.0071 / 0.0067 / 0.0068 |
| reopen embedded repeat | 0.056–0.074 | 0.057–0.068 | 0.054–0.069 | 0.0006 / 0.0006 / 0.0006 |
| reopen http fresh | 0.794–1.012 | 0.796–0.977 | 0.838–0.993 | 0.0086 / 0.0087 / 0.0091 |
| reopen http repeat | 0.152–0.184 | 0.146–0.189 | 0.148–0.188 | 0.0017 / 0.0017 / 0.0017 |

## Counts, 280 rewritten statements

### Process lifecycle

Each row contains six processes, each executing two complete passes. Both the p95 and p99 select the maximum at this sample size. Readiness is inside wall time. RSS is the child peak from the operating system.

| Start | API | Arm | Ready p50 / p95 / p99 ms | Wall p50 / p95 / p99 ms | Max RSS MiB | Lifecycle QPS |
|---|---|---|---|---|---|---|
| cold | embedded | S | 2162.6837 / 2213.8191 / 2213.8191 | 6758.2901 / 6846.4055 / 6846.4055 | 1219.01 | 82.635 |
| cold | embedded | O | 1404.2870 / 1454.3840 / 1454.3840 | 6244.0182 / 6482.0389 / 6482.0389 | 1177.16 | 89.107 |
| cold | embedded | R | 1394.6381 / 1400.1413 / 1400.1413 | 6225.3019 / 6388.3107 / 6388.3107 | 1177.55 | 89.774 |
| cold | http | S | 2164.4784 / 2221.2161 / 2221.2161 | 7321.6591 / 7560.6781 / 7560.6781 | 1207.05 | 76.106 |
| cold | http | O | 1409.5056 / 1536.6786 / 1536.6786 | 6771.8446 / 6978.6479 / 6978.6479 | 1230.62 | 82.257 |
| cold | http | R | 1394.7431 / 1423.8603 / 1423.8603 | 6710.8422 / 7065.5517 / 7065.5517 | 1232.37 | 82.251 |
| reopen | embedded | S | 1180.0086 / 1199.4512 / 1199.4512 | 5425.0813 / 5530.2360 / 5530.2360 | 1219.70 | 103.528 |
| reopen | embedded | O | 1099.4077 / 1193.3559 / 1193.3559 | 5550.6492 / 5885.4227 / 5885.4227 | 1176.19 | 99.192 |
| reopen | embedded | R | 1100.7572 / 1219.7967 / 1219.7967 | 5563.8618 / 5965.6759 / 5965.6759 | 1176.88 | 99.220 |
| reopen | http | S | 1170.1667 / 1218.6919 / 1218.6919 | 5796.5316 / 5963.0280 / 5963.0280 | 1223.61 | 96.099 |
| reopen | http | O | 1120.0443 / 1184.4129 / 1184.4129 | 6167.0930 / 6381.0342 / 6381.0342 | 1210.46 | 90.282 |
| reopen | http | R | 1100.2817 / 1180.8756 / 1180.8756 | 6072.4912 / 6251.1393 / 6251.1393 | 1208.95 | 91.608 |

### Service scope

The inner sum includes cache preparation and all four processes per service. The outer sum runs from the launch record to the receipt, including the surrounding checks. The memory column takes the maximum of the service peaks and can include file cache.

| Arm | Services | Inner sum s | Outer sum s | Peak bytes |
|---|---|---|---|---|
| S | 6 | 233.388 | 241.677 | 2,598,899,712 |
| O | 6 | 230.826 | 239.140 | 2,200,338,432 |
| R | 6 | 229.481 | 238.175 | 2,197,663,744 |

### Request clocks

| Process, API, pass | Arm | Calls | p50 / p95 / p99 ms | Total s | Serial QPS |
|---|---|---|---|---|---|
| cold embedded fresh | S | 1680 | 0.5847 / 0.8399 / 1.2718 | 14.5265 | 115.650 |
| cold embedded fresh | O | 1680 | 0.5856 / 0.8336 / 1.0691 | 15.3510 | 109.439 |
| cold embedded fresh | R | 1680 | 0.5934 / 0.8556 / 1.0878 | 15.2256 | 110.341 |
| cold embedded repeat | S | 1680 | 0.0341 / 0.0577 / 0.0858 | 12.6733 | 132.563 |
| cold embedded repeat | O | 1680 | 0.0371 / 0.0702 / 0.1166 | 13.5370 | 124.104 |
| cold embedded repeat | R | 1680 | 0.0336 / 0.0622 / 0.0884 | 13.4953 | 124.488 |
| cold http fresh | S | 1680 | 1.1057 / 1.5093 / 2.9980 | 16.0754 | 104.508 |
| cold http fresh | O | 1680 | 1.0891 / 1.4467 / 2.0134 | 16.4164 | 102.336 |
| cold http fresh | R | 1680 | 1.1005 / 1.4415 / 1.9799 | 16.9311 | 99.226 |
| cold http repeat | S | 1680 | 0.4324 / 0.5510 / 0.6424 | 13.5817 | 123.696 |
| cold http repeat | O | 1680 | 0.4354 / 0.5817 / 0.7119 | 14.3503 | 117.071 |
| cold http repeat | R | 1680 | 0.4258 / 0.5382 / 0.6480 | 14.1021 | 119.131 |
| reopen embedded fresh | S | 1680 | 0.1084 / 0.1841 / 0.3792 | 12.2939 | 136.654 |
| reopen embedded fresh | O | 1680 | 0.1102 / 0.1935 / 0.4146 | 13.1018 | 128.226 |
| reopen embedded fresh | R | 1680 | 0.1090 / 0.1861 / 0.3871 | 13.2824 | 126.484 |
| reopen embedded repeat | S | 1680 | 0.0354 / 0.0608 / 0.0838 | 12.7484 | 131.782 |
| reopen embedded repeat | O | 1680 | 0.0349 / 0.0604 / 0.0827 | 13.6780 | 122.825 |
| reopen embedded repeat | R | 1680 | 0.0342 / 0.0610 / 0.0869 | 13.4970 | 124.472 |
| reopen http fresh | S | 1680 | 0.5424 / 0.8044 / 1.2266 | 13.3423 | 125.915 |
| reopen http fresh | O | 1680 | 0.5493 / 0.8140 / 1.2579 | 14.2940 | 117.531 |
| reopen http fresh | R | 1680 | 0.5437 / 0.8039 / 1.3190 | 14.4089 | 116.594 |
| reopen http repeat | S | 1680 | 0.4278 / 0.5308 / 0.6273 | 13.1830 | 127.437 |
| reopen http repeat | O | 1680 | 0.4350 / 0.5642 / 0.6666 | 14.6717 | 114.506 |
| reopen http repeat | R | 1680 | 0.4244 / 0.5461 / 0.6786 | 14.1170 | 119.005 |

### Matched contrasts

Ratios above one indicate more time. Block losses count slower total times. Case losses sum the six signed time differences for each anonymous label before counting positive sums.

| Process, API, pass | Ratio | GM | p50 / p95 / p99 ratios | Blocks lost | Calls slower / tied / faster | Cases lost |
|---|---|---|---|---|---|---|
| cold embedded fresh | O/S | 1.0567 | 1.0017 / 0.9925 / 0.8406 | 6 | 844 / 0 / 836 | 128 |
| cold embedded fresh | R/O | 0.9919 | 1.0132 / 1.0264 / 1.0176 | 2 | 910 / 0 / 770 | 184 |
| cold embedded fresh | R/S | 1.0482 | 1.0148 / 1.0187 / 0.8553 | 6 | 882 / 0 / 798 | 163 |
| cold embedded repeat | O/S | 1.0681 | 1.0863 / 1.2179 / 1.3590 | 6 | 925 / 1 / 754 | 192 |
| cold embedded repeat | R/O | 0.9968 | 0.9057 / 0.8859 / 0.7583 | 4 | 652 / 2 / 1026 | 96 |
| cold embedded repeat | R/S | 1.0647 | 0.9839 / 1.0789 / 1.0306 | 5 | 754 / 1 / 925 | 152 |
| cold http fresh | O/S | 1.0215 | 0.9850 / 0.9585 / 0.6716 | 5 | 766 / 0 / 914 | 105 |
| cold http fresh | R/O | 1.0307 | 1.0104 / 0.9964 / 0.9834 | 6 | 882 / 0 / 798 | 157 |
| cold http fresh | R/S | 1.0529 | 0.9953 / 0.9551 / 0.6604 | 5 | 809 / 0 / 871 | 105 |
| cold http repeat | O/S | 1.0568 | 1.0071 / 1.0557 / 1.1082 | 6 | 889 / 0 / 791 | 172 |
| cold http repeat | R/O | 0.9829 | 0.9779 / 0.9252 / 0.9103 | 1 | 714 / 0 / 966 | 79 |
| cold http repeat | R/S | 1.0387 | 0.9848 / 0.9768 / 1.0088 | 5 | 785 / 0 / 895 | 120 |
| reopen embedded fresh | O/S | 1.0661 | 1.0164 / 1.0506 / 1.0935 | 6 | 974 / 0 / 706 | 159 |
| reopen embedded fresh | R/O | 1.0138 | 0.9893 / 0.9622 / 0.9336 | 4 | 680 / 2 / 998 | 106 |
| reopen embedded fresh | R/S | 1.0808 | 1.0055 / 1.0109 / 1.0209 | 6 | 850 / 0 / 830 | 120 |
| reopen embedded repeat | O/S | 1.0725 | 0.9850 / 0.9937 / 0.9873 | 6 | 795 / 0 / 885 | 145 |
| reopen embedded repeat | R/O | 0.9860 | 0.9799 / 1.0096 / 1.0512 | 2 | 737 / 3 / 940 | 118 |
| reopen embedded repeat | R/S | 1.0575 | 0.9652 / 1.0033 / 1.0379 | 4 | 689 / 0 / 991 | 125 |
| reopen http fresh | O/S | 1.0708 | 1.0128 / 1.0120 / 1.0255 | 5 | 891 / 0 / 789 | 169 |
| reopen http fresh | R/O | 1.0087 | 0.9897 / 0.9876 / 1.0486 | 4 | 818 / 0 / 862 | 127 |
| reopen http fresh | R/S | 1.0801 | 1.0023 / 0.9994 / 1.0753 | 6 | 833 / 0 / 847 | 146 |
| reopen http repeat | O/S | 1.1127 | 1.0167 / 1.0628 / 1.0626 | 6 | 923 / 0 / 757 | 179 |
| reopen http repeat | R/O | 0.9625 | 0.9757 / 0.9679 / 1.0181 | 1 | 776 / 0 / 904 | 110 |
| reopen http repeat | R/S | 1.0710 | 0.9920 / 1.0288 / 1.0818 | 6 | 829 / 0 / 851 | 151 |

### Reversal and omission checks

Pair means follow blocks 0–1, 2–3, 4–5. Leading API means compare the three blocks per lead. The omission range drops one whole block at a time.

| Process, API, pass | Ratio | Pair means | Embedded / HTTP lead | Omit one, min / max |
|---|---|---|---|---|
| cold embedded fresh | O/S | 1.0654 / 1.0240 / 1.0816 | 1.0440 / 1.0696 | 1.0492 / 1.0684 |
| cold embedded fresh | R/O | 0.9729 / 1.0231 / 0.9805 | 0.9991 / 0.9848 | 0.9830 / 0.9980 |
| cold embedded fresh | R/S | 1.0365 / 1.0477 / 1.0605 | 1.0430 / 1.0534 | 1.0445 / 1.0530 |
| cold embedded repeat | O/S | 1.1073 / 1.0541 / 1.0441 | 1.1059 / 1.0317 | 1.0489 / 1.0784 |
| cold embedded repeat | R/O | 0.9590 / 1.0441 / 0.9890 | 0.9933 / 1.0003 | 0.9823 / 1.0169 |
| cold embedded repeat | R/S | 1.0619 / 1.1006 / 1.0327 | 1.0985 / 1.0320 | 1.0468 / 1.0817 |
| cold http fresh | O/S | 1.0270 / 1.0039 / 1.0338 | 1.0123 / 1.0308 | 1.0166 / 1.0324 |
| cold http fresh | R/O | 1.0120 / 1.0170 / 1.0640 | 1.0091 / 1.0528 | 1.0138 / 1.0356 |
| cold http fresh | R/S | 1.0393 / 1.0209 / 1.0999 | 1.0215 / 1.0851 | 1.0311 / 1.0692 |
| cold http repeat | O/S | 1.0641 / 1.0500 / 1.0562 | 1.0441 / 1.0695 | 1.0501 / 1.0613 |
| cold http repeat | R/O | 0.9683 / 1.0000 / 0.9806 | 0.9857 / 0.9801 | 0.9794 / 0.9909 |
| cold http repeat | R/S | 1.0304 / 1.0500 / 1.0357 | 1.0292 / 1.0483 | 1.0316 / 1.0471 |
| reopen embedded fresh | O/S | 1.0290 / 1.0684 / 1.1021 | 1.0810 / 1.0513 | 1.0508 / 1.0739 |
| reopen embedded fresh | R/O | 1.0067 / 1.0062 / 1.0287 | 1.0041 / 1.0236 | 1.0081 / 1.0219 |
| reopen embedded fresh | R/S | 1.0359 / 1.0750 / 1.1337 | 1.0855 / 1.0761 | 1.0651 / 1.0969 |
| reopen embedded repeat | O/S | 1.0935 / 1.0196 / 1.1065 | 1.0856 / 1.0596 | 1.0597 / 1.0857 |
| reopen embedded repeat | R/O | 0.9715 / 0.9852 / 1.0016 | 0.9952 / 0.9769 | 0.9638 / 1.0036 |
| reopen embedded repeat | R/S | 1.0623 / 1.0045 / 1.1083 | 1.0803 / 1.0352 | 1.0261 / 1.0701 |
| reopen http fresh | O/S | 1.0721 / 1.0927 / 1.0482 | 1.0590 / 1.0827 | 1.0544 / 1.0869 |
| reopen http fresh | R/O | 0.9873 / 1.0169 / 1.0222 | 1.0193 / 0.9982 | 0.9986 / 1.0264 |
| reopen http fresh | R/S | 1.0585 / 1.1112 / 1.0715 | 1.0795 / 1.0808 | 1.0708 / 1.0870 |
| reopen http repeat | O/S | 1.0820 / 1.1425 / 1.1143 | 1.1382 / 1.0877 | 1.0968 / 1.1195 |
| reopen http repeat | R/O | 1.0064 / 0.9328 / 0.9500 | 0.9582 / 0.9668 | 0.9506 / 0.9722 |
| reopen http repeat | R/S | 1.0889 / 1.0657 / 1.0586 | 1.0906 / 1.0516 | 1.0641 / 1.0778 |

### Exploratory checks and worst regressions

Exposure groups use written predicate–object terms and historical posting bounds. The position split uses whether the numerator arm ran before or after the denominator arm. The last column reports the largest increase in six-block total time.

| Process, API, pass | Ratio | None / short / long | Earlier / later | Label (+ms) |
|---|---|---|---|---|
| cold embedded fresh | O/S | 1.0594 / 0.9885 / 1.0053 | 1.0609 / 1.0526 | 165 (+832.2063) |
| cold embedded fresh | R/O | 0.9908 / 1.0242 / 1.0155 | 0.9943 / 0.9896 | 134 (+0.7191) |
| cold embedded fresh | R/S | 1.0496 / 1.0124 / 1.0210 | 1.0512 / 1.0452 | 165 (+690.9171) |
| cold embedded repeat | O/S | 1.0681 / 1.0746 / 1.0957 | 1.0490 / 1.0877 | 165 (+858.0353) |
| cold embedded repeat | R/O | 0.9970 / 0.9401 / 0.8737 | 1.0185 / 0.9756 | 64 (+0.0744) |
| cold embedded repeat | R/S | 1.0649 / 1.0102 / 0.9573 | 1.1033 / 1.0275 | 165 (+821.2775) |
| cold http fresh | O/S | 1.0248 / 0.9799 / 0.9777 | 1.0241 / 1.0188 | 165 (+386.2161) |
| cold http fresh | R/O | 1.0328 / 0.9961 / 1.0082 | 1.0455 / 1.0162 | 165 (+506.4187) |
| cold http fresh | R/S | 1.0585 / 0.9760 / 0.9857 | 1.0105 / 1.0970 | 165 (+892.6349) |
| cold http repeat | O/S | 1.0578 / 1.0328 / 1.0137 | 1.0548 / 1.0588 | 165 (+751.6256) |
| cold http repeat | R/O | 0.9835 / 0.9590 / 0.9704 | 0.9798 / 0.9860 | 83 (+0.4188) |
| cold http repeat | R/S | 1.0404 / 0.9905 / 0.9837 | 1.0286 / 1.0489 | 165 (+530.8052) |
| reopen embedded fresh | O/S | 1.0666 / 1.0048 / 1.0190 | 1.0788 / 1.0535 | 165 (+802.2123) |
| reopen embedded fresh | R/O | 1.0141 / 0.9886 / 0.9714 | 1.0356 / 0.9925 | 165 (+186.0356) |
| reopen embedded fresh | R/S | 1.0817 / 0.9934 / 0.9898 | 1.1085 / 1.0537 | 165 (+988.2479) |
| reopen embedded repeat | O/S | 1.0728 / 0.9745 / 0.9856 | 1.0637 / 1.0814 | 165 (+929.9799) |
| reopen embedded repeat | R/O | 0.9860 / 1.0271 / 0.9517 | 0.9787 / 0.9934 | 41 (+0.0956) |
| reopen embedded repeat | R/S | 1.0578 / 1.0009 / 0.9380 | 1.1039 / 1.0131 | 165 (+749.3398) |
| reopen http fresh | O/S | 1.0734 / 1.0092 / 1.0202 | 1.0941 / 1.0481 | 165 (+937.8832) |
| reopen http fresh | R/O | 1.0095 / 0.9940 / 0.9860 | 0.9706 / 1.0484 | 165 (+122.0973) |
| reopen http fresh | R/S | 1.0836 / 1.0031 / 1.0059 | 1.0869 / 1.0734 | 165 (+1059.9805) |
| reopen http repeat | O/S | 1.1156 / 1.0253 / 1.0229 | 1.1062 / 1.1192 | 165 (+1471.1896) |
| reopen http repeat | R/O | 0.9620 / 0.9806 / 0.9776 | 0.9549 / 0.9702 | 166 (+0.7696) |
| reopen http repeat | R/S | 1.0733 / 1.0054 / 1.0000 | 1.0795 / 1.0625 | 165 (+930.6729) |

### Time spent on cases with no written direct POS

Each range gives the smallest and largest share across the six full passes of the indicated type. The last column gives a conditional lower bound on the time ratio if only directly exposed requests could improve, with all other times fixed. It takes the geometric mean of the six shares separately for each arm. These are exploratory bounds.

| Process, API, pass | S % | O % | R % | Floors S / O / R |
|---|---|---|---|---|
| cold embedded fresh | 95.528–96.061 | 95.939–96.154 | 95.708–96.149 | 0.9579 / 0.9603 / 0.9592 |
| cold embedded repeat | 99.689–99.747 | 99.695–99.757 | 99.709–99.757 | 0.9972 / 0.9972 / 0.9974 |
| cold http fresh | 92.560–92.881 | 92.590–93.155 | 92.913–93.598 | 0.9272 / 0.9302 / 0.9321 |
| cold http repeat | 96.591–97.012 | 96.659–97.082 | 96.751–97.029 | 0.9676 / 0.9686 / 0.9692 |
| reopen embedded fresh | 98.955–99.053 | 99.000–99.114 | 99.062–99.130 | 0.9901 / 0.9906 / 0.9909 |
| reopen embedded repeat | 99.693–99.735 | 99.725–99.764 | 99.720–99.768 | 0.9972 / 0.9974 / 0.9974 |
| reopen http fresh | 95.382–95.845 | 95.603–96.148 | 95.707–96.347 | 0.9563 / 0.9586 / 0.9594 |
| reopen http repeat | 96.498–96.788 | 96.581–97.191 | 96.758–97.030 | 0.9670 / 0.9696 / 0.9691 |

## File residency at reopen

Minima and maxima across the six reopen scans in each row, in percent of each file’s pages. Each active manifest had one page. All 72 prelaunch cold scans and their 72 preceding readbacks showed zero resident pages on both images. All 72 reopen scans showed zero on the idle image. Gap is from the preceding child’s exit observation to worker start, including cache surveys.

| Panel | API | Arm | Manifest | Dictionary | SPO | POS | PSO | OSP | Gap s |
|---|---|---|---|---|---|---|---|---|---|
| mini | embedded | S | 100.00–100.00 | 5.96–5.98 | 3.27–3.28 | 4.43–4.43 | 3.66–3.67 | 3.37–3.37 | 2.150–2.268 |
| mini | embedded | O | 100.00–100.00 | 5.96–5.98 | 2.09–2.10 | 2.23–2.23 | 2.07–2.07 | 1.62–1.62 | 2.173–2.343 |
| mini | embedded | R | 100.00–100.00 | 5.96–5.98 | 2.08–2.10 | 2.23–2.23 | 2.06–2.07 | 1.62–1.62 | 2.182–2.328 |
| mini | http | S | 100.00–100.00 | 5.96–5.98 | 3.27–3.28 | 4.43–4.43 | 3.67–3.67 | 3.37–3.37 | 2.156–2.393 |
| mini | http | O | 100.00–100.00 | 5.96–5.98 | 2.08–2.11 | 2.23–2.23 | 2.06–2.07 | 1.62–1.62 | 2.159–2.264 |
| mini | http | R | 100.00–100.00 | 5.96–5.98 | 2.08–2.10 | 2.23–2.23 | 2.06–2.07 | 1.62–1.62 | 2.154–2.220 |
| counts | embedded | S | 100.00–100.00 | 4.59–4.59 | 2.29–2.29 | 3.77–3.77 | 10.65–10.65 | 3.37–3.37 | 2.272–2.444 |
| counts | embedded | O | 100.00–100.00 | 4.59–4.59 | 1.10–1.10 | 1.55–1.56 | 9.17–9.17 | 1.62–1.62 | 2.268–2.517 |
| counts | embedded | R | 100.00–100.00 | 4.59–4.59 | 1.10–1.10 | 1.55–1.56 | 9.17–9.17 | 1.62–1.62 | 2.270–2.445 |
| counts | http | S | 100.00–100.00 | 4.59–4.59 | 2.29–2.29 | 3.77–3.77 | 10.65–10.65 | 3.37–3.37 | 2.136–2.323 |
| counts | http | O | 100.00–100.00 | 4.59–4.59 | 1.10–1.10 | 1.55–1.56 | 9.17–9.17 | 1.62–1.62 | 2.151–2.515 |
| counts | http | R | 100.00–100.00 | 4.59–4.59 | 1.10–1.10 | 1.55–1.56 | 9.17–9.17 | 1.62–1.62 | 2.130–2.220 |
