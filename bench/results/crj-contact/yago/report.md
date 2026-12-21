# Weighted path counts on compact YAGO 4.5

Worker source `67eead45adb5a4482c6566ae59696064952eee7d`. Graph SHA-256 `bfdf618c237b6cee359d1b9e321ba0a0a1f054d356fc298ea1c8339f24115ec2`.
Diagnostic receipt `1597eaef9330eee360ac638e95919ca9f1733d281e98dc8b560a41cc1517bd9b`. Timing receipt `cbf176cec6c86d84f15f8c0066dfa5058c9e975eaea50345199f173d9491ded9`.

Diagnostic requests 4,048 with 3,984 typed agreements,
56 memory limits and 8 timeouts.
The warm study recorded 19,440 agreements on 19,440 attempts
including warmups. The original 74 and the extra 18 labels remain separate.

## Diagnostics

Two requests per label in each row. Memory and timeout names can recur across plans.

| Mode | Plan | Sweep | Attempts | Typed | Memory | Timeout | Memory-labels | Timeout-labels |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ids | default | — | 184 | 172 | 8 | 4 | typed-targets, zone-01-bag, zone-01-inverse, zone-01-star | class-01-parent-inverse, class-02-grand-inverse |
| http | default | — | 184 | 172 | 8 | 4 | typed-targets, zone-01-bag, zone-01-inverse, zone-01-star | class-01-parent-inverse, class-02-grand-inverse |
| http | retire | row | 184 | 182 | 2 | 0 | zone-01-star | — |
| ids | retire | row | 184 | 182 | 2 | 0 | zone-01-star | — |
| ids | retire | column | 184 | 182 | 2 | 0 | zone-01-star | — |
| http | retire | column | 184 | 182 | 2 | 0 | zone-01-star | — |
| http | contact-retire | row | 184 | 182 | 2 | 0 | zone-01-star | — |
| ids | contact-retire | row | 184 | 182 | 2 | 0 | zone-01-star | — |
| ids | contact-retire | column | 184 | 182 | 2 | 0 | zone-01-star | — |
| http | contact-retire | column | 184 | 182 | 2 | 0 | zone-01-star | — |
| http | contact-bits | row | 184 | 182 | 2 | 0 | zone-01-star | — |
| ids | contact-bits | row | 184 | 182 | 2 | 0 | zone-01-star | — |
| ids | contact-bits | column | 184 | 182 | 2 | 0 | zone-01-star | — |
| http | contact-bits | column | 184 | 182 | 2 | 0 | zone-01-star | — |
| http | contact-fold | row | 184 | 182 | 2 | 0 | zone-01-star | — |
| ids | contact-fold | row | 184 | 182 | 2 | 0 | zone-01-star | — |
| ids | contact-fold | column | 184 | 182 | 2 | 0 | zone-01-star | — |
| http | contact-fold | column | 184 | 182 | 2 | 0 | zone-01-star | — |
| http | contact-switch | row | 184 | 182 | 2 | 0 | zone-01-star | — |
| ids | contact-switch | row | 184 | 182 | 2 | 0 | zone-01-star | — |
| ids | contact-switch | column | 184 | 182 | 2 | 0 | zone-01-star | — |
| http | contact-switch | column | 184 | 182 | 2 | 0 | zone-01-star | — |

## Additional controls

Distinct counts positive endpoint pairs or projected triangle targets.
Bag counts include witness multiplicities. Original targets remain in the archive.

