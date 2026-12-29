# Eight readers, sixteen query settings

Every time ratio is candidate divided by control. Lower is faster. For each of eight
blocks, divide the sum of the candidate's query times by the matching control sum.
Take the geometric mean of these eight ratios. The [reader definitions](README.md)
also apply to the tables below. ✓ marks a primary ratio below 0.98 with all ten
sensitivity estimates below one, evaluated before rounding. B/S max gives their
largest value. The H/D sham falls outside 0.98–1.02 only on Mini cold HTTP repeat.

| Setting | O/S | B/S | B/O | B/D | D/O | H/D | B/S max |
|---|---:|---:|---:|---:|---:|---:|---:|
| COUNT cold Rust fresh | 1.0762 | 1.0167 | 0.9447 ✓ | 0.9439 ✓ | 1.0009 | 1.0132 | 1.03731 |
| COUNT cold Rust repeat | 1.0649 | 0.9950 | 0.9344 ✓ | 0.9194 ✓ | 1.0163 | 0.9885 | 1.01515 |
| COUNT cold HTTP fresh | 1.0716 | 1.0036 | 0.9365 ✓ | 0.9422 ✓ | 0.9940 | 0.9861 | 1.01775 |
| COUNT cold HTTP repeat | 1.0957 | 1.0245 | 0.9350 ✓ | 0.9370 ✓ | 0.9978 | 0.9946 | 1.05185 |
| COUNT reopen Rust fresh | 1.0761 | 1.0029 | 0.9320 ✓ | 0.9085 ✓ | 1.0259 | 1.0066 | 1.00949 |
| COUNT reopen Rust repeat | 1.0880 | 1.0143 | 0.9322 ✓ | 0.9245 ✓ | 1.0084 | 0.9976 | 1.03587 |
| COUNT reopen HTTP fresh | 1.0949 | 0.9973 | 0.9108 ✓ | 0.9389 ✓ | 0.9701 | 1.0151 | 1.01395 |
| COUNT reopen HTTP repeat | 1.0734 | 0.9669 ✓ | 0.9008 ✓ | 0.9218 ✓ | 0.9772 | 0.9933 | 0.97878 |
| Mini cold Rust fresh | 0.9931 | 0.9808 | 0.9877 | 0.9925 | 0.9952 | 1.0073 | 1.00101 |
| Mini cold Rust repeat | 1.0160 | 0.9758 | 0.9604 ✓ | 1.0029 | 0.9576 | 1.0111 | 1.00557 |
| Mini cold HTTP fresh | 1.0261 | 0.9979 | 0.9725 | 0.9790 | 0.9934 | 0.9851 | 1.01531 |
| Mini cold HTTP repeat | 1.0332 | 0.9939 | 0.9620 ✓ | 0.9734 ✓ | 0.9883 | 0.9795 | 1.02306 |
| Mini reopen Rust fresh | 1.0187 | 0.9921 | 0.9738 | 0.9719 ✓ | 1.0019 | 0.9926 | 1.03654 |
| Mini reopen Rust repeat | 1.0500 | 0.9978 | 0.9503 ✓ | 0.9784 | 0.9713 | 0.9861 | 1.05853 |
| Mini reopen HTTP fresh | 1.0121 | 0.9971 | 0.9852 | 0.9594 ✓ | 1.0270 | 0.9926 | 1.05389 |
| Mini reopen HTTP repeat | 0.9955 | 1.0248 | 1.0295 | 1.0228 | 1.0065 | 1.0181 | 1.04904 |

## Validation components

F/D combines order and domain checks. G/F adds prefix specialization. C/D changes
only endpoint checks. B/G adds endpoints to grouped validation, B/C adds grouped
validation to the endpoint change. The interaction (B/G)/(C/D) compares those
endpoint effects on a multiplicative scale. No arm pairs F alone with C.

