# Retaining reachability evidence across representation changes

Local worker `d139e50295e7171e05a5462268c35a119cd2ab31`. All six archives include request-level results.
No filesystem cache flush or CPU reservation was used. The original clocks
and every timeout and budget refusal remain in the archives.

| Archive | SHA-256 |
| --- | --- |
| ledger.json.gz | cc501b8f92abeadf139a43a1f5984beb40f512e5bcc65fb86dbd77cd756207e5 |
| degrees.json.gz | 23c17c3c0cf886e5e3344341133e6a6403ce6184d57a2b8f9a2cc0b8b211d265 |
| times.json.gz | c730d22ce2b1a3d807346dbfdb536423b1ee622aecfa704e5f7902e1123d7d41 |
| grid.json.gz | 1a3622503f38377e48346851d3dd749d8f41bd49fe7c29bdd26e219c470c44d2 |
| validation.json.gz | afb2f796bb271fa5405f1d53850da6f819d72ae256b0f778f81c6d0c434e13f9 |
| paired.json.gz | afb04deadf525ecc3fcb6d2b14377bebfd21cbb121baa421e8c1759842b7e217 |

## Compact YAGO, 299,694 triples

Typed results on 3,640 of 3,680 diagnostic attempts
and 19,440 of 19,440 warm attempts including warmups.
Both sweeps, both worker surfaces and all unsupported labels are retained.

| Mode | Plan | Sweep | Attempts | Typed | Memory | Timeout | Memory-labels | Timeout-labels |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ids | contact-retire | row | 184 | 182 | 2 | 0 | zone-01-star | — |
| http | contact-retire | row | 184 | 182 | 2 | 0 | zone-01-star | — |
| http | contact-retire | column | 184 | 182 | 2 | 0 | zone-01-star | — |
| ids | contact-retire | column | 184 | 182 | 2 | 0 | zone-01-star | — |
| ids | contact-sorted | row | 184 | 182 | 2 | 0 | zone-01-star | — |
| http | contact-sorted | row | 184 | 182 | 2 | 0 | zone-01-star | — |
| http | contact-sorted | column | 184 | 182 | 2 | 0 | zone-01-star | — |
| ids | contact-sorted | column | 184 | 182 | 2 | 0 | zone-01-star | — |
| ids | contact-window | row | 184 | 182 | 2 | 0 | zone-01-star | — |
| http | contact-window | row | 184 | 182 | 2 | 0 | zone-01-star | — |
| http | contact-window | column | 184 | 182 | 2 | 0 | zone-01-star | — |
| ids | contact-window | column | 184 | 182 | 2 | 0 | zone-01-star | — |
| ids | contact-compact | row | 184 | 182 | 2 | 0 | zone-01-star | — |
| http | contact-compact | row | 184 | 182 | 2 | 0 | zone-01-star | — |
| http | contact-compact | column | 184 | 182 | 2 | 0 | zone-01-star | — |
| ids | contact-compact | column | 184 | 182 | 2 | 0 | zone-01-star | — |
| ids | contact-recover | row | 184 | 182 | 2 | 0 | zone-01-star | — |
| http | contact-recover | row | 184 | 182 | 2 | 0 | zone-01-star | — |
| http | contact-recover | column | 184 | 182 | 2 | 0 | zone-01-star | — |
| ids | contact-recover | column | 184 | 182 | 2 | 0 | zone-01-star | — |

### Peak reservation on matched queries

The first embedded attempt on each active label must finish on all five plans.
Peak is the largest path charge in bytes. Resumed counts restored row cursors.
Released sums initial row table refunds. Ratios divide the linked peak for each
query by its corresponding plan peak. A loss means a higher charge.

| Panel | Sweep | Plan | Labels | Peak-B | Resumed | Released-B | Median | Losses | Worst |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| original | row | contact-retire | 72 | 2810932 | 0 | 0 | 1.000 | 0 | 1.000 |
| original | row | contact-sorted | 72 | 2156116 | 0 | 0 | 1.782 | 0 | 1.169 |
| original | row | contact-window | 72 | 1835060 | 38872 | 3684352 | 1.052 | 15 | 0.978 |
| original | row | contact-compact | 72 | 1180244 | 38872 | 3684352 | 2.151 | 0 | 1.401 |
| original | row | contact-recover | 72 | 1189544 | 38872 | 3684352 | 2.149 | 0 | 1.370 |
| original | column | contact-retire | 72 | 2810932 | 0 | 0 | 1.000 | 0 | 1.000 |
| original | column | contact-sorted | 72 | 2156116 | 0 | 0 | 1.776 | 0 | 1.169 |
| original | column | contact-window | 72 | 1835060 | 37825 | 3653632 | 1.050 | 15 | 0.978 |
| original | column | contact-compact | 72 | 1180244 | 37825 | 3653632 | 2.151 | 0 | 1.376 |
| original | column | contact-recover | 72 | 1189544 | 37825 | 3653632 | 2.149 | 0 | 1.347 |
| extra | row | contact-retire | 9 | 1391388 | 0 | 0 | 1.000 | 0 | 1.000 |
| extra | row | contact-sorted | 9 | 792188 | 0 | 0 | 1.465 | 0 | 1.296 |
| extra | row | contact-window | 9 | 1417804 | 10555 | 956416 | 1.024 | 2 | 0.981 |
| extra | row | contact-compact | 9 | 562220 | 10555 | 956416 | 1.812 | 0 | 1.372 |
| extra | row | contact-recover | 9 | 562480 | 10555 | 956416 | 1.796 | 0 | 1.344 |
| extra | column | contact-retire | 9 | 1391388 | 0 | 0 | 1.000 | 0 | 1.000 |
| extra | column | contact-sorted | 9 | 792188 | 0 | 0 | 1.464 | 0 | 1.296 |
| extra | column | contact-window | 9 | 1417804 | 10576 | 956416 | 1.024 | 2 | 0.981 |
| extra | column | contact-compact | 9 | 562220 | 10576 | 956416 | 1.812 | 0 | 1.372 |
| extra | column | contact-recover | 9 | 562480 | 10576 | 956416 | 1.796 | 0 | 1.344 |

### Warm measurements

Percentiles use the common completed labels in milliseconds. Rate divides correct
answers by wall seconds for every timed attempt. Warmups are excluded.