| Label | Distinct | Bag | SHA-256 |
| --- | --- | --- | --- |
| zone-01-bag | 845 | 33814 | 13c3c5027bfc8789f1157786b153569fd7d8f481463186b3bcd86e38dc739a24 |
| zone-01-inverse | 845 | 33814 | 12d85a78417b92fc752726a48ec0feb4fc8624ed1be1683721e7d9d38404f7ae |
| zone-01-star | 1172 | 46176 | bafabd3de7ae1857c87c7d12fafbaa1e471060bccc5f0d822e20f27d3c173b44 |
| zone-01-shared | 801 | 2765 | 2421c8a3bb786721cf1d13ddc62a7f207260509ccb909bdf6a0a467b56789c92 |
| members-01-bag | 14 | 965 | be0a77f46db867441adc646ee69646af988d9752c74f65590842976212c2b225 |
| members-01-inverse | 14 | 965 | 73cba39adf12fc7a767a09ea0a1aa679f676597454c53b6fc3a64aff5379b063 |
| members-01-star | 25 | 1308 | 5f7aacf4f33f964ea8b1e56fe69f9439fec224c3f46ebf8ff20bef3db93893de |
| members-01-shared | 14 | 71 | 3b3da89ef67f327049458697c1e0669e1b93056bcfa1ee5d5f1dd61869ca2b2a |
| class-01-parent-bag | 3826 | 15440 | fb54daf6f5488714af39fc7cc1521fff0c985db5acd6a204fa1a77a519c41b46 |
| class-01-parent-inverse | 3826 | 15440 | 8deeb554cf1da11e2fc553076c6d2689223ca8e70193fdc818aae41ff4e4a3e9 |
| class-01-parent-star | 3826 | 15440 | a7a491f584998989b23cf5a0dd2f9d42606beb37d02b7b555606443a26b8e2e2 |
| class-01-parent-shared | 0 | 0 | 541ad858aff0fa07baaeff6d1e057b1a64890ab3dcefb371cc75849b7f09d8c5 |
| class-02-grand-bag | 1049 | 1150 | 3147cc91177ab574207408224dd5f548430245b559af56b19acf87e491555114 |
| class-02-grand-inverse | 1049 | 1150 | 86b4872b9b732253da857fe03dd420ee58d9cb6d9d5ae8ddbef152d9f0c033ca |
| class-02-grand-star | 1049 | 1150 | 8452d5e370cd9bbc92de4735018ce1b8b44f50d014206434fdf71ba49109fa01 |
| class-02-grand-shared | 0 | 0 | 15f15572713d3c1636e21b6c1dd96efe4b0ca4c20077d04fe47759d31e47e852 |
| triangles-edge | 11 | 12 | 96256657c403d6364c495da6617ccd775a5accccb992e784d54fd2f30c6c9930 |
| triangles-closure | 27 | 162 | 73baba29f34bc8da3f6cf648c408c5b78932689f0e94ebd7c00ab78a94fade9f |

Independent engines checked these controls. The 60 second ARQ follow-up
uses exactly the labels that expired under the initial eight second deadline.

| Journal | Agreements | Timeouts |
| --- | --- | --- |
| arq | 15 | 3 |
| ox | 18 | 0 |
| late | 0 | 3 |

## Successful factor dispatches

One first IDs call per label. Non-clock work is identical across both modes and repeats.
Cells counts all distinct endpoint products. Scanned comes from the factor receipt.
Events include list ends. Scheduler reports total nanoseconds. Checks counts
ordinal probes. Promotions and charged peak bytes are maxima over requests.
Unsupported counters contribute zero.

