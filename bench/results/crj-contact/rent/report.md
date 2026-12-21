# Delayed rank-index construction

Measured worker `038d5c59df40317ec46ff2033f2771e80a9a4e75`. Both panels used the same binaries.
All attempted calls appear in the receipts, including retries and warmups.

| Archive | SHA-256 |
| --- | --- |
| retry.json.gz | 16565f7a0b9f63d704324289989f8b0a0de24f1a9cabc08b25b24f670169d531 |
| degrees.json.gz | 90e5365e770e63d83336a7a775aa120a9005c6359dd2cd6207a2143ef935ee40 |
| ledger.json.gz | d3947bbb8a881b1d5885dcc9ffd528cf538e8139ac717a25002d15197ca0ac3b |
| times.json.gz | 19fcc1098da139f3a1309e97bd7d1b3f4c698fba33a14e767d50680ea9fd5197 |
| grid.json.gz | 4a4208daaf2f6ac01796915c0c9a44db3ff38df6665e3db87cb0731bf396472a |

## Compact YAGO

Typed agreements 2,912 of 2,944 diagnostics.
Warm protocol agreements 15,552 of 15,552 calls.
The diagnostic denominator includes unsupported labels and two calls per label.

| Mode | Plan | Sweep | Attempts | Typed | Memory | Timeout | Memory-labels | Timeout-labels |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ids | contact-retire | row | 184 | 182 | 2 | 0 | zone-01-star | — |
| http | contact-retire | row | 184 | 182 | 2 | 0 | zone-01-star | — |
| http | contact-retire | column | 184 | 182 | 2 | 0 | zone-01-star | — |
| ids | contact-retire | column | 184 | 182 | 2 | 0 | zone-01-star | — |
| ids | contact-switch | row | 184 | 182 | 2 | 0 | zone-01-star | — |
| http | contact-switch | row | 184 | 182 | 2 | 0 | zone-01-star | — |
| http | contact-switch | column | 184 | 182 | 2 | 0 | zone-01-star | — |
| ids | contact-switch | column | 184 | 182 | 2 | 0 | zone-01-star | — |
| ids | contact-forecast | row | 184 | 182 | 2 | 0 | zone-01-star | — |
| http | contact-forecast | row | 184 | 182 | 2 | 0 | zone-01-star | — |
| http | contact-forecast | column | 184 | 182 | 2 | 0 | zone-01-star | — |
| ids | contact-forecast | column | 184 | 182 | 2 | 0 | zone-01-star | — |
| ids | contact-rent | row | 184 | 182 | 2 | 0 | zone-01-star | — |
| http | contact-rent | row | 184 | 182 | 2 | 0 | zone-01-star | — |
| http | contact-rent | column | 184 | 182 | 2 | 0 | zone-01-star | — |
| ids | contact-rent | column | 184 | 182 | 2 | 0 | zone-01-star | — |

### First embedded diagnostic per eligible label

Counts are field observations on the first ID request, separated by requested sweep.

| Sweep | Plan | Choice | Labels |
| --- | --- | --- | --- |
| column | contact-forecast | forecast | 38 |
| column | contact-forecast | small | 43 |
| column | contact-rent | retained | 81 |
| row | contact-forecast | forecast | 38 |
| row | contact-forecast | small | 43 |
| row | contact-rent | retained | 81 |

Scheduler time sums nanoseconds. Promotions and charged peak bytes are per-query maxima.
Missing rank counters contribute zero.

| Panel | Sweep | Plan | Labels | Cells | Scanned | Events | Edges | Scheduler | Checks | Alternations | Promotions | Peak-B |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| original | row | contact-retire | 72 | 4359960 | 35373 | 377378 | 218659 | 40629847 | 0 | 0 | 0 | 2810932 |
| original | column | contact-retire | 72 | 4359960 | 35393 | 377378 | 218684 | 43705823 | 0 | 0 | 0 | 2810932 |
| original | row | contact-switch | 72 | 4359960 | 11862 | 377378 | 218659 | 53418430 | 19703 | 0 | 2 | 4128628 |
| original | column | contact-switch | 72 | 4359960 | 11864 | 377378 | 218684 | 57169192 | 19706 | 0 | 2 | 4128628 |
| original | row | contact-forecast | 72 | 4359960 | 24459 | 377378 | 218659 | 62848763 | 14250 | 0 | 2 | 4128628 |
| original | column | contact-forecast | 72 | 4359960 | 24461 | 377378 | 218684 | 54953769 | 14253 | 0 | 2 | 4128628 |
| original | row | contact-rent | 72 | 4359960 | 35373 | 377378 | 218659 | 48122152 | 0 | 0 | 0 | 2810932 |
| original | column | contact-rent | 72 | 4359960 | 35393 | 377378 | 218684 | 46064003 | 0 | 0 | 0 | 2810932 |
| extra | row | contact-retire | 9 | 1061327 | 3010 | 76308 | 46531 | 7540557 | 0 | 0 | 0 | 1391388 |
| extra | column | contact-retire | 9 | 1061327 | 3010 | 76308 | 46531 | 9126602 | 0 | 0 | 0 | 1391388 |
| extra | row | contact-switch | 9 | 1061327 | 2836 | 76308 | 46531 | 10374500 | 10425 | 0 | 2 | 1413020 |
| extra | column | contact-switch | 9 | 1061327 | 2836 | 76308 | 46531 | 13818714 | 10424 | 0 | 2 | 1413020 |
| extra | row | contact-forecast | 9 | 1061327 | 2836 | 76308 | 46531 | 10886667 | 10425 | 0 | 2 | 1413020 |
| extra | column | contact-forecast | 9 | 1061327 | 2836 | 76308 | 46531 | 11778735 | 10424 | 0 | 2 | 1413020 |
| extra | row | contact-rent | 9 | 1061327 | 3010 | 76308 | 46531 | 9447366 | 0 | 0 | 0 | 1391388 |
| extra | column | contact-rent | 9 | 1061327 | 3010 | 76308 | 46531 | 9622136 | 0 | 0 | 0 | 1391388 |