| Panel | Mode | Sweep | Plan | Attempts | Typed | Common | Rate | p50 | p95 | p99 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| original | ids | row | contact-retire | 576 | 576 | 576 | 657.8 | 0.508 | 4.412 | 25.371 |
| original | ids | row | contact-sorted | 576 | 576 | 576 | 745.1 | 0.496 | 4.226 | 24.256 |
| original | ids | row | contact-window | 576 | 576 | 576 | 738.8 | 0.515 | 3.971 | 20.558 |
| original | ids | row | contact-compact | 576 | 576 | 576 | 591.3 | 0.524 | 4.630 | 24.190 |
| original | ids | row | contact-recover | 576 | 576 | 576 | 679.3 | 0.546 | 4.236 | 21.123 |
| original | ids | column | contact-window | 576 | 576 | 576 | 659.9 | 0.614 | 3.908 | 19.249 |
| original | ids | column | contact-compact | 576 | 576 | 576 | 665.6 | 0.573 | 4.165 | 19.919 |
| original | ids | column | contact-recover | 576 | 576 | 576 | 628.6 | 0.612 | 4.362 | 21.145 |
| original | ids | column | contact-retire | 576 | 576 | 576 | 596.9 | 0.606 | 4.675 | 24.776 |
| original | ids | column | contact-sorted | 576 | 576 | 576 | 531.1 | 0.660 | 5.014 | 26.190 |
| original | http | column | contact-sorted | 576 | 576 | 576 | 312.1 | 1.827 | 9.583 | 28.782 |
| original | http | column | contact-window | 576 | 576 | 576 | 293.6 | 2.086 | 9.275 | 30.127 |
| original | http | column | contact-compact | 576 | 576 | 576 | 360.1 | 1.602 | 7.380 | 25.124 |
| original | http | column | contact-recover | 576 | 576 | 576 | 319.6 | 1.992 | 8.220 | 28.081 |
| original | http | column | contact-retire | 576 | 576 | 576 | 298.5 | 1.872 | 9.030 | 28.544 |
| original | http | row | contact-compact | 576 | 576 | 576 | 305.3 | 1.676 | 10.644 | 28.058 |
| original | http | row | contact-recover | 576 | 576 | 576 | 486.4 | 1.233 | 4.987 | 23.599 |
| original | http | row | contact-retire | 576 | 576 | 576 | 466.9 | 1.230 | 5.295 | 25.628 |
| original | http | row | contact-sorted | 576 | 576 | 576 | 408.3 | 1.374 | 5.731 | 28.126 |
| original | http | row | contact-window | 576 | 576 | 576 | 463.7 | 1.273 | 5.687 | 23.826 |
| extra | ids | row | contact-retire | 72 | 72 | 72 | 429.1 | 1.236 | 6.049 | 10.897 |
| extra | ids | row | contact-sorted | 72 | 72 | 72 | 507.3 | 1.198 | 5.468 | 9.771 |
| extra | ids | row | contact-window | 72 | 72 | 72 | 427.9 | 1.296 | 7.116 | 12.118 |
| extra | ids | row | contact-compact | 72 | 72 | 72 | 423.5 | 1.606 | 5.431 | 8.473 |
| extra | ids | row | contact-recover | 72 | 72 | 72 | 339.5 | 1.411 | 7.480 | 11.326 |
| extra | ids | column | contact-window | 72 | 72 | 72 | 417.2 | 1.241 | 5.976 | 10.914 |
| extra | ids | column | contact-compact | 72 | 72 | 72 | 437.5 | 1.530 | 6.915 | 10.338 |
| extra | ids | column | contact-recover | 72 | 72 | 72 | 426.1 | 1.654 | 6.735 | 8.857 |
| extra | ids | column | contact-retire | 72 | 72 | 72 | 436.3 | 1.350 | 6.158 | 9.853 |
| extra | ids | column | contact-sorted | 72 | 72 | 72 | 356.0 | 1.637 | 8.983 | 10.451 |
| extra | http | column | contact-sorted | 72 | 72 | 72 | 252.2 | 2.834 | 10.347 | 17.406 |
| extra | http | column | contact-window | 72 | 72 | 72 | 167.3 | 3.443 | 16.928 | 43.725 |
| extra | http | column | contact-compact | 72 | 72 | 72 | 293.7 | 2.768 | 8.294 | 10.946 |
| extra | http | column | contact-recover | 72 | 72 | 72 | 206.8 | 3.528 | 11.363 | 16.102 |
| extra | http | column | contact-retire | 72 | 72 | 72 | 236.3 | 2.873 | 10.862 | 12.660 |
| extra | http | row | contact-compact | 72 | 72 | 72 | 230.0 | 3.026 | 12.387 | 20.039 |
| extra | http | row | contact-recover | 72 | 72 | 72 | 314.0 | 2.459 | 7.980 | 9.578 |
| extra | http | row | contact-retire | 72 | 72 | 72 | 291.3 | 2.702 | 8.803 | 12.610 |
| extra | http | row | contact-sorted | 72 | 72 | 72 | 232.1 | 2.475 | 14.467 | 32.557 |
| extra | http | row | contact-window | 72 | 72 | 72 | 332.6 | 1.976 | 8.127 | 9.139 |

Each ratio divides the left median by the right median over four calls on one
label and block. Blocks show geometric means. A loss means the right was slower.