| Setting | F/D | G/D | G/F | C/D | B/G | B/C | Interaction |
|---|---:|---:|---:|---:|---:|---:|---:|
| COUNT cold Rust fresh | 0.9538 | 0.9359 | 0.9812 | 1.0005 | 1.0085 | 0.9434 | 1.0080 |
| COUNT cold Rust repeat | 0.9273 | 0.9207 | 0.9929 | 0.9975 | 0.9986 | 0.9218 | 1.0012 |
| COUNT cold HTTP fresh | 0.9487 | 0.9175 | 0.9671 | 0.9761 | 1.0269 | 0.9653 | 1.0521 |
| COUNT cold HTTP repeat | 0.9353 | 0.8988 | 0.9611 | 0.9777 | 1.0425 | 0.9584 | 1.0663 |
| COUNT reopen Rust fresh | 0.9362 | 0.9297 | 0.9930 | 0.9983 | 0.9772 | 0.9100 | 0.9788 |
| COUNT reopen Rust repeat | 0.9335 | 0.9236 | 0.9895 | 1.0252 | 1.0010 | 0.9018 | 0.9764 |
| COUNT reopen HTTP fresh | 0.9370 | 0.9253 | 0.9876 | 1.0350 | 1.0147 | 0.9071 | 0.9804 |
| COUNT reopen HTTP repeat | 0.9665 | 0.9314 | 0.9638 | 1.0247 | 0.9897 | 0.8996 | 0.9658 |
| Mini cold Rust fresh | 0.9994 | 1.0159 | 1.0165 | 1.0235 | 0.9770 | 0.9697 | 0.9545 |
| Mini cold Rust repeat | 1.0296 | 1.0295 | 0.9999 | 1.0627 | 0.9742 | 0.9437 | 0.9167 |
| Mini cold HTTP fresh | 0.9720 | 0.9904 | 1.0189 | 1.0101 | 0.9885 | 0.9691 | 0.9786 |
| Mini cold HTTP repeat | 0.9781 | 0.9873 | 1.0094 | 1.0008 | 0.9860 | 0.9727 | 0.9852 |
| Mini reopen Rust fresh | 0.9794 | 0.9563 | 0.9765 | 1.0159 | 1.0163 | 0.9567 | 1.0004 |
| Mini reopen Rust repeat | 0.9961 | 0.9948 | 0.9987 | 1.0335 | 0.9835 | 0.9467 | 0.9516 |
| Mini reopen HTTP fresh | 0.9332 | 0.9601 | 1.0289 | 0.9901 | 0.9992 | 0.9690 | 1.0092 |
| Mini reopen HTTP repeat | 0.9586 | 0.9920 | 1.0349 | 1.0227 | 1.0311 | 1.0001 | 1.0082 |

## B/S timing sensitivity

The first four columns cover the ten stability checks. Each split keeps four blocks.
Forward and reverse are even and odd blocks. Each deletion drops both blocks of
one mirrored pair. The column shows the minimum and maximum over four deletions.
First call and rest split each pass by position. The query in that position varies.
Serial queries/s divides all calls by summed query seconds for each arm, excluding
startup and collection gaps. It weights blocks differently from the primary ratio.