### Mirrored warm requests

Request clocks in ms exclude warmups. Common requires all plans to finish without
restart for the whole label and sweep on that surface. Rate counts successes
per timed wall second, including failed requests.

| Panel | Mode | Sweep | Plan | Attempts | Typed | Common | Rate | p50 | p95 | p99 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| original | ids | row | contact-retire | 576 | 576 | 576 | 547.7 | 0.555 | 4.972 | 24.552 |
| original | ids | row | contact-switch | 576 | 576 | 576 | 564.3 | 0.615 | 5.251 | 28.198 |
| original | ids | row | contact-forecast | 576 | 576 | 576 | 444.5 | 0.569 | 6.155 | 31.297 |
| original | ids | row | contact-rent | 576 | 576 | 576 | 615.3 | 0.570 | 5.004 | 25.363 |
| original | ids | column | contact-forecast | 576 | 576 | 576 | 609.8 | 0.525 | 4.749 | 25.889 |
| original | ids | column | contact-rent | 576 | 576 | 576 | 666.0 | 0.522 | 4.624 | 23.284 |
| original | ids | column | contact-retire | 576 | 576 | 576 | 636.7 | 0.520 | 4.808 | 21.643 |
| original | ids | column | contact-switch | 576 | 576 | 576 | 615.9 | 0.607 | 4.722 | 25.810 |
| original | http | column | contact-switch | 576 | 576 | 576 | 571.4 | 0.931 | 5.042 | 27.669 |
| original | http | column | contact-forecast | 576 | 576 | 576 | 549.7 | 0.834 | 5.421 | 27.950 |
| original | http | column | contact-rent | 576 | 576 | 576 | 568.1 | 0.935 | 4.776 | 22.452 |
| original | http | column | contact-retire | 576 | 576 | 576 | 662.0 | 0.789 | 4.274 | 22.341 |
| original | http | row | contact-rent | 576 | 576 | 576 | 625.9 | 0.807 | 4.781 | 25.434 |
| original | http | row | contact-retire | 576 | 576 | 576 | 563.9 | 0.917 | 4.811 | 25.493 |
| original | http | row | contact-switch | 576 | 576 | 576 | 558.2 | 0.926 | 5.176 | 28.276 |
| original | http | row | contact-forecast | 576 | 576 | 576 | 589.6 | 0.817 | 5.143 | 27.860 |
| extra | ids | row | contact-retire | 72 | 72 | 72 | 340.2 | 1.295 | 8.912 | 10.891 |
| extra | ids | row | contact-switch | 72 | 72 | 72 | 380.0 | 1.879 | 7.061 | 11.667 |
| extra | ids | row | contact-forecast | 72 | 72 | 72 | 214.4 | 2.154 | 12.233 | 15.855 |
| extra | ids | row | contact-rent | 72 | 72 | 72 | 389.9 | 1.677 | 6.372 | 10.744 |
| extra | ids | column | contact-forecast | 72 | 72 | 72 | 383.1 | 1.687 | 8.910 | 10.785 |
| extra | ids | column | contact-rent | 72 | 72 | 72 | 411.8 | 1.444 | 8.840 | 9.942 |
| extra | ids | column | contact-retire | 72 | 72 | 72 | 294.3 | 1.713 | 12.886 | 15.724 |
| extra | ids | column | contact-switch | 72 | 72 | 72 | 356.9 | 1.364 | 10.117 | 12.746 |
| extra | http | column | contact-switch | 72 | 72 | 72 | 350.0 | 1.727 | 6.954 | 13.143 |
| extra | http | column | contact-forecast | 72 | 72 | 72 | 381.2 | 1.771 | 7.018 | 7.209 |
| extra | http | column | contact-rent | 72 | 72 | 72 | 365.8 | 1.687 | 6.334 | 11.540 |
| extra | http | column | contact-retire | 72 | 72 | 72 | 436.7 | 1.546 | 5.933 | 6.841 |
| extra | http | row | contact-rent | 72 | 72 | 72 | 423.9 | 1.565 | 5.975 | 6.167 |
| extra | http | row | contact-retire | 72 | 72 | 72 | 376.3 | 1.695 | 6.202 | 7.548 |
| extra | http | row | contact-switch | 72 | 72 | 72 | 360.7 | 1.826 | 7.008 | 8.089 |
| extra | http | row | contact-forecast | 72 | 72 | 72 | 359.7 | 1.787 | 7.147 | 10.034 |