| Panel | Mode | Sweep | Left | Right | Block0 | Block1 | Losses | Total | Worst | Label/block |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| original | ids | row | contact-retire | contact-sorted | 1.058 | 0.985 | 56 | 144 | 0.522 | zone-04/1 |
| original | ids | row | contact-retire | contact-window | 0.963 | 0.949 | 84 | 144 | 0.514 | members-04/0 |
| original | ids | row | contact-retire | contact-compact | 0.792 | 1.120 | 83 | 144 | 0.395 | members-04/0 |
| original | ids | row | contact-retire | contact-recover | 0.974 | 0.818 | 92 | 144 | 0.418 | sibling-19/1 |
| original | ids | row | contact-sorted | contact-window | 0.910 | 0.964 | 97 | 144 | 0.524 | sibling-08/1 |
| original | ids | row | contact-sorted | contact-compact | 0.748 | 1.138 | 88 | 144 | 0.404 | members-04/0 |
| original | ids | row | contact-sorted | contact-recover | 0.920 | 0.831 | 94 | 144 | 0.399 | sibling-19/1 |
| original | ids | row | contact-window | contact-compact | 0.822 | 1.181 | 73 | 144 | 0.472 | class-04-parent/0 |
| original | ids | row | contact-window | contact-recover | 1.011 | 0.862 | 80 | 144 | 0.465 | members-05/1 |
| original | ids | row | contact-compact | contact-recover | 1.229 | 0.730 | 70 | 144 | 0.438 | members-01/1 |
| original | ids | column | contact-retire | contact-sorted | 0.901 | 0.896 | 106 | 144 | 0.464 | sibling-26/0 |
| original | ids | column | contact-retire | contact-window | 1.038 | 1.065 | 63 | 144 | 0.431 | members-02/0 |
| original | ids | column | contact-retire | contact-compact | 1.139 | 1.059 | 48 | 144 | 0.587 | sibling-25/0 |
| original | ids | column | contact-retire | contact-recover | 0.970 | 1.049 | 70 | 144 | 0.529 | sibling-28/1 |
| original | ids | column | contact-sorted | contact-window | 1.153 | 1.189 | 34 | 144 | 0.638 | sibling-02/1 |
| original | ids | column | contact-sorted | contact-compact | 1.265 | 1.181 | 27 | 144 | 0.546 | sibling-25/0 |
| original | ids | column | contact-sorted | contact-recover | 1.077 | 1.170 | 42 | 144 | 0.519 | sibling-37/0 |
| original | ids | column | contact-window | contact-compact | 1.097 | 0.994 | 68 | 144 | 0.415 | members-01/1 |
| original | ids | column | contact-window | contact-recover | 0.935 | 0.984 | 82 | 144 | 0.435 | members-05/0 |
| original | ids | column | contact-compact | contact-recover | 0.852 | 0.991 | 96 | 144 | 0.401 | sibling-27/1 |
| original | http | column | contact-retire | contact-sorted | 1.150 | 0.912 | 73 | 144 | 0.187 | members-05/1 |
| original | http | column | contact-retire | contact-window | 1.114 | 0.784 | 93 | 144 | 0.272 | members-01/1 |
| original | http | column | contact-retire | contact-compact | 1.248 | 1.042 | 48 | 144 | 0.393 | class-08-grand/1 |
| original | http | column | contact-retire | contact-recover | 1.124 | 0.894 | 81 | 144 | 0.319 | sibling-19/0 |
| original | http | column | contact-sorted | contact-window | 0.969 | 0.860 | 89 | 144 | 0.325 | members-01/1 |
| original | http | column | contact-sorted | contact-compact | 1.085 | 1.143 | 51 | 144 | 0.408 | class-08-grand/1 |
| original | http | column | contact-sorted | contact-recover | 0.978 | 0.981 | 80 | 144 | 0.338 | sibling-19/0 |
| original | http | column | contact-window | contact-compact | 1.120 | 1.330 | 39 | 144 | 0.510 | class-02-parent/0 |
| original | http | column | contact-window | contact-recover | 1.009 | 1.141 | 57 | 144 | 0.356 | sibling-19/0 |
| original | http | column | contact-compact | contact-recover | 0.901 | 0.858 | 94 | 144 | 0.376 | sibling-19/0 |
| original | http | row | contact-retire | contact-sorted | 0.786 | 1.029 | 91 | 144 | 0.323 | sibling-24/1 |
| original | http | row | contact-retire | contact-window | 0.893 | 1.163 | 68 | 144 | 0.332 | sibling-29/1 |
| original | http | row | contact-retire | contact-compact | 1.002 | 0.555 | 106 | 144 | 0.138 | sibling-14/1 |
| original | http | row | contact-retire | contact-recover | 0.914 | 1.137 | 70 | 144 | 0.516 | sibling-39/1 |
| original | http | row | contact-sorted | contact-window | 1.137 | 1.130 | 51 | 144 | 0.296 | sibling-29/1 |
| original | http | row | contact-sorted | contact-compact | 1.275 | 0.539 | 79 | 144 | 0.155 | sibling-14/1 |
| original | http | row | contact-sorted | contact-recover | 1.163 | 1.105 | 43 | 144 | 0.533 | sibling-38/1 |
| original | http | row | contact-window | contact-compact | 1.122 | 0.477 | 93 | 144 | 0.155 | sibling-16/1 |
| original | http | row | contact-window | contact-recover | 1.023 | 0.978 | 72 | 144 | 0.539 | sibling-39/1 |
| original | http | row | contact-compact | contact-recover | 0.912 | 2.049 | 50 | 144 | 0.530 | sibling-27/0 |
| extra | ids | row | contact-retire | contact-sorted | 1.096 | 1.120 | 2 | 18 | 0.987 | zone-01-inverse/0 |
| extra | ids | row | contact-retire | contact-window | 0.933 | 1.057 | 7 | 18 | 0.615 | members-01-inverse/0 |
| extra | ids | row | contact-retire | contact-compact | 0.902 | 0.938 | 14 | 18 | 0.804 | members-01-bag/0 |
| extra | ids | row | contact-retire | contact-recover | 1.106 | 0.751 | 10 | 18 | 0.520 | triangles-closure/1 |
| extra | ids | row | contact-sorted | contact-window | 0.852 | 0.944 | 12 | 18 | 0.501 | members-01-inverse/0 |
| extra | ids | row | contact-sorted | contact-compact | 0.823 | 0.837 | 15 | 18 | 0.636 | class-01-parent-bag/1 |
| extra | ids | row | contact-sorted | contact-recover | 1.009 | 0.670 | 13 | 18 | 0.482 | triangles-closure/1 |
| extra | ids | row | contact-window | contact-compact | 0.966 | 0.887 | 14 | 18 | 0.755 | class-01-parent-bag/1 |
| extra | ids | row | contact-window | contact-recover | 1.184 | 0.710 | 10 | 18 | 0.514 | triangles-closure/1 |
| extra | ids | row | contact-compact | contact-recover | 1.226 | 0.800 | 8 | 18 | 0.522 | triangles-closure/1 |
| extra | ids | column | contact-retire | contact-sorted | 0.811 | 0.742 | 17 | 18 | 0.556 | class-01-parent-inverse/1 |
| extra | ids | column | contact-retire | contact-window | 0.946 | 1.032 | 8 | 18 | 0.688 | class-01-parent-bag/1 |
| extra | ids | column | contact-retire | contact-compact | 1.144 | 0.967 | 7 | 18 | 0.673 | class-01-parent-bag/1 |
| extra | ids | column | contact-retire | contact-recover | 0.927 | 0.922 | 11 | 18 | 0.481 | members-01-inverse/0 |
| extra | ids | column | contact-sorted | contact-window | 1.166 | 1.390 | 1 | 18 | 0.853 | class-01-parent-bag/0 |
| extra | ids | column | contact-sorted | contact-compact | 1.410 | 1.302 | 1 | 18 | 0.848 | zone-01-bag/1 |
| extra | ids | column | contact-sorted | contact-recover | 1.142 | 1.243 | 3 | 18 | 0.806 | members-01-inverse/0 |
| extra | ids | column | contact-window | contact-compact | 1.209 | 0.937 | 8 | 18 | 0.649 | zone-01-bag/1 |
| extra | ids | column | contact-window | contact-recover | 0.979 | 0.894 | 10 | 18 | 0.635 | members-01-inverse/0 |
| extra | ids | column | contact-compact | contact-recover | 0.810 | 0.954 | 13 | 18 | 0.450 | members-01-inverse/0 |
| extra | http | column | contact-retire | contact-sorted | 0.987 | 1.117 | 6 | 18 | 0.735 | class-02-grand-bag/0 |
| extra | http | column | contact-retire | contact-window | 0.984 | 0.700 | 15 | 18 | 0.240 | members-01-inverse/1 |
| extra | http | column | contact-retire | contact-compact | 1.078 | 1.337 | 6 | 18 | 0.829 | zone-01-inverse/0 |
| extra | http | column | contact-retire | contact-recover | 0.862 | 0.894 | 14 | 18 | 0.592 | members-01-inverse/0 |
| extra | http | column | contact-sorted | contact-window | 0.997 | 0.627 | 14 | 18 | 0.217 | members-01-inverse/1 |
| extra | http | column | contact-sorted | contact-compact | 1.093 | 1.197 | 5 | 18 | 0.829 | class-01-parent-bag/1 |
| extra | http | column | contact-sorted | contact-recover | 0.873 | 0.800 | 15 | 18 | 0.410 | members-01-inverse/0 |
| extra | http | column | contact-window | contact-compact | 1.096 | 1.909 | 1 | 18 | 0.907 | members-01-bag/0 |
| extra | http | column | contact-window | contact-recover | 0.876 | 1.277 | 7 | 18 | 0.369 | members-01-inverse/0 |
| extra | http | column | contact-compact | contact-recover | 0.799 | 0.669 | 16 | 18 | 0.362 | members-01-inverse/0 |
| extra | http | row | contact-retire | contact-sorted | 0.920 | 1.097 | 8 | 18 | 0.648 | members-01-bag/0 |
| extra | http | row | contact-retire | contact-window | 1.204 | 1.028 | 5 | 18 | 0.493 | members-01-inverse/1 |
| extra | http | row | contact-retire | contact-compact | 1.223 | 0.566 | 12 | 18 | 0.249 | members-01-inverse/1 |
| extra | http | row | contact-retire | contact-recover | 1.113 | 0.834 | 8 | 18 | 0.553 | triangles-closure/1 |
| extra | http | row | contact-sorted | contact-window | 1.309 | 0.937 | 3 | 18 | 0.588 | members-01-inverse/1 |
| extra | http | row | contact-sorted | contact-compact | 1.330 | 0.516 | 10 | 18 | 0.207 | members-01-bag/1 |
| extra | http | row | contact-sorted | contact-recover | 1.210 | 0.760 | 9 | 18 | 0.457 | triangles-closure/1 |
| extra | http | row | contact-window | contact-compact | 1.016 | 0.551 | 13 | 18 | 0.333 | members-01-bag/1 |
| extra | http | row | contact-window | contact-recover | 0.924 | 0.811 | 11 | 18 | 0.406 | triangles-closure/1 |
| extra | http | row | contact-compact | contact-recover | 0.910 | 1.472 | 8 | 18 | 0.564 | triangles-closure/1 |

### Adjacent paired follow-up

Typed results on 15,552 of 15,552 attempts including warmups.
This follow-up was chosen after seeing variation between the previous blocks.
Each candidate has a separate Retire control. Each pair remains resident.
Requests are serial and each label receives ABBA or BAAB timing in each block.
The second block reverses label order, treatment order and store assignment.

Rates and times show Retire/candidate. Rates count typed answers per timed
wall second. Times in ms use pairs that finished without worker restarts.
Matched counts label-blocks. Block ratios are geometric means of each label's
two-call Retire median divided by its candidate median. Losses count ratios
below one. Both counts losses in both blocks on the common label set.