| Setting | Rust / HTTP leads | B earlier / later | Forward / reverse | Delete pair | First / rest | S / B queries/s |
|---|---:|---:|---:|---:|---:|---:|
| COUNT cold Rust fresh | 1.03731 / 0.99656 | 1.03248 / 1.00122 | 1.01290 / 1.02057 | 1.00391 / 1.03107 | 0.86983 / 1.01681 | 115.41 / 113.49 |
| COUNT cold Rust repeat | 0.99639 / 0.99367 | 0.98257 / 1.00764 | 1.01515 / 0.97530 | 0.98616 / 1.00972 | 0.98975 / 0.99503 | 132.72 / 133.32 |
| COUNT cold HTTP fresh | 0.99672 / 1.01046 | 1.01775 / 0.98958 | 0.99442 / 1.01280 | 0.99737 / 1.00855 | 0.91841 / 1.00375 | 105.96 / 105.54 |
| COUNT cold HTTP repeat | 1.00673 / 1.04254 | 0.99782 / 1.05185 | 1.04273 / 1.00655 | 1.01585 / 1.03575 | 0.99119 / 1.02449 | 127.86 / 124.74 |
| COUNT reopen Rust fresh | 1.00175 / 1.00408 | 1.00612 / 0.99973 | 1.00949 / 0.99639 | 0.99859 / 1.00590 | 2.12217 / 1.00251 | 138.83 / 138.42 |
| COUNT reopen Rust repeat | 1.03587 / 0.99311 | 1.01664 / 1.01190 | 1.01627 / 1.01227 | 1.00284 / 1.03512 | 0.95836 / 1.01427 | 135.45 / 133.51 |
| COUNT reopen HTTP fresh | 0.99878 / 0.99575 | 1.00978 / 0.98489 | 0.99679 / 0.99773 | 0.98228 / 1.01395 | 1.29117 / 0.99696 | 126.54 / 126.81 |
| COUNT reopen HTTP repeat | 0.95516 / 0.97878 | 0.96537 / 0.96844 | 0.95874 / 0.97513 | 0.96111 / 0.97659 | 0.91698 / 0.96691 | 125.83 / 130.19 |
| Mini cold Rust fresh | 0.96787 / 0.99397 | 1.00101 / 0.96106 | 0.99383 / 0.96801 | 0.96636 / 0.98965 | 0.97256 / 0.98067 | 7.79 / 7.94 |
| Mini cold Rust repeat | 0.95816 / 0.99380 | 1.00544 / 0.94706 | 1.00001 / 0.95221 | 0.94461 / 1.00557 | 0.94852 / 0.97587 | 16.70 / 17.11 |
| Mini cold HTTP fresh | 0.98076 / 1.01531 | 1.01464 / 0.98140 | 0.98790 / 1.00797 | 0.99283 / 1.00835 | 0.93996 / 0.99807 | 7.70 / 7.72 |
| Mini cold HTTP repeat | 1.00029 / 0.98761 | 1.00909 / 0.97900 | 0.96563 / 1.02306 | 0.98541 / 1.00017 | 1.02029 / 0.99384 | 16.35 / 16.45 |
| Mini reopen Rust fresh | 0.98446 / 0.99973 | 0.94950 / 1.03654 | 0.97479 / 1.00964 | 0.97107 / 1.00720 | 1.05214 / 0.99158 | 15.22 / 15.32 |
| Mini reopen Rust repeat | 1.00077 / 0.99492 | 0.96187 / 1.03516 | 0.94063 / 1.05853 | 0.98664 / 1.01040 | 1.02957 / 0.99784 | 16.70 / 16.76 |
| Mini reopen HTTP fresh | 1.05389 / 0.94340 | 0.98700 / 1.00733 | 1.00264 / 0.99162 | 0.97502 / 1.01239 | 0.94008 / 0.99704 | 14.97 / 15.01 |
| Mini reopen HTTP repeat | 1.04654 / 1.00350 | 1.02716 / 1.02243 | 1.04904 / 1.00110 | 1.00158 / 1.04451 | 1.09440 / 1.02471 | 16.17 / 15.78 |

## Tails and unconditional losses

Each p99 divides two arm percentiles. Each percentile uses nearest rank over
all eight blocks of a single setting. The only increases above 10% across all
12 comparisons were D/O on COUNT cold HTTP repeat (1.1213) and O/S on COUNT reopen Rust repeat (1.1518).

All remaining columns give triples in order **B/S, B/O, B/D**. Slower calls
and exact ties count all 2,240 COUNT or 288 Mini pairs without filtering. Slower
labels compare summed clocks per query over the eight blocks, out of 280 or 36
labels. Slower blocks compare the totals in each of eight blocks.