Left median divided by right median across four requests per label-block.
Values above one favor the right. Each block column is a geometric mean.
Worst gives the minimum ratio. Losses count slower right-hand label-blocks.

| Panel | Mode | Sweep | Left | Right | Block0 | Block1 | Losses | Total | Worst | Label/block |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| original | ids | row | contact-retire | contact-switch | 0.982 | 1.028 | 71 | 144 | 0.521 | sibling-31/0 |
| original | ids | row | contact-retire | contact-forecast | 0.879 | 1.048 | 93 | 144 | 0.241 | members-06/0 |
| original | ids | row | contact-retire | contact-rent | 1.289 | 0.747 | 72 | 144 | 0.466 | sibling-24/1 |
| original | ids | row | contact-switch | contact-forecast | 0.895 | 1.020 | 75 | 144 | 0.352 | members-06/0 |
| original | ids | row | contact-switch | contact-rent | 1.313 | 0.727 | 72 | 144 | 0.416 | sibling-24/1 |
| original | ids | row | contact-forecast | contact-rent | 1.467 | 0.713 | 74 | 144 | 0.484 | class-01-grand/1 |
| original | ids | column | contact-retire | contact-switch | 0.882 | 0.950 | 115 | 144 | 0.619 | members-05/1 |
| original | ids | column | contact-retire | contact-forecast | 0.957 | 1.051 | 74 | 144 | 0.660 | zone-03/1 |
| original | ids | column | contact-retire | contact-rent | 0.997 | 1.025 | 60 | 144 | 0.844 | sibling-16/0 |
| original | ids | column | contact-switch | contact-forecast | 1.085 | 1.106 | 51 | 144 | 0.531 | sibling-27/1 |
| original | ids | column | contact-switch | contact-rent | 1.130 | 1.079 | 34 | 144 | 0.545 | class-01-grand/1 |
| original | ids | column | contact-forecast | contact-rent | 1.041 | 0.976 | 65 | 144 | 0.567 | sibling-02/1 |
| original | http | column | contact-retire | contact-switch | 0.853 | 0.936 | 120 | 144 | 0.633 | sibling-23/0 |
| original | http | column | contact-retire | contact-forecast | 0.949 | 0.975 | 80 | 144 | 0.662 | class-05-parent/0 |
| original | http | column | contact-retire | contact-rent | 0.975 | 0.800 | 120 | 144 | 0.590 | class-07-grand/1 |
| original | http | column | contact-switch | contact-forecast | 1.113 | 1.042 | 47 | 144 | 0.726 | members-06/1 |
| original | http | column | contact-switch | contact-rent | 1.144 | 0.855 | 70 | 144 | 0.571 | class-07-grand/1 |
| original | http | column | contact-forecast | contact-rent | 1.027 | 0.821 | 92 | 144 | 0.553 | sibling-16/1 |
| original | http | row | contact-retire | contact-switch | 1.073 | 0.879 | 103 | 144 | 0.703 | sibling-26/1 |
| original | http | row | contact-retire | contact-forecast | 1.164 | 0.948 | 69 | 144 | 0.767 | class-01-parent/1 |
| original | http | row | contact-retire | contact-rent | 1.196 | 0.942 | 71 | 144 | 0.808 | sibling-10/1 |
| original | http | row | contact-switch | contact-forecast | 1.085 | 1.079 | 30 | 144 | 0.756 | members-01/0 |
| original | http | row | contact-switch | contact-rent | 1.115 | 1.072 | 33 | 144 | 0.871 | sibling-10/1 |
| original | http | row | contact-forecast | contact-rent | 1.028 | 0.994 | 68 | 144 | 0.811 | sibling-10/1 |
| extra | ids | row | contact-retire | contact-switch | 0.880 | 0.867 | 16 | 18 | 0.664 | members-01-bag/1 |
| extra | ids | row | contact-retire | contact-forecast | 0.678 | 0.681 | 16 | 18 | 0.462 | class-01-parent-inverse/1 |
| extra | ids | row | contact-retire | contact-rent | 1.050 | 0.729 | 14 | 18 | 0.531 | class-01-parent-inverse/1 |
| extra | ids | row | contact-switch | contact-forecast | 0.771 | 0.785 | 17 | 18 | 0.525 | class-01-parent-bag/1 |
| extra | ids | row | contact-switch | contact-rent | 1.193 | 0.840 | 7 | 18 | 0.593 | class-01-parent-bag/1 |
| extra | ids | row | contact-forecast | contact-rent | 1.548 | 1.069 | 1 | 18 | 0.865 | class-02-grand-inverse/1 |
| extra | ids | column | contact-retire | contact-switch | 0.893 | 1.317 | 8 | 18 | 0.840 | class-02-grand-inverse/0 |
| extra | ids | column | contact-retire | contact-forecast | 0.873 | 1.120 | 10 | 18 | 0.824 | members-01-bag/0 |
| extra | ids | column | contact-retire | contact-rent | 0.959 | 1.109 | 7 | 18 | 0.758 | triangles-closure/0 |
| extra | ids | column | contact-switch | contact-forecast | 0.977 | 0.850 | 12 | 18 | 0.555 | class-01-parent-bag/1 |
| extra | ids | column | contact-switch | contact-rent | 1.074 | 0.842 | 9 | 18 | 0.639 | class-01-parent-bag/1 |
| extra | ids | column | contact-forecast | contact-rent | 1.099 | 0.990 | 6 | 18 | 0.764 | triangles-closure/0 |
| extra | http | column | contact-retire | contact-switch | 0.926 | 0.925 | 15 | 18 | 0.832 | class-01-parent-inverse/0 |
| extra | http | column | contact-retire | contact-forecast | 0.946 | 0.894 | 15 | 18 | 0.835 | class-02-grand-inverse/0 |
| extra | http | column | contact-retire | contact-rent | 1.007 | 0.769 | 10 | 18 | 0.583 | class-01-parent-bag/1 |
| extra | http | column | contact-switch | contact-forecast | 1.022 | 0.967 | 9 | 18 | 0.901 | members-01-inverse/1 |
| extra | http | column | contact-switch | contact-rent | 1.088 | 0.832 | 9 | 18 | 0.612 | members-01-bag/1 |
| extra | http | column | contact-forecast | contact-rent | 1.064 | 0.861 | 9 | 18 | 0.634 | members-01-bag/1 |
| extra | http | row | contact-retire | contact-switch | 1.085 | 0.873 | 13 | 18 | 0.839 | class-02-grand-inverse/0 |
| extra | http | row | contact-retire | contact-forecast | 1.094 | 0.877 | 13 | 18 | 0.829 | members-01-inverse/1 |
| extra | http | row | contact-retire | contact-rent | 1.215 | 1.011 | 4 | 18 | 0.968 | triangles-closure/0 |
| extra | http | row | contact-switch | contact-forecast | 1.009 | 1.004 | 9 | 18 | 0.927 | members-01-bag/1 |
| extra | http | row | contact-switch | contact-rent | 1.120 | 1.158 | 0 | 18 | 1.030 | members-01-bag/0 |
| extra | http | row | contact-forecast | contact-rent | 1.111 | 1.153 | 1 | 18 | 0.985 | members-01-inverse/0 |

