# Ordered pages from reachability words · full timing tables

Read the [protocol](METHOD.md) before comparing cells. Each X/Y entry divides X time by Y time on matched calls. A value below one favors X. Rust measures native execution. HTTP includes a fresh connection and complete response read. The two APIs have different clock boundaries.

## Complete treatment matrix

The fixed estimator sums each action’s clocks in a block, then takes the geometric mean of 40 action ratios and the geometric mean across ten blocks. The first three columns isolate word delivery, the change to deferred remapping and their combination. S/C repeats the same clip implementation under two labels. The last four compare against ordinary execution on the same build.

| Panel | API | W/C | D/W | D/C | S/C | W/S | D/S | C/A | S/A | W/A | D/A |
|---|---|---|---|---|---|---|---|---|---|---|---|
| random | Rust first | 0.9110 | 0.9500 | 0.8655 | 0.9978 | 0.9130 | 0.8674 | 0.0291 | 0.0291 | 0.0265 | 0.0252 |
| random | Rust repeat | 0.9093 | 0.9700 | 0.8820 | 1.0344 | 0.8790 | 0.8527 | 0.0287 | 0.0297 | 0.0261 | 0.0253 |
| random | HTTP first | 0.9568 | 0.9903 | 0.9475 | 1.0296 | 0.9293 | 0.9202 | 0.0589 | 0.0607 | 0.0564 | 0.0558 |
| random | HTTP repeat | 0.9456 | 1.0039 | 0.9493 | 1.0106 | 0.9357 | 0.9394 | 0.0565 | 0.0571 | 0.0534 | 0.0536 |
| stress | Rust first | 0.9230 | 0.9904 | 0.9142 | 1.0282 | 0.8977 | 0.8891 | 0.0298 | 0.0306 | 0.0275 | 0.0272 |
| stress | Rust repeat | 0.9222 | 0.9813 | 0.9050 | 1.0266 | 0.8983 | 0.8815 | 0.0280 | 0.0288 | 0.0258 | 0.0254 |
| stress | HTTP first | 0.9507 | 1.0053 | 0.9557 | 1.0283 | 0.9245 | 0.9294 | 0.0611 | 0.0629 | 0.0581 | 0.0584 |
| stress | HTTP repeat | 0.9504 | 1.0360 | 0.9846 | 1.0188 | 0.9329 | 0.9665 | 0.0580 | 0.0591 | 0.0551 | 0.0571 |
| deep | Rust first | 0.8966 | 1.0016 | 0.8981 | 0.9957 | 0.9005 | 0.9020 | 0.0288 | 0.0286 | 0.0258 | 0.0258 |
| deep | Rust repeat | 0.8854 | 0.9931 | 0.8793 | 1.0011 | 0.8845 | 0.8783 | 0.0273 | 0.0273 | 0.0242 | 0.0240 |
| deep | HTTP first | 0.9355 | 0.9938 | 0.9297 | 1.0056 | 0.9303 | 0.9245 | 0.0606 | 0.0609 | 0.0567 | 0.0563 |
| deep | HTTP repeat | 0.9273 | 0.9907 | 0.9187 | 0.9990 | 0.9283 | 0.9197 | 0.0583 | 0.0582 | 0.0540 | 0.0535 |

## Tails and principal contrasts

EA is the equal-action estimate. Suite uses total query time instead. p50, p95 and p99 use geometric means of nearest-rank quantile ratios computed within each block. Pooled p99 takes the quantile across ten blocks per arm before division. Worst p99 is the largest block ratio. The p99 losses column counts slower blocks out of ten. The next two columns count slower action-blocks out of 400 and individual slower matched calls. Ties are preserved separately in the downloadable tables.