| Panel | Sweep | Plan | Labels | Cells | Scanned | Events | Edges | Scheduler | Checks | Alternations | Promotions | Peak-B |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| original | row | retire | 72 | 4359960 | 129031 | 446196 | 268557 | 71548751 | 0 | 0 | 0 | 2853904 |
| original | column | retire | 72 | 4359960 | 129031 | 446196 | 268557 | 74087174 | 0 | 0 | 0 | 2853904 |
| original | row | contact-retire | 72 | 4359960 | 35373 | 377378 | 218659 | 56053792 | 0 | 0 | 0 | 2810932 |
| original | column | contact-retire | 72 | 4359960 | 35393 | 377378 | 218684 | 64644278 | 0 | 0 | 0 | 2810932 |
| original | row | contact-bits | 72 | 4359960 | 11862 | 377378 | 218659 | 80082373 | 19703 | 0 | 2 | 4128372 |
| original | column | contact-bits | 72 | 4359960 | 11864 | 377378 | 218684 | 101996915 | 19706 | 0 | 2 | 4128372 |
| original | row | contact-fold | 72 | 4359960 | 11862 | 377378 | 218659 | 81927709 | 19674 | 0 | 2 | 4003700 |
| original | column | contact-fold | 72 | 4359960 | 11864 | 377378 | 218684 | 80501736 | 19677 | 0 | 2 | 4003700 |
| original | row | contact-switch | 72 | 4359960 | 11862 | 377378 | 218659 | 47478878 | 19703 | 0 | 2 | 4128628 |
| original | column | contact-switch | 72 | 4359960 | 11864 | 377378 | 218684 | 47951307 | 19706 | 0 | 2 | 4128628 |
| extra | row | retire | 9 | 1061327 | 27046 | 85684 | 54680 | 15980690 | 0 | 0 | 0 | 1739344 |
| extra | column | retire | 9 | 1061327 | 27046 | 85684 | 54680 | 14967665 | 0 | 0 | 0 | 1739344 |
| extra | row | contact-retire | 9 | 1061327 | 3010 | 76308 | 46531 | 13692756 | 0 | 0 | 0 | 1391388 |
| extra | column | contact-retire | 9 | 1061327 | 3010 | 76308 | 46531 | 12352350 | 0 | 0 | 0 | 1391388 |
| extra | row | contact-bits | 9 | 1061327 | 2836 | 76308 | 46531 | 14901498 | 10425 | 0 | 2 | 1412764 |
| extra | column | contact-bits | 9 | 1061327 | 2836 | 76308 | 46531 | 23105306 | 10424 | 0 | 2 | 1412764 |
| extra | row | contact-fold | 9 | 1061327 | 2836 | 76308 | 46531 | 12074261 | 10424 | 0 | 2 | 1413020 |
| extra | column | contact-fold | 9 | 1061327 | 2836 | 76308 | 46531 | 15417600 | 10424 | 0 | 2 | 1413020 |
| extra | row | contact-switch | 9 | 1061327 | 2836 | 76308 | 46531 | 9596284 | 10425 | 0 | 2 | 1413020 |
| extra | column | contact-switch | 9 | 1061327 | 2836 | 76308 | 46531 | 9718522 | 10424 | 0 | 2 | 1413020 |

## The typed-targets recovery

Expanded includes the endpoint multiplicities before the path test.
Default execution reached the query memory limit on all four diagnostic calls.

| Sweep | Plan | Count | Sources | Targets | Expanded | Scanned | Events | Edges | Peak-B |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| row | retire | 34862 | 2724 | 465 | 5066640 | 37362 | 119312 | 65678 | 2853904 |
| column | retire | 34862 | 465 | 2724 | 5066640 | 37362 | 119312 | 65678 | 2853904 |
| row | contact-retire | 34862 | 2724 | 465 | 5066640 | 3175 | 119312 | 66361 | 2810932 |
| column | contact-retire | 34862 | 465 | 2724 | 5066640 | 3175 | 119312 | 66361 | 2810932 |
| row | contact-bits | 34862 | 2724 | 465 | 5066640 | 2918 | 119312 | 66361 | 4128372 |
| column | contact-bits | 34862 | 465 | 2724 | 5066640 | 2918 | 119312 | 66361 | 4128372 |
| row | contact-fold | 34862 | 2724 | 465 | 5066640 | 2918 | 119312 | 66361 | 4003700 |
| column | contact-fold | 34862 | 465 | 2724 | 5066640 | 2918 | 119312 | 66361 | 4003700 |
| row | contact-switch | 34862 | 2724 | 465 | 5066640 | 2918 | 119312 | 66361 | 4128628 |
| column | contact-switch | 34862 | 465 | 2724 | 5066640 | 2918 | 119312 | 66361 | 4128628 |

## Warm timing

All 81 factorized labels, 72 original and nine extra. Request clocks in ms
exclude warmups. Common requires successful warmup and timed calls in every
plan on the corresponding interface and sweep. Rate is successes per timed
wall second, including time spent on failed attempts.