## Structural follow-up on compact YAGO

Capacity-two screening ledger `b72a991dded1e2a8357f8dc4b14fcdb10c48e38a441c470aa24613dff638d072`. The two surviving predicates were
tested on all four directions of the endpoint degree factors. Distinct counts
the reachable endpoint pairs and COUNT includes both endpoint degrees.
Typed agreements 192 of 256 attempts under the original caps.

| Mode | Plan | Sweep | Attempts | Typed | Memory | Timeout | Memory-labels | Timeout-labels |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ids | contact-retire | row | 16 | 12 | 4 | 0 | subClassOf-out-in, subClassOf-out-out | — |
| http | contact-retire | row | 16 | 12 | 4 | 0 | subClassOf-out-in, subClassOf-out-out | — |
| http | contact-retire | column | 16 | 12 | 4 | 0 | subClassOf-out-in, subClassOf-out-out | — |
| ids | contact-retire | column | 16 | 12 | 4 | 0 | subClassOf-out-in, subClassOf-out-out | — |
| ids | contact-switch | row | 16 | 12 | 4 | 0 | subClassOf-out-in, subClassOf-out-out | — |
| http | contact-switch | row | 16 | 12 | 4 | 0 | subClassOf-out-in, subClassOf-out-out | — |
| http | contact-switch | column | 16 | 12 | 4 | 0 | subClassOf-out-in, subClassOf-out-out | — |
| ids | contact-switch | column | 16 | 12 | 4 | 0 | subClassOf-out-in, subClassOf-out-out | — |
| ids | contact-forecast | row | 16 | 12 | 4 | 0 | subClassOf-out-in, subClassOf-out-out | — |
| http | contact-forecast | row | 16 | 12 | 4 | 0 | subClassOf-out-in, subClassOf-out-out | — |
| http | contact-forecast | column | 16 | 12 | 4 | 0 | subClassOf-out-in, subClassOf-out-out | — |
| ids | contact-forecast | column | 16 | 12 | 4 | 0 | subClassOf-out-in, subClassOf-out-out | — |
| ids | contact-rent | row | 16 | 12 | 4 | 0 | subClassOf-out-in, subClassOf-out-out | — |
| http | contact-rent | row | 16 | 12 | 4 | 0 | subClassOf-out-in, subClassOf-out-out | — |
| http | contact-rent | column | 16 | 12 | 4 | 0 | subClassOf-out-in, subClassOf-out-out | — |
| ids | contact-rent | column | 16 | 12 | 4 | 0 | subClassOf-out-in, subClassOf-out-out | — |