| Panel | API | X/Y | EA | Suite | p50 | p95 | p99 | Pooled p99 | Worst p99 | p99 losses | Actions /400 | Slower calls |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| random | Rust first | W/C | 0.9110 | 0.9038 | 0.8611 | 0.9268 | 0.9901 | 0.9295 | 1.7402 | 3 | 84 | 786/3,200 |
| random | Rust first | D/W | 0.9500 | 0.9520 | 0.9448 | 0.9525 | 0.9472 | 0.8728 | 1.4085 | 5 | 147 | 1,138/3,200 |
| random | Rust first | D/C | 0.8655 | 0.8604 | 0.8136 | 0.8828 | 0.9379 | 0.8113 | 1.0641 | 2 | 37 | 445/3,200 |
| random | Rust first | S/C | 0.9978 | 1.0004 | 1.0006 | 0.9970 | 1.0022 | 0.9567 | 1.4505 | 4 | 206 | 1,637/3,200 |
| random | Rust repeat | W/C | 0.9093 | 0.9005 | 0.8507 | 0.9357 | 0.9267 | 0.9642 | 1.1984 | 1 | 72 | 687/3,200 |
| random | Rust repeat | D/W | 0.9700 | 0.9711 | 0.9683 | 0.9716 | 0.9816 | 0.9230 | 1.0817 | 5 | 153 | 1,202/3,200 |
| random | Rust repeat | D/C | 0.8820 | 0.8745 | 0.8237 | 0.9092 | 0.9096 | 0.8899 | 1.0727 | 1 | 59 | 566/3,200 |
| random | Rust repeat | S/C | 1.0344 | 1.0330 | 1.0207 | 1.0301 | 1.0220 | 1.1220 | 1.4695 | 5 | 221 | 1,835/3,200 |
| random | HTTP first | W/C | 0.9568 | 0.9506 | 0.9256 | 0.9643 | 0.9779 | 0.9565 | 1.9136 | 2 | 132 | 1,156/3,200 |
| random | HTTP first | D/W | 0.9903 | 0.9830 | 1.0074 | 0.9698 | 0.8750 | 0.8903 | 1.1881 | 2 | 186 | 1,595/3,200 |
| random | HTTP first | D/C | 0.9475 | 0.9344 | 0.9325 | 0.9352 | 0.8557 | 0.8516 | 1.1043 | 1 | 110 | 1,178/3,200 |
| random | HTTP first | S/C | 1.0296 | 1.0204 | 1.0229 | 1.0087 | 0.9778 | 0.9488 | 1.6285 | 5 | 244 | 1,757/3,200 |
| random | HTTP repeat | W/C | 0.9456 | 0.9401 | 0.9323 | 0.9416 | 0.9465 | 0.9455 | 1.0541 | 2 | 92 | 1,067/3,200 |
| random | HTTP repeat | D/W | 1.0039 | 1.0013 | 1.0047 | 0.9993 | 0.9819 | 1.0065 | 1.3248 | 4 | 222 | 1,687/3,200 |
| random | HTTP repeat | D/C | 0.9493 | 0.9414 | 0.9367 | 0.9410 | 0.9293 | 0.9516 | 1.2959 | 1 | 107 | 1,163/3,200 |
| random | HTTP repeat | S/C | 1.0106 | 1.0090 | 1.0175 | 0.9912 | 0.9571 | 0.9946 | 1.0449 | 4 | 219 | 1,763/3,200 |
| stress | Rust first | W/C | 0.9230 | 0.9113 | 0.8754 | 0.9258 | 0.9432 | 0.9672 | 1.0834 | 2 | 97 | 372/1,600 |
| stress | Rust first | D/W | 0.9904 | 0.9878 | 1.0065 | 1.0012 | 1.0706 | 0.9961 | 1.6613 | 6 | 168 | 658/1,600 |
| stress | Rust first | D/C | 0.9142 | 0.9002 | 0.8811 | 0.9269 | 1.0098 | 0.9634 | 1.5453 | 5 | 78 | 312/1,600 |
| stress | Rust first | S/C | 1.0282 | 1.0260 | 1.0396 | 1.0243 | 1.1137 | 1.0932 | 1.5949 | 6 | 239 | 954/1,600 |
| stress | Rust repeat | W/C | 0.9222 | 0.9095 | 0.8961 | 0.9271 | 0.9212 | 0.9269 | 0.9692 | 0 | 83 | 331/1,600 |
| stress | Rust repeat | D/W | 0.9813 | 0.9749 | 0.9554 | 0.9800 | 0.9672 | 0.9654 | 1.0604 | 3 | 149 | 576/1,600 |
| stress | Rust repeat | D/C | 0.9050 | 0.8867 | 0.8562 | 0.9086 | 0.8909 | 0.8949 | 0.9861 | 0 | 67 | 284/1,600 |
| stress | Rust repeat | S/C | 1.0266 | 1.0192 | 1.0417 | 1.0015 | 0.9789 | 0.9878 | 1.1579 | 2 | 255 | 1,007/1,600 |
| stress | HTTP first | W/C | 0.9507 | 0.9508 | 0.9478 | 0.9588 | 0.9828 | 1.0804 | 1.1737 | 3 | 136 | 556/1,600 |
| stress | HTTP first | D/W | 1.0053 | 0.9990 | 1.0023 | 0.9891 | 0.9873 | 0.9268 | 1.4467 | 3 | 207 | 827/1,600 |
| stress | HTTP first | D/C | 0.9557 | 0.9498 | 0.9500 | 0.9483 | 0.9703 | 1.0013 | 1.3435 | 4 | 138 | 594/1,600 |
| stress | HTTP first | S/C | 1.0283 | 1.0275 | 1.0523 | 1.0212 | 1.1225 | 1.1884 | 1.6553 | 6 | 225 | 868/1,600 |
| stress | HTTP repeat | W/C | 0.9504 | 0.9370 | 0.9437 | 0.9365 | 0.9355 | 0.9331 | 1.1895 | 3 | 134 | 553/1,600 |
| stress | HTTP repeat | D/W | 1.0360 | 1.0353 | 1.0409 | 1.0370 | 1.0839 | 1.0422 | 1.4567 | 7 | 231 | 921/1,600 |
| stress | HTTP repeat | D/C | 0.9846 | 0.9702 | 0.9823 | 0.9712 | 1.0139 | 0.9725 | 1.4683 | 4 | 157 | 665/1,600 |
| stress | HTTP repeat | S/C | 1.0188 | 1.0120 | 1.0206 | 1.0049 | 1.0327 | 0.9889 | 1.3138 | 4 | 214 | 857/1,600 |
| deep | Rust first | W/C | 0.8966 | 0.8900 | 0.8657 | 0.9025 | 0.9587 | 0.9775 | 1.1361 | 4 | 60 | 250/1,600 |
| deep | Rust first | D/W | 1.0016 | 0.9904 | 0.9849 | 1.0015 | 1.0219 | 0.9775 | 1.3352 | 5 | 198 | 761/1,600 |
| deep | Rust first | D/C | 0.8981 | 0.8814 | 0.8526 | 0.9038 | 0.9797 | 0.9556 | 1.1813 | 3 | 70 | 290/1,600 |
| deep | Rust first | S/C | 0.9957 | 0.9892 | 0.9903 | 0.9974 | 1.0087 | 1.0220 | 1.1580 | 4 | 202 | 757/1,600 |
| deep | Rust repeat | W/C | 0.8854 | 0.8821 | 0.8507 | 0.9283 | 0.9230 | 0.8930 | 1.0357 | 3 | 40 | 208/1,600 |
| deep | Rust repeat | D/W | 0.9931 | 0.9871 | 0.9609 | 0.9844 | 0.9861 | 1.0222 | 1.1003 | 6 | 176 | 688/1,600 |
| deep | Rust repeat | D/C | 0.8793 | 0.8707 | 0.8174 | 0.9138 | 0.9102 | 0.9128 | 0.9914 | 0 | 43 | 204/1,600 |
| deep | Rust repeat | S/C | 1.0011 | 0.9986 | 0.9978 | 1.0159 | 0.9762 | 0.9635 | 1.0787 | 4 | 206 | 819/1,600 |
| deep | HTTP first | W/C | 0.9355 | 0.9279 | 0.9128 | 0.9232 | 0.9220 | 0.9893 | 1.3679 | 1 | 106 | 509/1,600 |
| deep | HTTP first | D/W | 0.9938 | 0.9931 | 0.9908 | 1.0014 | 0.9997 | 0.9759 | 1.1695 | 5 | 196 | 801/1,600 |
| deep | HTTP first | D/C | 0.9297 | 0.9216 | 0.9044 | 0.9245 | 0.9217 | 0.9655 | 1.3230 | 2 | 112 | 509/1,600 |
| deep | HTTP first | S/C | 1.0056 | 1.0000 | 0.9942 | 0.9808 | 0.9864 | 1.0689 | 1.3170 | 5 | 204 | 798/1,600 |
| deep | HTTP repeat | W/C | 0.9273 | 0.9264 | 0.9282 | 0.9537 | 0.9899 | 0.9420 | 1.6360 | 3 | 105 | 497/1,600 |
| deep | HTTP repeat | D/W | 0.9907 | 0.9838 | 0.9762 | 0.9685 | 0.9198 | 0.9569 | 1.2318 | 2 | 188 | 742/1,600 |
| deep | HTTP repeat | D/C | 0.9187 | 0.9114 | 0.9062 | 0.9237 | 0.9105 | 0.9014 | 1.3622 | 1 | 95 | 445/1,600 |
| deep | HTTP repeat | S/C | 0.9990 | 0.9997 | 1.0046 | 1.0079 | 1.0479 | 1.0154 | 1.4960 | 6 | 190 | 763/1,600 |

## All matched losses and ties

Each pair shows strict losses / exact ties. Subtract both counts from Calls to obtain the faster count for that pair. The ten columns reuse the same five arms. See [loss commitments](measurements/reference_losses.tsv) for total and maximum excess nanoseconds. The replay exports every strict loss.