| Panel | Mode | Sweep | Plan | Attempts | Typed | Common | Rate | p50 | p95 | p99 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| original | ids | row | retire | 576 | 576 | 576 | 439.7 | 0.646 | 5.495 | 21.274 |
| original | ids | row | contact-retire | 576 | 576 | 576 | 542.0 | 0.539 | 5.107 | 24.370 |
| original | ids | row | contact-bits | 576 | 576 | 576 | 417.3 | 0.645 | 6.038 | 34.280 |
| original | ids | row | contact-fold | 576 | 576 | 576 | 387.3 | 0.660 | 5.825 | 35.841 |
| original | ids | row | contact-switch | 576 | 576 | 576 | 428.9 | 0.602 | 5.483 | 26.816 |
| original | ids | column | contact-bits | 576 | 576 | 576 | 478.5 | 0.705 | 6.342 | 31.632 |
| original | ids | column | contact-fold | 576 | 576 | 576 | 437.5 | 0.744 | 6.634 | 32.682 |
| original | ids | column | contact-switch | 576 | 576 | 576 | 494.9 | 0.692 | 5.912 | 31.315 |
| original | ids | column | retire | 576 | 576 | 576 | 482.7 | 0.697 | 6.121 | 24.991 |
| original | ids | column | contact-retire | 576 | 576 | 576 | 474.1 | 0.602 | 5.637 | 26.745 |
| original | http | column | contact-retire | 576 | 576 | 576 | 320.7 | 1.708 | 8.164 | 30.877 |
| original | http | column | contact-bits | 576 | 576 | 576 | 306.7 | 1.884 | 8.269 | 39.713 |
| original | http | column | contact-fold | 576 | 576 | 576 | 326.7 | 1.844 | 8.360 | 35.336 |
| original | http | column | contact-switch | 576 | 576 | 576 | 332.5 | 1.823 | 7.892 | 33.123 |
| original | http | column | retire | 576 | 576 | 576 | 376.5 | 1.615 | 6.895 | 25.478 |
| original | http | row | contact-fold | 576 | 576 | 576 | 327.4 | 1.718 | 9.180 | 33.704 |
| original | http | row | contact-switch | 576 | 576 | 576 | 305.6 | 1.816 | 9.342 | 35.849 |
| original | http | row | retire | 576 | 576 | 576 | 352.1 | 1.708 | 8.000 | 28.524 |
| original | http | row | contact-retire | 576 | 576 | 576 | 327.4 | 1.713 | 8.911 | 31.339 |
| original | http | row | contact-bits | 576 | 576 | 576 | 300.2 | 1.790 | 9.430 | 36.428 |
| extra | ids | row | retire | 72 | 72 | 72 | 346.4 | 1.926 | 7.274 | 10.832 |
| extra | ids | row | contact-retire | 72 | 72 | 72 | 309.3 | 1.500 | 10.323 | 12.866 |
| extra | ids | row | contact-bits | 72 | 72 | 72 | 303.9 | 1.642 | 11.114 | 15.548 |
| extra | ids | row | contact-fold | 72 | 72 | 72 | 252.3 | 2.038 | 12.322 | 18.443 |
| extra | ids | row | contact-switch | 72 | 72 | 72 | 288.1 | 1.758 | 12.440 | 15.772 |
| extra | ids | column | contact-bits | 72 | 72 | 72 | 306.2 | 2.150 | 10.814 | 12.231 |
| extra | ids | column | contact-fold | 72 | 72 | 72 | 262.6 | 2.237 | 10.064 | 12.557 |
| extra | ids | column | contact-switch | 72 | 72 | 72 | 318.1 | 2.130 | 8.415 | 11.713 |
| extra | ids | column | retire | 72 | 72 | 72 | 244.8 | 1.894 | 8.550 | 15.402 |
| extra | ids | column | contact-retire | 72 | 72 | 72 | 303.9 | 1.786 | 7.063 | 16.350 |
| extra | http | column | contact-retire | 72 | 72 | 72 | 237.1 | 2.774 | 11.020 | 15.114 |
| extra | http | column | contact-bits | 72 | 72 | 72 | 221.1 | 2.990 | 12.611 | 13.372 |
| extra | http | column | contact-fold | 72 | 72 | 72 | 213.4 | 3.439 | 11.648 | 13.726 |
| extra | http | column | contact-switch | 72 | 72 | 72 | 222.5 | 3.139 | 11.001 | 12.835 |
| extra | http | column | retire | 72 | 72 | 72 | 204.3 | 3.139 | 12.013 | 32.621 |
| extra | http | row | contact-fold | 72 | 72 | 72 | 203.9 | 3.117 | 12.029 | 12.932 |
| extra | http | row | contact-switch | 72 | 72 | 72 | 168.3 | 3.560 | 12.110 | 97.995 |
| extra | http | row | retire | 72 | 72 | 72 | 250.3 | 2.898 | 9.711 | 10.061 |
| extra | http | row | contact-retire | 72 | 72 | 72 | 223.1 | 3.214 | 11.404 | 12.710 |
| extra | http | row | contact-bits | 72 | 72 | 72 | 201.0 | 3.352 | 13.479 | 17.945 |