| Setting | p99 B/S | p99 B/O | p99 B/D | Slower calls | Ties | Slower labels | Slower blocks |
|---|---:|---:|---:|---:|---:|---:|---:|
| COUNT cold Rust fresh | 0.9492 | 0.9818 | 1.0227 | 1066 / 1053 / 961 | 0 / 0 / 0 | 123 / 108 / 71 | 5 / 1 / 1 |
| COUNT cold Rust repeat | 0.9075 | 1.0183 | 0.9538 | 1007 / 987 / 996 | 0 / 2 / 0 | 118 / 117 / 123 | 3 / 2 / 0 |
| COUNT cold HTTP fresh | 0.6759 | 0.9414 | 0.9160 | 1050 / 1092 / 872 | 0 / 0 / 0 | 111 / 125 / 50 | 5 / 0 / 0 |
| COUNT cold HTTP repeat | 0.9663 | 0.9520 | 0.8491 | 1037 / 1097 / 989 | 0 / 0 / 0 | 125 / 131 / 83 | 4 / 0 / 1 |
| COUNT reopen Rust fresh | 0.9884 | 0.9873 | 0.9785 | 1133 / 1008 / 953 | 0 / 0 / 1 | 144 / 144 / 116 | 5 / 0 / 0 |
| COUNT reopen Rust repeat | 1.0697 | 0.9287 | 0.9776 | 1046 / 1164 / 878 | 2 / 1 / 0 | 131 / 123 / 105 | 5 / 0 / 0 |
| COUNT reopen HTTP fresh | 1.0377 | 1.0021 | 0.9351 | 1006 / 882 / 824 | 0 / 0 / 0 | 105 / 68 / 61 | 4 / 1 / 1 |
| COUNT reopen HTTP repeat | 0.9292 | 0.8937 | 0.8832 | 853 / 830 / 893 | 0 / 0 / 0 | 62 / 60 / 76 | 1 / 0 / 0 |
| Mini cold Rust fresh | 0.9653 | 1.0405 | 1.0185 | 122 / 127 / 121 | 0 / 0 / 0 | 9 / 8 / 14 | 2 / 4 / 3 |
| Mini cold Rust repeat | 0.9788 | 0.9753 | 1.0331 | 144 / 130 / 134 | 0 / 0 / 0 | 18 / 19 / 17 | 3 / 2 / 4 |
| Mini cold HTTP fresh | 1.0154 | 0.9906 | 0.9676 | 139 / 123 / 127 | 0 / 0 / 0 | 21 / 16 / 14 | 3 / 3 / 3 |
| Mini cold HTTP repeat | 1.0212 | 1.0029 | 1.0131 | 131 / 109 / 140 | 0 / 0 / 0 | 21 / 4 / 21 | 4 / 2 / 2 |
| Mini reopen Rust fresh | 0.9646 | 0.9920 | 0.9876 | 175 / 128 / 132 | 0 / 0 / 0 | 24 / 18 / 16 | 6 / 2 / 3 |
| Mini reopen Rust repeat | 0.9809 | 0.9394 | 1.0167 | 128 / 142 / 134 | 0 / 0 / 0 | 14 / 18 / 14 | 3 / 1 / 3 |
| Mini reopen HTTP fresh | 1.0276 | 0.9974 | 0.9796 | 153 / 137 / 118 | 0 / 0 / 0 | 21 / 12 / 12 | 5 / 4 / 3 |
| Mini reopen HTTP repeat | 1.0073 | 1.0091 | 1.0161 | 138 / 153 / 128 | 0 / 0 / 0 | 18 / 18 / 17 | 5 / 6 / 4 |

## Largest losses

Each entry gives the public label and additional milliseconds in parentheses.
Label sums all eight differences for a query. Call uses one matched pair.
Both columns select the largest signed difference among all observations.