| Panel | API | Calls | W/C | D/W | D/C | S/C | W/S | D/S | C/A | S/A | W/A | D/A |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| random | Rust first | 3200 | 786/0 | 1138/2 | 445/3 | 1637/2 | 653/2 | 391/1 | 0/0 | 2/0 | 2/0 | 0/0 |
| random | Rust repeat | 3200 | 687/0 | 1202/2 | 566/0 | 1835/3 | 426/2 | 366/1 | 1/0 | 2/0 | 2/0 | 0/0 |
| random | HTTP first | 3200 | 1156/0 | 1595/0 | 1178/1 | 1757/0 | 1061/0 | 997/0 | 9/0 | 21/0 | 17/0 | 7/0 |
| random | HTTP repeat | 3200 | 1067/0 | 1687/1 | 1163/0 | 1763/0 | 917/0 | 1055/0 | 7/0 | 14/0 | 10/0 | 8/0 |
| stress | Rust first | 1600 | 372/2 | 658/1 | 312/2 | 954/1 | 286/0 | 268/1 | 1/0 | 0/0 | 1/0 | 0/0 |
| stress | Rust repeat | 1600 | 331/1 | 576/6 | 284/1 | 1007/0 | 242/2 | 185/2 | 0/0 | 1/0 | 0/0 | 0/0 |
| stress | HTTP first | 1600 | 556/0 | 827/0 | 594/0 | 868/0 | 509/0 | 535/0 | 3/0 | 8/0 | 7/0 | 9/0 |
| stress | HTTP repeat | 1600 | 553/0 | 921/0 | 665/0 | 857/0 | 523/0 | 621/0 | 1/0 | 6/0 | 7/0 | 5/0 |
| deep | Rust first | 1600 | 250/0 | 761/1 | 290/2 | 757/2 | 266/1 | 307/0 | 1/0 | 0/0 | 0/0 | 1/0 |
| deep | Rust repeat | 1600 | 208/1 | 688/6 | 204/0 | 819/1 | 201/1 | 225/0 | 0/0 | 1/0 | 0/0 | 1/0 |
| deep | HTTP first | 1600 | 509/1 | 801/0 | 509/0 | 798/0 | 502/0 | 476/0 | 5/0 | 4/0 | 8/0 | 6/0 |
| deep | HTTP repeat | 1600 | 497/0 | 742/0 | 445/0 | 763/0 | 512/0 | 477/0 | 11/0 | 9/0 | 4/0 | 9/0 |

## Reversals and order

The first numeric column counts reversal pairs with a geometric mean below one. Omit one shows the range after dropping one pair. X or Y first groups by within-API order. Lead and Follow group by API order. Early and Late use blocks 0–4 and 5–9. Skip 1 and Skip 4 remove the first call and first quartet of each sweep. Plus drop adds the native result-drop duration. These diagnostics retain the registered estimates above.