| Panel | Mode | Sweep | Candidate | Matched | Rate | p50 | p95 | p99 | Block0 | Block1 | Losses | Both | Worst | Label/block |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| original | ids | row | contact-sorted | 144/144 | 1172.7/1170.6 | 0.283/0.285 | 3.188/3.297 | 17.658/17.550 | 1.017 | 1.001 | 49 | 6/72 | 0.866 | class-01-parent/1 |
| original | ids | row | contact-window | 144/144 | 1163.3/1206.5 | 0.298/0.277 | 3.103/2.872 | 18.978/17.370 | 0.997 | 0.999 | 69 | 25/72 | 0.705 | sibling-16/1 |
| original | ids | row | contact-compact | 144/144 | 784.0/793.5 | 0.478/0.466 | 4.157/4.033 | 19.040/17.509 | 1.026 | 0.991 | 63 | 12/72 | 0.611 | sibling-39/1 |
| original | ids | row | contact-recover | 144/144 | 741.1/734.3 | 0.444/0.456 | 3.791/3.714 | 15.520/14.838 | 0.983 | 0.982 | 67 | 21/72 | 0.454 | sibling-01/1 |
| original | ids | column | contact-sorted | 144/144 | 1312.8/1304.1 | 0.283/0.283 | 2.840/2.859 | 15.357/15.854 | 1.024 | 0.989 | 55 | 6/72 | 0.890 | class-05-parent/1 |
| original | ids | column | contact-window | 144/144 | 1176.6/1245.6 | 0.279/0.263 | 3.308/3.127 | 16.529/15.485 | 1.009 | 0.998 | 60 | 22/72 | 0.611 | members-04/1 |
| original | ids | column | contact-compact | 144/144 | 1225.4/1273.9 | 0.285/0.275 | 3.159/3.051 | 15.849/14.774 | 1.014 | 1.002 | 63 | 24/72 | 0.861 | class-02-parent/1 |
| original | ids | column | contact-recover | 144/144 | 1180.2/1220.9 | 0.295/0.286 | 2.968/2.982 | 18.282/16.989 | 0.990 | 0.983 | 77 | 28/72 | 0.630 | sibling-21/1 |
| original | http | row | contact-sorted | 144/144 | 793.4/788.6 | 0.665/0.667 | 3.693/3.632 | 18.190/19.161 | 0.990 | 1.005 | 65 | 9/72 | 0.449 | sibling-05/0 |
| original | http | row | contact-window | 144/144 | 796.6/839.0 | 0.683/0.682 | 3.689/3.259 | 18.912/15.100 | 1.026 | 1.011 | 57 | 14/72 | 0.839 | sibling-05/1 |
| original | http | row | contact-compact | 144/144 | 793.1/807.9 | 0.647/0.629 | 3.774/3.477 | 18.094/16.713 | 0.997 | 1.012 | 71 | 19/72 | 0.825 | sibling-29/1 |
| original | http | row | contact-recover | 144/144 | 793.5/794.0 | 0.623/0.621 | 3.785/3.495 | 19.079/17.825 | 1.010 | 0.995 | 67 | 18/72 | 0.799 | class-04-grand/1 |
| original | http | column | contact-sorted | 144/144 | 812.6/815.0 | 0.669/0.674 | 3.478/3.529 | 17.383/17.442 | 0.992 | 1.017 | 78 | 20/72 | 0.823 | class-01-parent/0 |
| original | http | column | contact-window | 144/144 | 792.7/815.6 | 0.711/0.704 | 3.602/3.382 | 18.041/16.964 | 1.014 | 1.006 | 59 | 12/72 | 0.798 | sibling-10/0 |
| original | http | column | contact-compact | 144/144 | 754.8/782.3 | 0.700/0.703 | 3.717/3.507 | 19.884/17.957 | 1.011 | 1.006 | 56 | 11/72 | 0.268 | sibling-19/0 |
| original | http | column | contact-recover | 144/144 | 767.5/798.3 | 0.694/0.681 | 3.876/3.496 | 19.512/17.593 | 1.022 | 1.015 | 58 | 15/72 | 0.862 | members-02/1 |
| extra | ids | row | contact-sorted | 18/18 | 698.6/693.1 | 0.844/0.827 | 4.226/4.312 | 4.378/4.350 | 1.028 | 0.980 | 10 | 2/9 | 0.838 | triangles-closure/1 |
| extra | ids | row | contact-window | 18/18 | 681.4/696.8 | 0.842/0.830 | 4.337/4.157 | 4.384/4.262 | 1.030 | 0.994 | 7 | 2/9 | 0.864 | class-01-parent-inverse/0 |
| extra | ids | row | contact-compact | 18/18 | 424.6/462.7 | 1.110/1.192 | 9.819/9.048 | 10.054/9.242 | 1.017 | 1.005 | 7 | 2/9 | 0.692 | class-01-parent-bag/1 |
| extra | ids | row | contact-recover | 18/18 | 720.6/748.7 | 0.897/0.868 | 3.943/3.815 | 3.951/4.163 | 0.994 | 1.046 | 7 | 3/9 | 0.834 | class-01-parent-bag/1 |
| extra | ids | column | contact-sorted | 18/18 | 710.2/698.4 | 0.826/0.805 | 4.031/4.270 | 4.181/4.384 | 1.022 | 0.985 | 11 | 3/9 | 0.864 | triangles-closure/1 |
| extra | ids | column | contact-window | 18/18 | 735.8/762.6 | 0.842/0.815 | 4.137/3.950 | 4.344/4.020 | 1.056 | 1.000 | 5 | 2/9 | 0.881 | class-01-parent-inverse/0 |
| extra | ids | column | contact-compact | 18/18 | 750.1/770.6 | 0.828/0.791 | 3.916/3.649 | 4.034/4.155 | 1.029 | 0.984 | 6 | 2/9 | 0.834 | triangles-closure/1 |
| extra | ids | column | contact-recover | 18/18 | 696.0/706.6 | 0.866/0.857 | 4.064/4.093 | 4.335/4.157 | 1.039 | 0.981 | 7 | 2/9 | 0.855 | triangles-closure/1 |
| extra | http | row | contact-sorted | 18/18 | 568.7/565.4 | 1.233/1.223 | 4.554/5.013 | 5.716/5.109 | 1.012 | 0.988 | 8 | 2/9 | 0.863 | class-02-grand-inverse/1 |
| extra | http | row | contact-window | 18/18 | 556.6/565.7 | 1.239/1.208 | 4.662/4.256 | 4.860/4.908 | 1.022 | 0.983 | 7 | 2/9 | 0.877 | members-01-bag/1 |
| extra | http | row | contact-compact | 18/18 | 550.4/557.1 | 1.303/1.327 | 4.570/4.620 | 4.952/4.795 | 1.012 | 0.986 | 8 | 2/9 | 0.904 | class-01-parent-bag/1 |
| extra | http | row | contact-recover | 18/18 | 566.4/565.1 | 1.210/1.218 | 4.573/4.767 | 4.832/4.821 | 0.994 | 0.985 | 10 | 3/9 | 0.907 | triangles-closure/1 |
| extra | http | column | contact-sorted | 18/18 | 533.7/526.0 | 1.265/1.286 | 4.685/4.916 | 4.780/4.974 | 0.980 | 0.981 | 13 | 5/9 | 0.860 | triangles-closure/0 |
| extra | http | column | contact-window | 18/18 | 555.2/552.7 | 1.218/1.192 | 4.464/4.468 | 4.757/4.678 | 0.977 | 0.995 | 9 | 2/9 | 0.798 | class-01-parent-inverse/0 |
| extra | http | column | contact-compact | 18/18 | 517.4/539.9 | 1.295/1.339 | 4.897/4.454 | 5.485/4.530 | 1.002 | 1.009 | 9 | 4/9 | 0.884 | triangles-closure/1 |
| extra | http | column | contact-recover | 18/18 | 533.9/552.4 | 1.295/1.326 | 4.852/4.653 | 4.994/4.744 | 1.010 | 1.001 | 7 | 2/9 | 0.896 | triangles-closure/1 |

## Endpoint degree products

Typed results on 280 of 320 attempts at 128 MiB.
A completed result must match the prior 128 or 256 MiB control, including
the ordered demand, event and verdict digest. COUNT incorporates both degrees.

| Label | Sources | Targets | Cells | Reachable | COUNT |
| --- | --- | --- | --- | --- | --- |
| subClassOf-out-out | 132877 | 132877 | 17656297129 | 1584715 | 2760331 |
| subClassOf-out-in | 132877 | 40730 | 5412080210 | 1717592 | 148806264 |
| subClassOf-in-out | 40730 | 132877 | 5412080210 | 482924 | 1984959 |
| subClassOf-in-in | 40730 | 40730 | 1658932900 | 523653 | 114344399 |
| neighbors-out-out | 1824 | 1824 | 3326976 | 1869 | 81446 |
| neighbors-out-in | 1824 | 7729 | 14097696 | 14509 | 148024 |
| neighbors-in-out | 7729 | 1824 | 14097696 | 1860 | 17626 |
| neighbors-in-in | 7729 | 7729 | 59737441 | 8759 | 20886 |

The last five columns show only the first embedded attempt. A stopped attempt
can retain a partial path receipt, never a scalar answer.

