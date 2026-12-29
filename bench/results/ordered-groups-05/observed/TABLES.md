# Observed order on six paired requests

Read the [setup and limitations](METHOD.md) before interpreting these measurements. A ratio below one favors the numerator. The first two tables use a fixed pair order. The last column lists six corresponding counts of strict losses out of 24 blocks each. No matched call or matched total tied exactly.

## All set comparisons

For each block, sum the query times of each arm on the indicated requests and divide. The table shows the geometric mean over 24 paired blocks. Overall uses all six queries. S and V invoke the same implementation under separate labels.

| Set | API | X/V | X/F | X/S | S/V | V/F | S/F | Slower /24 in column order |
|---|---|---|---|---|---|---|---|---|
| legal | Rust first | 0.061921 | 0.942491 | 0.060878 | 1.017134 | 15.220819 | 15.481615 | 0, 4, 0, 16, 24, 24 |
| legal | Rust repeat | 0.053017 | 0.948745 | 0.052990 | 1.000506 | 17.895178 | 17.904225 | 0, 4, 0, 11, 24, 24 |
| legal | HTTP first | 0.220977 | 1.027740 | 0.216839 | 1.019085 | 4.650885 | 4.739645 | 0, 15, 0, 14, 24, 24 |
| legal | HTTP repeat | 0.208865 | 1.110606 | 0.207008 | 1.008970 | 5.317340 | 5.365036 | 0, 18, 0, 12, 24, 24 |
| late | Rust first | 1.068397 | 16.210349 | 1.069874 | 0.998619 | 15.172587 | 15.151641 | 22, 24, 19, 11, 24, 24 |
| late | Rust repeat | 1.027417 | 17.758704 | 1.030178 | 0.997320 | 17.284810 | 17.238481 | 17, 24, 20, 12, 24, 24 |
| late | HTTP first | 1.042064 | 4.966800 | 1.044597 | 0.997575 | 4.766311 | 4.754753 | 20, 24, 18, 10, 24, 24 |
| late | HTTP repeat | 0.989950 | 5.203175 | 0.982370 | 1.007716 | 5.255996 | 5.296554 | 8, 24, 9, 12, 24, 24 |
| overall | Rust first | 0.567152 | 8.593383 | 0.562620 | 1.008054 | 15.151827 | 15.273857 | 0, 24, 0, 13, 24, 24 |
| overall | Rust repeat | 0.539198 | 9.480135 | 0.539715 | 0.999043 | 17.581906 | 17.565074 | 0, 24, 0, 10, 24, 24 |
| overall | HTTP first | 0.634263 | 2.981552 | 0.629166 | 1.008100 | 4.700817 | 4.738895 | 0, 24, 0, 13, 24, 24 |
| overall | HTTP repeat | 0.600459 | 3.173931 | 0.595433 | 1.008441 | 5.285840 | 5.330457 | 0, 24, 0, 17, 24, 24 |

## All individual requests

The same computation on one matched request per block. Each loss is recoverable with its exact nanosecond clocks from the replay.