| Panel | API | X/Y | Pairs /5 | Omit one | X first | Y first | Lead | Follow | Early | Late | Skip 1 | Skip 4 | Plus drop |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| random | Rust first | W/C | 5 | 0.8980–0.9324 | 1.0037 | 0.8269 | 0.9735 | 0.8525 | 0.9317 | 0.8908 | 0.9111 | 0.9113 | 0.9110 |
| random | Rust first | D/W | 5 | 0.9396–0.9709 | 0.9263 | 0.9743 | 0.9293 | 0.9713 | 0.9575 | 0.9426 | 0.9484 | 0.9483 | 0.9500 |
| random | Rust first | D/C | 5 | 0.8588–0.8777 | 0.9075 | 0.8254 | 0.9047 | 0.8280 | 0.8921 | 0.8397 | 0.8641 | 0.8642 | 0.8655 |
| random | Rust first | S/C | 1 | 0.9883–1.0178 | 1.0218 | 0.9744 | 1.0586 | 0.9406 | 1.0021 | 0.9936 | 0.9972 | 0.9984 | 0.9978 |
| random | Rust repeat | W/C | 5 | 0.8979–0.9159 | 0.9535 | 0.8670 | 0.9503 | 0.8700 | 0.9072 | 0.9113 | 0.9095 | 0.9095 | 0.9092 |
| random | Rust repeat | D/W | 5 | 0.9635–0.9814 | 0.9580 | 0.9822 | 0.9617 | 0.9785 | 0.9824 | 0.9578 | 0.9700 | 0.9701 | 0.9701 |
| random | Rust repeat | D/C | 5 | 0.8742–0.8905 | 0.9208 | 0.8449 | 0.9138 | 0.8513 | 0.8912 | 0.8729 | 0.8822 | 0.8823 | 0.8820 |
| random | Rust repeat | S/C | 1 | 1.0113–1.0507 | 1.0972 | 0.9752 | 1.0974 | 0.9751 | 1.0078 | 1.0617 | 1.0345 | 1.0346 | 1.0344 |
| random | HTTP first | W/C | 5 | 0.9493–0.9646 | 0.9590 | 0.9546 | 0.9825 | 0.9318 | 0.9479 | 0.9658 | 0.9571 | 0.9559 | n/a |
| random | HTTP first | D/W | 3 | 0.9842–0.9979 | 0.9944 | 0.9862 | 0.9739 | 1.0070 | 0.9995 | 0.9812 | 0.9897 | 0.9903 | n/a |
| random | HTTP first | D/C | 5 | 0.9439–0.9506 | 0.9458 | 0.9492 | 0.9568 | 0.9383 | 0.9474 | 0.9476 | 0.9473 | 0.9467 | n/a |
| random | HTTP first | S/C | 2 | 1.0233–1.0387 | 1.0464 | 1.0131 | 1.0268 | 1.0324 | 1.0289 | 1.0303 | 1.0297 | 1.0273 | n/a |
| random | HTTP repeat | W/C | 5 | 0.9404–0.9493 | 0.9522 | 0.9391 | 0.9532 | 0.9381 | 0.9401 | 0.9512 | 0.9454 | 0.9454 | n/a |
| random | HTTP repeat | D/W | 3 | 0.9967–1.0138 | 1.0174 | 0.9905 | 1.0053 | 1.0025 | 1.0075 | 1.0003 | 1.0041 | 1.0038 | n/a |
| random | HTTP repeat | D/C | 5 | 0.9429–0.9591 | 0.9603 | 0.9385 | 0.9583 | 0.9404 | 0.9471 | 0.9515 | 0.9492 | 0.9490 | n/a |
| random | HTTP repeat | S/C | 2 | 1.0023–1.0179 | 1.0288 | 0.9927 | 1.0242 | 0.9971 | 1.0120 | 1.0091 | 1.0104 | 1.0103 | n/a |
| stress | Rust first | W/C | 5 | 0.9171–0.9271 | 0.9217 | 0.9244 | 0.9276 | 0.9185 | 0.9223 | 0.9237 | 0.9234 | 0.9224 | 0.9231 |
| stress | Rust first | D/W | 2 | 0.9854–0.9971 | 0.9802 | 1.0007 | 0.9818 | 0.9991 | 1.0070 | 0.9740 | 0.9878 | 0.9886 | 0.9904 |
| stress | Rust first | D/C | 5 | 0.9088–0.9204 | 0.9129 | 0.9155 | 0.9107 | 0.9176 | 0.9288 | 0.8998 | 0.9121 | 0.9119 | 0.9143 |
| stress | Rust first | S/C | 1 | 1.0203–1.0386 | 1.0485 | 1.0083 | 1.0472 | 1.0096 | 1.0241 | 1.0323 | 1.0278 | 1.0276 | 1.0282 |
| stress | Rust repeat | W/C | 5 | 0.9109–0.9349 | 0.9312 | 0.9133 | 0.9130 | 0.9315 | 0.9302 | 0.9144 | 0.9223 | 0.9205 | 0.9223 |
| stress | Rust repeat | D/W | 5 | 0.9772–0.9875 | 0.9741 | 0.9885 | 0.9921 | 0.9706 | 0.9825 | 0.9801 | 0.9810 | 0.9817 | 0.9812 |
| stress | Rust repeat | D/C | 5 | 0.8969–0.9136 | 0.8970 | 0.9130 | 0.9058 | 0.9041 | 0.9138 | 0.8961 | 0.9048 | 0.9037 | 0.9050 |
| stress | Rust repeat | S/C | 1 | 1.0180–1.0345 | 1.0188 | 1.0345 | 1.0377 | 1.0156 | 1.0401 | 1.0133 | 1.0266 | 1.0254 | 1.0266 |
| stress | HTTP first | W/C | 5 | 0.9478–0.9554 | 0.9466 | 0.9548 | 0.9645 | 0.9370 | 0.9466 | 0.9547 | 0.9515 | 0.9484 | n/a |
| stress | HTTP first | D/W | 1 | 1.0008–1.0128 | 1.0188 | 0.9921 | 0.9853 | 1.0258 | 1.0197 | 0.9912 | 1.0040 | 1.0050 | n/a |
| stress | HTTP first | D/C | 5 | 0.9487–0.9603 | 0.9534 | 0.9581 | 0.9504 | 0.9612 | 0.9652 | 0.9463 | 0.9553 | 0.9531 | n/a |
| stress | HTTP first | S/C | 0 | 1.0198–1.0352 | 1.0081 | 1.0490 | 1.0370 | 1.0198 | 1.0392 | 1.0176 | 1.0284 | 1.0285 | n/a |
| stress | HTTP repeat | W/C | 4 | 0.9346–0.9633 | 0.9605 | 0.9404 | 0.9675 | 0.9337 | 0.9251 | 0.9764 | 0.9505 | 0.9503 | n/a |
| stress | HTTP repeat | D/W | 1 | 1.0184–1.0511 | 1.0425 | 1.0295 | 1.0459 | 1.0261 | 1.0382 | 1.0338 | 1.0360 | 1.0370 | n/a |
| stress | HTTP repeat | D/C | 4 | 0.9675–0.9965 | 0.9965 | 0.9729 | 1.0119 | 0.9581 | 0.9605 | 1.0094 | 0.9847 | 0.9855 | n/a |
| stress | HTTP repeat | S/C | 2 | 1.0043–1.0303 | 1.0028 | 1.0350 | 1.0568 | 0.9821 | 1.0060 | 1.0318 | 1.0188 | 1.0202 | n/a |
| deep | Rust first | W/C | 5 | 0.8948–0.9006 | 0.8944 | 0.8989 | 0.9028 | 0.8906 | 0.8982 | 0.8951 | 0.8983 | 0.8979 | 0.8967 |
| deep | Rust first | D/W | 1 | 0.9985–1.0065 | 1.0016 | 1.0017 | 1.0060 | 0.9973 | 1.0051 | 0.9982 | 0.9988 | 0.9985 | 1.0017 |
| deep | Rust first | D/C | 5 | 0.8951–0.9010 | 0.8980 | 0.8983 | 0.9082 | 0.8882 | 0.9028 | 0.8934 | 0.8972 | 0.8966 | 0.8981 |
| deep | Rust first | S/C | 4 | 0.9919–0.9991 | 1.0082 | 0.9834 | 0.9999 | 0.9914 | 0.9947 | 0.9967 | 0.9961 | 0.9960 | 0.9957 |
| deep | Rust repeat | W/C | 5 | 0.8804–0.8900 | 0.8872 | 0.8836 | 0.8816 | 0.8893 | 0.8916 | 0.8792 | 0.8855 | 0.8856 | 0.8855 |
| deep | Rust repeat | D/W | 4 | 0.9909–0.9949 | 0.9979 | 0.9883 | 0.9958 | 0.9904 | 0.9909 | 0.9953 | 0.9928 | 0.9932 | 0.9931 |
| deep | Rust repeat | D/C | 5 | 0.8750–0.8847 | 0.8727 | 0.8859 | 0.8779 | 0.8807 | 0.8835 | 0.8751 | 0.8791 | 0.8796 | 0.8793 |
| deep | Rust repeat | S/C | 2 | 0.9963–1.0074 | 0.9978 | 1.0044 | 0.9972 | 1.0050 | 0.9987 | 1.0034 | 1.0015 | 1.0013 | 1.0012 |
| deep | HTTP first | W/C | 5 | 0.9290–0.9469 | 0.9525 | 0.9188 | 0.9746 | 0.8980 | 0.9356 | 0.9353 | 0.9353 | 0.9357 | n/a |
| deep | HTTP first | D/W | 3 | 0.9777–1.0071 | 0.9866 | 1.0011 | 0.9606 | 1.0282 | 0.9968 | 0.9908 | 0.9926 | 0.9930 | n/a |
| deep | HTTP first | D/C | 4 | 0.9089–0.9416 | 0.9104 | 0.9493 | 0.9361 | 0.9233 | 0.9326 | 0.9267 | 0.9284 | 0.9292 | n/a |
| deep | HTTP first | S/C | 2 | 0.9933–1.0193 | 1.0253 | 0.9863 | 1.0163 | 0.9950 | 1.0092 | 1.0020 | 1.0034 | 1.0054 | n/a |
| deep | HTTP repeat | W/C | 4 | 0.9071–0.9555 | 0.9320 | 0.9227 | 0.9523 | 0.9031 | 0.9333 | 0.9214 | 0.9273 | 0.9270 | n/a |
| deep | HTTP repeat | D/W | 4 | 0.9711–1.0026 | 0.9850 | 0.9965 | 0.9678 | 1.0142 | 0.9766 | 1.0051 | 0.9907 | 0.9905 | n/a |
| deep | HTTP repeat | D/C | 4 | 0.8938–0.9450 | 0.9038 | 0.9339 | 0.9216 | 0.9159 | 0.9114 | 0.9261 | 0.9187 | 0.9182 | n/a |
| deep | HTTP repeat | S/C | 3 | 0.9716–1.0206 | 1.0235 | 0.9750 | 0.9974 | 1.0006 | 1.0242 | 0.9744 | 0.9989 | 0.9992 | n/a |