The table below isolates delayed conversion. Events, visits and charged peak
refer to the first embedded row-sweep request. They are partial on failure.
COUNT and distinct are direct references even for failed queries.

| Query | Cells | Distinct | COUNT | Typed | Attempts | First-status | Events | Visits | Peak-B |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| subClassOf-out-out | 17656297129 | 1584715 | 2760331 | 0 | 8 | memory_limit | 2144114 | 41660 | 123045680 |
| subClassOf-out-in | 5412080210 | 1717592 | 148806264 | 0 | 8 | memory_limit | 4519425 | 165934 | 118338376 |
| subClassOf-in-out | 5412080210 | 482924 | 1984959 | 8 | 8 | ok | 2411736 | 53478 | 90508260 |
| subClassOf-in-in | 1658932900 | 523653 | 114344399 | 8 | 8 | ok | 2411736 | 81634 | 70467864 |
| neighbors-out-out | 3326976 | 1869 | 81446 | 8 | 8 | ok | 11556 | 866 | 1342424 |
| neighbors-out-in | 14097696 | 14509 | 148024 | 8 | 8 | ok | 66828 | 7179 | 4009868 |
| neighbors-in-out | 14097696 | 1860 | 17626 | 8 | 8 | ok | 11556 | 642 | 3241168 |
| neighbors-in-in | 59737441 | 8759 | 20886 | 8 | 8 | ok | 55602 | 4962 | 5686820 |

### Separate 256 MiB repeat of every failed degree attempt

Recovered 63 of 64 requests. The 128 MiB denominator stays fixed.

| Query | Cells | Distinct | COUNT | Typed | Attempts | First-status | Events | Visits | Peak-B |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| subClassOf-out-out | 17656297129 | 1584715 | 2760331 | 8 | 8 | ok | 7103362 | 165228 | 196446000 |
| subClassOf-out-in | 5412080210 | 1717592 | 148806264 | 7 | 8 | ok | 7394258 | 294535 | 172864328 |

| Mode | Plan | Sweep | Attempts | Typed | Memory | Timeout | Memory-labels | Timeout-labels |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ids | contact-retire | row | 4 | 4 | 0 | 0 | — | — |
| http | contact-retire | row | 4 | 4 | 0 | 0 | — | — |
| http | contact-retire | column | 4 | 4 | 0 | 0 | — | — |
| ids | contact-retire | column | 4 | 4 | 0 | 0 | — | — |
| ids | contact-switch | row | 4 | 4 | 0 | 0 | — | — |
| http | contact-switch | row | 4 | 4 | 0 | 0 | — | — |
| http | contact-switch | column | 4 | 4 | 0 | 0 | — | — |
| ids | contact-switch | column | 4 | 4 | 0 | 0 | — | — |
| ids | contact-forecast | row | 4 | 4 | 0 | 0 | — | — |
| http | contact-forecast | row | 4 | 4 | 0 | 0 | — | — |
| http | contact-forecast | column | 4 | 4 | 0 | 0 | — | — |
| ids | contact-forecast | column | 4 | 4 | 0 | 0 | — | — |
| ids | contact-rent | row | 4 | 4 | 0 | 0 | — | — |
| http | contact-rent | row | 4 | 3 | 0 | 1 | — | subClassOf-out-in |
| http | contact-rent | column | 4 | 4 | 0 | 0 | — | — |
| ids | contact-rent | column | 4 | 4 | 0 | 0 | — | — |

## Generated V6 shared POS controls

Recorded 1,152 requests. Each fresh process handled two calls.
A fresh process can still benefit from warm filesystem pages.