| Case | API | X/V | X/F | X/S | S/V | V/F | S/F | Slower /24 in column order |
|---|---|---|---|---|---|---|---|---|
| ridgeok | Rust first | 0.050129 | 0.926143 | 0.048850 | 1.026184 | 18.475295 | 18.959055 | 0, 4, 0, 16, 24, 24 |
| ridgeok | Rust repeat | 0.044936 | 0.984723 | 0.045487 | 0.987884 | 21.914034 | 21.648519 | 0, 11, 0, 11, 24, 24 |
| ridgeok | HTTP first | 0.188645 | 1.077186 | 0.186244 | 1.012891 | 5.710127 | 5.783736 | 0, 16, 0, 12, 24, 24 |
| ridgeok | HTTP repeat | 0.182229 | 1.118423 | 0.181504 | 1.003994 | 6.137458 | 6.161973 | 0, 17, 0, 12, 24, 24 |
| ridgelate | Rust first | 1.088145 | 20.471090 | 1.074007 | 1.013164 | 18.812827 | 19.060482 | 18, 24, 17, 13, 24, 24 |
| ridgelate | Rust repeat | 1.003483 | 20.586075 | 1.006529 | 0.996974 | 20.514613 | 20.452533 | 15, 24, 15, 10, 24, 24 |
| ridgelate | HTTP first | 1.068652 | 5.913084 | 1.075250 | 0.993864 | 5.533215 | 5.499263 | 18, 24, 19, 9, 24, 24 |
| ridgelate | HTTP repeat | 0.967781 | 5.845003 | 0.971263 | 0.996415 | 6.039591 | 6.017939 | 7, 24, 10, 13, 24, 24 |
| foldok | Rust first | 0.057067 | 1.034541 | 0.057149 | 0.998566 | 18.128411 | 18.102424 | 0, 15, 0, 11, 24, 24 |
| foldok | Rust repeat | 0.051686 | 1.050055 | 0.050436 | 1.024769 | 20.316192 | 20.819408 | 0, 14, 0, 16, 24, 24 |
| foldok | HTTP first | 0.203115 | 1.012842 | 0.199587 | 1.017679 | 4.986537 | 5.074693 | 0, 12, 0, 13, 24, 24 |
| foldok | HTTP repeat | 0.203146 | 1.165634 | 0.202530 | 1.003043 | 5.737912 | 5.755370 | 0, 20, 0, 13, 24, 24 |
| foldlate | Rust first | 1.092294 | 19.678285 | 1.096129 | 0.996502 | 18.015553 | 17.952530 | 20, 24, 17, 11, 24, 24 |
| foldlate | Rust repeat | 1.048938 | 21.550518 | 1.070789 | 0.979593 | 20.545091 | 20.125836 | 17, 24, 18, 11, 24, 24 |
| foldlate | HTTP first | 1.037139 | 5.741419 | 1.030952 | 1.006002 | 5.535824 | 5.569047 | 14, 24, 15, 9, 24, 24 |
| foldlate | HTTP repeat | 1.017137 | 5.671829 | 1.000067 | 1.017069 | 5.576266 | 5.671448 | 14, 24, 15, 13, 24, 24 |
| denseok | Rust first | 0.079629 | 0.897858 | 0.078108 | 1.019466 | 11.275582 | 11.495070 | 0, 3, 0, 17, 24, 24 |
| denseok | Rust repeat | 0.064637 | 0.865716 | 0.064794 | 0.997573 | 13.393481 | 13.360970 | 0, 2, 0, 14, 24, 24 |
| denseok | HTTP first | 0.271469 | 0.992890 | 0.265879 | 1.021025 | 3.657470 | 3.734370 | 0, 10, 0, 15, 24, 24 |
| denseok | HTTP repeat | 0.241040 | 1.056143 | 0.236436 | 1.019473 | 4.381607 | 4.466930 | 0, 15, 0, 13, 24, 24 |
| denselate | Rust first | 1.022054 | 11.322014 | 1.040904 | 0.981891 | 11.077704 | 10.877101 | 15, 24, 18, 11, 24, 24 |
| denselate | Rust repeat | 1.040358 | 13.520145 | 1.028344 | 1.011682 | 12.995667 | 13.147488 | 20, 24, 19, 13, 24, 24 |
| denselate | HTTP first | 1.011667 | 3.823606 | 1.021242 | 0.990623 | 3.779512 | 3.744073 | 14, 24, 17, 11, 24, 24 |
| denselate | HTTP repeat | 0.997782 | 4.371949 | 0.983211 | 1.014820 | 4.381668 | 4.446605 | 12, 24, 9, 14, 24, 24 |

## Work observed in diagnostics

For each request the recorded counters agreed across both APIs and both passes. Candidates are outer × inner witness occurrences. Matches count distinct hit cells. Keys count distinct complete ordering tuples. Each packed entry gives runs and distribution passes. V and S report their ordinary packed work after fallback. X reports that work for late requests and the inner count, emission positions and mixed prefix count for direct execution. This table gives no timed route counts.

| Case | Candidates | Matches | Rows | Keys | F | V and S | X |
|---|---|---|---|---|---|---|---|
| ridgeok | 131072 | 1024 | 16384 | 1024 | 1024 / 3 | 16384 / 3 | direct 128 / 1024 / 8 |
| ridgelate | 131072 | 1024 | 16384 | 1024 | 1024 / 4 | 16384 / 4 | 16384 / 4 |
| foldok | 131072 | 512 | 8192 | 512 | 512 / 2 | 1024 / 4 | direct 128 / 1024 / 8 |
| foldlate | 131072 | 512 | 8192 | 512 | 512 / 4 | 1024 / 4 | 1024 / 4 |
| denseok | 27648 | 6784 | 20352 | 1024 | 6784 / 3 | 20352 / 3 | direct 128 / 1024 / 8 |
| denselate | 27648 | 6784 | 20352 | 1024 | 6784 / 4 | 20352 / 4 | 20352 / 4 |