## Sham sensitivity

For a fixed candidate and metric, choose either C or S independently in each block. The minimum and maximum over all 1,024 assignments follow from pointwise extrema. Balanced uses exactly five of each label. Omit one also deletes one reversal pair. The last columns count blocks strictly faster than both labels or slower than both. These are control choices on the same observations. They supply no confidence interval.

| Panel | API | Arm | All choices | Balanced 252 | Omit one | Faster /10 | Slower /10 |
|---|---|---|---|---|---|---|---|
| random | Rust first | W | 0.8791–0.9462 | 0.8792–0.9460 | 0.8611–0.9584 | 8 | 1 |
| random | Rust first | D | 0.8351–0.8989 | 0.8353–0.8987 | 0.8224–0.9015 | 10 | 0 |
| random | Rust repeat | W | 0.8626–0.9265 | 0.8629–0.9263 | 0.8532–0.9377 | 9 | 0 |
| random | Rust repeat | D | 0.8368–0.8988 | 0.8370–0.8985 | 0.8221–0.9052 | 9 | 0 |
| random | HTTP first | W | 0.9245–0.9617 | 0.9258–0.9603 | 0.9125–0.9708 | 7 | 2 |
| random | HTTP first | D | 0.9155–0.9524 | 0.9169–0.9510 | 0.9100–0.9555 | 7 | 1 |
| random | HTTP repeat | W | 0.9245–0.9571 | 0.9271–0.9544 | 0.9159–0.9637 | 9 | 0 |
| random | HTTP repeat | D | 0.9281–0.9608 | 0.9308–0.9581 | 0.9186–0.9737 | 8 | 1 |
| stress | Rust first | W | 0.8918–0.9292 | 0.8938–0.9270 | 0.8878–0.9341 | 10 | 0 |
| stress | Rust first | D | 0.8832–0.9203 | 0.8853–0.9181 | 0.8765–0.9262 | 10 | 0 |
| stress | Rust repeat | W | 0.8927–0.9280 | 0.8990–0.9215 | 0.8853–0.9387 | 9 | 0 |
| stress | Rust repeat | D | 0.8760–0.9106 | 0.8822–0.9043 | 0.8725–0.9173 | 10 | 0 |
| stress | HTTP first | W | 0.9190–0.9564 | 0.9223–0.9529 | 0.9121–0.9626 | 7 | 0 |
| stress | HTTP first | D | 0.9239–0.9615 | 0.9272–0.9580 | 0.9174–0.9649 | 9 | 0 |
| stress | HTTP repeat | W | 0.9180–0.9659 | 0.9207–0.9630 | 0.9101–0.9829 | 8 | 0 |
| stress | HTTP repeat | D | 0.9510–1.0006 | 0.9539–0.9976 | 0.9441–1.0057 | 5 | 0 |
| deep | Rust first | W | 0.8898–0.9075 | 0.8898–0.9075 | 0.8881–0.9094 | 10 | 0 |
| deep | Rust first | D | 0.8912–0.9090 | 0.8912–0.9090 | 0.8892–0.9111 | 10 | 0 |
| deep | Rust repeat | W | 0.8764–0.8935 | 0.8774–0.8926 | 0.8731–0.8968 | 10 | 0 |
| deep | Rust repeat | D | 0.8704–0.8873 | 0.8713–0.8864 | 0.8678–0.8901 | 10 | 0 |
| deep | HTTP first | W | 0.9145–0.9516 | 0.9147–0.9514 | 0.9030–0.9671 | 9 | 0 |
| deep | HTTP first | D | 0.9088–0.9457 | 0.9090–0.9455 | 0.8976–0.9547 | 8 | 0 |
| deep | HTTP repeat | W | 0.8959–0.9609 | 0.8972–0.9595 | 0.8811–0.9775 | 7 | 0 |
| deep | HTTP repeat | D | 0.8876–0.9520 | 0.8889–0.9506 | 0.8695–0.9667 | 8 | 0 |

## Eligibility and transpose control

Direct eligibility follows from the frozen orientation of 39 actions. In the remaining action both D and W use an eager transpose. Variation in that D/W comparison is a useful warning when interpreting a small difference elsewhere. One action alone cannot identify a cause. The primary estimate retains all 40.

| Panel | API | D/W all | D/W direct | D/W transpose | D/C all | D/C direct | D/C transpose |
|---|---|---|---|---|---|---|---|
| random | Rust first | 0.9500 | 0.9506 | 0.9261 | 0.8655 | 0.8666 | 0.8232 |
| random | Rust repeat | 0.9700 | 0.9694 | 0.9968 | 0.8820 | 0.8827 | 0.8571 |
| random | HTTP first | 0.9903 | 0.9889 | 1.0459 | 0.9475 | 0.9461 | 1.0049 |
| random | HTTP repeat | 1.0039 | 1.0036 | 1.0150 | 0.9493 | 0.9504 | 0.9098 |
| stress | Rust first | 0.9904 | 0.9914 | 0.9524 | 0.9142 | 0.9146 | 0.8999 |
| stress | Rust repeat | 0.9813 | 0.9816 | 0.9692 | 0.9050 | 0.9063 | 0.8529 |
| stress | HTTP first | 1.0053 | 1.0054 | 1.0025 | 0.9557 | 0.9578 | 0.8777 |
| stress | HTTP repeat | 1.0360 | 1.0334 | 1.1438 | 0.9846 | 0.9829 | 1.0530 |
| deep | Rust first | 1.0016 | 0.9987 | 1.1239 | 0.8981 | 0.8979 | 0.9064 |
| deep | Rust repeat | 0.9931 | 0.9931 | 0.9908 | 0.8793 | 0.8797 | 0.8644 |
| deep | HTTP first | 0.9938 | 0.9952 | 0.9423 | 0.9297 | 0.9312 | 0.8721 |
| deep | HTTP repeat | 0.9907 | 0.9913 | 0.9674 | 0.9187 | 0.9187 | 0.9210 |

## Absolute clocks and rates

Nearest-rank quantiles pool all ten blocks within each API, sweep and arm. Service queries per second divide calls by the summed query clocks. Native drop time remains separate. The maximum records the largest single observation.