| Label | Sweep | Plan | Typed | Attempts | Memory | Timeout | First | Peak-B | Events | Visits | Resumed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| neighbors-in-in | column | contact-compact | 4 | 4 | 0 | 0 | ok | 2796120 | 55602 | 4967 | 7729 |
| neighbors-in-in | column | contact-recover | 4 | 4 | 0 | 0 | ok | 2842092 | 55602 | 4967 | 7729 |
| neighbors-in-in | column | contact-retire | 4 | 4 | 0 | 0 | ok | 5668304 | 55602 | 4967 | — |
| neighbors-in-in | column | contact-sorted | 4 | 4 | 0 | 0 | ok | 3195024 | 55602 | 4967 | — |
| neighbors-in-in | column | contact-window | 4 | 4 | 0 | 0 | ok | 5269400 | 55602 | 4967 | 7729 |
| neighbors-in-in | row | contact-compact | 4 | 4 | 0 | 0 | ok | 2829692 | 55602 | 4962 | 642 |
| neighbors-in-in | row | contact-recover | 4 | 4 | 0 | 0 | ok | 2860608 | 55602 | 4962 | 642 |
| neighbors-in-in | row | contact-retire | 4 | 4 | 0 | 0 | ok | 5686820 | 55602 | 4962 | — |
| neighbors-in-in | row | contact-sorted | 4 | 4 | 0 | 0 | ok | 3213540 | 55602 | 4962 | — |
| neighbors-in-in | row | contact-window | 4 | 4 | 0 | 0 | ok | 5302972 | 55602 | 4962 | 642 |
| neighbors-in-out | column | contact-compact | 4 | 4 | 0 | 0 | ok | 1334768 | 11556 | 642 | 504 |
| neighbors-in-out | column | contact-recover | 4 | 4 | 0 | 0 | ok | 1349392 | 11556 | 642 | 504 |
| neighbors-in-out | column | contact-retire | 4 | 4 | 0 | 0 | ok | 3241168 | 11556 | 642 | — |
| neighbors-in-out | column | contact-sorted | 4 | 4 | 0 | 0 | ok | 1334768 | 11556 | 642 | — |
| neighbors-in-out | column | contact-window | 4 | 4 | 0 | 0 | ok | 3241168 | 11556 | 642 | 504 |
| neighbors-in-out | row | contact-compact | 4 | 4 | 0 | 0 | ok | 1334768 | 11556 | 642 | 504 |
| neighbors-in-out | row | contact-recover | 4 | 4 | 0 | 0 | ok | 1349392 | 11556 | 642 | 504 |
| neighbors-in-out | row | contact-retire | 4 | 4 | 0 | 0 | ok | 3241168 | 11556 | 642 | — |
| neighbors-in-out | row | contact-sorted | 4 | 4 | 0 | 0 | ok | 1334768 | 11556 | 642 | — |
| neighbors-in-out | row | contact-window | 4 | 4 | 0 | 0 | ok | 3241168 | 11556 | 642 | 504 |
| neighbors-out-in | column | contact-compact | 4 | 4 | 0 | 0 | ok | 1673780 | 66828 | 7179 | 7729 |
| neighbors-out-in | column | contact-recover | 4 | 4 | 0 | 0 | ok | 1710260 | 66828 | 7179 | 7729 |
| neighbors-out-in | column | contact-retire | 4 | 4 | 0 | 0 | ok | 4009868 | 66828 | 7179 | — |
| neighbors-out-in | column | contact-sorted | 4 | 4 | 0 | 0 | ok | 2103468 | 66828 | 7179 | — |
| neighbors-out-in | column | contact-window | 4 | 4 | 0 | 0 | ok | 3580180 | 66828 | 7179 | 7729 |
| neighbors-out-in | row | contact-compact | 4 | 4 | 0 | 0 | ok | 1673780 | 66828 | 7179 | 7729 |
| neighbors-out-in | row | contact-recover | 4 | 4 | 0 | 0 | ok | 1710260 | 66828 | 7179 | 7729 |
| neighbors-out-in | row | contact-retire | 4 | 4 | 0 | 0 | ok | 4009868 | 66828 | 7179 | — |
| neighbors-out-in | row | contact-sorted | 4 | 4 | 0 | 0 | ok | 2103468 | 66828 | 7179 | — |
| neighbors-out-in | row | contact-window | 4 | 4 | 0 | 0 | ok | 3580180 | 66828 | 7179 | 7729 |
| neighbors-out-out | column | contact-compact | 4 | 4 | 0 | 0 | ok | 737404 | 11556 | 855 | 642 |
| neighbors-out-out | column | contact-recover | 4 | 4 | 0 | 0 | ok | 744700 | 11556 | 855 | 642 |
| neighbors-out-out | column | contact-retire | 4 | 4 | 0 | 0 | ok | 1371516 | 11556 | 855 | — |
| neighbors-out-out | column | contact-sorted | 4 | 4 | 0 | 0 | ok | 787836 | 11556 | 855 | — |
| neighbors-out-out | column | contact-window | 4 | 4 | 0 | 0 | ok | 1321084 | 11556 | 855 | 642 |
| neighbors-out-out | row | contact-compact | 4 | 4 | 0 | 0 | ok | 708312 | 11556 | 866 | 1824 |
| neighbors-out-out | row | contact-recover | 4 | 4 | 0 | 0 | ok | 715608 | 11556 | 866 | 1824 |
| neighbors-out-out | row | contact-retire | 4 | 4 | 0 | 0 | ok | 1342424 | 11556 | 866 | — |
| neighbors-out-out | row | contact-sorted | 4 | 4 | 0 | 0 | ok | 758744 | 11556 | 866 | — |
| neighbors-out-out | row | contact-window | 4 | 4 | 0 | 0 | ok | 1291992 | 11556 | 866 | 1824 |
| subClassOf-in-in | column | contact-compact | 4 | 4 | 0 | 0 | ok | 29143780 | 2411736 | 78138 | 40730 |
| subClassOf-in-in | column | contact-recover | 4 | 4 | 0 | 0 | ok | 29958380 | 2411736 | 78138 | 40730 |
| subClassOf-in-in | column | contact-retire | 4 | 4 | 0 | 0 | ok | 69900724 | 2411736 | 78138 | — |
| subClassOf-in-in | column | contact-sorted | 4 | 4 | 0 | 0 | ok | 56867124 | 2411736 | 78138 | — |
| subClassOf-in-in | column | contact-window | 4 | 4 | 0 | 0 | ok | 42177380 | 2411736 | 78138 | 40730 |
| subClassOf-in-in | row | contact-compact | 4 | 4 | 0 | 0 | ok | 41772104 | 2411736 | 81634 | 40729 |
| subClassOf-in-in | row | contact-recover | 4 | 4 | 0 | 0 | ok | 42586704 | 2411736 | 81634 | 40729 |
| subClassOf-in-in | row | contact-retire | 4 | 4 | 0 | 0 | ok | 70467864 | 2411736 | 81634 | — |
| subClassOf-in-in | row | contact-sorted | 4 | 4 | 0 | 0 | ok | 57434264 | 2411736 | 81634 | — |
| subClassOf-in-in | row | contact-window | 4 | 4 | 0 | 0 | ok | 54805704 | 2411736 | 81634 | 40729 |
| subClassOf-in-out | column | contact-compact | 4 | 4 | 0 | 0 | ok | 38038960 | 2411736 | 53478 | 40729 |
| subClassOf-in-out | column | contact-recover | 4 | 4 | 0 | 0 | ok | 38038960 | 2411736 | 53478 | 40729 |
| subClassOf-in-out | column | contact-retire | 4 | 4 | 0 | 0 | ok | 90508260 | 2411736 | 53478 | — |
| subClassOf-in-out | column | contact-sorted | 4 | 4 | 0 | 0 | ok | 56833732 | 2411736 | 53478 | — |
| subClassOf-in-out | column | contact-window | 4 | 4 | 0 | 0 | ok | 71713488 | 2411736 | 53478 | 40729 |
| subClassOf-in-out | row | contact-compact | 4 | 4 | 0 | 0 | ok | 38038960 | 2411736 | 53478 | 40729 |
| subClassOf-in-out | row | contact-recover | 4 | 4 | 0 | 0 | ok | 38038960 | 2411736 | 53478 | 40729 |
| subClassOf-in-out | row | contact-retire | 4 | 4 | 0 | 0 | ok | 90508260 | 2411736 | 53478 | — |
| subClassOf-in-out | row | contact-sorted | 4 | 4 | 0 | 0 | ok | 56833732 | 2411736 | 53478 | — |
| subClassOf-in-out | row | contact-window | 4 | 4 | 0 | 0 | ok | 71713488 | 2411736 | 53478 | 40729 |
| subClassOf-out-in | column | contact-compact | 4 | 4 | 0 | 0 | ok | 76292976 | 7394258 | 294535 | 132877 |
| subClassOf-out-in | column | contact-recover | 4 | 4 | 0 | 0 | ok | 77107576 | 7394258 | 294535 | 132877 |
| subClassOf-out-in | column | contact-retire | 0 | 4 | 4 | 0 | memory_limit | 118338376 | 4519425 | 165934 | — |
| subClassOf-out-in | column | contact-sorted | 0 | 4 | 4 | 0 | memory_limit | 114023976 | 4665358 | 172027 | — |
| subClassOf-out-in | column | contact-window | 4 | 4 | 0 | 0 | ok | 109967504 | 7394258 | 294535 | 132877 |
| subClassOf-out-in | row | contact-compact | 4 | 4 | 0 | 0 | ok | 76292976 | 7394258 | 294535 | 132877 |
| subClassOf-out-in | row | contact-recover | 4 | 4 | 0 | 0 | ok | 77107576 | 7394258 | 294535 | 132877 |
| subClassOf-out-in | row | contact-retire | 0 | 4 | 4 | 0 | memory_limit | 118338376 | 4519425 | 165934 | — |
| subClassOf-out-in | row | contact-sorted | 0 | 4 | 4 | 0 | memory_limit | 114023976 | 4665358 | 172027 | — |
| subClassOf-out-in | row | contact-window | 4 | 4 | 0 | 0 | ok | 109967504 | 7394258 | 294535 | 132877 |
| subClassOf-out-out | column | contact-compact | 4 | 4 | 0 | 0 | ok | 99389556 | 7103362 | 165024 | 40729 |
| subClassOf-out-out | column | contact-recover | 4 | 4 | 0 | 0 | ok | 102047096 | 7103362 | 165024 | 40729 |
| subClassOf-out-out | column | contact-retire | 0 | 4 | 4 | 0 | memory_limit | 123000684 | 2152141 | 41621 | — |
| subClassOf-out-out | column | contact-sorted | 0 | 4 | 4 | 0 | memory_limit | 107743020 | 4681265 | 107968 | — |
| subClassOf-out-out | column | contact-window | 0 | 4 | 4 | 0 | memory_limit | 112627892 | 4681265 | 107968 | 23477 |
| subClassOf-out-out | row | contact-compact | 4 | 4 | 0 | 0 | ok | 99417144 | 7103362 | 165228 | 132877 |
| subClassOf-out-out | row | contact-recover | 4 | 4 | 0 | 0 | ok | 102074684 | 7103362 | 165228 | 132877 |
| subClassOf-out-out | row | contact-retire | 0 | 4 | 4 | 0 | memory_limit | 123045680 | 2144114 | 41660 | — |
| subClassOf-out-out | row | contact-sorted | 0 | 4 | 4 | 0 | memory_limit | 107788016 | 4665358 | 105411 | — |
| subClassOf-out-out | row | contact-window | 0 | 4 | 4 | 0 | memory_limit | 112577656 | 4732807 | 106889 | 78307 |