| Surface | Call | Plan | Attempts | Typed | Failed | Rate | Common | p50 | p95 | p99 | Scheduler50 | Scheduler95 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ids | 1 | contact-retire | 72 | 62 | 10 | 2.55 | 62 | 8.738 | 267.970 | 366.580 | 6.411 | 264.445 |
| ids | 1 | contact-switch | 72 | 72 | 0 | 19.87 | 62 | 5.601 | 127.343 | 152.533 | 2.790 | 77.432 |
| ids | 1 | contact-forecast | 72 | 72 | 0 | 18.53 | 62 | 6.921 | 137.018 | 201.465 | 3.354 | 83.192 |
| ids | 1 | contact-rent | 72 | 72 | 0 | 16.78 | 62 | 6.665 | 128.154 | 231.440 | 3.762 | 57.679 |
| ids | 2 | contact-retire | 72 | 62 | 10 | 2.56 | 62 | 11.555 | 273.575 | 507.342 | 6.397 | 270.683 |
| ids | 2 | contact-switch | 72 | 72 | 0 | 19.77 | 62 | 5.157 | 143.106 | 214.218 | 2.950 | 79.113 |
| ids | 2 | contact-forecast | 72 | 72 | 0 | 19.17 | 62 | 4.674 | 166.653 | 235.486 | 2.783 | 82.412 |
| ids | 2 | contact-rent | 72 | 72 | 0 | 18.24 | 62 | 5.734 | 97.748 | 273.831 | 3.653 | 57.967 |
| http | 1 | contact-retire | 72 | 62 | 10 | 2.49 | 62 | 24.748 | 262.428 | 704.808 | 7.111 | 256.109 |
| http | 1 | contact-switch | 72 | 72 | 0 | 19.07 | 62 | 8.510 | 132.236 | 187.854 | 3.402 | 85.572 |
| http | 1 | contact-forecast | 72 | 72 | 0 | 18.38 | 62 | 10.934 | 148.051 | 203.206 | 3.733 | 77.847 |
| http | 1 | contact-rent | 72 | 72 | 0 | 17.49 | 62 | 9.795 | 112.649 | 248.051 | 4.987 | 57.333 |
| http | 2 | contact-retire | 72 | 62 | 10 | 2.51 | 62 | 27.606 | 303.403 | 480.388 | 6.771 | 298.123 |
| http | 2 | contact-switch | 72 | 72 | 0 | 20.17 | 62 | 9.022 | 141.071 | 166.263 | 3.547 | 76.599 |
| http | 2 | contact-forecast | 72 | 72 | 0 | 19.86 | 62 | 7.944 | 122.659 | 177.343 | 3.217 | 72.453 |
| http | 2 | contact-rent | 72 | 72 | 0 | 17.35 | 62 | 9.068 | 178.891 | 222.734 | 4.309 | 69.022 |

Request and scheduler times above are in ms for common successes on all four arms.
Rate uses typed completions per wall second, retaining time spent on failures.
Below, ratios divide `contact-rent` by the baseline for each matched successful
request. A ratio above one means the delayed plan took longer.

| Mode | Baseline | Recovered | Lost | Matched | Slower | Median | Worst |
| --- | --- | --- | --- | --- | --- | --- | --- |
| ids | contact-retire | 20 | 0 | 124 | 52 | 0.951 | 4.513 |
| ids | contact-switch | 0 | 0 | 144 | 82 | 1.091 | 7.797 |
| ids | contact-forecast | 0 | 0 | 144 | 81 | 1.074 | 5.671 |
| http | contact-retire | 20 | 0 | 124 | 36 | 0.722 | 7.753 |
| http | contact-switch | 0 | 0 | 144 | 85 | 1.140 | 8.075 |
| http | contact-forecast | 0 | 0 | 144 | 80 | 1.071 | 6.561 |

### All failed attempts

| Shape | Frame | Sweep | Plan | Mode | Outcome | Attempts |
| --- | --- | --- | --- | --- | --- | --- |
| billion-alternation | control | column | contact-retire | http | timeout | 2 |
| billion-alternation | control | column | contact-retire | ids | timeout | 2 |
| billion-alternation | control | row | contact-retire | http | timeout | 2 |
| billion-alternation | control | row | contact-retire | ids | timeout | 2 |
| billion-anchor | control | column | contact-retire | http | timeout | 2 |
| billion-anchor | control | column | contact-retire | ids | timeout | 2 |
| billion-anchor | control | row | contact-retire | http | timeout | 2 |
| billion-anchor | control | row | contact-retire | ids | timeout | 2 |
| billion-credit | control | column | contact-retire | http | timeout | 2 |
| billion-credit | control | column | contact-retire | ids | timeout | 2 |
| billion-credit | control | row | contact-retire | http | timeout | 2 |
| billion-credit | control | row | contact-retire | ids | timeout | 2 |
| billion-private | control | column | contact-retire | http | timeout | 2 |
| billion-private | control | column | contact-retire | ids | timeout | 2 |
| billion-private | control | row | contact-retire | http | timeout | 2 |
| billion-private | control | row | contact-retire | ids | timeout | 2 |
| billion-shift | control | column | contact-retire | http | timeout | 2 |
| billion-shift | control | column | contact-retire | ids | timeout | 2 |
| billion-shift | control | row | contact-retire | http | timeout | 2 |
| billion-shift | control | row | contact-retire | ids | timeout | 2 |

### Events, explicit pairs and delayed upgrades

Every available successful plan for each case agrees on paid events.
The four plan columns give explicit pair counts. The last three columns
record the delayed decision, completed row boundary and charged peak bytes.
A dash marks an arm with no successful observation for that cell.