| Panel | API | Arm | Calls | p50 µs | p95 µs | p99 µs | Max µs | QPS |
|---|---|---|---|---|---|---|---|---|
| random | Rust first | A | 3200 | 22,086.7 | 73,345.5 | 85,717.5 | 127,718.4 | 35.8 |
| random | Rust first | C | 3200 | 364.4 | 931.4 | 1,186.8 | 3,246.8 | 2,326.8 |
| random | Rust first | W | 3200 | 313.8 | 869.9 | 1,103.1 | 3,129.5 | 2,575.1 |
| random | Rust first | D | 3200 | 288.5 | 798.5 | 962.8 | 2,451.1 | 2,720.0 |
| random | Rust first | S | 3200 | 362.9 | 918.5 | 1,135.5 | 1,856.7 | 2,332.7 |
| random | Rust repeat | A | 3200 | 21,351.8 | 70,962.2 | 82,225.2 | 110,598.6 | 37.0 |
| random | Rust repeat | C | 3200 | 338.3 | 858.6 | 1,028.6 | 1,282.2 | 2,458.1 |
| random | Rust repeat | W | 3200 | 288.5 | 819.1 | 991.8 | 1,532.2 | 2,720.3 |
| random | Rust repeat | D | 3200 | 280.9 | 783.0 | 915.4 | 1,105.5 | 2,812.6 |
| random | Rust repeat | S | 3200 | 350.7 | 910.2 | 1,154.1 | 1,466.3 | 2,367.4 |
| random | HTTP first | A | 3200 | 22,113.9 | 71,535.5 | 83,082.6 | 107,788.7 | 36.1 |
| random | HTTP first | C | 3200 | 769.0 | 1,382.5 | 1,728.2 | 5,807.2 | 1,200.7 |
| random | HTTP first | W | 3200 | 712.1 | 1,302.5 | 1,653.0 | 7,717.0 | 1,263.5 |
| random | HTTP first | D | 3200 | 715.7 | 1,290.6 | 1,471.7 | 6,309.7 | 1,285.7 |
| random | HTTP first | S | 3200 | 788.8 | 1,391.6 | 1,639.7 | 9,669.0 | 1,176.5 |
| random | HTTP repeat | A | 3200 | 22,345.2 | 73,473.8 | 88,859.0 | 138,267.8 | 35.2 |
| random | HTTP repeat | C | 3200 | 740.8 | 1,308.5 | 1,473.4 | 4,496.6 | 1,251.1 |
| random | HTTP repeat | W | 3200 | 690.2 | 1,229.5 | 1,393.0 | 3,855.0 | 1,331.2 |
| random | HTTP repeat | D | 3200 | 690.8 | 1,223.4 | 1,402.0 | 3,750.7 | 1,329.3 |
| random | HTTP repeat | S | 3200 | 751.0 | 1,305.3 | 1,465.4 | 3,972.1 | 1,239.8 |
| stress | Rust first | A | 1600 | 22,154.3 | 67,479.0 | 77,476.0 | 90,319.0 | 37.8 |
| stress | Rust first | C | 1600 | 339.0 | 881.0 | 1,035.1 | 2,453.8 | 2,397.0 |
| stress | Rust first | W | 1600 | 296.8 | 821.4 | 1,001.1 | 2,613.9 | 2,629.7 |
| stress | Rust first | D | 1600 | 302.0 | 811.7 | 997.2 | 1,678.6 | 2,662.5 |
| stress | Rust first | S | 1600 | 349.3 | 898.4 | 1,131.6 | 2,327.9 | 2,335.2 |
| stress | Rust repeat | A | 1600 | 22,028.2 | 67,141.0 | 77,132.2 | 86,990.5 | 37.9 |
| stress | Rust repeat | C | 1600 | 318.1 | 833.7 | 930.8 | 1,079.7 | 2,575.9 |
| stress | Rust repeat | W | 1600 | 282.5 | 767.5 | 862.8 | 945.0 | 2,831.9 |
| stress | Rust repeat | D | 1600 | 271.3 | 755.0 | 833.0 | 959.9 | 2,904.9 |
| stress | Rust repeat | S | 1600 | 327.8 | 833.3 | 919.4 | 1,051.0 | 2,527.1 |
| stress | HTTP first | A | 1600 | 22,758.8 | 67,223.5 | 77,561.2 | 106,618.3 | 37.0 |
| stress | HTTP first | C | 1600 | 773.9 | 1,388.5 | 1,597.1 | 4,496.9 | 1,181.9 |
| stress | HTTP first | W | 1600 | 739.8 | 1,346.8 | 1,725.6 | 4,207.5 | 1,242.7 |
| stress | HTTP first | D | 1600 | 733.8 | 1,333.6 | 1,599.2 | 3,181.2 | 1,244.3 |
| stress | HTTP first | S | 1600 | 804.3 | 1,422.0 | 1,898.0 | 3,554.9 | 1,149.9 |
| stress | HTTP repeat | A | 1600 | 22,320.8 | 67,004.9 | 75,708.5 | 78,514.6 | 37.6 |
| stress | HTTP repeat | C | 1600 | 710.8 | 1,271.2 | 1,432.9 | 5,056.6 | 1,274.5 |
| stress | HTTP repeat | W | 1600 | 683.1 | 1,188.9 | 1,337.1 | 2,973.0 | 1,359.7 |
| stress | HTTP repeat | D | 1600 | 703.0 | 1,232.3 | 1,393.5 | 5,696.6 | 1,313.5 |
| stress | HTTP repeat | S | 1600 | 740.3 | 1,283.6 | 1,417.0 | 3,002.3 | 1,259.2 |
| deep | Rust first | A | 1600 | 23,083.2 | 71,311.2 | 82,376.4 | 88,041.8 | 35.5 |
| deep | Rust first | C | 1600 | 345.2 | 898.2 | 1,044.6 | 4,906.2 | 2,361.9 |
| deep | Rust first | W | 1600 | 299.9 | 807.3 | 1,021.1 | 2,257.9 | 2,654.5 |
| deep | Rust first | D | 1600 | 296.0 | 806.8 | 998.2 | 2,101.2 | 2,680.3 |
| deep | Rust first | S | 1600 | 339.9 | 899.2 | 1,067.5 | 1,881.6 | 2,388.2 |
| deep | Rust repeat | A | 1600 | 22,837.7 | 70,688.2 | 81,604.0 | 84,434.4 | 35.9 |
| deep | Rust repeat | C | 1600 | 325.4 | 835.5 | 960.5 | 1,053.5 | 2,544.0 |
| deep | Rust repeat | W | 1600 | 276.3 | 766.1 | 857.8 | 1,023.3 | 2,884.2 |
| deep | Rust repeat | D | 1600 | 265.9 | 758.1 | 876.8 | 1,010.0 | 2,921.9 |
| deep | Rust repeat | S | 1600 | 325.2 | 837.7 | 925.5 | 1,034.8 | 2,547.8 |
| deep | HTTP first | A | 1600 | 23,247.8 | 69,954.4 | 81,437.8 | 88,378.7 | 35.6 |
| deep | HTTP first | C | 1600 | 794.2 | 1,442.3 | 1,619.7 | 5,161.7 | 1,161.5 |
| deep | HTTP first | W | 1600 | 736.6 | 1,324.4 | 1,602.3 | 3,660.8 | 1,250.9 |
| deep | HTTP first | D | 1600 | 728.0 | 1,331.7 | 1,563.7 | 2,950.2 | 1,260.0 |
| deep | HTTP first | S | 1600 | 790.9 | 1,410.9 | 1,731.2 | 5,211.9 | 1,161.4 |
| deep | HTTP repeat | A | 1600 | 22,939.3 | 69,442.8 | 79,403.6 | 82,920.2 | 36.1 |
| deep | HTTP repeat | C | 1600 | 745.3 | 1,300.1 | 1,475.5 | 3,788.0 | 1,241.3 |
| deep | HTTP repeat | W | 1600 | 689.5 | 1,230.7 | 1,390.0 | 4,554.0 | 1,340.0 |
| deep | HTTP repeat | D | 1600 | 672.4 | 1,184.5 | 1,330.1 | 2,751.2 | 1,364.0 |
| deep | HTTP repeat | S | 1600 | 746.5 | 1,323.7 | 1,498.2 | 5,429.1 | 1,243.0 |