Diagnostic mode records proofs. Rate uses every scheduled request. Times
in milliseconds use only requests completed by all plans. With at most
16 matched requests per row, both tail percentiles equal the maximum.

| Mode | Sweep | Plan | Typed | Attempts | Common | Rate | p50 | p95 | p99 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ids | row | contact-retire | 12 | 16 | 12 | 1.23 | 15.097 | 1088.296 | 1088.296 |
| http | row | contact-retire | 12 | 16 | 12 | 1.30 | 16.273 | 895.114 | 895.114 |
| http | column | contact-retire | 12 | 16 | 12 | 1.40 | 24.605 | 874.659 | 874.659 |
| ids | column | contact-retire | 12 | 16 | 12 | 1.34 | 18.855 | 973.253 | 973.253 |
| ids | row | contact-sorted | 12 | 16 | 12 | 1.10 | 14.523 | 813.652 | 813.652 |
| http | row | contact-sorted | 12 | 16 | 12 | 0.80 | 20.327 | 1886.909 | 1886.909 |
| http | column | contact-sorted | 12 | 16 | 12 | 1.09 | 16.488 | 865.166 | 865.166 |
| ids | column | contact-sorted | 12 | 16 | 12 | 0.80 | 37.364 | 2077.317 | 2077.317 |
| ids | row | contact-window | 14 | 16 | 12 | 0.77 | 23.273 | 830.027 | 830.027 |
| http | row | contact-window | 14 | 16 | 12 | 1.10 | 20.219 | 869.925 | 869.925 |
| http | column | contact-window | 14 | 16 | 12 | 1.09 | 24.533 | 873.927 | 873.927 |
| ids | column | contact-window | 14 | 16 | 12 | 1.20 | 14.007 | 856.431 | 856.431 |
| ids | row | contact-compact | 16 | 16 | 12 | 1.16 | 18.511 | 892.765 | 892.765 |
| http | row | contact-compact | 16 | 16 | 12 | 1.29 | 23.947 | 765.673 | 765.673 |
| http | column | contact-compact | 16 | 16 | 12 | 1.25 | 15.616 | 805.522 | 805.522 |
| ids | column | contact-compact | 16 | 16 | 12 | 1.29 | 14.268 | 661.590 | 661.590 |
| ids | row | contact-recover | 16 | 16 | 12 | 1.47 | 12.286 | 663.950 | 663.950 |
| http | row | contact-recover | 16 | 16 | 12 | 1.41 | 18.379 | 742.383 | 742.383 |
| http | column | contact-recover | 16 | 16 | 12 | 1.35 | 13.852 | 644.954 | 644.954 |
| ids | column | contact-recover | 16 | 16 | 12 | 1.52 | 15.149 | 716.787 | 716.787 |

## Compressed generated stores

The separate validation batch completed 256 of 256 requests.
Those requests are excluded from every timing and completion comparison below.
All 1,280 attempts used adaptive blocks and POS sharing enabled.
The panel rotates the starting plan. The two calls share a worker. Dashes in
the work table indicate that the plan did not finish on that cell.

| retire | switch | rent | paid | replay | full | restore | recover | Matched |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ok | ok | ok | ok | ok | ok | ok | ok | 128 |
| timeout | ok | ok | ok | ok | ok | ok | ok | 24 |
| timeout | ok | ok | timeout | timeout | ok | ok | ok | 4 |
| timeout | ok | timeout | ok | ok | ok | ok | ok | 4 |

### Paid events and explicit visits

OPT is the arbitrary-meeting offline event price. Successful plans share
the observed event count. The final four columns describe Restore at the
conversion boundary. Retired counts proposals retained from closed columns.