| Shape | Sweep | Frame | OPT | E | E/OPT | Linked | Immediate | Forecast | Delayed | State | Rows | Peak-B |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| alternation | column | control | 768 | 1276 | 1.6615 | 16384 | 319 | 319 | 1331 | upgrade | 9 | 128960 |
| alternation | row | control | 768 | 1276 | 1.6615 | 16384 | 319 | 319 | 1271 | upgrade | 9 | 141120 |
| anchor | column | control | 767 | 1276 | 1.6636 | 16130 | 439 | 439 | 1323 | upgrade | 9 | 137888 |
| anchor | row | control | 767 | 1276 | 1.6636 | 16130 | 439 | 439 | 1323 | upgrade | 9 | 137888 |
| billion | column | control | 65536 | 65536 | 1.0000 | 0 | 0 | 0 | 0 | prelude | 0 | 22153728 |
| billion | row | control | 65536 | 65536 | 1.0000 | 0 | 0 | 0 | 0 | prelude | 0 | 22153728 |
| billion-alternation | column | control | 196608 | 327676 | 1.6666 | — | 81919 | 81919 | 344051 | upgrade | 9 | 32116128 |
| billion-alternation | row | control | 196608 | 327676 | 1.6666 | — | 81919 | 81919 | 327671 | upgrade | 9 | 35001024 |
| billion-anchor | column | control | 196613 | 327686 | 1.6667 | — | 114682 | 114682 | 344053 | upgrade | 9 | 39063776 |
| billion-anchor | row | control | 196613 | 327686 | 1.6667 | — | 114682 | 114682 | 344053 | upgrade | 9 | 39063776 |
| billion-cell | column | control | 131069 | 196604 | 1.5000 | 1 | 1 | 1 | 1 | retained | 32768 | 23857664 |
| billion-cell | column | project-carry | 131069 | 196604 | 1.5000 | 1 | 1 | 1 | 1 | retained | 32768 | 23880652 |
| billion-cell | row | control | 131069 | 196604 | 1.5000 | 1 | 1 | 1 | 1 | retained | 32768 | 23857664 |
| billion-cell | row | project-carry | 131069 | 196604 | 1.5000 | 1 | 1 | 1 | 1 | retained | 32768 | 23880652 |
| billion-credit | column | control | 196612 | 327680 | 1.6666 | — | 131062 | 131062 | 360421 | upgrade | 10 | 32247688 |
| billion-credit | row | control | 196612 | 327680 | 1.6666 | — | 131062 | 131062 | 360421 | upgrade | 9 | 34869128 |
| billion-detour | column | control | 65538 | 65540 | 1.0000 | 32768 | 1 | 32768 | 32768 | retained | 32768 | 23595520 |
| billion-detour | row | control | 65538 | 65540 | 1.0000 | 32768 | 1 | 32768 | 32768 | retained | 32768 | 23595520 |
| billion-forest | column | control | 163838 | 327676 | 2.0000 | 65535 | 65535 | 65535 | 65535 | retained | 32768 | 24644612 |
| billion-forest | row | control | 163838 | 327676 | 2.0000 | 65535 | 65535 | 65535 | 65535 | retained | 32768 | 24644612 |
| billion-late | column | control | 196608 | 322636 | 1.6410 | 410864 | 94529 | 94529 | 410864 | tail | 29932 | 27528196 |
| billion-late | row | control | 196608 | 322636 | 1.6410 | 410864 | 94529 | 94529 | 410864 | tail | 32768 | 27528196 |
| billion-negative | column | control | 98304 | 196608 | 2.0000 | 32768 | 32768 | 32768 | 32768 | retained | 32768 | 23858180 |
| billion-negative | row | control | 98304 | 196608 | 2.0000 | 32768 | 32768 | 32768 | 32768 | retained | 32768 | 23858180 |
| billion-outlier | column | control | 98303 | 131070 | 1.3333 | 32767 | 32767 | 32767 | 32767 | retained | 32768 | 23857664 |
| billion-outlier | row | control | 98303 | 131070 | 1.3333 | 32767 | 32767 | 32767 | 32767 | retained | 32768 | 23857664 |
| billion-private | column | control | 196608 | 327676 | 1.6666 | — | 131065 | 131065 | 360430 | upgrade | 9 | 34869184 |
| billion-private | row | control | 196608 | 327676 | 1.6666 | — | 131065 | 131065 | 360430 | upgrade | 9 | 34869184 |
| billion-row | column | control | 65538 | 65540 | 1.0000 | 1 | 1 | 1 | 1 | retained | 32768 | 23071232 |
| billion-row | row | control | 65538 | 65540 | 1.0000 | 1 | 1 | 1 | 1 | retained | 32768 | 23071232 |
| billion-runs | column | control | 65550 | 65564 | 1.0002 | 7 | 7 | 7 | 7 | retained | 32768 | 23071232 |
| billion-runs | row | control | 65550 | 65564 | 1.0002 | 7 | 7 | 7 | 7 | retained | 32768 | 23071232 |
| billion-shift | column | control | 196608 | 327676 | 1.6666 | — | 106490 | 106490 | 335813 | upgrade | 30 | 29102016 |
| billion-shift | row | control | 196608 | 327676 | 1.6666 | — | 106490 | 106490 | 335855 | upgrade | 9 | 31461312 |
| blocks | column | control | 1476 | 2544 | 1.7236 | 74 | 74 | 74 | 74 | retained | 48 | 83352 |
| blocks | row | control | 1476 | 2744 | 1.8591 | 80 | 80 | 80 | 80 | retained | 48 | 83352 |
| cap-alternation | column | control | 6144 | 10236 | 1.6660 | 1048576 | 2559 | 2559 | 10739 | upgrade | 9 | 1007008 |
| cap-alternation | row | control | 6144 | 10236 | 1.6660 | 1048576 | 2559 | 2559 | 10231 | upgrade | 9 | 1097984 |
| cap-anchor | column | control | 7205 | 12006 | 1.6663 | 1440001 | 4194 | 4194 | 12589 | upgrade | 9 | 1446352 |
| cap-anchor | row | control | 7205 | 12006 | 1.6663 | 1440001 | 4194 | 4194 | 12589 | upgrade | 9 | 1446352 |
| cap-credit | column | control | 7204 | 12000 | 1.6657 | 1437603 | 4790 | 4790 | 13173 | upgrade | 10 | 1446024 |
| cap-credit | row | control | 7204 | 12000 | 1.6657 | 1437603 | 4790 | 4790 | 13173 | upgrade | 9 | 1446024 |
| cap-forest | column | control | 5998 | 11996 | 2.0000 | 2399 | 2399 | 2399 | 2399 | retained | 1200 | 1055876 |
| cap-forest | row | control | 5998 | 11996 | 2.0000 | 2399 | 2399 | 2399 | 2399 | retained | 1200 | 1055876 |
| cap-late | column | control | 7200 | 11812 | 1.6406 | 15048 | 3467 | 3467 | 15048 | tail | 1096 | 1072260 |
| cap-late | row | control | 7200 | 11812 | 1.6406 | 15048 | 3467 | 3467 | 15048 | tail | 1200 | 1072260 |
| cap-negative | column | control | 3600 | 7200 | 2.0000 | 1200 | 1200 | 1200 | 1200 | retained | 1200 | 969988 |
| cap-negative | row | control | 3600 | 7200 | 2.0000 | 1200 | 1200 | 1200 | 1200 | retained | 1200 | 969988 |
| cap-private | column | control | 7200 | 11996 | 1.6661 | 1440000 | 4793 | 4793 | 13182 | upgrade | 9 | 1446080 |
| cap-private | row | control | 7200 | 11996 | 1.6661 | 1440000 | 4793 | 4793 | 13182 | upgrade | 9 | 1446080 |
| cap-shift | column | control | 7200 | 11996 | 1.6661 | 360901 | 3894 | 3894 | 12241 | upgrade | 30 | 1121248 |
| cap-shift | row | control | 7200 | 11996 | 1.6661 | 360901 | 3894 | 3894 | 12283 | upgrade | 9 | 1216704 |
| credit | column | control | 766 | 1270 | 1.6580 | 15878 | 498 | 498 | 1370 | upgrade | 10 | 129368 |
| credit | row | control | 766 | 1270 | 1.6580 | 15878 | 498 | 498 | 1370 | upgrade | 9 | 129368 |
| forest | column | control | 633 | 1266 | 2.0000 | 253 | 253 | 253 | 253 | retained | 127 | 98796 |
| forest | row | control | 633 | 1266 | 2.0000 | 253 | 253 | 253 | 253 | retained | 127 | 98796 |
| late | column | control | 762 | 1246 | 1.6352 | 1591 | 371 | 371 | 1591 | tail | 116 | 110060 |
| late | row | control | 762 | 1246 | 1.6352 | 1591 | 371 | 371 | 1591 | tail | 127 | 110060 |
| negative | column | control | 381 | 762 | 2.0000 | 127 | 127 | 127 | 127 | retained | 127 | 95724 |
| negative | row | control | 381 | 762 | 2.0000 | 127 | 127 | 127 | 127 | retained | 127 | 95724 |
| one-cell | column | control | 505 | 758 | 1.5010 | 1 | 1 | 1 | 1 | retained | 127 | 95296 |
| one-cell | row | control | 505 | 758 | 1.5010 | 1 | 1 | 1 | 1 | retained | 127 | 95296 |
| one-row | column | control | 256 | 258 | 1.0078 | 1 | 1 | 1 | 1 | retained | 127 | 91176 |
| one-row | row | control | 256 | 258 | 1.0078 | 1 | 1 | 1 | 1 | retained | 127 | 91148 |
| private | column | control | 762 | 1266 | 1.6614 | 16129 | 501 | 501 | 1379 | upgrade | 9 | 129424 |
| private | row | control | 762 | 1266 | 1.6614 | 16129 | 501 | 501 | 1379 | upgrade | 9 | 129424 |
| shift | column | control | 762 | 1266 | 1.6614 | 4033 | 405 | 405 | 1336 | upgrade | 34 | 117136 |
| shift | row | control | 762 | 1266 | 1.6614 | 4033 | 405 | 405 | 1283 | upgrade | 9 | 126352 |
| tall | column | control | 35 | 35 | 1.0000 | 0 | 0 | 0 | 0 | prelude | 0 | 14656 |
| tall | row | control | 35 | 35 | 1.0000 | 0 | 0 | 0 | 0 | prelude | 0 | 14656 |
| trap | column | control | 205 | 410 | 2.0000 | 1 | 1 | 1 | 1 | retained | 102 | 48716 |
| trap | row | control | 205 | 410 | 2.0000 | 1 | 1 | 1 | 1 | retained | 102 | 48716 |