## Session and memory accounting

Ten sessions contribute both sweeps per row. The first query, logged readiness, wall time and peak resident bytes use medians. Max peak is the largest observed peak. Wall QPS includes setup, scratch preparation, export, validation and teardown. Drop is summed over both Rust sweeps in all ten sessions.

| Panel | API | Arm | Calls | First µs | Ready ms | Wall ms | Wall QPS | Peak MiB | Max peak MiB | Drop ms |
|---|---|---|---|---|---|---|---|---|---|---|
| random | Rust | A | 6400 | 18,406.4 | 50.14 | 17,512.27 | 36.2 | 251.48 | 259.12 | 2.555 |
| random | Rust | C | 6400 | 789.4 | 50.21 | 335.70 | 1,821.3 | 25.20 | 26.52 | 0.741 |
| random | Rust | W | 6400 | 681.6 | 42.46 | 312.70 | 1,917.9 | 25.05 | 25.95 | 0.726 |
| random | Rust | D | 6400 | 969.4 | 47.86 | 310.03 | 2,032.4 | 24.73 | 26.16 | 0.681 |
| random | Rust | S | 6400 | 1,146.5 | 45.46 | 333.17 | 1,830.9 | 25.50 | 26.84 | 0.761 |
| random | HTTP | A | 6400 | 20,804.2 | 10.00 | 17,675.34 | 35.2 | 248.25 | 260.38 | n/a |
| random | HTTP | C | 6400 | 1,839.9 | 10.00 | 653.21 | 974.7 | 24.71 | 25.09 | n/a |
| random | HTTP | W | 6400 | 1,611.2 | 10.00 | 615.23 | 1,029.9 | 24.40 | 25.06 | n/a |
| random | HTTP | D | 6400 | 1,827.5 | 10.00 | 626.80 | 1,009.0 | 24.63 | 25.05 | n/a |
| random | HTTP | S | 6400 | 1,992.6 | 10.00 | 670.61 | 956.6 | 24.77 | 25.52 | n/a |
| stress | Rust | A | 3200 | 18,684.7 | 49.11 | 8,534.04 | 37.5 | 185.80 | 188.11 | 1.278 |
| stress | Rust | C | 3200 | 797.6 | 40.47 | 196.97 | 1,560.3 | 25.06 | 25.70 | 0.353 |
| stress | Rust | W | 3200 | 686.1 | 44.51 | 192.52 | 1,637.6 | 25.00 | 25.70 | 0.381 |
| stress | Rust | D | 3200 | 943.8 | 46.44 | 185.95 | 1,718.0 | 24.84 | 25.66 | 0.363 |
| stress | Rust | S | 3200 | 1,112.1 | 40.31 | 194.30 | 1,610.1 | 25.09 | 25.80 | 0.397 |
| stress | HTTP | A | 3200 | 19,448.5 | 10.00 | 8,679.82 | 36.7 | 181.90 | 191.11 | n/a |
| stress | HTTP | C | 3200 | 1,557.3 | 10.00 | 340.63 | 933.6 | 24.05 | 24.81 | n/a |
| stress | HTTP | W | 3200 | 1,675.4 | 10.00 | 324.96 | 978.3 | 24.21 | 24.88 | n/a |
| stress | HTTP | D | 3200 | 1,979.9 | 10.00 | 341.94 | 903.5 | 24.73 | 25.11 | n/a |
| stress | HTTP | S | 3200 | 1,875.4 | 10.00 | 351.28 | 912.6 | 24.54 | 24.89 | n/a |
| deep | Rust | A | 3200 | 18,738.5 | 44.94 | 9,039.73 | 35.4 | 185.64 | 188.05 | 1.216 |
| deep | Rust | C | 3200 | 713.9 | 40.78 | 194.48 | 1,547.4 | 25.01 | 25.89 | 0.396 |
| deep | Rust | W | 3200 | 651.9 | 49.11 | 187.64 | 1,705.2 | 24.99 | 25.69 | 0.348 |
| deep | Rust | D | 3200 | 959.3 | 45.48 | 183.31 | 1,663.3 | 24.95 | 26.27 | 0.384 |
| deep | Rust | S | 3200 | 1,014.2 | 44.04 | 199.78 | 1,407.2 | 25.06 | 25.81 | 0.391 |
| deep | HTTP | A | 3200 | 19,598.3 | 10.00 | 9,064.37 | 35.4 | 186.82 | 188.72 | n/a |
| deep | HTTP | C | 3200 | 1,612.1 | 10.00 | 354.92 | 894.5 | 24.12 | 24.75 | n/a |
| deep | HTTP | W | 3200 | 1,576.1 | 10.00 | 346.10 | 920.6 | 24.40 | 24.88 | n/a |
| deep | HTTP | D | 3200 | 1,909.9 | 10.00 | 330.66 | 938.2 | 24.20 | 24.89 | n/a |
| deep | HTTP | S | 3200 | 2,020.2 | 10.00 | 353.70 | 871.5 | 24.17 | 24.86 | n/a |

## Exploratory action sizes

This grouping was added after seeing the random panel. The four columns partition all 40 actions by matching-cell count, with ten actions per group. Each value averages the per-action ratios geometrically. The first size group coincides with one source project, so the observed differences cannot isolate a size effect. The last columns show the number of slower actions and the worst action by its ten-block geometric mean. Action numbers use the same zero-based public order as the requests table.