| Setting | B/S label | B/S call | B/O label | B/O call | B/D label | B/D call |
|---|---:|---:|---:|---:|---:|---:|
| COUNT cold Rust fresh | 165 (+337.896) | 165 (+264.475) | 38 (+0.691) | 190 (+0.397) | 146 (+0.467) | 165 (+59.508) |
| COUNT cold Rust repeat | 265 (+0.124) | 165 (+152.172) | 229 (+0.122) | 165 (+8.805) | 229 (+0.101) | 235 (+0.093) |
| COUNT cold HTTP fresh | 165 (+128.789) | 165 (+94.199) | 187 (+1.637) | 187 (+0.654) | 21 (+0.765) | 165 (+4.027) |
| COUNT cold HTTP repeat | 165 (+446.620) | 165 (+252.840) | 197 (+0.620) | 153 (+0.339) | 197 (+0.641) | 165 (+31.576) |
| COUNT reopen Rust fresh | 165 (+44.194) | 165 (+54.477) | 211 (+1.064) | 211 (+1.052) | 92 (+1.263) | 92 (+1.574) |
| COUNT reopen Rust repeat | 165 (+239.809) | 165 (+128.515) | 27 (+0.123) | 27 (+0.110) | 27 (+0.148) | 27 (+0.117) |
| COUNT reopen HTTP fresh | 92 (+1.605) | 165 (+139.919) | 211 (+0.969) | 165 (+64.820) | 92 (+0.979) | 165 (+56.773) |
| COUNT reopen HTTP repeat | 7 (+0.449) | 165 (+36.598) | 160 (+0.539) | 160 (+0.746) | 160 (+0.753) | 160 (+0.786) |
| Mini cold Rust fresh | 18 (+20.675) | 22 (+112.183) | 18 (+17.710) | 22 (+273.527) | 10 (+57.591) | 22 (+213.898) |
| Mini cold Rust repeat | 0 (+1.332) | 22 (+269.272) | 32 (+0.867) | 22 (+279.067) | 22 (+406.481) | 22 (+323.007) |
| Mini cold HTTP fresh | 21 (+24.145) | 22 (+193.236) | 21 (+15.942) | 22 (+169.373) | 21 (+21.713) | 22 (+205.438) |
| Mini cold HTTP repeat | 22 (+214.345) | 22 (+186.478) | 7 (+0.631) | 22 (+181.564) | 22 (+27.662) | 22 (+215.073) |
| Mini reopen Rust fresh | 10 (+141.065) | 22 (+213.560) | 10 (+7.514) | 22 (+259.826) | 1 (+10.709) | 22 (+255.304) |
| Mini reopen Rust repeat | 10 (+68.792) | 22 (+290.238) | 10 (+14.308) | 22 (+130.569) | 22 (+41.792) | 22 (+225.184) |
| Mini reopen HTTP fresh | 22 (+88.843) | 22 (+242.400) | 22 (+60.160) | 22 (+193.665) | 33 (+6.669) | 22 (+254.980) |
| Mini reopen HTTP repeat | 22 (+424.755) | 22 (+262.807) | 22 (+542.896) | 22 (+197.993) | 22 (+550.787) | 22 (+359.714) |

## How much of the change came from the focus queries?

These retrospective pairs show **focus / rest** in signed percentage points for
COUNT 165 or Mini 16 and 22 together. Add the two values to recover the plotted
change before rounding. Each block uses the same scale for both groups.

For a block with candidate and control totals X and Y, let r = X/Y. Write R
for the eight-block geometric mean and L(t) = (t − 1)/ln(t), with L(1) = 1.
For either group, multiply its signed time difference by 100 L(R)/(8 Y L(r))
and sum over blocks. This works because the two differences sum to X − Y.
Dividing by Y L(r) gives ln(r), whose block average is ln(R). This is one
additive accounting convention. It preserves the original estimator and
cannot isolate causal effects of individual queries on later calls.

| Setting | O/S | B/S | B/O | B/D |
|---|---:|---:|---:|---:|
| COUNT cold Rust fresh | +7.5988 / +0.0235 | +1.7144 / -0.0414 | -5.4634 / -0.0645 | -5.4400 / -0.1743 |
| COUNT cold Rust repeat | +6.4886 / -0.0028 | -0.4861 / -0.0113 | -6.5499 / -0.0080 | -8.0486 / -0.0103 |
| COUNT cold HTTP fresh | +7.3194 / -0.1623 | +0.5756 / -0.2190 | -6.2991 / -0.0472 | -5.3328 / -0.4490 |
| COUNT cold HTTP repeat | +9.5976 / -0.0295 | +2.4947 / -0.0469 | -6.4854 / -0.0131 | -6.1224 / -0.1740 |
| COUNT reopen Rust fresh | +7.6011 / +0.0105 | +0.2715 / +0.0201 | -6.8110 / +0.0088 | -9.1321 / -0.0212 |
| COUNT reopen Rust repeat | +8.7931 / +0.0050 | +1.4269 / -0.0003 | -6.7700 / -0.0053 | -7.5338 / -0.0141 |
| COUNT reopen HTTP fresh | +9.2924 / +0.1986 | -0.1808 / -0.0931 | -8.6537 / -0.2648 | -5.7533 / -0.3584 |
| COUNT reopen HTTP repeat | +7.2810 / +0.0553 | -3.0949 / -0.2150 | -9.6655 / -0.2530 | -7.6306 / -0.1889 |
| Mini cold Rust fresh | -0.4045 / -0.2894 | -1.3476 / -0.5691 | -0.9392 / -0.2922 | -0.7198 / -0.0309 |
| Mini cold Rust repeat | +1.0396 / +0.5637 | -2.2630 / -0.1553 | -3.2504 / -0.7077 | +0.2422 / +0.0483 |
| Mini cold HTTP fresh | +1.6716 / +0.9376 | -0.2208 / +0.0091 | -1.8457 / -0.9034 | -1.5001 / -0.6039 |
| Mini cold HTTP repeat | +3.0183 / +0.3027 | +0.1915 / -0.7982 | -2.7608 / -1.0406 | -2.2662 / -0.3930 |
| Mini reopen Rust fresh | +0.7639 / +1.1097 | -1.8402 / +1.0465 | -2.5661 / -0.0521 | -2.3473 / -0.4602 |
| Mini reopen Rust repeat | +4.6322 / +0.3654 | -0.6023 / +0.3865 | -4.9808 / +0.0155 | -2.0230 / -0.1363 |
| Mini reopen HTTP fresh | +0.5448 / +0.6603 | -0.5263 / +0.2378 | -1.0636 / -0.4122 | -2.8957 / -1.1687 |
| Mini reopen HTTP repeat | -0.3909 / -0.0621 | +1.7065 / +0.7728 | +2.1127 / +0.8330 | +1.9130 / +0.3706 |