F retains the same run count within each pair. Its late member adds a distribution pass in ridge and dense, and two in fold. The fallback sort on V and S also changes in ridge and dense. Thus a difference between the paired timings can include changed sorting work.

## Sensitivity to order

Earlier and Later split blocks by which arm of the contrast launched first within the API. Rust leads and HTTP leads split by the leading API. Forward and Reversed split by the two orientations of the schedule. Each column uses 12 blocks. The final column counts adjacent reversal pairs whose geometric mean exceeded one. The export also reports this breakdown for every case, pair and union.

| API | Set | Ratio | Earlier | Later | Rust leads | HTTP leads | Forward | Reversed | Slower /12 |
|---|---|---|---|---|---|---|---|---|---|
| Rust first | legal | X/V | 0.060906 | 0.062953 | 0.062630 | 0.061221 | 0.061561 | 0.062284 | 0 |
| Rust first | late | X/V | 1.086636 | 1.050465 | 1.058827 | 1.078054 | 1.075560 | 1.061282 | 12 |
| Rust first | legal | X/F | 0.938315 | 0.946686 | 0.950132 | 0.934911 | 0.936666 | 0.948352 | 1 |
| Rust first | late | X/F | 16.521468 | 15.905089 | 16.105672 | 16.315707 | 16.484632 | 15.940631 | 12 |
| Rust first | legal | X/S | 0.060935 | 0.060821 | 0.060624 | 0.061133 | 0.060923 | 0.060833 | 0 |
| Rust first | late | X/S | 1.064908 | 1.074863 | 1.060173 | 1.079664 | 1.095130 | 1.045201 | 11 |
| Rust first | legal | S/V | 1.016435 | 1.017834 | 1.033087 | 1.001428 | 1.010467 | 1.023845 | 10 |
| Rust first | late | S/V | 1.019456 | 0.978209 | 0.998731 | 0.998508 | 0.982130 | 1.015386 | 6 |
| Rust repeat | legal | X/V | 0.052144 | 0.053904 | 0.054351 | 0.051716 | 0.052219 | 0.053826 | 0 |
| Rust repeat | late | X/V | 1.039520 | 1.015455 | 1.010618 | 1.044495 | 1.035314 | 1.019580 | 9 |
| Rust repeat | legal | X/F | 0.974481 | 0.923688 | 0.978472 | 0.919920 | 0.928831 | 0.969085 | 3 |
| Rust repeat | late | X/F | 18.032058 | 17.489493 | 17.556929 | 17.962797 | 17.861712 | 17.656290 | 12 |
| Rust repeat | legal | X/S | 0.053625 | 0.052362 | 0.055144 | 0.050921 | 0.051725 | 0.054286 | 0 |
| Rust repeat | late | X/S | 1.029807 | 1.030549 | 1.016141 | 1.044409 | 1.038118 | 1.022298 | 11 |
| Rust repeat | legal | S/V | 0.994598 | 1.006448 | 0.985622 | 1.015614 | 1.009562 | 0.991530 | 5 |
| Rust repeat | late | S/V | 0.999695 | 0.994950 | 0.994564 | 1.000083 | 0.997299 | 0.997341 | 6 |
| HTTP first | legal | X/V | 0.221607 | 0.220349 | 0.217653 | 0.224352 | 0.218265 | 0.223723 | 0 |
| HTTP first | late | X/V | 1.037579 | 1.046568 | 1.034990 | 1.049186 | 1.063857 | 1.020717 | 10 |
| HTTP first | legal | X/F | 1.031205 | 1.024286 | 1.023579 | 1.031917 | 1.015877 | 1.039741 | 8 |
| HTTP first | late | X/F | 4.871072 | 5.064409 | 4.924055 | 5.009915 | 4.930344 | 5.003525 | 12 |
| HTTP first | legal | X/S | 0.218261 | 0.215427 | 0.218067 | 0.215618 | 0.213430 | 0.220302 | 0 |
| HTTP first | late | X/S | 1.013734 | 1.076399 | 1.029768 | 1.059639 | 1.064172 | 1.025382 | 10 |
| HTTP first | legal | S/V | 1.001085 | 1.037408 | 0.998105 | 1.040505 | 1.022654 | 1.015528 | 8 |
| HTTP first | late | S/V | 0.985159 | 1.010148 | 1.005071 | 0.990135 | 0.999704 | 0.995451 | 6 |
| HTTP repeat | legal | X/V | 0.207083 | 0.210662 | 0.217211 | 0.200839 | 0.214172 | 0.203689 | 0 |
| HTTP repeat | late | X/V | 0.997011 | 0.982939 | 0.981603 | 0.998368 | 0.998612 | 0.981364 | 4 |
| HTTP repeat | legal | X/F | 1.121315 | 1.099999 | 1.192254 | 1.034550 | 1.147003 | 1.075363 | 9 |
| HTTP repeat | late | X/F | 5.125284 | 5.282250 | 5.211730 | 5.194634 | 5.223691 | 5.182739 | 12 |
| HTTP repeat | legal | X/S | 0.213406 | 0.200802 | 0.222484 | 0.192609 | 0.212131 | 0.202009 | 0 |
| HTTP repeat | late | X/S | 0.991429 | 0.973393 | 0.966289 | 0.998718 | 1.001514 | 0.963592 | 4 |
| HTTP repeat | legal | S/V | 1.021232 | 0.996855 | 0.976301 | 1.042732 | 1.009621 | 1.008319 | 8 |
| HTTP repeat | late | S/V | 1.008225 | 1.007208 | 1.015848 | 0.999650 | 0.997102 | 1.018444 | 7 |