| Panel | API | X/Y | 52–277 | 1978–3739 | 3856–5083 | 5425–7390 | Slower /40 | Worst action | Worst ratio |
|---|---|---|---|---|---|---|---|---|---|
| random | Rust first | W/C | 0.9764 | 0.8730 | 0.9059 | 0.8920 | 2 | 34 | 1.1085 |
| random | Rust first | D/W | 0.9471 | 0.9543 | 0.9428 | 0.9559 | 3 | 32 | 1.0801 |
| random | Rust first | D/C | 0.9248 | 0.8331 | 0.8542 | 0.8527 | 1 | 35 | 1.0067 |
| random | Rust first | S/C | 0.9917 | 0.9931 | 1.0052 | 1.0015 | 16 | 35 | 1.1128 |
| random | Rust repeat | W/C | 0.9818 | 0.8679 | 0.9047 | 0.8866 | 3 | 36 | 1.1361 |
| random | Rust repeat | D/W | 0.9736 | 0.9645 | 0.9711 | 0.9711 | 5 | 38 | 1.0325 |
| random | Rust repeat | D/C | 0.9559 | 0.8371 | 0.8785 | 0.8610 | 0 | 36 | 0.9976 |
| random | Rust repeat | S/C | 1.0391 | 1.0347 | 1.0315 | 1.0325 | 37 | 33 | 1.1161 |
| random | HTTP first | W/C | 1.0294 | 0.9571 | 0.9353 | 0.9095 | 7 | 33 | 1.3483 |
| random | HTTP first | D/W | 0.9893 | 0.9880 | 0.9937 | 0.9902 | 19 | 37 | 1.0884 |
| random | HTTP first | D/C | 1.0184 | 0.9456 | 0.9294 | 0.9006 | 7 | 37 | 1.0705 |
| random | HTTP first | S/C | 1.0690 | 1.0447 | 1.0056 | 1.0008 | 29 | 9 | 1.1845 |
| random | HTTP repeat | W/C | 0.9805 | 0.9441 | 0.9359 | 0.9230 | 5 | 34 | 1.0681 |
| random | HTTP repeat | D/W | 1.0146 | 1.0073 | 1.0014 | 0.9924 | 21 | 34 | 1.0625 |
| random | HTTP repeat | D/C | 0.9949 | 0.9510 | 0.9372 | 0.9160 | 6 | 34 | 1.1349 |
| random | HTTP repeat | S/C | 1.0080 | 1.0137 | 1.0154 | 1.0052 | 25 | 37 | 1.1129 |
| stress | Rust first | W/C | 0.9936 | 0.8922 | 0.9106 | 0.8993 | 5 | 30 | 1.1059 |
| stress | Rust first | D/W | 1.0041 | 0.9997 | 0.9830 | 0.9751 | 14 | 32 | 1.1877 |
| stress | Rust first | D/C | 0.9976 | 0.8919 | 0.8951 | 0.8769 | 4 | 35 | 1.1686 |
| stress | Rust first | S/C | 1.0247 | 1.0427 | 1.0188 | 1.0268 | 30 | 35 | 1.2060 |
| stress | Rust repeat | W/C | 0.9889 | 0.8908 | 0.9241 | 0.8886 | 5 | 34 | 1.0505 |
| stress | Rust repeat | D/W | 1.0037 | 0.9827 | 0.9685 | 0.9707 | 8 | 30 | 1.1065 |
| stress | Rust repeat | D/C | 0.9925 | 0.8754 | 0.8950 | 0.8625 | 5 | 34 | 1.0595 |
| stress | Rust repeat | S/C | 1.0359 | 1.0323 | 1.0277 | 1.0107 | 31 | 36 | 1.1472 |
| stress | HTTP first | W/C | 0.9705 | 0.9462 | 0.9580 | 0.9285 | 7 | 32 | 1.0461 |
| stress | HTTP first | D/W | 1.0409 | 1.0039 | 0.9984 | 0.9792 | 22 | 7 | 1.1512 |
| stress | HTTP first | D/C | 1.0102 | 0.9499 | 0.9564 | 0.9092 | 9 | 9 | 1.0725 |
| stress | HTTP first | S/C | 1.0453 | 1.0317 | 1.0301 | 1.0067 | 32 | 39 | 1.1579 |
| stress | HTTP repeat | W/C | 1.0278 | 0.9448 | 0.9244 | 0.9090 | 8 | 30 | 1.1449 |
| stress | HTTP repeat | D/W | 1.0472 | 1.0348 | 1.0320 | 1.0300 | 29 | 33 | 1.2960 |
| stress | HTTP repeat | D/C | 1.0763 | 0.9777 | 0.9539 | 0.9363 | 12 | 33 | 1.2054 |
| stress | HTTP repeat | S/C | 1.0463 | 1.0146 | 1.0059 | 1.0089 | 24 | 2 | 1.1720 |
| deep | Rust first | W/C | 0.9452 | 0.8719 | 0.8903 | 0.8809 | 2 | 31 | 1.0535 |
| deep | Rust first | D/W | 1.0389 | 1.0063 | 0.9857 | 0.9768 | 15 | 32 | 1.2734 |
| deep | Rust first | D/C | 0.9820 | 0.8774 | 0.8776 | 0.8605 | 3 | 32 | 1.1501 |
| deep | Rust first | S/C | 1.0057 | 1.0010 | 0.9869 | 0.9893 | 21 | 30 | 1.1468 |
| deep | Rust repeat | W/C | 0.9266 | 0.8622 | 0.8818 | 0.8725 | 0 | 36 | 0.9726 |
| deep | Rust repeat | D/W | 1.0237 | 0.9787 | 0.9873 | 0.9832 | 15 | 34 | 1.1000 |
| deep | Rust repeat | D/C | 0.9485 | 0.8438 | 0.8706 | 0.8578 | 2 | 34 | 1.0665 |
| deep | Rust repeat | S/C | 1.0035 | 1.0039 | 1.0028 | 0.9942 | 16 | 33 | 1.0834 |
| deep | HTTP first | W/C | 0.9922 | 0.9277 | 0.9146 | 0.9097 | 5 | 30 | 1.1358 |
| deep | HTTP first | D/W | 0.9994 | 0.9913 | 0.9950 | 0.9896 | 19 | 35 | 1.1109 |
| deep | HTTP first | D/C | 0.9916 | 0.9196 | 0.9100 | 0.9003 | 5 | 30 | 1.1178 |
| deep | HTTP first | S/C | 1.0265 | 1.0070 | 0.9853 | 1.0040 | 25 | 33 | 1.1203 |
| deep | HTTP repeat | W/C | 0.9363 | 0.9252 | 0.9454 | 0.9030 | 1 | 35 | 1.0029 |
| deep | HTTP repeat | D/W | 1.0412 | 0.9764 | 0.9670 | 0.9799 | 14 | 30 | 1.1680 |
| deep | HTTP repeat | D/C | 0.9749 | 0.9034 | 0.9143 | 0.8849 | 3 | 30 | 1.0859 |
| deep | HTTP repeat | S/C | 1.0025 | 0.9974 | 0.9986 | 0.9974 | 22 | 37 | 1.1187 |