## COUNT influence

The share uses total S nanoseconds for public label 165 divided by total S nanoseconds.
The other columns reuse the eight-block estimator on the selected sets. To test
sensitivity, remove each possible label from both arms in every block. Min and max
give the extreme B/S estimates with the omitted label in parentheses. Flips counts
single omissions that move the estimate strictly across one. Deletions only change
the accounting. The recorded execution and the primary results stay intact.

| Setting | S share | B/S 165 | B/S rest | O/S 165 / rest | B/O 165 / rest | B/D 165 / rest | Min | Max | Flips |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| COUNT cold Rust fresh | 93.42% | 1.01842 | 0.99347 | 1.08134 / 1.00386 | 0.94181 / 0.98965 | 0.94195 / 0.97268 | 0.99347 (165) | 1.01682 (35) | 1 |
| COUNT cold Rust repeat | 99.48% | 0.99511 | 0.97845 | 1.06522 / 0.99538 | 0.93418 / 0.98298 | 0.91913 / 0.97772 | 0.97845 (165) | 0.99503 (73) | 0 |
| COUNT cold HTTP fresh | 88.11% | 1.00649 | 0.98214 | 1.08312 / 0.98690 | 0.92925 / 0.99518 | 0.93972 / 0.96152 | 0.98214 (165) | 1.00375 (248) | 1 |
| COUNT cold HTTP repeat | 94.35% | 1.02639 | 0.99218 | 1.10174 / 0.99475 | 0.93160 / 0.99742 | 0.93532 / 0.96710 | 0.99218 (165) | 1.02451 (6) | 1 |
| COUNT reopen Rust fresh | 98.36% | 1.00276 | 1.01231 | 1.07728 / 1.00692 | 0.93083 / 1.00535 | 0.90727 / 0.98761 | 1.00283 (92) | 1.01231 (165) | 0 |
| COUNT reopen Rust repeat | 99.48% | 1.01435 | 0.99690 | 1.08839 / 1.00694 | 0.93197 / 0.99003 | 0.92429 / 0.96939 | 0.99690 (165) | 1.01428 (46) | 1 |
| COUNT reopen HTTP fresh | 92.91% | 0.99806 | 0.98721 | 1.09995 / 1.02785 | 0.90737 / 0.96047 | 0.93816 / 0.94858 | 0.98721 (165) | 0.99730 (169) | 0 |
| COUNT reopen HTTP repeat | 94.41% | 0.96721 | 0.96133 | 1.07710 / 1.00852 | 0.89797 / 0.95320 | 0.91942 / 0.96436 | 0.96133 (165) | 0.96694 (100) | 0 |

## Mini influence

The same calculations use labels 16 and 22 together as the focus. Each solo
column gives B/S on that label alone and B/S with just that label removed.
Min, max and flips cover all 36 possible omissions. Public labels are zero-based
positions in the first block of their own suite.