| Shape | Frame | Sweep | OPT | Events | Ratio | Retire | Switch | Rent | Paid | Replay | Full | Restore | Recover | Proposed | Promoted | Owned | Retired |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| order-decoy-192 | control | row | 1408 | 2426 | 1.7230 | 36864 | 637 | 13560 | 637 | 2157 | 637 | 2157 | 2157 | 192 | 2 | 192 | 0 |
| order-decoy-192 | control | column | 1408 | 2426 | 1.7230 | 36864 | 574 | 2103 | 574 | 2102 | 574 | 2102 | 2102 | 192 | 2 | 192 | 0 |
| order-cached-192 | control | row | 1086 | 1786 | 1.6446 | 36863 | 447 | 1524 | 12670 | 13427 | 447 | 1523 | 1523 | 64 | 1 | 65 | 0 |
| order-cached-192 | control | column | 1086 | 1786 | 1.6446 | 36863 | 446 | 1974 | 446 | 1974 | 447 | 1974 | 1974 | 191 | 1 | 192 | 0 |
| order-threshold-192 | control | row | 1504 | 2618 | 1.7407 | 24640 | 383 | 2161 | 383 | 2161 | 383 | 2161 | 2161 | 128 | 2 | 128 | 0 |
| order-threshold-192 | control | column | 1504 | 2618 | 1.7407 | 24640 | 383 | 2293 | 383 | 2293 | 383 | 2293 | 2293 | 192 | 2 | 192 | 0 |
| order-evict-192 | control | row | 1349 | 2304 | 1.7079 | 36674 | 946 | 2465 | 946 | 2465 | 946 | 2465 | 2465 | 192 | 1 | 191 | 1 |
| order-evict-192 | control | column | 1349 | 2304 | 1.7079 | 36674 | 946 | 2276 | 946 | 2276 | 946 | 2276 | 2276 | 191 | 2 | 192 | 0 |
| order-decoy-1536 | control | row | 11264 | 19450 | 1.7267 | 2359296 | 5117 | 796664 | 5117 | 17389 | 5117 | 17389 | 17389 | 1536 | 2 | 1536 | 0 |
| order-decoy-1536 | control | column | 11264 | 19450 | 1.7267 | 2359296 | 4606 | 16887 | 4606 | 16886 | 4606 | 16886 | 16886 | 1536 | 2 | 1536 | 0 |
| order-cached-1536 | control | row | 8702 | 14330 | 1.6467 | 2359295 | 3583 | 12276 | 789502 | 795635 | 3583 | 12275 | 12275 | 512 | 1 | 513 | 0 |
| order-cached-1536 | control | column | 8702 | 14330 | 1.6467 | 2359295 | 3582 | 15862 | 3582 | 15862 | 3583 | 15862 | 15862 | 1535 | 1 | 1536 | 0 |
| order-threshold-1536 | control | row | 12032 | 20986 | 1.7442 | 1573376 | 3071 | 17393 | 3071 | 17393 | 3071 | 17393 | 17393 | 1024 | 2 | 1024 | 0 |
| order-threshold-1536 | control | column | 12032 | 20986 | 1.7442 | 1573376 | 3071 | 18421 | 3071 | 18421 | 3071 | 18421 | 18421 | 1536 | 2 | 1536 | 0 |
| order-evict-1536 | control | row | 10757 | 18432 | 1.7135 | 2357762 | 7666 | 19937 | 7666 | 19937 | 7666 | 19937 | 19937 | 1536 | 1 | 1535 | 1 |
| order-evict-1536 | control | column | 10757 | 18432 | 1.7135 | 2357762 | 7666 | 18404 | 7666 | 18404 | 7666 | 18404 | 18404 | 1535 | 2 | 1536 | 0 |
| order-decoy-32766 | control | row | 240284 | 415030 | 1.7272 | — | 109217 | — | 109217 | 371329 | 109217 | 371329 | 371329 | 32766 | 2 | 32766 | 0 |
| order-decoy-32766 | control | column | 240284 | 415030 | 1.7272 | — | 98296 | 360417 | 98296 | 360416 | 98296 | 360416 | 360416 | 32766 | 2 | 32766 | 0 |
| order-cached-32766 | control | row | 185672 | 305810 | 1.6470 | — | 76453 | 262116 | — | — | 76453 | 262115 | 262115 | 10922 | 1 | 10923 | 0 |
| order-cached-32766 | control | column | 185672 | 305810 | 1.6470 | — | 76452 | 338572 | 76452 | 338572 | 76453 | 338572 | 338572 | 32765 | 1 | 32766 | 0 |
| order-threshold-32766 | control | row | 256667 | 447796 | 1.7447 | — | 65531 | 371333 | 65531 | 371333 | 65531 | 371333 | 371333 | 21844 | 2 | 21844 | 0 |
| order-threshold-32766 | control | column | 256667 | 447796 | 1.7447 | — | 65531 | 393181 | 65531 | 393181 | 65531 | 393181 | 393181 | 32766 | 2 | 32766 | 0 |
| order-evict-32766 | control | row | 229367 | 393192 | 1.7142 | — | 163816 | 425927 | 163816 | 425927 | 163816 | 425927 | 425927 | 32766 | 1 | 32765 | 1 |
| order-evict-32766 | control | column | 229367 | 393192 | 1.7142 | — | 163816 | 393164 | 163816 | 393164 | 163816 | 393164 | 393164 | 32765 | 2 | 32766 | 0 |
| one-cell | control | row | 505 | 758 | 1.5010 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 0 | 0 | 0 | 0 |
| one-cell | control | column | 505 | 758 | 1.5010 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 0 | 0 | 0 | 0 |
| billion-cell | control | row | 131069 | 196604 | 1.5000 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 0 | 0 | 0 | 0 |
| billion-cell | control | column | 131069 | 196604 | 1.5000 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 0 | 0 | 0 | 0 |
| billion-cell | project-carry | row | 131069 | 196604 | 1.5000 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 0 | 0 | 0 | 0 |
| billion-cell | project-carry | column | 131069 | 196604 | 1.5000 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 0 | 0 | 0 | 0 |
| credit | control | row | 766 | 1270 | 1.6580 | 15878 | 498 | 1370 | 498 | 1370 | 498 | 1370 | 1370 | 126 | 1 | 126 | 0 |
| credit | control | column | 766 | 1270 | 1.6580 | 15878 | 498 | 1370 | 498 | 1370 | 498 | 1370 | 1370 | 125 | 1 | 126 | 0 |
| anchor | control | row | 767 | 1276 | 1.6636 | 16130 | 439 | 1323 | 439 | 1323 | 439 | 1323 | 1323 | 127 | 1 | 127 | 0 |
| anchor | control | column | 767 | 1276 | 1.6636 | 16130 | 439 | 1323 | 439 | 1323 | 439 | 1323 | 1323 | 127 | 1 | 127 | 0 |
| blocks | control | row | 1476 | 2744 | 1.8591 | 80 | 80 | 80 | 80 | 80 | 80 | 80 | 80 | 0 | 0 | 0 | 0 |
| blocks | control | column | 1476 | 2544 | 1.7236 | 74 | 74 | 74 | 74 | 74 | 74 | 74 | 74 | 0 | 0 | 0 | 0 |
| trap | control | row | 205 | 410 | 2.0000 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 0 | 0 | 0 | 0 |
| trap | control | column | 205 | 410 | 2.0000 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 0 | 0 | 0 | 0 |
| split33 | control | row | 4864 | 9362 | 1.9248 | 16384 | 4505 | 5856 | 4505 | 5856 | 4505 | 5856 | 5856 | 128 | 33 | 128 | 0 |
| split33 | control | column | 4864 | 9362 | 1.9248 | 16384 | 4505 | 5777 | 4505 | 5777 | 4505 | 5777 | 5777 | 128 | 1 | 128 | 0 |

### Timing and failures

Common counts calls completed by all eight plans. Percentiles use those calls
and are in ms. Rate includes unsuccessful calls in total wall time.

| Mode | Call | Plan | Total | Typed | Failed | Rate | Common | p50 | p95 | p99 | Scheduler-p50 | Scheduler-p95 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ids | 1 | contact-retire | 40 | 32 | 8 | 1.73 | 32 | 9.615 | 310.779 | 340.291 | 4.408 | 308.761 |
| ids | 1 | contact-switch | 40 | 40 | 0 | 32.71 | 32 | 4.365 | 36.856 | 36.966 | 0.500 | 25.475 |
| ids | 1 | contact-rent | 40 | 39 | 1 | 11.27 | 32 | 4.304 | 32.038 | 188.364 | 0.658 | 20.616 |
| ids | 1 | contact-paid | 40 | 39 | 1 | 11.90 | 32 | 5.209 | 37.416 | 182.792 | 0.543 | 26.449 |
| ids | 1 | contact-replay | 40 | 39 | 1 | 11.00 | 32 | 5.520 | 31.233 | 189.438 | 0.725 | 19.838 |
| ids | 1 | contact-full | 40 | 40 | 0 | 33.28 | 32 | 4.391 | 37.134 | 38.103 | 0.479 | 25.875 |
| ids | 1 | contact-restore | 40 | 40 | 0 | 26.16 | 32 | 4.462 | 30.732 | 31.848 | 0.677 | 19.382 |
| ids | 1 | contact-recover | 40 | 40 | 0 | 29.81 | 32 | 5.719 | 31.614 | 33.762 | 0.616 | 20.123 |
| ids | 2 | contact-retire | 40 | 32 | 8 | 1.73 | 32 | 6.427 | 324.164 | 325.905 | 4.474 | 321.595 |
| ids | 2 | contact-switch | 40 | 40 | 0 | 34.74 | 32 | 4.086 | 34.588 | 35.622 | 0.472 | 24.774 |
| ids | 2 | contact-rent | 40 | 39 | 1 | 11.14 | 32 | 5.023 | 30.528 | 182.362 | 0.599 | 20.175 |
| ids | 2 | contact-paid | 40 | 39 | 1 | 12.20 | 32 | 4.220 | 34.670 | 183.359 | 0.486 | 24.931 |
| ids | 2 | contact-replay | 40 | 39 | 1 | 11.15 | 32 | 5.479 | 27.991 | 187.993 | 0.718 | 18.397 |
| ids | 2 | contact-full | 40 | 40 | 0 | 35.06 | 32 | 3.911 | 34.408 | 35.167 | 0.476 | 24.691 |
| ids | 2 | contact-restore | 40 | 40 | 0 | 27.35 | 32 | 5.703 | 28.826 | 29.237 | 0.674 | 19.036 |
| ids | 2 | contact-recover | 40 | 40 | 0 | 30.43 | 32 | 5.127 | 29.227 | 31.475 | 0.599 | 19.503 |
| http | 1 | contact-retire | 40 | 32 | 8 | 1.73 | 32 | 6.944 | 322.393 | 350.107 | 4.458 | 319.572 |
| http | 1 | contact-switch | 40 | 40 | 0 | 34.49 | 32 | 4.879 | 35.736 | 35.791 | 0.501 | 24.142 |
| http | 1 | contact-rent | 40 | 39 | 1 | 11.18 | 32 | 5.920 | 36.486 | 187.043 | 0.685 | 23.906 |
| http | 1 | contact-paid | 40 | 39 | 1 | 12.09 | 32 | 4.356 | 35.004 | 182.543 | 0.519 | 23.482 |
| http | 1 | contact-replay | 40 | 39 | 1 | 10.95 | 32 | 5.224 | 31.765 | 182.915 | 0.709 | 19.927 |
| http | 1 | contact-full | 40 | 40 | 0 | 33.91 | 32 | 4.763 | 34.842 | 35.068 | 0.461 | 23.407 |
| http | 1 | contact-restore | 40 | 40 | 0 | 26.68 | 32 | 5.701 | 29.776 | 31.664 | 0.684 | 18.237 |
| http | 1 | contact-recover | 40 | 40 | 0 | 30.32 | 32 | 4.394 | 30.376 | 31.886 | 0.616 | 18.708 |
| http | 2 | contact-retire | 40 | 32 | 8 | 1.73 | 32 | 6.157 | 329.850 | 358.829 | 4.426 | 326.817 |
| http | 2 | contact-switch | 40 | 40 | 0 | 35.96 | 32 | 4.629 | 33.163 | 33.260 | 0.467 | 23.115 |
| http | 2 | contact-rent | 40 | 39 | 1 | 11.24 | 32 | 5.649 | 30.926 | 188.232 | 0.601 | 19.366 |
| http | 2 | contact-paid | 40 | 39 | 1 | 11.91 | 32 | 4.630 | 32.821 | 182.379 | 0.494 | 22.719 |
| http | 2 | contact-replay | 40 | 39 | 1 | 10.97 | 32 | 6.012 | 27.991 | 191.042 | 0.675 | 17.993 |
| http | 2 | contact-full | 40 | 40 | 0 | 35.57 | 32 | 4.562 | 32.422 | 36.753 | 0.431 | 22.404 |
| http | 2 | contact-restore | 40 | 40 | 0 | 27.08 | 32 | 5.693 | 28.062 | 28.548 | 0.652 | 17.753 |
| http | 2 | contact-recover | 40 | 40 | 0 | 31.25 | 32 | 5.597 | 27.969 | 29.254 | 0.620 | 18.099 |