### Every individual comparison that changes direction

In 18 of 144 individual case contrasts the two order splits strictly straddled one. Of these, 12 compared identical S and V settings. This descriptive screen uses the reported six-place means. Both launch orders remain in the complete results. An order association alone cannot identify a cause.

| API | Case | Pair | All blocks | Numerator first | Denominator first |
|---|---|---|---|---|---|
| Rust first | foldok | S/V | 0.998566 | 0.990953 | 1.006238 |
| Rust first | ridgelate | S/V | 1.013164 | 1.054746 | 0.973222 |
| Rust first | foldlate | S/V | 0.996502 | 1.037339 | 0.957273 |
| Rust first | denselate | S/V | 0.981891 | 0.958606 | 1.005743 |
| Rust repeat | ridgelate | X/V | 1.003483 | 1.030194 | 0.977465 |
| Rust repeat | ridgeok | X/F | 0.984723 | 1.002761 | 0.967008 |
| Rust repeat | denseok | S/V | 0.997573 | 0.994692 | 1.000461 |
| Rust repeat | ridgelate | S/V | 0.996974 | 1.009150 | 0.984944 |
| HTTP first | foldok | X/F | 1.012842 | 1.027535 | 0.998359 |
| HTTP first | denseok | X/F | 0.992890 | 1.023726 | 0.962982 |
| HTTP first | ridgeok | S/V | 1.012891 | 0.986168 | 1.040338 |
| HTTP first | ridgelate | S/V | 0.993864 | 0.972236 | 1.015973 |
| HTTP first | denselate | S/V | 0.990623 | 0.978733 | 1.002658 |
| HTTP repeat | denselate | X/V | 0.997782 | 1.025647 | 0.970675 |
| HTTP repeat | foldlate | X/S | 1.000067 | 1.052349 | 0.950382 |
| HTTP repeat | foldok | S/V | 1.003043 | 1.037273 | 0.969941 |
| HTTP repeat | ridgelate | S/V | 0.996415 | 0.985912 | 1.007030 |
| HTTP repeat | denselate | S/V | 1.014820 | 1.034694 | 0.995328 |

## Interaction between legal and late requests

Divide each legal ratio by the corresponding late ratio within a block, then take the geometric mean. Trios compares the two block totals. The other rows pair individual cases. Values below one indicate a lower relative time on the legal side.