| Setting | S share | B/S focus | B/S rest | 16 solo / omit | 22 solo / omit | Min | Max | Flips |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Mini cold Rust fresh | 51.12% | 0.97420 | 0.98894 | 0.97814 / 0.98125 | 0.97097 / 0.98580 | 0.97978 (1) | 0.98580 (22) | 0 |
| Mini cold Rust repeat | 91.84% | 0.97504 | 0.98137 | 0.97026 / 0.97796 | 0.97695 / 0.97286 | 0.97286 (22) | 0.97796 (16) | 0 |
| Mini cold HTTP fresh | 50.95% | 0.99531 | 1.00019 | 0.98769 / 1.00026 | 0.99977 / 0.99678 | 0.99678 (22) | 1.00026 (16) | 1 |
| Mini cold HTTP repeat | 90.82% | 1.00195 | 0.91261 | 0.96435 / 1.00635 | 1.01971 / 0.95146 | 0.95146 (22) | 1.00635 (16) | 2 |
| Mini reopen Rust fresh | 85.98% | 0.97850 | 1.07484 | 0.98258 / 0.99473 | 0.97572 / 1.01501 | 0.98344 (10) | 1.01501 (22) | 1 |
| Mini reopen Rust repeat | 92.07% | 0.99359 | 1.05134 | 0.96066 / 1.01366 | 1.00950 / 0.97931 | 0.97931 (22) | 1.01366 (16) | 1 |
| Mini reopen HTTP fresh | 84.23% | 0.99376 | 1.01635 | 0.96085 / 1.00963 | 1.00828 / 0.98183 | 0.98183 (22) | 1.00963 (16) | 1 |
| Mini reopen HTTP repeat | 91.30% | 1.01891 | 1.08875 | 0.97534 / 1.04479 | 1.03924 / 1.00200 | 1.00200 (22) | 1.04479 (16) | 0 |

## Process lifecycle

Triples list **S / O / B**. Readiness and process wall use the fourth sorted
observation among eight. Process wall includes launch, open, both passes,
checks, collection, export and shutdown. Lifecycle queries/s divides all calls
in both passes by total process seconds across the eight launches. RSS is the
largest individual process peak among eight runs. The process fields come from
the summary and cannot be recovered from per-query clocks alone.

| Setting | Ready ms | Wall ms | Lifecycle queries/s | B vs S | Peak RSS MiB |
|---|---:|---:|---:|---:|---:|
| COUNT cold Rust | 2183.55 / 1405.39 / 1417.17 | 6757.41 / 6280.85 / 5965.01 | 82.57 / 88.56 / 92.48 | +12.01% | 1219.71 / 1177.04 / 1177.11 |
| COUNT cold HTTP | 2170.54 / 1442.02 / 1422.64 | 7232.66 / 6905.84 / 6592.34 | 77.22 / 80.82 / 85.29 | +10.45% | 1206.76 / 1230.82 / 1231.16 |
| COUNT reopen Rust | 1170.80 / 1110.28 / 1100.26 | 5307.12 / 5609.95 / 5286.03 | 105.29 / 100.03 / 105.84 | +0.52% | 1219.46 / 1175.94 / 1176.32 |
| COUNT reopen HTTP | 1160.96 / 1110.39 / 1100.84 | 5822.89 / 6158.31 / 5626.07 | 95.88 / 90.68 / 98.20 | +2.42% | 1223.56 / 1210.59 / 1210.34 |
| Mini cold Rust | 2162.98 / 1421.24 / 1423.48 | 8966.31 / 8237.76 / 8032.38 | 7.99 / 8.73 / 8.88 | +11.07% | 2717.16 / 2749.77 / 2714.50 |
| Mini cold HTTP | 2191.64 / 1434.29 / 1431.47 | 9116.46 / 8464.72 / 8303.19 | 7.88 / 8.39 / 8.61 | +9.25% | 2740.22 / 2763.42 / 2742.12 |
| Mini reopen Rust | 1178.89 / 1096.54 / 1089.11 | 5854.71 / 5851.23 / 5629.42 | 12.47 / 12.32 / 12.71 | +1.93% | 2709.95 / 2780.48 / 2722.11 |
| Mini reopen HTTP | 1159.49 / 1116.79 / 1096.15 | 5796.53 / 5776.12 / 5839.59 | 12.27 / 12.33 / 12.33 | +0.42% | 2733.05 / 2745.25 / 2741.58 |