Time ratios divide contact-restore by each listed control using matched complete
calls. Slower counts ratios above one. Recovered and lost compare completion.

| Mode | Control | Recovered | Lost | Matched | Slower | Median | Worst |
| --- | --- | --- | --- | --- | --- | --- | --- |
| ids | contact-retire | 16 | 0 | 64 | 18 | 0.615 | 1.960 |
| ids | contact-switch | 0 | 0 | 80 | 58 | 1.176 | 5.631 |
| ids | contact-rent | 2 | 0 | 78 | 44 | 1.019 | 6.175 |
| ids | contact-paid | 2 | 0 | 78 | 52 | 1.103 | 4.576 |
| ids | contact-replay | 2 | 0 | 78 | 41 | 1.012 | 4.065 |
| ids | contact-full | 0 | 0 | 80 | 52 | 1.142 | 5.500 |
| ids | contact-recover | 0 | 0 | 80 | 60 | 1.078 | 1.835 |
| http | contact-retire | 16 | 0 | 64 | 12 | 0.821 | 2.594 |
| http | contact-switch | 0 | 0 | 80 | 57 | 1.160 | 6.231 |
| http | contact-rent | 2 | 0 | 78 | 43 | 1.007 | 1.411 |
| http | contact-paid | 2 | 0 | 78 | 46 | 1.129 | 13.034 |
| http | contact-replay | 2 | 0 | 78 | 32 | 0.991 | 9.465 |
| http | contact-full | 0 | 0 | 80 | 54 | 1.177 | 1.754 |
| http | contact-recover | 0 | 0 | 80 | 65 | 1.075 | 5.119 |

Time ratios divide contact-full by each listed control using matched complete
calls. Slower counts ratios above one. Recovered and lost compare completion.

| Mode | Control | Recovered | Lost | Matched | Slower | Median | Worst |
| --- | --- | --- | --- | --- | --- | --- | --- |
| ids | contact-retire | 16 | 0 | 64 | 25 | 0.697 | 2.687 |
| ids | contact-switch | 0 | 0 | 80 | 44 | 1.007 | 6.399 |
| ids | contact-rent | 2 | 0 | 78 | 24 | 0.905 | 6.956 |
| ids | contact-paid | 2 | 0 | 78 | 39 | 0.999 | 4.215 |
| ids | contact-replay | 2 | 0 | 78 | 27 | 0.846 | 4.336 |
| ids | contact-restore | 0 | 0 | 80 | 28 | 0.875 | 2.910 |
| ids | contact-recover | 0 | 0 | 80 | 27 | 0.926 | 2.638 |
| http | contact-retire | 16 | 0 | 64 | 24 | 0.798 | 1.692 |
| http | contact-switch | 0 | 0 | 80 | 40 | 1.000 | 6.182 |
| http | contact-rent | 2 | 0 | 78 | 26 | 0.869 | 3.150 |
| http | contact-paid | 2 | 0 | 78 | 35 | 0.994 | 8.277 |
| http | contact-replay | 2 | 0 | 78 | 27 | 0.910 | 6.174 |
| http | contact-restore | 0 | 0 | 80 | 26 | 0.849 | 3.706 |
| http | contact-recover | 0 | 0 | 80 | 32 | 0.932 | 6.612 |

Time ratios divide contact-recover by each listed control using matched complete
calls. Slower counts ratios above one. Recovered and lost compare completion.

| Mode | Control | Recovered | Lost | Matched | Slower | Median | Worst |
| --- | --- | --- | --- | --- | --- | --- | --- |
| ids | contact-retire | 16 | 0 | 64 | 15 | 0.773 | 2.416 |
| ids | contact-switch | 0 | 0 | 80 | 50 | 1.102 | 3.166 |
| ids | contact-rent | 2 | 0 | 78 | 26 | 0.963 | 9.338 |
| ids | contact-paid | 2 | 0 | 78 | 45 | 1.053 | 4.615 |
| ids | contact-replay | 2 | 0 | 78 | 24 | 0.928 | 6.947 |
| ids | contact-full | 0 | 0 | 80 | 53 | 1.080 | 8.319 |
| ids | contact-restore | 0 | 0 | 80 | 20 | 0.927 | 3.470 |
| http | contact-retire | 16 | 0 | 64 | 15 | 0.689 | 1.758 |
| http | contact-switch | 0 | 0 | 80 | 50 | 1.037 | 3.324 |
| http | contact-rent | 2 | 0 | 78 | 26 | 0.958 | 2.574 |
| http | contact-paid | 2 | 0 | 78 | 43 | 1.026 | 14.223 |
| http | contact-replay | 2 | 0 | 78 | 20 | 0.933 | 6.414 |
| http | contact-full | 0 | 0 | 80 | 48 | 1.074 | 3.732 |
| http | contact-restore | 0 | 0 | 80 | 15 | 0.930 | 3.707 |

Failures include the full shape, sweep, mode and repeat in the raw ledger.

| Shape | Frame | Sweep | Plan | Surface | Status | Attempts |
| --- | --- | --- | --- | --- | --- | --- |
| order-cached-32766 | control | column | contact-retire | http | timeout | 2 |
| order-cached-32766 | control | column | contact-retire | ids | timeout | 2 |
| order-cached-32766 | control | row | contact-paid | http | timeout | 2 |
| order-cached-32766 | control | row | contact-paid | ids | timeout | 2 |
| order-cached-32766 | control | row | contact-replay | http | timeout | 2 |
| order-cached-32766 | control | row | contact-replay | ids | timeout | 2 |
| order-cached-32766 | control | row | contact-retire | http | timeout | 2 |
| order-cached-32766 | control | row | contact-retire | ids | timeout | 2 |
| order-decoy-32766 | control | column | contact-retire | http | timeout | 2 |
| order-decoy-32766 | control | column | contact-retire | ids | timeout | 2 |
| order-decoy-32766 | control | row | contact-rent | http | timeout | 2 |
| order-decoy-32766 | control | row | contact-rent | ids | timeout | 2 |
| order-decoy-32766 | control | row | contact-retire | http | timeout | 2 |
| order-decoy-32766 | control | row | contact-retire | ids | timeout | 2 |
| order-evict-32766 | control | column | contact-retire | http | timeout | 2 |
| order-evict-32766 | control | column | contact-retire | ids | timeout | 2 |
| order-evict-32766 | control | row | contact-retire | http | timeout | 2 |
| order-evict-32766 | control | row | contact-retire | ids | timeout | 2 |
| order-threshold-32766 | control | column | contact-retire | http | timeout | 2 |
| order-threshold-32766 | control | column | contact-retire | ids | timeout | 2 |
| order-threshold-32766 | control | row | contact-retire | http | timeout | 2 |
| order-threshold-32766 | control | row | contact-retire | ids | timeout | 2 |