| API | Scope | X/V | X/F | X/S | S/V | V/F | S/F |
|---|---|---|---|---|---|---|---|
| Rust first | trios | 0.057957 | 0.058141 | 0.056902 | 1.018540 | 1.003179 | 1.021778 |
| Rust first | ridge | 0.046068 | 0.045241 | 0.045484 | 1.012851 | 0.982058 | 0.994679 |
| Rust first | fold | 0.052245 | 0.052573 | 0.052137 | 1.002072 | 1.006265 | 1.008349 |
| Rust first | dense | 0.077910 | 0.079302 | 0.075039 | 1.038268 | 1.017863 | 1.056814 |
| Rust repeat | trios | 0.051602 | 0.053424 | 0.051438 | 1.003194 | 1.035312 | 1.038620 |
| Rust repeat | ridge | 0.044780 | 0.047834 | 0.045192 | 0.990882 | 1.068216 | 1.058476 |
| Rust repeat | fold | 0.049274 | 0.048725 | 0.047102 | 1.046117 | 0.988859 | 1.034462 |
| Rust repeat | dense | 0.062130 | 0.064032 | 0.063008 | 0.986053 | 1.030611 | 1.016237 |
| HTTP first | trios | 0.212057 | 0.206922 | 0.207581 | 1.021562 | 0.975783 | 0.996823 |
| HTTP first | ridge | 0.176526 | 0.182170 | 0.173210 | 1.019145 | 1.031973 | 1.051729 |
| HTTP first | fold | 0.195842 | 0.176410 | 0.193595 | 1.011608 | 0.900776 | 0.911232 |
| HTTP first | dense | 0.268338 | 0.259674 | 0.260348 | 1.030690 | 0.967710 | 0.997409 |
| HTTP repeat | trios | 0.210985 | 0.213448 | 0.210723 | 1.001244 | 1.011671 | 1.012930 |
| HTTP repeat | ridge | 0.188296 | 0.191347 | 0.186874 | 1.007607 | 1.016204 | 1.023934 |
| HTTP repeat | fold | 0.199723 | 0.205513 | 0.202516 | 0.986209 | 1.028988 | 1.014797 |
| HTTP repeat | dense | 0.241576 | 0.241572 | 0.240473 | 1.004585 | 0.999986 | 1.004571 |

## Latency and serial throughput

All latency columns are milliseconds. Quantiles use nearest ranks over the indicated requests and 24 blocks. At 72 observations the p99 equals the maximum. QPS divides the number of calls by summed query time. HTTP includes a fresh connection and response transfer. Rust excludes result destruction and export.