## Within-block comparisons

For each label and block take the left median over the right median across
four timed requests per plan. Values above one favor the right. Block columns
are geometric means. Losses are slower right-hand label-blocks. Worst gives
the minimum ratio and its label/block. These are local sequential trials.

| Panel | Mode | Sweep | Left | Right | Block0 | Block1 | Losses | Total | Worst | Label/block |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| original | ids | row | retire | contact-retire | 1.107 | 1.056 | 54 | 144 | 0.552 | members-04/0 |
| original | ids | row | contact-retire | contact-bits | 0.948 | 0.844 | 108 | 144 | 0.472 | sibling-17/0 |
| original | ids | row | contact-bits | contact-fold | 0.997 | 0.906 | 102 | 144 | 0.499 | members-06/0 |
| original | ids | row | contact-fold | contact-switch | 1.008 | 1.141 | 37 | 144 | 0.396 | members-03/0 |
| original | ids | row | contact-bits | contact-switch | 1.004 | 1.034 | 52 | 144 | 0.345 | members-03/0 |
| original | ids | row | retire | contact-switch | 1.054 | 0.922 | 84 | 144 | 0.401 | members-03/0 |
| original | ids | column | retire | contact-retire | 1.109 | 1.037 | 62 | 144 | 0.533 | members-05/1 |
| original | ids | column | contact-retire | contact-bits | 0.927 | 0.761 | 107 | 144 | 0.483 | members-06/0 |
| original | ids | column | contact-bits | contact-fold | 1.022 | 0.914 | 78 | 144 | 0.543 | class-05-parent/0 |
| original | ids | column | contact-fold | contact-switch | 0.929 | 1.204 | 61 | 144 | 0.575 | sibling-10/0 |
| original | ids | column | contact-bits | contact-switch | 0.949 | 1.101 | 69 | 144 | 0.517 | class-07-grand/0 |
| original | ids | column | retire | contact-switch | 0.975 | 0.870 | 93 | 144 | 0.442 | sibling-31/0 |
| original | http | column | retire | contact-retire | 0.757 | 1.005 | 94 | 144 | 0.268 | sibling-20/0 |
| original | http | column | contact-retire | contact-bits | 0.881 | 0.958 | 96 | 144 | 0.340 | sibling-28/0 |
| original | http | column | contact-bits | contact-fold | 1.119 | 1.068 | 53 | 144 | 0.651 | sibling-12/0 |
| original | http | column | contact-fold | contact-switch | 1.107 | 0.925 | 75 | 144 | 0.545 | zone-03/0 |
| original | http | column | contact-bits | contact-switch | 1.238 | 0.988 | 53 | 144 | 0.535 | sibling-30/1 |
| original | http | column | retire | contact-switch | 0.826 | 0.951 | 92 | 144 | 0.425 | zone-02/0 |
| original | http | row | retire | contact-retire | 0.975 | 1.021 | 75 | 144 | 0.289 | sibling-30/1 |
| original | http | row | contact-retire | contact-bits | 0.853 | 1.010 | 91 | 144 | 0.432 | sibling-15/0 |
| original | http | row | contact-bits | contact-fold | 1.124 | 1.010 | 55 | 144 | 0.572 | class-02-parent/0 |
| original | http | row | contact-fold | contact-switch | 0.983 | 0.973 | 81 | 144 | 0.574 | members-05/1 |
| original | http | row | contact-bits | contact-switch | 1.105 | 0.983 | 65 | 144 | 0.660 | members-04/0 |
| original | http | row | retire | contact-switch | 0.919 | 1.014 | 83 | 144 | 0.462 | members-05/1 |
| extra | ids | row | retire | contact-retire | 1.014 | 0.932 | 11 | 18 | 0.738 | members-01-inverse/0 |
| extra | ids | row | contact-retire | contact-bits | 0.920 | 0.903 | 14 | 18 | 0.431 | zone-01-inverse/0 |
| extra | ids | row | contact-bits | contact-fold | 1.028 | 0.721 | 14 | 18 | 0.447 | members-01-bag/1 |
| extra | ids | row | contact-fold | contact-switch | 0.962 | 1.417 | 6 | 18 | 0.729 | class-02-grand-inverse/0 |
| extra | ids | row | contact-bits | contact-switch | 0.989 | 1.022 | 9 | 18 | 0.608 | class-02-grand-inverse/0 |
| extra | ids | row | retire | contact-switch | 0.922 | 0.861 | 13 | 18 | 0.453 | class-02-grand-inverse/0 |
| extra | ids | column | retire | contact-retire | 1.018 | 1.038 | 11 | 18 | 0.805 | zone-01-bag/0 |
| extra | ids | column | contact-retire | contact-bits | 0.958 | 0.784 | 13 | 18 | 0.501 | triangles-closure/1 |
| extra | ids | column | contact-bits | contact-fold | 1.106 | 0.904 | 9 | 18 | 0.615 | class-01-parent-inverse/1 |
| extra | ids | column | contact-fold | contact-switch | 0.940 | 1.194 | 6 | 18 | 0.780 | class-01-parent-bag/0 |
| extra | ids | column | contact-bits | contact-switch | 1.039 | 1.079 | 9 | 18 | 0.756 | members-01-inverse/0 |
| extra | ids | column | retire | contact-switch | 1.013 | 0.879 | 14 | 18 | 0.658 | zone-01-bag/1 |
| extra | http | column | retire | contact-retire | 0.969 | 1.061 | 7 | 18 | 0.521 | class-02-grand-inverse/0 |
| extra | http | column | contact-retire | contact-bits | 0.792 | 1.087 | 12 | 18 | 0.582 | zone-01-inverse/0 |
| extra | http | column | contact-bits | contact-fold | 1.033 | 0.891 | 12 | 18 | 0.693 | zone-01-inverse/1 |
| extra | http | column | contact-fold | contact-switch | 1.030 | 1.012 | 7 | 18 | 0.636 | triangles-closure/0 |
| extra | http | column | contact-bits | contact-switch | 1.064 | 0.902 | 10 | 18 | 0.757 | zone-01-inverse/1 |
| extra | http | column | retire | contact-switch | 0.817 | 1.040 | 12 | 18 | 0.528 | zone-01-inverse/0 |
| extra | http | row | retire | contact-retire | 0.902 | 0.936 | 11 | 18 | 0.604 | members-01-inverse/1 |
| extra | http | row | contact-retire | contact-bits | 0.901 | 1.011 | 11 | 18 | 0.519 | members-01-inverse/0 |
| extra | http | row | contact-bits | contact-fold | 1.068 | 1.019 | 9 | 18 | 0.841 | class-02-grand-inverse/0 |
| extra | http | row | contact-fold | contact-switch | 1.026 | 0.951 | 8 | 18 | 0.653 | members-01-bag/1 |
| extra | http | row | contact-bits | contact-switch | 1.096 | 0.969 | 8 | 18 | 0.793 | members-01-bag/1 |
| extra | http | row | retire | contact-switch | 0.890 | 0.917 | 11 | 18 | 0.587 | class-02-grand-inverse/1 |