| API | Set | Arm | Calls | p50 | p95 | p99 | Max | QPS |
|---|---|---|---|---|---|---|---|---|
| Rust first | legal | F | 72 | 0.7425 | 1.2113 | 1.2595 | 1.2595 | 1334.4 |
| Rust first | legal | V | 72 | 10.7045 | 16.4805 | 18.0451 | 18.0451 | 87.9 |
| Rust first | legal | X | 72 | 0.6791 | 1.1187 | 1.1930 | 1.1930 | 1417.1 |
| Rust first | legal | S | 72 | 10.8994 | 17.4737 | 19.3391 | 19.3391 | 86.5 |
| Rust first | late | F | 72 | 0.7173 | 1.2313 | 1.4230 | 1.4230 | 1317.1 |
| Rust first | late | V | 72 | 11.0104 | 16.9335 | 18.8637 | 18.8637 | 87.1 |
| Rust first | late | X | 72 | 11.4214 | 18.0319 | 19.2535 | 19.2535 | 81.6 |
| Rust first | late | S | 72 | 10.8031 | 17.5209 | 18.7418 | 18.7418 | 87.2 |
| Rust first | overall | F | 144 | 0.7221 | 1.2113 | 1.3460 | 1.4230 | 1325.7 |
| Rust first | overall | V | 144 | 10.9324 | 16.6959 | 18.3657 | 18.8637 | 87.5 |
| Rust first | overall | X | 144 | 1.1930 | 16.5894 | 18.9380 | 19.2535 | 154.2 |
| Rust first | overall | S | 144 | 10.8161 | 17.4737 | 18.7418 | 19.3391 | 86.8 |
| Rust repeat | legal | F | 72 | 0.6175 | 0.7690 | 0.9673 | 0.9673 | 1734.2 |
| Rust repeat | legal | V | 72 | 9.8281 | 13.9777 | 16.0424 | 16.0424 | 97.0 |
| Rust repeat | legal | X | 72 | 0.5807 | 0.7102 | 0.8546 | 0.8546 | 1827.5 |
| Rust repeat | legal | S | 72 | 9.8614 | 14.1060 | 15.0501 | 15.0501 | 96.9 |
| Rust repeat | late | F | 72 | 0.6307 | 0.8367 | 0.9009 | 0.9009 | 1682.4 |
| Rust repeat | late | V | 72 | 9.8223 | 14.3009 | 14.7895 | 14.7895 | 97.3 |
| Rust repeat | late | X | 72 | 10.2108 | 13.7743 | 16.5547 | 16.5547 | 94.8 |
| Rust repeat | late | S | 72 | 9.9585 | 13.7270 | 15.2393 | 15.2393 | 97.6 |
| Rust repeat | overall | F | 144 | 0.6235 | 0.8117 | 0.9009 | 0.9673 | 1707.9 |
| Rust repeat | overall | V | 144 | 9.8281 | 13.9777 | 15.2870 | 16.0424 | 97.2 |
| Rust repeat | overall | X | 144 | 0.8546 | 13.2729 | 14.3908 | 16.5547 | 180.2 |
| Rust repeat | overall | S | 144 | 9.8761 | 13.7593 | 15.0501 | 15.2393 | 97.3 |
| HTTP first | legal | F | 72 | 3.0280 | 4.8169 | 5.1052 | 5.1052 | 316.6 |
| HTTP first | legal | V | 72 | 14.3149 | 20.9133 | 22.6087 | 22.6087 | 68.3 |
| HTTP first | legal | X | 72 | 3.1254 | 5.0078 | 5.4860 | 5.4860 | 308.3 |
| HTTP first | legal | S | 72 | 14.7428 | 20.0925 | 27.2978 | 27.2978 | 66.9 |
| HTTP first | late | F | 72 | 3.0425 | 4.8290 | 6.1477 | 6.1477 | 319.9 |
| HTTP first | late | V | 72 | 14.9335 | 20.8774 | 22.1770 | 22.1770 | 67.3 |
| HTTP first | late | X | 72 | 14.7541 | 21.4932 | 26.5484 | 26.5484 | 64.6 |
| HTTP first | late | S | 72 | 14.3758 | 20.7136 | 22.7127 | 22.7127 | 67.5 |
| HTTP first | overall | F | 144 | 3.0425 | 4.8169 | 5.8034 | 6.1477 | 318.2 |
| HTTP first | overall | V | 144 | 14.4842 | 20.8774 | 22.1770 | 22.6087 | 67.8 |
| HTTP first | overall | X | 144 | 5.4860 | 20.6890 | 22.3880 | 26.5484 | 106.8 |
| HTTP first | overall | S | 144 | 14.4799 | 20.0925 | 25.9506 | 27.2978 | 67.2 |
| HTTP repeat | legal | F | 72 | 2.6017 | 3.3137 | 4.1948 | 4.1948 | 397.5 |
| HTTP repeat | legal | V | 72 | 13.4249 | 17.4202 | 17.9574 | 17.9574 | 74.8 |
| HTTP repeat | legal | X | 72 | 2.8427 | 4.0276 | 5.1277 | 5.1277 | 356.1 |
| HTTP repeat | legal | S | 72 | 13.8445 | 17.1627 | 18.9610 | 18.9610 | 74.1 |
| HTTP repeat | late | F | 72 | 2.6272 | 3.4675 | 4.3399 | 4.3399 | 391.1 |
| HTTP repeat | late | V | 72 | 13.3926 | 17.2491 | 20.6333 | 20.6333 | 74.6 |
| HTTP repeat | late | X | 72 | 13.6363 | 16.9663 | 18.5522 | 18.5522 | 75.3 |
| HTTP repeat | late | S | 72 | 13.6621 | 17.3564 | 18.2353 | 18.2353 | 74.0 |
| HTTP repeat | overall | F | 144 | 2.6272 | 3.3239 | 4.1948 | 4.3399 | 394.3 |
| HTTP repeat | overall | V | 144 | 13.4249 | 17.3365 | 19.5326 | 20.6333 | 74.7 |
| HTTP repeat | overall | X | 144 | 5.1277 | 16.2947 | 17.2450 | 18.5522 | 124.4 |
| HTTP repeat | overall | S | 144 | 13.8445 | 17.2489 | 18.7090 | 18.9610 | 74.0 |

## Process and memory measurements

Each row aggregates 24 fresh processes. Each process handled all six requests twice. Wall time is the median duration per process. Serial QPS uses summed query clocks. Wall QPS uses summed process wall clocks. Peak RSS is the median of the 24 process peaks. Max RSS is the largest peak. Drop sums the native destruction times.

| API | Arm | Calls | Wall ms | Serial QPS | Wall QPS | Peak MiB | Max MiB | Drop ms |
|---|---|---|---|---|---|---|---|---|
| Rust | F | 288 | 54.16 | 1492.7 | 214.0 | 16.05 | 16.77 | 0.242 |
| Rust | V | 288 | 182.37 | 92.1 | 65.2 | 84.62 | 86.52 | 0.378 |
| Rust | X | 288 | 121.29 | 166.2 | 96.9 | 65.90 | 70.34 | 0.329 |
| Rust | S | 288 | 181.29 | 91.7 | 65.5 | 85.65 | 87.02 | 0.353 |
| HTTP | F | 288 | 80.91 | 352.2 | 152.1 | 14.78 | 15.64 | n/a |
| HTTP | V | 288 | 218.54 | 71.1 | 54.9 | 84.40 | 88.30 | n/a |
| HTTP | X | 288 | 153.29 | 114.9 | 78.4 | 67.60 | 70.05 | n/a |
| HTTP | S | 288 | 219.03 | 70.5 | 54.5 | 84.38 | 88.83 | n/a |

The ratios below divide matched within-block process measurements and take their geometric mean. Higher counts the blocks in which the numerator exceeded the denominator. Query time includes both passes across all six cases.

| API | Pair | Peak RSS | Higher /24 | Wall | Higher /24 | Query | Higher /24 |
|---|---|---|---|---|---|---|---|
| Rust | X/V | 0.783540 | 0 | 0.671928 | 0 | 0.554019 | 0 |
| Rust | X/F | 4.154590 | 24 | 2.213064 | 24 | 8.981718 | 24 |
| Rust | X/S | 0.777410 | 0 | 0.674559 | 0 | 0.551924 | 0 |
| Rust | S/V | 1.007885 | 15 | 0.996099 | 8 | 1.003795 | 13 |
| Rust | V/F | 5.302334 | 24 | 3.293606 | 24 | 16.211937 | 24 |
| Rust | S/F | 5.344140 | 24 | 3.280758 | 24 | 16.273469 | 24 |
| HTTP | X/V | 0.773846 | 0 | 0.699654 | 0 | 0.618207 | 0 |
| HTTP | X/F | 4.521143 | 24 | 1.942227 | 24 | 3.066925 | 24 |
| HTTP | X/S | 0.772149 | 0 | 0.694002 | 0 | 0.613107 | 0 |
| HTTP | S/V | 1.002197 | 15 | 1.008144 | 14 | 1.008318 | 14 |
| HTTP | V/F | 5.842435 | 24 | 2.775980 | 24 | 4.960999 | 24 |
| HTTP | S/F | 5.855270 | 24 | 2.798588 | 24 | 5.002266 | 24 |

## Exploratory cost of late failures

This post hoc calculation compares X with F by reweighting measured total query clocks. Gain is F minus X over the legal requests. Cost is X minus F over the same number of late requests. The last column gives the late fraction where these two sums balance, assuming equal profile frequencies within each trio. If gain is negative, even the all-legal sum favors F.

| API | Legal gain ns | Late cost ns | Break-even late fraction |
|---|---|---|---|
| Rust first | 3,147,787 | 828,097,334 | 0.3787% |
| Rust repeat | 2,118,875 | 716,989,089 | 0.2947% |
| HTTP first | -6,133,082 | 889,536,462 | none |
| HTTP repeat | -21,046,582 | 771,734,710 | none |

For a hypothetical fraction q of late calls, the modeled saving is proportional to (1 − q) × gain − q × cost. The crossing is gain / (gain + cost) for positive gain. This uses pooled arithmetic totals. The registered comparisons above use paired geometric means. Reordering or changing the mix could change the costs themselves. The fraction is a sensitivity calculation with no estimate of deployment prevalence.
