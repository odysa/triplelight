# Ordering tied prefixes · complete results

See the [measurement rules](METHOD.md) and [interpretation](README.md). All twelve queries are reused. Crossings means the two nonuniform declines, stridelate and fringelate. Scatter means those two plus strideok and fringeok. These nested sets use the same clocks as the corresponding primary cohort rows. The secondary cohort is separate. Only process measurements cover both cohorts and passes.

## Observed diagnostic work

Counters agree across APIs and diagnostic passes. Hits count matched endpoint pairs. Uniform counts those with constant complete order words on each side. T and S show packed runs / distribution passes. Packed runs equaled weighted pushes on this panel. Z either emitted directly or recovered by packing. B and D show final runs / mixed groups. For D, zero bins means comparison sorting. A blank diagnostic bin count on capacity recovery is shown as n/a. The final column contains independent model predictions of queued positions / peak live records. Timed calls had no traces.

| Query | Candidates | Inner | Hits | Uniform | Rows | T and S | Z | B and D | D bins | Model queue |
|---|---|---|---|---|---|---|---|---|---|---|
| strideok | 524288 | 128 | 256 | 160 | 16384 | 5536 / 4 | direct | 256 / 0 | 2116 | 448 / 32 |
| stridelate | 524288 | 128 | 256 | 160 | 16384 | 5536 / 4 | recovered | 256 / 0 | 2116 | 448 / 32 |
| fringeok | 450560 | 128 | 2560 | 640 | 12160 | 7040 / 4 | direct | 768 / 176 | 1849 | 2432 / 48 |
| fringelate | 450560 | 128 | 2560 | 640 | 12160 | 7040 / 4 | recovered | 770 / 176 | 1849 | 2450 / 50 |
| singleok | 130048 | 127 | 16256 | 16256 | 16256 | 16256 / 3 | direct | 2032 / 0 | 0 | 2032 / 127 |
| tightwide | 524256 | 129 | 513 | 513 | 16377 | 513 / 3 | recovered | recovered | n/a | n/a |
| ridgeok | 131072 | 128 | 1024 | 1024 | 16384 | 1024 / 3 | direct | 1024 / 0 | 0 | 1024 / 128 |
| ridgelate | 131072 | 128 | 1024 | 1024 | 16384 | 1024 / 4 | recovered | 1024 / 0 | 0 | 1024 / 128 |
| foldok | 131072 | 128 | 512 | 512 | 8192 | 512 / 2 | direct | 512 / 0 | 0 | 1024 / 64 |
| foldlate | 131072 | 128 | 512 | 512 | 8192 | 512 / 4 | recovered | 512 / 0 | 0 | 1024 / 64 |
| denseok | 27648 | 128 | 6784 | 6784 | 20352 | 6784 / 3 | direct | 1024 / 8 | 0 | 1024 / 128 |
| denselate | 27648 | 128 | 6784 | 6784 | 20352 | 6784 / 4 | recovered | 1024 / 8 | 0 | 1024 / 128 |

The packed run and band run columns measure different stages. The latter allow coalescing projected values once relative order is fixed. Both strategies still expand all logical row occurrences. A head-to-head comparison of these counters alone cannot establish a speedup.

## All registered contrasts

Lower than one favors the numerator. Overall covers all six requests in the named cohort. Legal and declined refer to Z eligibility. The four nonuniform requests and their legal and declined halves overlap the other primary sets. Each value is the geometric mean of 60 matched ratios of total query clocks within a block. Each individual request uses the same calculation on that request alone.

### Primary timing ratios

| Set or query | API | B/T | D/B | B/Z | D/T | D/Z | Z/T | S/T | B/S | D/S | Z/S |
|---|---|---|---|---|---|---|---|---|---|---|---|
| overall | Rust first | 0.997009 | 0.959444 | 0.984228 | 0.956574 | 0.944312 | 1.012985 | 1.000645 | 0.996366 | 0.955958 | 1.012332 |
| overall | Rust repeat | 0.994953 | 0.938683 | 0.976670 | 0.933945 | 0.916783 | 1.018720 | 1.007367 | 0.987677 | 0.927115 | 1.011270 |
| overall | HTTP first | 0.971247 | 0.986229 | 0.959152 | 0.957872 | 0.945944 | 1.012609 | 0.980425 | 0.990639 | 0.976997 | 1.032827 |
| overall | HTTP repeat | 0.966974 | 0.981815 | 0.978958 | 0.949390 | 0.961156 | 0.987759 | 0.983850 | 0.982847 | 0.964974 | 1.003973 |
| legal | Rust first | 0.970063 | 0.966678 | 1.017940 | 0.937738 | 0.984020 | 0.952966 | 1.003344 | 0.966830 | 0.934613 | 0.949790 |
| legal | Rust repeat | 0.966757 | 0.937804 | 1.011758 | 0.906629 | 0.948831 | 0.955522 | 1.010264 | 0.956936 | 0.897418 | 0.945815 |
| legal | HTTP first | 0.956843 | 0.998974 | 0.967145 | 0.955861 | 0.966153 | 0.989348 | 0.970976 | 0.985444 | 0.984433 | 1.018920 |
| legal | HTTP repeat | 0.950099 | 0.978800 | 0.997532 | 0.929957 | 0.976385 | 0.952450 | 0.971951 | 0.977517 | 0.956794 | 0.979936 |
| declined | Rust first | 1.029513 | 0.949931 | 0.947740 | 0.977967 | 0.900288 | 1.086283 | 0.998419 | 1.031143 | 0.979515 | 1.088002 |
| declined | Rust repeat | 1.025647 | 0.941225 | 0.939519 | 0.965364 | 0.884299 | 1.091672 | 1.004002 | 1.021559 | 0.961517 | 1.087321 |
| declined | HTTP first | 0.986295 | 0.975983 | 0.951382 | 0.962607 | 0.928532 | 1.036697 | 0.994384 | 0.991866 | 0.968044 | 1.042553 |
| declined | HTTP repeat | 0.988962 | 0.987045 | 0.958074 | 0.976150 | 0.945662 | 1.032240 | 1.002459 | 0.986536 | 0.973755 | 1.029707 |
| nonuniform | Rust first | 1.030355 | 0.934013 | 0.965180 | 0.962365 | 0.901491 | 1.067526 | 1.001337 | 1.028979 | 0.961080 | 1.066101 |
| nonuniform | Rust repeat | 1.030411 | 0.917282 | 0.961868 | 0.945177 | 0.882304 | 1.071261 | 1.010249 | 1.019958 | 0.935589 | 1.060393 |
| nonuniform | HTTP first | 0.983623 | 0.971446 | 0.965428 | 0.955536 | 0.937861 | 1.018847 | 0.980451 | 1.003235 | 0.974588 | 1.039161 |
| nonuniform | HTTP repeat | 0.953316 | 0.991209 | 0.952596 | 0.944935 | 0.944222 | 1.000755 | 0.965555 | 0.987324 | 0.978644 | 1.036456 |
| nonuniform_legal | Rust first | 1.024957 | 0.936816 | 1.006191 | 0.960196 | 0.942616 | 1.018650 | 1.002567 | 1.022332 | 0.957737 | 1.016042 |
| nonuniform_legal | Rust repeat | 1.036478 | 0.912483 | 1.013776 | 0.945769 | 0.925054 | 1.022393 | 1.018758 | 1.017394 | 0.928354 | 1.003568 |
| nonuniform_legal | HTTP first | 0.972919 | 0.982115 | 0.984096 | 0.955519 | 0.966496 | 0.988643 | 0.964406 | 1.008828 | 0.990785 | 1.025131 |
| nonuniform_legal | HTTP repeat | 0.931545 | 0.987128 | 0.969496 | 0.919555 | 0.957017 | 0.960855 | 0.949903 | 0.980674 | 0.968051 | 1.011529 |
| nonuniform_declined | Rust first | 1.037099 | 0.928710 | 0.926001 | 0.963164 | 0.859987 | 1.119976 | 1.002244 | 1.034777 | 0.961008 | 1.117468 |
| nonuniform_declined | Rust repeat | 1.021409 | 0.924427 | 0.912106 | 0.944218 | 0.843175 | 1.119836 | 1.001662 | 1.019714 | 0.942651 | 1.117977 |
| nonuniform_declined | HTTP first | 0.990711 | 0.967408 | 0.941494 | 0.958422 | 0.910809 | 1.052275 | 1.001699 | 0.989030 | 0.956796 | 1.050490 |
| nonuniform_declined | HTTP repeat | 0.988056 | 0.993022 | 0.936115 | 0.981161 | 0.929583 | 1.055485 | 0.994771 | 0.993249 | 0.986318 | 1.061033 |
| strideok | Rust first | 1.011142 | 0.942049 | 1.012831 | 0.952546 | 0.954137 | 0.998332 | 1.014668 | 0.996525 | 0.938776 | 0.983901 |
| strideok | Rust repeat | 1.007519 | 0.930933 | 0.999329 | 0.937932 | 0.930308 | 1.008195 | 1.029785 | 0.978378 | 0.910804 | 0.979035 |
| strideok | HTTP first | 0.927595 | 1.039855 | 0.964229 | 0.964564 | 1.002658 | 0.962007 | 0.967001 | 0.959249 | 0.997480 | 0.994836 |
| strideok | HTTP repeat | 0.915462 | 0.978499 | 0.964310 | 0.895778 | 0.943576 | 0.949344 | 0.969477 | 0.944284 | 0.923980 | 0.979232 |
| stridelate | Rust first | 1.023669 | 0.930982 | 0.917569 | 0.953018 | 0.854240 | 1.115632 | 0.998815 | 1.024884 | 0.954148 | 1.116955 |
| stridelate | Rust repeat | 1.006741 | 0.928572 | 0.913194 | 0.934832 | 0.847966 | 1.102440 | 1.005943 | 1.000794 | 0.929309 | 1.095927 |
| stridelate | HTTP first | 0.994316 | 0.980151 | 0.953606 | 0.974579 | 0.934678 | 1.042690 | 0.991121 | 1.003223 | 0.983310 | 1.052031 |
| stridelate | HTTP repeat | 0.971035 | 0.986249 | 0.935515 | 0.957682 | 0.922651 | 1.037968 | 0.994716 | 0.976193 | 0.962769 | 1.043482 |
| fringeok | Rust first | 1.035038 | 0.926818 | 1.001326 | 0.959293 | 0.928048 | 1.033667 | 0.992739 | 1.042609 | 0.966309 | 1.041228 |
| fringeok | Rust repeat | 1.053259 | 0.903505 | 1.019730 | 0.951624 | 0.921331 | 1.032880 | 1.009254 | 1.043602 | 0.942899 | 1.023409 |
| fringeok | HTTP first | 1.019174 | 0.930390 | 1.002348 | 0.948229 | 0.932574 | 1.016787 | 0.971324 | 1.049263 | 0.976224 | 1.046805 |
| fringeok | HTTP repeat | 0.959708 | 0.987455 | 0.974905 | 0.947669 | 0.962675 | 0.984412 | 0.939477 | 1.021534 | 1.008719 | 1.047830 |
| fringelate | Rust first | 1.046268 | 0.926889 | 0.932114 | 0.969774 | 0.863966 | 1.122469 | 1.006284 | 1.039734 | 0.963718 | 1.115459 |
| fringelate | Rust repeat | 1.032776 | 0.921058 | 0.911206 | 0.951246 | 0.839274 | 1.133416 | 0.998021 | 1.034824 | 0.953133 | 1.135664 |
| fringelate | HTTP first | 0.984172 | 0.958928 | 0.922572 | 0.943751 | 0.884680 | 1.066771 | 1.011145 | 0.973324 | 0.933348 | 1.055012 |
| fringelate | HTTP repeat | 1.009017 | 0.992823 | 0.939922 | 1.001775 | 0.933177 | 1.073511 | 0.998299 | 1.010736 | 1.003482 | 1.075340 |
| singleok | Rust first | 0.891382 | 1.017993 | 1.029700 | 0.907421 | 1.048228 | 0.865671 | 1.009390 | 0.883090 | 0.898980 | 0.857618 |
| singleok | Rust repeat | 0.854767 | 0.988922 | 1.004548 | 0.845298 | 0.993420 | 0.850898 | 0.996635 | 0.857653 | 0.848152 | 0.853770 |
| singleok | HTTP first | 0.937213 | 1.023095 | 0.956484 | 0.958858 | 0.978575 | 0.979852 | 0.996022 | 0.940955 | 0.962687 | 0.983765 |
| singleok | HTTP repeat | 0.978603 | 0.973904 | 1.040987 | 0.953066 | 1.013822 | 0.940072 | 1.018694 | 0.960645 | 0.935576 | 0.922821 |
| tightwide | Rust first | 1.013013 | 1.000163 | 0.998384 | 1.013178 | 0.998547 | 1.014653 | 0.992952 | 1.020203 | 1.020369 | 1.021854 |
| tightwide | Rust repeat | 1.035152 | 0.981432 | 1.012136 | 1.015932 | 0.993343 | 1.022740 | 1.008937 | 1.025983 | 1.006933 | 1.013681 |
| tightwide | HTTP first | 0.972975 | 0.992153 | 0.970337 | 0.965340 | 0.962723 | 1.002718 | 0.984128 | 0.988667 | 0.980909 | 1.018890 |
| tightwide | HTTP repeat | 0.985709 | 0.981627 | 1.006564 | 0.967599 | 0.988070 | 0.979282 | 1.009870 | 0.976075 | 0.958142 | 0.969710 |

### Primary losses out of 60 blocks

Counts use strict comparisons on integer durations. A suffix such as + 1t denotes one additional exact tie. The export retains both clocks and positions for each individual loss and group loss.

| Set or query | API | B/T | D/B | B/Z | D/T | D/Z | Z/T | S/T | B/S | D/S | Z/S |
|---|---|---|---|---|---|---|---|---|---|---|---|
| overall | Rust first | 30 | 12 | 17 | 14 | 7 | 36 | 34 | 23 | 10 | 36 |
| overall | Rust repeat | 18 | 3 | 9 | 1 | 1 | 46 | 32 | 14 | 1 | 39 |
| overall | HTTP first | 21 | 30 | 26 | 23 | 19 | 34 | 32 | 24 | 25 | 37 |
| overall | HTTP repeat | 30 | 21 | 19 | 21 | 16 | 33 | 33 | 25 | 19 | 30 |
| legal | Rust first | 16 | 17 | 36 | 9 | 15 | 14 | 36 | 13 | 10 | 11 |
| legal | Rust repeat | 6 | 5 | 32 | 1 | 5 | 6 | 32 | 7 | 1 | 3 |
| legal | HTTP first | 23 | 32 | 29 | 23 | 25 | 31 | 28 | 24 | 25 | 30 |
| legal | HTTP repeat | 21 | 24 | 27 | 18 | 20 | 18 | 28 | 20 | 18 | 22 |
| declined | Rust first | 44 | 13 | 9 | 22 | 4 | 52 | 35 | 41 | 23 | 55 |
| declined | Rust repeat | 47 | 3 | 3 | 9 | 1 | 60 | 29 | 45 | 8 | 59 |
| declined | HTTP first | 29 | 29 | 17 | 25 | 16 | 41 | 37 | 25 | 28 | 40 |
| declined | HTTP repeat | 34 | 21 | 19 | 27 | 17 | 44 | 32 | 28 | 25 | 37 |
| nonuniform | Rust first | 46 | 6 | 15 | 13 | 3 | 52 | 32 | 43 | 11 | 55 |
| nonuniform | Rust repeat | 44 | 1 | 7 | 1 | 1 | 60 | 35 | 35 | 1 | 58 |
| nonuniform | HTTP first | 26 | 27 | 25 | 24 | 17 | 35 | 30 | 29 | 26 | 35 |
| nonuniform | HTTP repeat | 24 | 25 | 17 | 21 | 13 | 37 | 29 | 28 | 21 | 45 |
| nonuniform_legal | Rust first | 39 | 7 | 34 | 13 | 9 | 34 | 35 | 39 | 10 | 34 |
| nonuniform_legal | Rust repeat | 45 | 1 | 30 | 7 | 3 | 42 | 32 | 34 | 2 | 37 |
| nonuniform_legal | HTTP first | 29 | 24 | 27 | 23 | 26 | 29 | 28 | 31 | 27 | 32 |
| nonuniform_legal | HTTP repeat | 25 | 26 | 21 | 20 | 16 | 30 | 25 | 26 | 19 | 38 |
| nonuniform_declined | Rust first | 44 | 7 | 8 | 17 | 2 | 56 | 33 | 37 | 14 | 58 |
| nonuniform_declined | Rust repeat | 38 | 2 | 1 | 3 | 1 | 60 | 33 | 43 | 6 | 59 |
| nonuniform_declined | HTTP first | 28 | 25 | 16 | 27 | 20 | 47 | 36 | 25 | 24 | 39 |
| nonuniform_declined | HTTP repeat | 33 | 24 | 16 | 29 | 15 | 48 | 31 | 26 | 27 | 46 |
| strideok | Rust first | 29 | 12 | 39 | 13 | 17 | 24 | 31 | 32 | 9 | 22 |
| strideok | Rust repeat | 31 | 7 | 34 | 10 | 12 | 33 | 38 | 22 | 8 | 22 |
| strideok | HTTP first | 27 | 36 | 23 | 31 | 29 | 30 | 36 | 26 | 25 | 27 |
| strideok | HTTP repeat | 30 | 17 | 24 | 17 | 14 | 29 | 34 | 23 | 15 | 32 |
| stridelate | Rust first | 35 | 14 | 12 | 18 | 3 | 53 | 31 | 30 | 13 | 53 |
| stridelate | Rust repeat | 33 | 4 | 1 | 5 | 1 | 60 | 30 | 32 | 6 | 57 |
| stridelate | HTTP first | 27 | 29 | 23 | 27 | 20 | 39 | 34 | 27 | 28 | 37 |
| stridelate | HTTP repeat | 28 | 25 | 22 | 22 | 14 | 41 | 31 | 27 | 24 | 40 |
| fringeok | Rust first | 38 | 12 | 31 | 18 | 11 | 40 | 29 | 44 | 20 | 41 |
| fringeok | Rust repeat | 48 | 3 | 34 | 12 | 6 | 40 | 33 | 42 | 10 | 42 |
| fringeok | HTTP first | 33 | 21 | 33 | 19 | 17 | 31 | 25 | 35 | 22 | 37 |
| fringeok | HTTP repeat | 30 | 25 | 26 | 24 | 20 | 35 | 20 | 35 | 27 | 38 |
| fringelate | Rust first | 45 | 11 | 9 | 23 | 2 | 55 | 32 | 42 | 19 | 57 |
| fringelate | Rust repeat | 46 | 6 | 3 | 8 | 1 | 59 | 33 | 48 | 11 | 58 |
| fringelate | HTTP first | 31 | 21 | 14 | 28 | 13 | 41 | 34 | 27 | 23 | 39 |
| fringelate | HTTP repeat | 36 | 23 | 16 | 35 | 14 | 49 | 34 | 34 | 27 | 45 |
| singleok | Rust first | 6 | 31 | 32 | 11 | 35 | 2 | 33 | 8 | 10 | 7 |
| singleok | Rust repeat | 2 | 28 | 32 | 1 | 29 | 0 | 26 | 3 | 1 | 2 |
| singleok | HTTP first | 21 | 33 | 30 | 23 | 30 | 24 | 28 | 19 | 19 | 23 |
| singleok | HTTP repeat | 20 | 27 | 35 | 22 | 31 | 15 | 32 | 19 | 18 | 12 |
| tightwide | Rust first | 36 | 32 | 25 | 32 | 30 | 37 | 30 | 35 | 39 | 36 |
| tightwide | Rust repeat | 44 | 28 | 35 | 39 | 31 | 38 | 34 | 42 | 33 | 38 |
| tightwide | HTTP first | 27 | 29 | 27 | 26 | 24 | 29 | 32 | 27 | 27 | 32 |
| tightwide | HTTP repeat | 31 | 28 | 35 | 26 | 29 | 26 | 29 | 32 | 27 | 25 |

### Primary calibration against both weighted processes

Each triple counts faster than both / slower than both / between or tied. The three counts sum to 60. Spread is the geometric mean of max(S/T, T/S) within a block. This describes control variation and supplies no decision threshold.

| Set or query | API | S/T | Spread | B | D | Z |
|---|---|---|---|---|---|---|
| overall | Rust first | 1.000645 | 1.047827 | 23 / 16 / 21 | 41 / 5 / 14 | 16 / 28 / 16 |
| overall | Rust repeat | 1.007367 | 1.027492 | 38 / 10 / 12 | 59 / 1 / 0 | 8 / 33 / 19 |
| overall | HTTP first | 0.980425 | 1.092753 | 31 / 16 / 13 | 27 / 15 / 18 | 14 / 25 / 21 |
| overall | HTTP repeat | 0.983850 | 1.096860 | 23 / 18 / 19 | 30 / 10 / 20 | 18 / 21 / 21 |
| legal | Rust first | 1.003344 | 1.056002 | 40 / 9 / 11 | 48 / 7 / 5 | 42 / 7 / 11 |
| legal | Rust repeat | 1.010264 | 1.030137 | 50 / 3 / 7 | 59 / 1 / 0 | 53 / 2 / 5 |
| legal | HTTP first | 0.970976 | 1.099874 | 30 / 17 / 13 | 28 / 16 / 16 | 22 / 23 / 15 |
| legal | HTTP repeat | 0.971951 | 1.112558 | 34 / 15 / 11 | 35 / 11 / 14 | 32 / 12 / 16 |
| declined | Rust first | 0.998419 | 1.061697 | 7 / 32 / 21 | 29 / 14 / 17 | 1 / 48 / 11 |
| declined | Rust repeat | 1.004002 | 1.031749 | 4 / 36 / 20 | 47 / 4 / 9 | 0 / 59 / 1 |
| declined | HTTP first | 0.994384 | 1.110583 | 24 / 18 / 18 | 25 / 18 / 17 | 12 / 33 / 15 |
| declined | HTTP repeat | 1.002459 | 1.162441 | 16 / 18 / 26 | 23 / 15 / 22 | 10 / 31 / 19 |
| nonuniform | Rust first | 1.001337 | 1.041145 | 5 / 34 / 21 | 44 / 8 / 8 | 1 / 48 / 11 |
| nonuniform | Rust repeat | 1.010249 | 1.028309 | 9 / 28 / 23 | 59 / 1 / 0 | 0 / 58 / 2 |
| nonuniform | HTTP first | 0.980451 | 1.108296 | 25 / 20 / 15 | 27 / 17 / 16 | 15 / 25 / 20 |
| nonuniform | HTTP repeat | 0.965555 | 1.112267 | 24 / 16 / 20 | 27 / 9 / 24 | 12 / 34 / 14 |
| nonuniform_legal | Rust first | 1.002567 | 1.058100 | 11 / 29 / 20 | 42 / 5 / 13 | 18 / 26 / 16 |
| nonuniform_legal | Rust repeat | 1.018758 | 1.038138 | 13 / 32 / 15 | 53 / 2 / 5 | 10 / 29 / 21 |
| nonuniform_legal | HTTP first | 0.964406 | 1.136112 | 23 / 23 / 14 | 25 / 15 / 20 | 20 / 21 / 19 |
| nonuniform_legal | HTTP repeat | 0.949903 | 1.164433 | 24 / 15 / 21 | 30 / 9 / 21 | 13 / 21 / 26 |
| nonuniform_declined | Rust first | 1.002244 | 1.051093 | 9 / 30 / 21 | 39 / 10 / 11 | 1 / 55 / 4 |
| nonuniform_declined | Rust repeat | 1.001662 | 1.032817 | 10 / 31 / 19 | 53 / 2 / 5 | 0 / 59 / 1 |
| nonuniform_declined | HTTP first | 1.001699 | 1.142296 | 24 / 17 / 19 | 28 / 19 / 13 | 7 / 33 / 20 |
| nonuniform_declined | HTTP repeat | 0.994771 | 1.142068 | 19 / 18 / 23 | 19 / 15 / 26 | 6 / 40 / 14 |
| strideok | Rust first | 1.014668 | 1.059654 | 22 / 23 / 15 | 45 / 7 / 8 | 28 / 14 / 18 |
| strideok | Rust repeat | 1.029785 | 1.059255 | 24 / 17 / 19 | 47 / 5 / 8 | 23 / 18 / 19 |
| strideok | HTTP first | 0.967001 | 1.168332 | 24 / 17 / 19 | 22 / 18 / 20 | 20 / 17 / 23 |
| strideok | HTTP repeat | 0.969477 | 1.227210 | 22 / 15 / 23 | 39 / 11 / 10 | 20 / 21 / 19 |
| stridelate | Rust first | 0.998815 | 1.081287 | 16 / 21 / 23 | 39 / 10 / 11 | 2 / 48 / 10 |
| stridelate | Rust repeat | 1.005943 | 1.043830 | 20 / 25 / 15 | 51 / 2 / 7 | 0 / 57 / 3 |
| stridelate | HTTP first | 0.991121 | 1.211646 | 22 / 16 / 22 | 25 / 20 / 15 | 9 / 25 / 26 |
| stridelate | HTTP repeat | 0.994716 | 1.188626 | 22 / 17 / 21 | 28 / 14 / 18 | 9 / 30 / 21 |
| fringeok | Rust first | 0.992739 | 1.087124 | 9 / 31 / 20 | 33 / 11 / 16 | 8 / 29 / 23 |
| fringeok | Rust repeat | 1.009254 | 1.045512 | 7 / 37 / 16 | 43 / 5 / 12 | 11 / 33 / 16 |
| fringeok | HTTP first | 0.971324 | 1.128093 | 20 / 28 / 12 | 34 / 15 / 11 | 16 / 24 / 20 |
| fringeok | HTTP repeat | 0.939477 | 1.135150 | 20 / 25 / 15 | 27 / 18 / 15 | 14 / 27 / 19 |
| fringelate | Rust first | 1.006284 | 1.059701 | 7 / 34 / 19 | 33 / 15 / 12 | 1 / 53 / 6 |
| fringelate | Rust repeat | 0.998021 | 1.044153 | 7 / 41 / 12 | 45 / 4 / 11 | 1 / 58 / 1 |
| fringelate | HTTP first | 1.011145 | 1.136027 | 20 / 18 / 22 | 26 / 17 / 17 | 12 / 32 / 16 |
| fringelate | HTTP repeat | 0.998299 | 1.137317 | 15 / 25 / 20 | 18 / 20 / 22 | 6 / 40 / 14 |
| singleok | Rust first | 1.009390 | 1.097956 | 51 / 5 / 4 | 47 / 8 / 5 | 52 / 1 / 7 |
| singleok | Rust repeat | 0.996635 | 1.044048 | 56 / 1 / 3 | 59 / 1 / 0 | 58 / 0 / 2 |
| singleok | HTTP first | 0.996022 | 1.130445 | 32 / 12 / 16 | 34 / 16 / 10 | 30 / 17 / 13 |
| singleok | HTTP repeat | 1.018694 | 1.155621 | 33 / 12 / 15 | 34 / 14 / 12 | 40 / 7 / 13 |
| tightwide | Rust first | 0.992952 | 1.131499 | 10 / 21 / 29 | 14 / 25 / 21 | 8 / 21 / 31 |
| tightwide | Rust repeat | 1.008937 | 1.054563 | 5 / 31 / 24 | 14 / 26 / 20 | 15 / 31 / 14 |
| tightwide | HTTP first | 0.984128 | 1.165674 | 23 / 17 / 20 | 23 / 16 / 21 | 21 / 22 / 17 |
| tightwide | HTTP repeat | 1.009870 | 1.244399 | 19 / 22 / 19 | 23 / 16 / 21 | 25 / 16 / 19 |

### Secondary timing ratios

| Set or query | API | B/T | D/B | B/Z | D/T | D/Z | Z/T | S/T | B/S | D/S | Z/S |
|---|---|---|---|---|---|---|---|---|---|---|---|
| overall | Rust first | 0.956117 | 0.997228 | 0.912319 | 0.953467 | 0.909790 | 1.048007 | 1.001759 | 0.954438 | 0.951792 | 1.046167 |
| overall | Rust repeat | 0.957616 | 1.006190 | 0.932127 | 0.963544 | 0.937897 | 1.027345 | 1.005034 | 0.952820 | 0.958718 | 1.022200 |
| overall | HTTP first | 0.963431 | 1.026472 | 0.921082 | 0.988934 | 0.945465 | 1.045977 | 1.005936 | 0.957746 | 0.983099 | 1.039805 |
| overall | HTTP repeat | 1.002341 | 0.938373 | 1.005798 | 0.940570 | 0.943814 | 0.996563 | 0.992982 | 1.009425 | 0.947217 | 1.003606 |
| legal | Rust first | 0.979628 | 0.985667 | 0.959022 | 0.965588 | 0.945277 | 1.021487 | 1.016665 | 0.963570 | 0.949760 | 1.004743 |
| legal | Rust repeat | 0.966621 | 1.005541 | 1.018768 | 0.971977 | 1.024413 | 0.948814 | 1.004848 | 0.961958 | 0.967288 | 0.944236 |
| legal | HTTP first | 0.955856 | 1.042760 | 0.921808 | 0.996729 | 0.961225 | 1.036937 | 0.979076 | 0.976284 | 1.018030 | 1.059097 |
| legal | HTTP repeat | 0.976468 | 0.936743 | 1.003315 | 0.914700 | 0.939849 | 0.973241 | 0.961652 | 1.015407 | 0.951176 | 1.012052 |
| declined | Rust first | 0.933149 | 1.008344 | 0.887242 | 0.940935 | 0.894645 | 1.051741 | 0.987581 | 0.944883 | 0.952767 | 1.064966 |
| declined | Rust repeat | 0.948623 | 1.006087 | 0.858434 | 0.954397 | 0.863659 | 1.105062 | 1.004327 | 0.944536 | 0.950285 | 1.100301 |
| declined | HTTP first | 0.959090 | 1.019517 | 0.915559 | 0.977808 | 0.933427 | 1.047546 | 1.030456 | 0.930744 | 0.948909 | 1.016585 |
| declined | HTTP repeat | 1.025071 | 0.946306 | 1.002417 | 0.970030 | 0.948593 | 1.022599 | 1.026131 | 0.998966 | 0.945327 | 0.996557 |
| ridgeok | Rust first | 1.042378 | 1.018287 | 0.970815 | 1.061440 | 0.988569 | 1.073714 | 1.032106 | 1.009953 | 1.028422 | 1.040314 |
| ridgeok | Rust repeat | 1.049846 | 1.003798 | 1.034532 | 1.053834 | 1.038462 | 1.014803 | 0.992844 | 1.057413 | 1.061429 | 1.022117 |
| ridgeok | HTTP first | 1.025817 | 1.071043 | 0.953789 | 1.098694 | 1.021549 | 1.075518 | 1.017439 | 1.008234 | 1.079862 | 1.057083 |
| ridgeok | HTTP repeat | 0.927969 | 1.028429 | 0.998610 | 0.954350 | 1.026999 | 0.929260 | 0.935270 | 0.992193 | 1.020400 | 0.993574 |
| ridgelate | Rust first | 1.035636 | 0.995031 | 0.971874 | 1.030490 | 0.967045 | 1.065607 | 1.000867 | 1.034739 | 1.029597 | 1.064684 |
| ridgelate | Rust repeat | 1.040255 | 1.000520 | 0.958931 | 1.040796 | 0.959429 | 1.084807 | 0.999163 | 1.041127 | 1.041669 | 1.085717 |
| ridgelate | HTTP first | 0.941869 | 1.056101 | 0.879582 | 0.994709 | 0.928927 | 1.070815 | 1.016928 | 0.926191 | 0.978151 | 1.052990 |
| ridgelate | HTTP repeat | 1.023046 | 0.982753 | 0.982239 | 1.005401 | 0.965298 | 1.041545 | 1.055647 | 0.969117 | 0.952403 | 0.986642 |
| foldok | Rust first | 1.109439 | 0.987947 | 1.016499 | 1.096067 | 1.004247 | 1.091431 | 1.032507 | 1.074509 | 1.061558 | 1.057069 |
| foldok | Rust repeat | 1.113520 | 1.020344 | 0.990905 | 1.136174 | 1.011063 | 1.123741 | 0.975751 | 1.141193 | 1.164410 | 1.151668 |
| foldok | HTTP first | 0.967086 | 0.998137 | 0.918512 | 0.965285 | 0.916801 | 1.052884 | 0.993226 | 0.973682 | 0.971868 | 1.060065 |
| foldok | HTTP repeat | 1.054657 | 0.939318 | 0.949518 | 0.990659 | 0.891899 | 1.110730 | 1.004794 | 1.049625 | 0.985932 | 1.105430 |
| foldlate | Rust first | 1.067578 | 1.038284 | 0.943159 | 1.108449 | 0.979267 | 1.131917 | 1.007340 | 1.059799 | 1.100373 | 1.123669 |
| foldlate | Rust repeat | 1.111895 | 0.984050 | 0.983253 | 1.094160 | 0.967571 | 1.130833 | 0.981170 | 1.133233 | 1.115159 | 1.152535 |
| foldlate | HTTP first | 1.009386 | 0.974565 | 0.972111 | 0.983712 | 0.947386 | 1.038344 | 0.996134 | 1.013303 | 0.987530 | 1.042374 |
| foldlate | HTTP repeat | 1.074218 | 0.945568 | 1.071873 | 1.015746 | 1.013528 | 1.002188 | 1.002682 | 1.071344 | 1.013028 | 0.999507 |
| denseok | Rust first | 0.873838 | 0.966416 | 0.968569 | 0.844491 | 0.936041 | 0.902195 | 0.995135 | 0.878110 | 0.848619 | 0.906605 |
| denseok | Rust repeat | 0.834891 | 0.996615 | 1.023000 | 0.832064 | 1.019537 | 0.816120 | 1.023699 | 0.815562 | 0.812801 | 0.797226 |
| denseok | HTTP first | 0.888950 | 1.022224 | 0.894442 | 0.908706 | 0.914321 | 0.993860 | 0.958677 | 0.927268 | 0.947876 | 1.036699 |
| denseok | HTTP repeat | 0.980937 | 0.877703 | 1.051136 | 0.860971 | 0.922585 | 0.933216 | 0.978280 | 1.002716 | 0.880087 | 0.953936 |
| denselate | Rust first | 0.810291 | 0.997830 | 0.795561 | 0.808532 | 0.793835 | 1.018515 | 0.971092 | 0.834412 | 0.832601 | 1.048834 |
| denselate | Rust repeat | 0.802824 | 1.025932 | 0.724443 | 0.823643 | 0.743230 | 1.108195 | 1.018846 | 0.787974 | 0.808408 | 1.087696 |
| denselate | HTTP first | 0.941917 | 1.026373 | 0.915122 | 0.966758 | 0.939257 | 1.029280 | 1.060328 | 0.888327 | 0.911755 | 0.970719 |
| denselate | HTTP repeat | 0.982934 | 0.942780 | 0.957407 | 0.926691 | 0.902624 | 1.026663 | 1.009156 | 0.974016 | 0.918283 | 1.017347 |

### Secondary losses out of 60 blocks

Counts use strict comparisons on integer durations. A suffix such as + 1t denotes one additional exact tie. The export retains both clocks and positions for each individual loss and group loss.

| Set or query | API | B/T | D/B | B/Z | D/T | D/Z | Z/T | S/T | B/S | D/S | Z/S |
|---|---|---|---|---|---|---|---|---|---|---|---|
| overall | Rust first | 11 | 27 | 15 | 14 | 10 | 40 | 28 | 13 | 12 | 35 |
| overall | Rust repeat | 9 | 33 | 4 | 12 | 7 | 46 | 29 | 11 | 10 | 40 |
| overall | HTTP first | 23 | 35 | 17 | 33 | 19 | 40 | 27 | 22 | 28 | 40 |
| overall | HTTP repeat | 26 | 26 | 27 | 22 | 18 | 33 | 36 | 28 | 19 | 31 |
| legal | Rust first | 23 | 30 | 32 | 20 | 30 | 18 | 35 | 15 | 17 | 15 |
| legal | Rust repeat | 20 | 30 | 38 | 18 | 35 | 11 | 29 | 21 | 21 | 11 |
| legal | HTTP first | 26 | 33 | 23 | 29 | 22 | 33 | 27 | 25 | 33 | 34 |
| legal | HTTP repeat | 26 | 22 | 29 | 24 | 23 | 27 | 28 | 30 | 20 | 32 |
| declined | Rust first | 13 | 27 | 5 | 11 | 6 | 48 | 27 | 15 | 13 | 48 |
| declined | Rust repeat | 9 | 31 | 0 | 14 | 0 | 57 | 30 | 13 | 13 | 57 |
| declined | HTTP first | 23 | 34 | 15 | 30 | 19 | 41 | 34 | 22 | 28 | 32 |
| declined | HTTP repeat | 29 | 28 | 22 | 23 | 18 | 35 | 36 | 27 | 21 | 31 |
| ridgeok | Rust first | 45 | 30 | 31 | 43 | 32 | 43 + 1t | 39 | 30 | 36 | 34 |
| ridgeok | Rust repeat | 44 | 31 | 36 | 46 | 37 | 34 | 32 | 46 | 42 | 33 |
| ridgeok | HTTP first | 32 | 35 | 28 | 40 | 33 | 37 | 31 | 30 | 36 | 39 |
| ridgeok | HTTP repeat | 30 | 30 | 24 | 27 | 30 | 30 | 23 | 32 | 31 | 33 |
| ridgelate | Rust first | 39 | 28 | 26 | 35 | 29 | 41 | 31 | 44 | 42 | 43 |
| ridgelate | Rust repeat | 37 | 33 | 22 | 37 | 19 | 46 | 28 | 42 | 43 | 50 |
| ridgelate | HTTP first | 25 | 38 | 19 | 29 | 23 | 36 | 29 | 21 | 33 | 37 |
| ridgelate | HTTP repeat | 36 | 27 | 32 | 33 | 26 | 32 | 34 | 32 | 25 | 28 |
| foldok | Rust first | 45 | 28 | 32 | 42 | 36 | 39 | 31 | 43 | 41 | 40 |
| foldok | Rust repeat | 50 | 31 | 26 | 46 | 31 | 45 | 27 | 51 | 52 | 47 |
| foldok | HTTP first | 30 | 33 | 22 | 29 | 22 | 35 | 36 | 28 | 30 | 37 |
| foldok | HTTP repeat | 38 | 23 | 29 | 31 | 19 | 32 | 30 | 42 | 30 | 40 |
| foldlate | Rust first | 40 | 35 | 19 | 44 | 23 | 50 | 32 | 43 | 42 | 49 |
| foldlate | Rust repeat | 49 | 30 | 22 | 43 | 24 | 51 | 21 + 1t | 49 | 46 | 51 |
| foldlate | HTTP first | 28 | 27 | 23 | 31 | 25 | 35 | 31 | 30 | 31 | 34 |
| foldlate | HTTP repeat | 38 | 31 | 33 | 38 | 31 | 36 | 34 | 38 | 35 | 37 |
| denseok | Rust first | 8 | 27 | 30 | 3 | 24 | 5 | 32 | 6 | 4 | 7 |
| denseok | Rust repeat | 4 | 30 | 33 | 4 | 32 | 3 | 35 | 2 | 4 | 2 |
| denseok | HTTP first | 16 | 33 | 20 | 20 | 25 | 26 | 28 | 16 | 24 | 28 |
| denseok | HTTP repeat | 20 | 24 | 33 | 13 | 29 | 22 | 33 | 25 | 14 | 19 |
| denselate | Rust first | 3 | 25 | 3 | 4 | 3 | 32 | 25 | 2 | 4 | 38 |
| denselate | Rust repeat | 1 | 36 | 0 | 1 | 0 | 52 | 36 | 1 | 1 | 48 |
| denselate | HTTP first | 19 | 36 | 19 | 26 | 18 | 37 | 38 | 18 | 24 | 30 |
| denselate | HTTP repeat | 22 | 27 | 19 | 18 | 14 | 32 | 32 | 21 | 17 | 32 |

### Secondary calibration against both weighted processes

Each triple counts faster than both / slower than both / between or tied. The three counts sum to 60. Spread is the geometric mean of max(S/T, T/S) within a block. This describes control variation and supplies no decision threshold.

| Set or query | API | S/T | Spread | B | D | Z |
|---|---|---|---|---|---|---|
| overall | Rust first | 1.001759 | 1.062905 | 42 / 6 / 12 | 43 / 9 / 8 | 13 / 28 / 19 |
| overall | Rust repeat | 1.005034 | 1.049358 | 44 / 4 / 12 | 44 / 6 / 10 | 8 / 34 / 18 |
| overall | HTTP first | 1.005936 | 1.104027 | 28 / 13 / 19 | 20 / 21 / 19 | 9 / 29 / 22 |
| overall | HTTP repeat | 0.992982 | 1.130204 | 23 / 17 / 20 | 31 / 12 / 17 | 18 / 22 / 20 |
| legal | Rust first | 1.016665 | 1.068775 | 34 / 12 / 14 | 35 / 12 / 13 | 37 / 10 / 13 |
| legal | Rust repeat | 1.004848 | 1.069612 | 33 / 14 / 13 | 33 / 12 / 15 | 44 / 6 / 10 |
| legal | HTTP first | 0.979076 | 1.141870 | 26 / 17 / 17 | 19 / 21 / 20 | 15 / 22 / 23 |
| legal | HTTP repeat | 0.961652 | 1.175703 | 22 / 18 / 20 | 28 / 12 / 20 | 19 / 18 / 23 |
| declined | Rust first | 0.987581 | 1.088000 | 39 / 7 / 14 | 40 / 4 / 16 | 5 / 41 / 14 |
| declined | Rust repeat | 1.004327 | 1.046687 | 44 / 6 / 10 | 41 / 8 / 11 | 0 / 54 / 6 |
| declined | HTTP first | 1.030456 | 1.153622 | 27 / 12 / 21 | 23 / 21 / 16 | 15 / 28 / 17 |
| declined | HTTP repeat | 1.026131 | 1.165836 | 22 / 18 / 20 | 31 / 15 / 14 | 16 / 22 / 22 |
| ridgeok | Rust first | 1.032106 | 1.124596 | 10 / 25 / 25 | 12 / 31 / 17 | 13 / 30 / 17 |
| ridgeok | Rust repeat | 0.992844 | 1.078994 | 4 / 34 / 22 | 6 / 34 / 20 | 17 / 24 / 19 |
| ridgeok | HTTP first | 1.017439 | 1.195737 | 19 / 21 / 20 | 12 / 28 / 20 | 15 / 31 / 14 |
| ridgeok | HTTP repeat | 0.935270 | 1.290599 | 17 / 19 / 24 | 19 / 17 / 24 | 18 / 21 / 21 |
| ridgelate | Rust first | 1.000867 | 1.119434 | 8 / 31 / 21 | 10 / 27 / 23 | 6 / 30 / 24 |
| ridgelate | Rust repeat | 0.999163 | 1.087702 | 8 / 27 / 25 | 9 / 29 / 22 | 4 / 40 / 16 |
| ridgelate | HTTP first | 1.016928 | 1.193372 | 25 / 11 / 24 | 20 / 22 / 18 | 16 / 29 / 15 |
| ridgelate | HTTP repeat | 1.055647 | 1.221101 | 15 / 23 / 22 | 21 / 19 / 20 | 21 / 21 / 18 |
| foldok | Rust first | 1.032507 | 1.145546 | 5 / 33 / 22 | 9 / 32 / 19 | 13 / 32 / 15 |
| foldok | Rust repeat | 0.975751 | 1.144339 | 3 / 44 / 13 | 3 / 41 / 16 | 3 / 35 / 22 |
| foldok | HTTP first | 0.993226 | 1.251854 | 18 / 16 / 26 | 17 / 16 / 27 | 13 / 25 / 22 |
| foldok | HTTP repeat | 1.004794 | 1.217223 | 12 / 32 / 16 | 21 / 22 / 17 | 14 / 26 / 20 |
| foldlate | Rust first | 1.007340 | 1.116103 | 8 / 31 / 21 | 6 / 32 / 22 | 3 / 42 / 15 |
| foldlate | Rust repeat | 0.981170 | 1.101733 | 6 / 44 / 10 | 8 / 37 / 15 | 5 / 47 / 8 |
| foldlate | HTTP first | 0.996134 | 1.268221 | 21 / 19 / 20 | 16 / 18 / 26 | 12 / 21 / 27 |
| foldlate | HTTP repeat | 1.002682 | 1.274809 | 12 / 28 / 20 | 12 / 25 / 23 | 13 / 26 / 21 |
| denseok | Rust first | 0.995135 | 1.094960 | 51 / 5 / 4 | 54 / 1 / 5 | 51 / 3 / 6 |
| denseok | Rust repeat | 1.023699 | 1.097435 | 56 / 2 / 2 | 55 / 3 / 2 | 57 / 2 / 1 |
| denseok | HTTP first | 0.958677 | 1.201181 | 36 / 8 / 16 | 30 / 14 / 16 | 25 / 19 / 16 |
| denseok | HTTP repeat | 0.978280 | 1.222025 | 27 / 12 / 21 | 40 / 7 / 13 | 30 / 11 / 19 |
| denselate | Rust first | 0.971092 | 1.118711 | 56 / 1 / 3 | 55 / 3 / 2 | 15 / 25 / 20 |
| denselate | Rust repeat | 1.018846 | 1.075155 | 59 / 1 / 0 | 58 / 0 / 2 | 3 / 43 / 14 |
| denselate | HTTP first | 1.060328 | 1.204940 | 34 / 11 / 15 | 27 / 17 / 16 | 17 / 24 / 19 |
| denselate | HTTP repeat | 1.009156 | 1.240147 | 32 / 15 / 13 | 36 / 11 / 13 | 19 / 23 / 18 |

## Order sensitivity

Earlier and Later compare the numerator launching before or after its denominator. Rust leads and HTTP leads split by API execution order. Forward and Reversed refer to the first and second block of each matched reversal pair. Each split has 30 blocks. Slower counts pairs whose geometric mean exceeds one. Omit min and max give an additional sensitivity check over all 30 choices of a single pair to remove. The export includes every position and mirror for all sets and queries.

| Set | API | Pair | Earlier | Later | Rust leads | HTTP leads | Forward | Reversed | Slower /30 | Omit min | Omit max |
|---|---|---|---|---|---|---|---|---|---|---|---|
| primary | Rust first | B/T | 1.001029 | 0.993005 | 1.005390 | 0.988698 | 0.976262 | 1.018197 | 12 | 0.988074 | 1.000265 |
| scatter | Rust first | B/T | 1.031409 | 1.029302 | 1.039183 | 1.021601 | 1.015388 | 1.045542 | 25 | 1.023891 | 1.033757 |
| crossings | Rust first | B/T | 1.052311 | 1.022107 | 1.049668 | 1.024680 | 1.018170 | 1.056380 | 25 | 1.028834 | 1.039993 |
| primary | Rust first | D/B | 0.986549 | 0.933084 | 0.931979 | 0.987719 | 0.987113 | 0.932551 | 5 | 0.952653 | 0.969580 |
| scatter | Rust first | D/B | 0.954587 | 0.913883 | 0.905341 | 0.963594 | 0.961679 | 0.907144 | 2 | 0.925799 | 0.940564 |
| crossings | Rust first | D/B | 0.948089 | 0.909727 | 0.892589 | 0.966293 | 0.956156 | 0.902052 | 2 | 0.922950 | 0.935980 |
| primary | Rust first | B/Z | 0.977702 | 0.990798 | 1.001015 | 0.967724 | 0.963427 | 1.005479 | 10 | 0.975238 | 0.988159 |
| scatter | Rust first | B/Z | 0.955404 | 0.975056 | 0.978795 | 0.951754 | 0.948798 | 0.981844 | 7 | 0.960290 | 0.969856 |
| crossings | Rust first | B/Z | 0.920681 | 0.931352 | 0.940287 | 0.911933 | 0.906041 | 0.946402 | 4 | 0.919119 | 0.931210 |
| primary | Rust first | D/T | 0.989463 | 0.924778 | 0.937002 | 0.976555 | 0.963681 | 0.949520 | 4 | 0.950867 | 0.960048 |
| scatter | Rust first | D/T | 0.996691 | 0.929221 | 0.940815 | 0.984409 | 0.976478 | 0.948457 | 6 | 0.954736 | 0.966469 |
| crossings | Rust first | D/T | 1.000997 | 0.926762 | 0.936922 | 0.990141 | 0.973529 | 0.952910 | 7 | 0.958152 | 0.969358 |
| primary | Rust first | D/Z | 0.958176 | 0.930649 | 0.932925 | 0.955839 | 0.951011 | 0.937661 | 3 | 0.937577 | 0.948517 |
| scatter | Rust first | D/Z | 0.910712 | 0.892363 | 0.886143 | 0.917105 | 0.912440 | 0.890674 | 1 | 0.893053 | 0.905856 |
| crossings | Rust first | D/Z | 0.853376 | 0.866650 | 0.839290 | 0.881195 | 0.866316 | 0.853704 | 1 | 0.854981 | 0.864814 |
| primary | Rust first | Z/T | 0.999868 | 1.026274 | 1.004370 | 1.021674 | 1.013322 | 1.012648 | 17 | 1.009367 | 1.015831 |
| scatter | Rust first | Z/T | 1.062624 | 1.072450 | 1.061696 | 1.073388 | 1.070183 | 1.064876 | 27 | 1.063475 | 1.071190 |
| crossings | Rust first | Z/T | 1.115308 | 1.124662 | 1.116328 | 1.123635 | 1.123757 | 1.116207 | 29 | 1.114567 | 1.125727 |
| primary | Rust first | S/T | 1.022290 | 0.979458 | 0.978946 | 1.022824 | 0.999276 | 1.002015 | 13 | 0.995009 | 1.004580 |
| scatter | Rust first | S/T | 1.018615 | 0.984351 | 0.990125 | 1.012675 | 1.006892 | 0.995811 | 17 | 0.997582 | 1.005018 |
| crossings | Rust first | S/T | 1.027857 | 0.977268 | 0.995750 | 1.008780 | 1.012472 | 0.992118 | 20 | 0.999586 | 1.007407 |
| primary | Rust first | B/S | 0.999838 | 0.992907 | 1.027012 | 0.966635 | 0.976969 | 1.016149 | 12 | 0.985499 | 1.001008 |
| scatter | Rust first | B/S | 1.038861 | 1.019192 | 1.049547 | 1.008814 | 1.008438 | 1.049939 | 25 | 1.022354 | 1.031438 |
| crossings | Rust first | B/S | 1.064918 | 1.005490 | 1.054148 | 1.015762 | 1.005627 | 1.064772 | 23 | 1.026953 | 1.037683 |
| primary | Rust first | D/S | 0.967671 | 0.944387 | 0.957154 | 0.954763 | 0.964378 | 0.947611 | 3 | 0.951056 | 0.959423 |
| scatter | Rust first | D/S | 0.980433 | 0.942110 | 0.950198 | 0.972088 | 0.969793 | 0.952446 | 4 | 0.953437 | 0.963667 |
| crossings | Rust first | D/S | 0.983387 | 0.939139 | 0.940922 | 0.981524 | 0.961536 | 0.960481 | 5 | 0.956281 | 0.964511 |
| primary | Rust first | Z/S | 1.008013 | 1.016670 | 1.025971 | 0.998875 | 1.014056 | 1.010612 | 18 | 1.007275 | 1.014897 |
| scatter | Rust first | Z/S | 1.068805 | 1.063404 | 1.072285 | 1.059953 | 1.062858 | 1.069355 | 30 | 1.060416 | 1.068279 |
| crossings | Rust first | Z/S | 1.123590 | 1.111380 | 1.121093 | 1.113856 | 1.109914 | 1.125074 | 30 | 1.111755 | 1.121462 |
| secondary | Rust first | B/T | 0.954152 | 0.958086 | 0.970626 | 0.941825 | 0.958370 | 0.953869 | 6 | 0.950620 | 0.960867 |
| secondary | Rust first | D/B | 1.010865 | 0.983775 | 0.984168 | 1.010460 | 0.996022 | 0.998434 | 14 | 0.990071 | 1.002494 |
| secondary | Rust first | B/Z | 0.937123 | 0.888172 | 0.897087 | 0.927810 | 0.928328 | 0.896587 | 4 | 0.906784 | 0.944961 |
| secondary | Rust first | D/T | 0.979810 | 0.927832 | 0.955260 | 0.951677 | 0.954558 | 0.952376 | 3 | 0.947734 | 0.958314 |
| secondary | Rust first | D/Z | 0.946623 | 0.874390 | 0.882885 | 0.937515 | 0.924635 | 0.895183 | 4 | 0.904532 | 0.943294 |
| secondary | Rust first | Z/T | 0.997669 | 1.100885 | 1.081975 | 1.015106 | 1.032362 | 1.063890 | 20 | 1.015923 | 1.052521 |
| secondary | Rust first | S/T | 1.034770 | 0.969801 | 1.003118 | 1.000401 | 1.015468 | 0.988235 | 17 | 0.997802 | 1.005463 |
| secondary | Rust first | B/S | 0.959447 | 0.949456 | 0.967609 | 0.941447 | 0.943772 | 0.965225 | 5 | 0.950393 | 0.957476 |
| secondary | Rust first | D/S | 0.963644 | 0.940087 | 0.952290 | 0.951295 | 0.940018 | 0.963714 | 2 | 0.947116 | 0.955091 |
| secondary | Rust first | Z/S | 1.086513 | 1.007319 | 1.078612 | 1.014699 | 1.016637 | 1.076555 | 19 | 1.010403 | 1.051144 |
| primary | Rust repeat | B/T | 0.995623 | 0.994283 | 0.987656 | 1.002304 | 1.001428 | 0.988520 | 8 | 0.988677 | 0.996222 |
| scatter | Rust repeat | B/T | 1.023547 | 1.037322 | 1.019407 | 1.041535 | 1.037260 | 1.023607 | 27 | 1.022023 | 1.032359 |
| crossings | Rust repeat | B/T | 1.024380 | 1.018446 | 1.014897 | 1.027962 | 1.018753 | 1.024071 | 23 | 1.019579 | 1.023494 |
| primary | Rust repeat | D/B | 0.936390 | 0.940981 | 0.945530 | 0.931886 | 0.933946 | 0.943444 | 0 | 0.936933 | 0.944939 |
| scatter | Rust repeat | D/B | 0.913765 | 0.920812 | 0.924737 | 0.909886 | 0.910903 | 0.923705 | 0 | 0.915684 | 0.925205 |
| crossings | Rust repeat | D/B | 0.926318 | 0.922540 | 0.929688 | 0.919196 | 0.929492 | 0.919390 | 0 | 0.922245 | 0.926065 |
| primary | Rust repeat | B/Z | 0.985149 | 0.968264 | 0.971627 | 0.981739 | 0.980664 | 0.972693 | 2 | 0.971234 | 0.977724 |
| scatter | Rust repeat | B/Z | 0.970746 | 0.953071 | 0.954289 | 0.969506 | 0.967654 | 0.956116 | 2 | 0.954350 | 0.963248 |
| crossings | Rust repeat | B/Z | 0.912720 | 0.911491 | 0.909324 | 0.914896 | 0.910174 | 0.914041 | 0 | 0.909901 | 0.913792 |
| primary | Rust repeat | D/T | 0.937917 | 0.929990 | 0.933858 | 0.934033 | 0.935279 | 0.932614 | 0 | 0.932288 | 0.935477 |
| scatter | Rust repeat | D/T | 0.950074 | 0.940306 | 0.942683 | 0.947678 | 0.944843 | 0.945512 | 1 | 0.943126 | 0.946015 |
| crossings | Rust repeat | D/T | 0.947044 | 0.941400 | 0.943538 | 0.944898 | 0.946923 | 0.941521 | 2 | 0.940929 | 0.945569 |
| primary | Rust repeat | D/Z | 0.920534 | 0.913048 | 0.918702 | 0.914868 | 0.915887 | 0.917681 | 0 | 0.915430 | 0.918060 |
| scatter | Rust repeat | D/Z | 0.889129 | 0.875530 | 0.882467 | 0.882140 | 0.881439 | 0.883169 | 0 | 0.880208 | 0.884264 |
| crossings | Rust repeat | D/Z | 0.840650 | 0.845708 | 0.845388 | 0.840969 | 0.845999 | 0.840361 | 0 | 0.839567 | 0.844507 |
| primary | Rust repeat | Z/T | 1.024495 | 1.012977 | 1.016497 | 1.020948 | 1.021173 | 1.016272 | 26 | 1.017184 | 1.019977 |
| scatter | Rust repeat | Z/T | 1.076487 | 1.066060 | 1.068237 | 1.074294 | 1.071933 | 1.070590 | 30 | 1.069499 | 1.072725 |
| crossings | Rust repeat | Z/T | 1.120276 | 1.119397 | 1.116101 | 1.123583 | 1.119295 | 1.120377 | 30 | 1.118209 | 1.121495 |
| primary | Rust repeat | S/T | 1.006721 | 1.008013 | 1.002526 | 1.012230 | 1.010234 | 1.004507 | 18 | 1.003966 | 1.008390 |
| scatter | Rust repeat | S/T | 1.008236 | 1.012266 | 1.002786 | 1.017768 | 1.009874 | 1.010624 | 17 | 1.005337 | 1.011799 |
| crossings | Rust repeat | S/T | 1.002835 | 1.000492 | 0.990768 | 1.012677 | 1.001732 | 1.001593 | 12 | 0.997224 | 1.004194 |
| primary | Rust repeat | B/S | 0.980269 | 0.995141 | 0.985167 | 0.990194 | 0.991282 | 0.984085 | 6 | 0.980556 | 0.991755 |
| scatter | Rust repeat | B/S | 1.005564 | 1.034558 | 1.016575 | 1.023352 | 1.027119 | 1.012847 | 22 | 1.011290 | 1.025213 |
| crossings | Rust repeat | B/S | 1.016668 | 1.022768 | 1.024354 | 1.015094 | 1.016992 | 1.022443 | 23 | 1.017794 | 1.023982 |
| primary | Rust repeat | D/S | 0.933409 | 0.920864 | 0.931505 | 0.922747 | 0.925804 | 0.928429 | 0 | 0.924714 | 0.930078 |
| scatter | Rust repeat | D/S | 0.942448 | 0.928779 | 0.940065 | 0.931134 | 0.935605 | 0.935572 | 1 | 0.932786 | 0.940236 |
| crossings | Rust repeat | D/S | 0.949948 | 0.935410 | 0.952330 | 0.933070 | 0.945285 | 0.940024 | 1 | 0.939251 | 0.946604 |
| primary | Rust repeat | Z/S | 1.010241 | 1.012300 | 1.013935 | 1.008612 | 1.010828 | 1.011712 | 22 | 1.009598 | 1.014611 |
| scatter | Rust repeat | Z/S | 1.058438 | 1.062352 | 1.065269 | 1.055539 | 1.061452 | 1.059335 | 29 | 1.059146 | 1.065238 |
| crossings | Rust repeat | Z/S | 1.115085 | 1.120877 | 1.126501 | 1.109518 | 1.117359 | 1.118596 | 30 | 1.116373 | 1.122262 |
| secondary | Rust repeat | B/T | 0.959764 | 0.955473 | 0.954942 | 0.960297 | 0.954969 | 0.960271 | 3 | 0.954645 | 0.960156 |
| secondary | Rust repeat | D/B | 1.010044 | 1.002351 | 1.014266 | 0.998178 | 1.010828 | 1.001574 | 15 | 1.003153 | 1.008272 |
| secondary | Rust repeat | B/Z | 0.948431 | 0.916103 | 0.927773 | 0.936502 | 0.933371 | 0.930885 | 0 | 0.930145 | 0.934004 |
| secondary | Rust repeat | D/T | 0.964157 | 0.962931 | 0.968566 | 0.958548 | 0.965309 | 0.961782 | 5 | 0.960509 | 0.965899 |
| secondary | Rust repeat | D/Z | 0.937675 | 0.938119 | 0.941008 | 0.934796 | 0.943477 | 0.932350 | 1 | 0.934963 | 0.939986 |
| secondary | Rust repeat | Z/T | 1.022164 | 1.032553 | 1.029285 | 1.025409 | 1.023140 | 1.031567 | 25 | 1.025088 | 1.028921 |
| secondary | Rust repeat | S/T | 1.014717 | 0.995442 | 0.994184 | 1.016002 | 1.005790 | 1.004279 | 16 | 0.998287 | 1.008154 |
| secondary | Rust repeat | B/S | 0.940784 | 0.965010 | 0.960529 | 0.945172 | 0.949472 | 0.956180 | 1 | 0.951105 | 0.959100 |
| secondary | Rust repeat | D/S | 0.963450 | 0.954009 | 0.974232 | 0.943451 | 0.959752 | 0.957684 | 3 | 0.954584 | 0.965780 |
| secondary | Rust repeat | Z/S | 1.027201 | 1.017223 | 1.035307 | 1.009259 | 1.017251 | 1.027173 | 22 | 1.019613 | 1.027745 |
| primary | HTTP first | B/T | 0.962949 | 0.979615 | 0.981919 | 0.960690 | 0.955171 | 0.987593 | 12 | 0.966186 | 0.984683 |
| scatter | HTTP first | B/T | 0.990106 | 0.977182 | 0.990559 | 0.976736 | 0.982526 | 0.984720 | 14 | 0.974895 | 0.999869 |
| crossings | HTTP first | B/T | 0.974057 | 1.007649 | 0.979380 | 1.002173 | 0.988873 | 0.992552 | 17 | 0.980717 | 1.017370 |
| primary | HTTP first | D/B | 0.992691 | 0.979810 | 0.979009 | 0.993503 | 0.988458 | 0.984006 | 15 | 0.980359 | 0.994212 |
| scatter | HTTP first | D/B | 0.985694 | 0.957403 | 0.982385 | 0.960628 | 0.965621 | 0.977306 | 15 | 0.963669 | 0.978958 |
| crossings | HTTP first | D/B | 0.982801 | 0.952257 | 0.993786 | 0.941731 | 0.941473 | 0.994058 | 12 | 0.957862 | 0.981539 |
| primary | HTTP first | B/Z | 0.986256 | 0.932793 | 0.959736 | 0.958569 | 0.971398 | 0.947061 | 12 | 0.951041 | 0.971902 |
| scatter | HTTP first | B/Z | 0.990324 | 0.941158 | 0.965572 | 0.965284 | 0.967111 | 0.963748 | 9 | 0.957860 | 0.972305 |
| crossings | HTTP first | B/Z | 0.947292 | 0.935732 | 0.932308 | 0.950770 | 0.959146 | 0.924167 | 6 | 0.929288 | 0.947315 |
| primary | HTTP first | D/T | 0.975431 | 0.940629 | 0.961307 | 0.954449 | 0.944146 | 0.971798 | 11 | 0.954022 | 0.971738 |
| scatter | HTTP first | D/T | 0.986212 | 0.925814 | 0.973110 | 0.938279 | 0.948748 | 0.962373 | 14 | 0.949853 | 0.976300 |
| crossings | HTTP first | D/T | 0.958125 | 0.958719 | 0.973293 | 0.943777 | 0.930998 | 0.986654 | 13 | 0.950604 | 0.988268 |
| primary | HTTP first | D/Z | 0.971576 | 0.920989 | 0.939591 | 0.952341 | 0.960185 | 0.931914 | 5 | 0.942663 | 0.960770 |
| scatter | HTTP first | D/Z | 0.967361 | 0.909260 | 0.948563 | 0.927279 | 0.933862 | 0.941876 | 6 | 0.933540 | 0.943629 |
| crossings | HTTP first | D/Z | 0.925613 | 0.896242 | 0.926515 | 0.895370 | 0.903011 | 0.918675 | 6 | 0.905758 | 0.922087 |
| primary | HTTP first | Z/T | 1.029564 | 0.995934 | 1.023113 | 1.002213 | 0.983295 | 1.042797 | 17 | 1.000401 | 1.024189 |
| scatter | HTTP first | Z/T | 1.035122 | 1.002827 | 1.025878 | 1.011863 | 1.015940 | 1.021762 | 19 | 1.012628 | 1.037451 |
| crossings | HTTP first | Z/T | 1.033576 | 1.071312 | 1.050489 | 1.054064 | 1.030993 | 1.073996 | 21 | 1.042799 | 1.078297 |
| primary | HTTP first | S/T | 0.977645 | 0.983212 | 0.988091 | 0.972817 | 0.951901 | 1.009803 | 13 | 0.975127 | 0.993111 |
| scatter | HTTP first | S/T | 0.983172 | 0.977737 | 0.990428 | 0.970575 | 0.962457 | 0.998781 | 15 | 0.974596 | 0.997296 |
| crossings | HTTP first | S/T | 1.012470 | 0.991043 | 0.998033 | 1.005379 | 0.957436 | 1.048009 | 17 | 0.992182 | 1.025692 |
| primary | HTTP first | B/S | 0.987500 | 0.993788 | 0.993753 | 0.987534 | 1.003435 | 0.978005 | 13 | 0.983049 | 0.995493 |
| scatter | HTTP first | B/S | 1.001992 | 1.004480 | 1.000132 | 1.006348 | 1.020852 | 0.985922 | 14 | 0.994540 | 1.008556 |
| crossings | HTTP first | B/S | 0.984477 | 0.993604 | 0.981310 | 0.996811 | 1.032834 | 0.947084 | 14 | 0.981484 | 0.999308 |
| primary | HTTP first | D/S | 0.970563 | 0.983474 | 0.972893 | 0.981118 | 0.991853 | 0.962363 | 13 | 0.971982 | 0.984486 |
| scatter | HTTP first | D/S | 0.962945 | 0.986372 | 0.982515 | 0.966726 | 0.985756 | 0.963548 | 12 | 0.967352 | 0.982324 |
| crossings | HTTP first | D/S | 0.909879 | 1.006132 | 0.975212 | 0.938728 | 0.972386 | 0.941456 | 12 | 0.948146 | 0.966808 |
| primary | HTTP first | Z/S | 1.043458 | 1.022305 | 1.035444 | 1.030218 | 1.032981 | 1.032674 | 22 | 1.021659 | 1.041016 |
| scatter | HTTP first | Z/S | 1.028467 | 1.049967 | 1.035793 | 1.042541 | 1.055569 | 1.023009 | 20 | 1.030488 | 1.046842 |
| crossings | HTTP first | Z/S | 1.029924 | 1.071466 | 1.052559 | 1.048425 | 1.076827 | 1.024797 | 22 | 1.043970 | 1.059147 |
| secondary | HTTP first | B/T | 0.931150 | 0.996831 | 0.970648 | 0.956267 | 0.991993 | 0.935691 | 10 | 0.955514 | 0.973986 |
| secondary | HTTP first | D/B | 1.074480 | 0.980609 | 0.996325 | 1.057530 | 0.985183 | 1.069491 | 19 | 1.013258 | 1.035920 |
| secondary | HTTP first | B/Z | 0.920669 | 0.921495 | 0.920363 | 0.921802 | 0.963583 | 0.880456 | 4 | 0.916246 | 0.930536 |
| secondary | HTTP first | D/T | 1.019550 | 0.959238 | 0.967081 | 1.011281 | 0.977294 | 1.000713 | 17 | 0.979828 | 1.000529 |
| secondary | HTTP first | D/Z | 0.963061 | 0.928190 | 0.916981 | 0.974833 | 0.949305 | 0.941640 | 7 | 0.933927 | 0.955476 |
| secondary | HTTP first | Z/T | 1.043196 | 1.048766 | 1.054636 | 1.037389 | 1.029484 | 1.062734 | 18 | 1.035870 | 1.050124 |
| secondary | HTTP first | S/T | 1.017698 | 0.994310 | 1.013984 | 0.997952 | 1.011888 | 1.000019 | 15 | 0.997897 | 1.012126 |
| secondary | HTTP first | B/S | 0.976742 | 0.939118 | 0.957262 | 0.958230 | 0.980338 | 0.935673 | 11 | 0.951987 | 0.965895 |
| secondary | HTTP first | D/S | 0.996388 | 0.969986 | 0.953744 | 1.013356 | 0.965812 | 1.000694 | 14 | 0.971494 | 0.990590 |
| secondary | HTTP first | Z/S | 1.038043 | 1.041570 | 1.040092 | 1.039518 | 1.017389 | 1.062714 | 23 | 1.029860 | 1.044485 |
| primary | HTTP repeat | B/T | 0.942277 | 0.992319 | 0.994499 | 0.940210 | 0.983917 | 0.950323 | 12 | 0.960877 | 0.983590 |
| scatter | HTTP repeat | B/T | 0.932925 | 0.974152 | 0.970729 | 0.936214 | 0.955010 | 0.951624 | 11 | 0.947525 | 0.964504 |
| crossings | HTTP repeat | B/T | 0.955371 | 1.021858 | 1.030016 | 0.947805 | 0.995421 | 0.980745 | 15 | 0.977937 | 1.006413 |
| primary | HTTP repeat | D/B | 0.977060 | 0.986594 | 0.976812 | 0.986844 | 0.966313 | 0.997567 | 10 | 0.973974 | 0.988308 |
| scatter | HTTP repeat | D/B | 0.979307 | 1.003255 | 0.988224 | 0.994202 | 0.974008 | 1.008713 | 13 | 0.982874 | 0.997659 |
| crossings | HTTP repeat | D/B | 0.966139 | 1.020653 | 0.996966 | 0.989093 | 1.003530 | 0.982623 | 13 | 0.985995 | 1.000346 |
| primary | HTTP repeat | B/Z | 0.987637 | 0.970354 | 0.978835 | 0.979080 | 0.984497 | 0.973449 | 11 | 0.972258 | 0.985292 |
| scatter | HTTP repeat | B/Z | 0.958905 | 0.946329 | 0.931223 | 0.974460 | 0.961431 | 0.943843 | 8 | 0.945963 | 0.960270 |
| crossings | HTTP repeat | B/Z | 0.919672 | 0.952852 | 0.935310 | 0.936921 | 0.921252 | 0.951218 | 7 | 0.927836 | 0.946102 |
| primary | HTTP repeat | D/T | 0.942199 | 0.956636 | 0.971439 | 0.927841 | 0.950772 | 0.948010 | 6 | 0.945257 | 0.964868 |
| scatter | HTTP repeat | D/T | 0.937421 | 0.952509 | 0.959298 | 0.930786 | 0.930187 | 0.959915 | 6 | 0.937357 | 0.956095 |
| crossings | HTTP repeat | D/T | 0.973424 | 0.988958 | 1.026890 | 0.937468 | 0.998935 | 0.963702 | 14 | 0.970552 | 1.001882 |
| primary | HTTP repeat | D/Z | 0.945041 | 0.977545 | 0.956138 | 0.966200 | 0.951333 | 0.971080 | 5 | 0.953506 | 0.967432 |
| scatter | HTTP repeat | D/Z | 0.940328 | 0.948131 | 0.920257 | 0.968810 | 0.936441 | 0.952067 | 6 | 0.932795 | 0.950312 |
| crossings | HTTP repeat | D/Z | 0.891886 | 0.968873 | 0.932472 | 0.926703 | 0.924504 | 0.934689 | 6 | 0.921199 | 0.936251 |
| primary | HTTP repeat | Z/T | 1.009523 | 0.966464 | 1.016003 | 0.960300 | 0.999411 | 0.976243 | 16 | 0.979161 | 1.004145 |
| scatter | HTTP repeat | Z/T | 1.018554 | 0.983267 | 1.042424 | 0.960752 | 0.993322 | 1.008244 | 19 | 0.989443 | 1.013703 |
| crossings | HTTP repeat | Z/T | 1.092451 | 1.019770 | 1.101256 | 1.011616 | 1.080509 | 1.031041 | 24 | 1.045814 | 1.077157 |
| primary | HTTP repeat | S/T | 0.968491 | 0.999453 | 1.005248 | 0.962908 | 0.991877 | 0.975889 | 15 | 0.974986 | 1.004756 |
| scatter | HTTP repeat | S/T | 0.932137 | 1.000171 | 0.983912 | 0.947541 | 0.966494 | 0.964617 | 11 | 0.954975 | 0.982080 |
| crossings | HTTP repeat | S/T | 0.954872 | 1.036338 | 1.045515 | 0.946490 | 1.017713 | 0.972346 | 14 | 0.984991 | 1.019191 |
| primary | HTTP repeat | B/S | 0.999296 | 0.966668 | 0.989308 | 0.976428 | 0.991975 | 0.973802 | 13 | 0.974167 | 0.991055 |
| scatter | HTTP repeat | B/S | 0.968400 | 1.006617 | 0.986602 | 0.988046 | 0.988118 | 0.986530 | 17 | 0.981838 | 0.998061 |
| crossings | HTTP repeat | B/S | 0.988077 | 0.998449 | 0.985176 | 1.001390 | 0.978096 | 1.008638 | 15 | 0.982374 | 1.003974 |
| primary | HTTP repeat | D/S | 0.978871 | 0.951274 | 0.966368 | 0.963582 | 0.958558 | 0.971433 | 9 | 0.960301 | 0.969508 |
| scatter | HTTP repeat | D/S | 0.981577 | 0.975719 | 0.974984 | 0.982317 | 0.962434 | 0.995126 | 11 | 0.973445 | 0.985647 |
| crossings | HTTP repeat | D/S | 1.020269 | 0.953497 | 0.982186 | 0.990468 | 0.981549 | 0.991111 | 15 | 0.978056 | 0.992593 |
| primary | HTTP repeat | Z/S | 1.015316 | 0.992756 | 1.010699 | 0.997291 | 1.007595 | 1.000363 | 15 | 0.997214 | 1.013400 |
| scatter | HTTP repeat | Z/S | 1.025469 | 1.047560 | 1.059469 | 1.013942 | 1.027758 | 1.045227 | 24 | 1.031140 | 1.053598 |
| crossings | HTTP repeat | Z/S | 1.043570 | 1.078788 | 1.053315 | 1.068808 | 1.061703 | 1.060364 | 26 | 1.053957 | 1.074948 |
| secondary | HTTP repeat | B/T | 0.991979 | 1.012811 | 1.026024 | 0.979204 | 1.058523 | 0.949141 | 14 | 0.983976 | 1.025462 |
| secondary | HTTP repeat | D/B | 0.944931 | 0.931861 | 0.981728 | 0.896933 | 0.907660 | 0.970126 | 9 | 0.928460 | 0.958104 |
| secondary | HTTP repeat | B/Z | 1.039267 | 0.973406 | 0.963662 | 1.049776 | 1.056225 | 0.957778 | 14 | 0.988121 | 1.015178 |
| secondary | HTTP repeat | D/T | 0.934030 | 0.947156 | 1.007277 | 0.878281 | 0.960779 | 0.920786 | 9 | 0.927407 | 0.960283 |
| secondary | HTTP repeat | D/Z | 0.942636 | 0.944994 | 0.946054 | 0.941579 | 0.958693 | 0.929166 | 8 | 0.936183 | 0.956178 |
| secondary | HTTP repeat | Z/T | 1.057021 | 0.939563 | 1.064713 | 0.932775 | 1.002176 | 0.990981 | 16 | 0.982736 | 1.018343 |
| secondary | HTTP repeat | S/T | 0.955896 | 1.031507 | 1.059176 | 0.930925 | 0.988226 | 0.997761 | 16 | 0.978508 | 1.018593 |
| secondary | HTTP repeat | B/S | 1.016105 | 1.002788 | 0.968700 | 1.051862 | 1.071135 | 0.951270 | 15 | 0.988321 | 1.017707 |
| secondary | HTTP repeat | D/S | 0.977003 | 0.918340 | 0.951000 | 0.943449 | 0.972226 | 0.922852 | 9 | 0.938351 | 0.956455 |
| secondary | HTTP repeat | Z/S | 1.015134 | 0.992209 | 1.005228 | 1.001987 | 1.014116 | 0.993205 | 14 | 0.996547 | 1.012197 |

## Legal and crossing interactions

For each block divide the legal time ratio by its crossing partner's ratio. Take the geometric mean of those quotients. Matched uses block totals for the two primary or three secondary profile pairs. The singleton and capacity controls have no crossing partners. The two members of a pair can also differ in ordering work.

| Cohort | Profile | API | B/T | D/B | B/Z | D/T | D/Z | Z/T | S/T | B/S | D/S | Z/S |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| primary | fringe | HTTP first | 1.035565 | 0.970239 | 1.086472 | 1.004745 | 1.054138 | 0.953144 | 0.960617 | 1.078020 | 1.045937 | 0.992221 |
| primary | fringe | HTTP repeat | 0.951132 | 0.994593 | 1.037219 | 0.945989 | 1.031610 | 0.917002 | 0.941078 | 1.010684 | 1.005219 | 0.974417 |
| primary | fringe | Rust first | 0.989267 | 0.999924 | 1.074253 | 0.989192 | 1.074172 | 0.920888 | 0.986539 | 1.002764 | 1.002688 | 0.933452 |
| primary | fringe | Rust repeat | 1.019833 | 0.980942 | 1.119099 | 1.000397 | 1.097772 | 0.911298 | 1.011255 | 1.008482 | 0.989263 | 0.901155 |
| primary | matched | HTTP first | 0.982042 | 1.015202 | 1.045249 | 0.996971 | 1.061140 | 0.939529 | 0.962770 | 1.020017 | 1.035524 | 0.975860 |
| primary | matched | HTTP repeat | 0.942806 | 0.994065 | 1.035659 | 0.937211 | 1.029513 | 0.910344 | 0.954896 | 0.987339 | 0.981480 | 0.953344 |
| primary | matched | Rust first | 0.988292 | 1.008728 | 1.086598 | 0.996918 | 1.096082 | 0.909529 | 1.000323 | 0.987973 | 0.996596 | 0.909235 |
| primary | matched | Rust repeat | 1.014754 | 0.987079 | 1.111468 | 1.001642 | 1.097107 | 0.912985 | 1.017067 | 0.997725 | 0.984834 | 0.897664 |
| primary | stride | HTTP first | 0.932898 | 1.060913 | 1.011139 | 0.989724 | 1.072731 | 0.922621 | 0.975663 | 0.956168 | 1.014411 | 0.945634 |
| primary | stride | HTTP repeat | 0.942769 | 0.992142 | 1.030780 | 0.935361 | 1.022680 | 0.914617 | 0.974628 | 0.967312 | 0.959711 | 0.938427 |
| primary | stride | Rust first | 0.987762 | 1.011888 | 1.103820 | 0.999505 | 1.116942 | 0.894858 | 1.015871 | 0.972330 | 0.983889 | 0.880878 |
| primary | stride | Rust repeat | 1.000772 | 1.002543 | 1.094323 | 1.003317 | 1.097105 | 0.914513 | 1.023701 | 0.977602 | 0.980088 | 0.893339 |
| secondary | dense | HTTP first | 0.943767 | 0.995958 | 0.977402 | 0.939952 | 0.973451 | 0.965587 | 0.904133 | 1.043837 | 1.039617 | 1.067971 |
| secondary | dense | HTTP repeat | 0.997968 | 0.930973 | 1.097898 | 0.929082 | 1.022114 | 0.908980 | 0.969404 | 1.029466 | 0.958405 | 0.937670 |
| secondary | dense | Rust first | 1.078425 | 0.968518 | 1.217467 | 1.044474 | 1.179138 | 0.885794 | 1.024759 | 1.052370 | 1.019239 | 0.864393 |
| secondary | dense | Rust repeat | 1.039942 | 0.971424 | 1.412119 | 1.010224 | 1.371766 | 0.736441 | 1.004764 | 1.035011 | 1.005435 | 0.732949 |
| secondary | fold | HTTP first | 0.958094 | 1.024187 | 0.944863 | 0.981267 | 0.967716 | 1.014003 | 0.997081 | 0.960899 | 0.984140 | 1.016972 |
| secondary | fold | HTTP repeat | 0.981791 | 0.993391 | 0.885849 | 0.975302 | 0.879995 | 1.108305 | 1.002106 | 0.979727 | 0.973252 | 1.105975 |
| secondary | fold | Rust first | 1.039211 | 0.951519 | 1.077759 | 0.988829 | 1.025508 | 0.964233 | 1.024984 | 1.013880 | 0.964726 | 0.940730 |
| secondary | fold | Rust repeat | 1.001462 | 1.036882 | 1.007782 | 1.038398 | 1.044950 | 0.993729 | 0.994477 | 1.007024 | 1.044165 | 0.999248 |
| secondary | matched | HTTP first | 0.996628 | 1.022798 | 1.006826 | 1.019350 | 1.029780 | 0.989872 | 0.950139 | 1.048929 | 1.072843 | 1.041818 |
| secondary | matched | HTTP repeat | 0.952586 | 0.989895 | 1.000896 | 0.942961 | 0.990783 | 0.951733 | 0.937163 | 1.016458 | 1.006187 | 1.015548 |
| secondary | matched | Rust first | 1.049809 | 0.977511 | 1.080902 | 1.026200 | 1.056594 | 0.971234 | 1.029449 | 1.019778 | 0.996844 | 0.943450 |
| secondary | matched | Rust repeat | 1.018973 | 0.999457 | 1.186775 | 1.018420 | 1.186131 | 0.858607 | 1.000519 | 1.018445 | 1.017892 | 0.858162 |
| secondary | ridge | HTTP first | 1.089129 | 1.014149 | 1.084367 | 1.104539 | 1.099709 | 1.004392 | 1.000503 | 1.088581 | 1.103983 | 1.003887 |
| secondary | ridge | HTTP repeat | 0.907065 | 1.046478 | 1.016667 | 0.949223 | 1.063920 | 0.892194 | 0.885969 | 1.023811 | 1.071395 | 1.007026 |
| secondary | ridge | Rust first | 1.006510 | 1.023372 | 0.998910 | 1.030034 | 1.022257 | 1.007608 | 1.031212 | 0.976046 | 0.998858 | 0.977111 |
| secondary | ridge | Rust repeat | 1.009220 | 1.003277 | 1.078839 | 1.012527 | 1.082374 | 0.935468 | 0.993676 | 1.015642 | 1.018970 | 0.941421 |

## Latency and serial throughput

Nearest-rank quantiles use 120 calls for crossings, 240 for scatter and 360 per full cohort in each arm and API pass. Durations are milliseconds. QPS divides the number of calls by total query seconds. The export includes every individual request and subset.

| Set | API | Arm | Calls | p50 | p95 | p99 | Max | QPS |
|---|---|---|---|---|---|---|---|---|
| primary | Rust first | T | 360 | 1.7109 | 2.5763 | 3.2698 | 4.4244 | 557.0 |
| primary | Rust first | Z | 360 | 1.8507 | 2.4012 | 2.8490 | 3.3978 | 550.2 |
| primary | Rust first | B | 360 | 1.7730 | 2.4665 | 2.9547 | 7.9289 | 557.1 |
| primary | Rust first | D | 360 | 1.6269 | 2.3901 | 3.0642 | 5.5237 | 582.0 |
| primary | Rust first | S | 360 | 1.7244 | 2.5332 | 2.8897 | 4.0561 | 557.0 |
| scatter | Rust first | T | 240 | 1.6872 | 2.2832 | 2.8606 | 3.4031 | 589.0 |
| scatter | Rust first | Z | 240 | 1.8267 | 2.3855 | 2.8490 | 3.3978 | 551.5 |
| scatter | Rust first | B | 240 | 1.7487 | 2.4665 | 2.8401 | 3.0240 | 571.4 |
| scatter | Rust first | D | 240 | 1.5953 | 2.2412 | 2.6552 | 5.5237 | 611.0 |
| scatter | Rust first | S | 240 | 1.6821 | 2.2157 | 2.6698 | 2.7359 | 588.5 |
| crossings | Rust first | T | 120 | 1.6787 | 2.2282 | 2.5278 | 3.0350 | 595.2 |
| crossings | Rust first | Z | 120 | 1.9070 | 2.4012 | 2.8490 | 3.0606 | 531.6 |
| crossings | Rust first | B | 120 | 1.7402 | 2.5491 | 2.9547 | 3.0240 | 572.4 |
| crossings | Rust first | D | 120 | 1.5908 | 2.1431 | 2.6395 | 2.8682 | 617.5 |
| crossings | Rust first | S | 120 | 1.6767 | 2.1470 | 2.4114 | 2.6698 | 594.6 |
| secondary | Rust first | T | 360 | 0.6462 | 1.1337 | 1.4014 | 2.7218 | 1439.8 |
| secondary | Rust first | Z | 360 | 0.6703 | 1.1118 | 1.6170 | 31.7020 | 1263.8 |
| secondary | Rust first | B | 360 | 0.6521 | 1.0368 | 1.3075 | 2.0472 | 1504.1 |
| secondary | Rust first | D | 360 | 0.6517 | 1.0374 | 1.1476 | 1.9175 | 1510.2 |
| secondary | Rust first | S | 360 | 0.6541 | 1.1328 | 1.5601 | 1.6546 | 1437.4 |
| primary | Rust repeat | T | 360 | 1.4422 | 1.9249 | 2.0405 | 2.3335 | 661.0 |
| primary | Rust repeat | Z | 360 | 1.5154 | 1.9572 | 2.0680 | 2.1900 | 648.7 |
| primary | Rust repeat | B | 360 | 1.4676 | 1.8305 | 1.9330 | 6.1899 | 663.0 |
| primary | Rust repeat | D | 360 | 1.4141 | 1.7030 | 1.7519 | 2.2847 | 707.6 |
| primary | Rust repeat | S | 360 | 1.5372 | 1.9472 | 2.0597 | 2.4985 | 655.8 |
| scatter | Rust repeat | T | 240 | 1.4422 | 1.7783 | 1.8283 | 1.8591 | 672.2 |
| scatter | Rust repeat | Z | 240 | 1.5660 | 1.9891 | 2.0757 | 2.1900 | 627.4 |
| scatter | Rust repeat | B | 240 | 1.4788 | 1.8376 | 1.9330 | 6.1899 | 650.2 |
| scatter | Rust repeat | D | 240 | 1.3678 | 1.6949 | 1.7519 | 2.2847 | 711.1 |
| scatter | Rust repeat | S | 240 | 1.5329 | 1.7833 | 2.0597 | 2.4985 | 664.8 |
| crossings | Rust repeat | T | 120 | 1.4330 | 1.7866 | 1.8283 | 1.8382 | 670.5 |
| crossings | Rust repeat | Z | 120 | 1.5887 | 2.0085 | 2.0757 | 2.1900 | 598.6 |
| crossings | Rust repeat | B | 120 | 1.4334 | 1.8455 | 1.9330 | 2.0085 | 656.3 |
| crossings | Rust repeat | D | 120 | 1.3650 | 1.7017 | 1.7985 | 2.2847 | 709.6 |
| crossings | Rust repeat | S | 120 | 1.4636 | 1.7606 | 1.8100 | 2.4985 | 669.0 |
| secondary | Rust repeat | T | 360 | 0.5634 | 0.8041 | 0.9039 | 0.9478 | 1804.0 |
| secondary | Rust repeat | Z | 360 | 0.5764 | 0.8469 | 0.9713 | 1.1008 | 1755.9 |
| secondary | Rust repeat | B | 360 | 0.5661 | 0.6664 | 0.7458 | 1.0555 | 1883.6 |
| secondary | Rust repeat | D | 360 | 0.5682 | 0.6814 | 0.7808 | 1.3121 | 1870.8 |
| secondary | Rust repeat | S | 360 | 0.5584 | 0.8085 | 0.9328 | 2.1397 | 1790.8 |
| primary | HTTP first | T | 360 | 4.0412 | 6.1501 | 10.0162 | 21.9295 | 229.7 |
| primary | HTTP first | Z | 360 | 4.1493 | 5.7520 | 7.9290 | 28.0498 | 227.5 |
| primary | HTTP first | B | 360 | 3.9668 | 5.7701 | 8.3435 | 9.9279 | 238.2 |
| primary | HTTP first | D | 360 | 3.9258 | 5.9210 | 7.8027 | 8.2421 | 241.5 |
| primary | HTTP first | S | 360 | 4.0339 | 5.7701 | 6.5244 | 8.9685 | 236.4 |
| scatter | HTTP first | T | 240 | 3.8685 | 5.5196 | 8.1221 | 21.9295 | 241.1 |
| scatter | HTTP first | Z | 240 | 4.0317 | 5.5502 | 6.6600 | 9.9475 | 239.7 |
| scatter | HTTP first | B | 240 | 3.8112 | 5.4548 | 8.5839 | 9.9279 | 247.8 |
| scatter | HTTP first | D | 240 | 3.7568 | 5.2114 | 6.2154 | 6.5796 | 255.2 |
| scatter | HTTP first | S | 240 | 3.8908 | 5.2690 | 5.9315 | 7.6495 | 249.4 |
| crossings | HTTP first | T | 120 | 3.8536 | 5.4097 | 7.1998 | 21.9295 | 241.3 |
| crossings | HTTP first | Z | 120 | 4.0840 | 5.5907 | 6.5610 | 6.6600 | 234.8 |
| crossings | HTTP first | B | 120 | 3.7658 | 5.4548 | 8.5839 | 9.7852 | 247.5 |
| crossings | HTTP first | D | 120 | 3.7502 | 5.1936 | 5.9989 | 6.2154 | 256.8 |
| crossings | HTTP first | S | 120 | 3.8958 | 5.6292 | 6.2269 | 7.6495 | 246.6 |
| secondary | HTTP first | T | 360 | 2.8874 | 5.1972 | 7.5923 | 9.3714 | 329.9 |
| secondary | HTTP first | Z | 360 | 3.0020 | 5.1786 | 9.3795 | 11.4545 | 316.9 |
| secondary | HTTP first | B | 360 | 2.7757 | 4.6876 | 6.7906 | 9.9737 | 345.6 |
| secondary | HTTP first | D | 360 | 2.8625 | 4.8329 | 8.3066 | 15.1421 | 335.0 |
| secondary | HTTP first | S | 360 | 2.8902 | 4.8804 | 5.7625 | 12.2537 | 331.3 |
| primary | HTTP repeat | T | 360 | 3.4047 | 5.0646 | 9.6050 | 19.2208 | 273.0 |
| primary | HTTP repeat | Z | 360 | 3.5068 | 4.4103 | 6.3525 | 7.2217 | 280.0 |
| primary | HTTP repeat | B | 360 | 3.4095 | 4.5180 | 5.8793 | 15.7988 | 285.0 |
| primary | HTTP repeat | D | 360 | 3.3282 | 4.4022 | 5.8878 | 7.9183 | 291.0 |
| primary | HTTP repeat | S | 360 | 3.4287 | 4.5190 | 6.4863 | 9.8450 | 280.6 |
| scatter | HTTP repeat | T | 240 | 3.3707 | 5.4563 | 9.6050 | 11.3302 | 278.8 |
| scatter | HTTP repeat | Z | 240 | 3.5068 | 4.2498 | 5.8456 | 6.5934 | 280.7 |
| scatter | HTTP repeat | B | 240 | 3.3730 | 4.2366 | 5.6195 | 6.3093 | 294.2 |
| scatter | HTTP repeat | D | 240 | 3.2709 | 4.3548 | 6.7568 | 7.9183 | 297.0 |
| scatter | HTTP repeat | S | 240 | 3.3682 | 4.0505 | 5.1221 | 9.8450 | 290.8 |
| crossings | HTTP repeat | T | 120 | 3.3398 | 4.1352 | 9.9928 | 11.3302 | 287.6 |
| crossings | HTTP repeat | Z | 120 | 3.5507 | 4.0592 | 6.3525 | 6.5934 | 278.1 |
| crossings | HTTP repeat | B | 120 | 3.3552 | 4.2366 | 5.0658 | 5.6195 | 296.7 |
| crossings | HTTP repeat | D | 120 | 3.2994 | 4.2757 | 4.9306 | 7.9183 | 298.9 |
| crossings | HTTP repeat | S | 120 | 3.3682 | 3.9488 | 4.6425 | 5.1221 | 295.7 |
| secondary | HTTP repeat | T | 360 | 2.5176 | 3.7423 | 6.0492 | 21.5084 | 386.7 |
| secondary | HTTP repeat | Z | 360 | 2.5696 | 3.6096 | 5.8062 | 6.8696 | 396.0 |
| secondary | HTTP repeat | B | 360 | 2.5615 | 3.8288 | 5.2015 | 18.0085 | 388.5 |
| secondary | HTTP repeat | D | 360 | 2.5112 | 3.2600 | 4.9274 | 5.7531 | 418.3 |
| secondary | HTTP repeat | S | 360 | 2.5391 | 3.7317 | 5.5889 | 7.4598 | 396.9 |

## Whole-process time and memory

Every row covers 60 processes with 24 calls each. Wall and peak RSS report medians of process observations. Max peak is the largest process peak. Wall QPS divides calls by summed process seconds. Drop sums the separate native result destruction clocks.

| API | Arm | Calls | Wall ms | Wall QPS | Peak MiB | Max peak MiB | Drop ms |
|---|---|---|---|---|---|---|---|
| Rust | T | 1440 | 96.33 | 246.5 | 19.28 | 19.70 | 1.109 |
| Rust | Z | 1440 | 95.05 | 242.2 | 19.46 | 20.30 | 1.230 |
| Rust | B | 1440 | 90.66 | 251.7 | 19.37 | 20.00 | 1.199 |
| Rust | D | 1440 | 92.68 | 253.4 | 19.42 | 19.86 | 1.241 |
| Rust | S | 1440 | 94.79 | 247.7 | 19.23 | 19.97 | 1.246 |
| HTTP | T | 1440 | 138.41 | 169.1 | 18.34 | 19.55 | n/a |
| HTTP | Z | 1440 | 140.67 | 169.5 | 18.48 | 19.02 | n/a |
| HTTP | B | 1440 | 137.46 | 173.2 | 18.22 | 19.02 | n/a |
| HTTP | D | 1440 | 137.57 | 171.7 | 18.45 | 19.94 | n/a |
| HTTP | S | 1440 | 140.15 | 171.8 | 18.26 | 19.73 | n/a |

Ratios divide matched process measurements and take the geometric mean over 60 blocks. Higher counts blocks in which the numerator exceeded the denominator. Query sums all 24 query clocks per process. The process-level measures include both cohorts.

| API | Pair | Peak RSS | Higher /60 | Wall | Higher /60 | Query | Higher /60 |
|---|---|---|---|---|---|---|---|
| Rust | B/T | 1.005351 | 39 | 0.977565 | 23 | 0.985943 | 16 |
| Rust | D/B | 1.004649 | 27 | 0.993443 | 33 | 0.963034 | 5 |
| Rust | B/Z | 0.994928 | 28 | 0.966552 | 25 | 0.958373 | 3 |
| Rust | D/T | 1.010025 | 39 | 0.971154 | 22 | 0.949496 | 4 |
| Rust | D/Z | 0.999554 | 26 | 0.960214 | 24 | 0.922946 | 2 |
| Rust | Z/T | 1.010476 | 43 | 1.011393 | 28 | 1.028767 | 42 |
| Rust | S/T | 0.999831 | 28 | 0.994481 | 29 | 1.003432 | 30 |
| Rust | B/S | 1.005520 | 38 | 0.982989 | 24 | 0.982571 | 15 |
| Rust | D/S | 1.010195 | 42 | 0.976544 | 23 | 0.946249 | 4 |
| Rust | Z/S | 1.010646 | 45 | 1.017006 | 33 | 1.025248 | 42 |
| HTTP | B/T | 0.995485 | 26 | 0.980460 | 18 | 0.973072 | 21 |
| HTTP | D/B | 1.007257 | 36 | 1.005932 | 29 | 0.984544 | 25 |
| HTTP | B/Z | 0.988887 | 22 | 0.978879 | 19 | 0.965398 | 17 |
| HTTP | D/T | 1.002709 | 33 | 0.986276 | 22 | 0.958032 | 21 |
| HTTP | D/Z | 0.996064 | 23 | 0.984686 | 23 | 0.950477 | 12 |
| HTTP | Z/T | 1.006672 | 35 | 1.001615 | 35 | 1.007948 | 34 |
| HTTP | S/T | 0.998777 | 27 | 0.988624 | 28 | 0.986565 | 29 |
| HTTP | B/S | 0.996704 | 30 | 0.991742 | 20 | 0.986323 | 21 |
| HTTP | D/S | 1.003937 | 33 | 0.997625 | 27 | 0.971078 | 21 |
| HTTP | Z/S | 1.007904 | 34 | 1.013141 | 39 | 1.021674 | 39 |

## Paired sham sensitivity

These additional calculations use all observed clocks. They do not change the registered estimates. First compare each primary ratio within one reversal pair against one and against the range between S/T and T/S in the same two blocks. Faster, slower and tied compare with one. Below, above and inside compare with that sham range, including its endpoints in the last count.

| API | Pair | Faster | Slower | Tied | Below | Above | Inside |
|---|---|---|---|---|---|---|---|
| Rust first | B/T | 5 | 25 | 0 | 2 | 18 | 10 |
| Rust repeat | B/T | 7 | 23 | 0 | 2 | 13 | 15 |
| HTTP first | B/T | 13 | 17 | 0 | 8 | 9 | 13 |
| HTTP repeat | B/T | 15 | 15 | 0 | 7 | 9 | 14 |
| Rust first | D/B | 28 | 2 | 0 | 22 | 1 | 7 |
| Rust repeat | D/B | 30 | 0 | 0 | 29 | 0 | 1 |
| HTTP first | D/B | 15 | 15 | 0 | 10 | 7 | 13 |
| HTTP repeat | D/B | 17 | 13 | 0 | 12 | 5 | 13 |

Next keep the numerator fixed and replace the weighted denominator by a mixture of 15 T and 15 S pairs. Low and high give the extremes over all 1,180,980 assignments with the stated [balance constraints](METHOD.md#paired-sham-sensitivity). Each pair uses the same denominator in both orders. The first two columns of estimates show the original comparisons using T alone and S alone. No sampling inference follows.

| Set | API | Arm | Over T | Over S | Low | High |
|---|---|---|---|---|---|---|
| crossings | Rust first | B | 1.037099 | 1.034777 | 1.021354 | 1.050729 |
| crossings | Rust first | D | 0.963164 | 0.961008 | 0.948542 | 0.975823 |
| crossings | Rust first | Z | 1.119976 | 1.117468 | 1.102973 | 1.134695 |
| crossings | Rust repeat | B | 1.021409 | 1.019714 | 1.008552 | 1.032712 |
| crossings | Rust repeat | D | 0.944218 | 0.942651 | 0.932333 | 0.954667 |
| crossings | Rust repeat | Z | 1.119836 | 1.117977 | 1.105740 | 1.132229 |
| crossings | HTTP first | B | 0.990711 | 0.989030 | 0.941405 | 1.040830 |
| crossings | HTTP first | D | 0.958422 | 0.956796 | 0.910723 | 1.006908 |
| crossings | HTTP first | Z | 1.052275 | 1.050490 | 0.999905 | 1.105509 |
| crossings | HTTP repeat | B | 0.988056 | 0.993249 | 0.946658 | 1.036685 |
| crossings | HTTP repeat | D | 0.981161 | 0.986318 | 0.940052 | 1.029450 |
| crossings | HTTP repeat | Z | 1.055485 | 1.061033 | 1.011262 | 1.107432 |
| scatter | Rust first | B | 1.030355 | 1.028979 | 1.016319 | 1.043190 |
| scatter | Rust first | D | 0.962365 | 0.961080 | 0.949255 | 0.974354 |
| scatter | Rust first | Z | 1.067526 | 1.066101 | 1.052984 | 1.080825 |
| scatter | Rust repeat | B | 1.030411 | 1.019958 | 1.015906 | 1.034521 |
| scatter | Rust repeat | D | 0.945177 | 0.935589 | 0.931871 | 0.948947 |
| scatter | Rust repeat | Z | 1.071261 | 1.060393 | 1.056180 | 1.075534 |
| scatter | HTTP first | B | 0.983623 | 1.003235 | 0.955416 | 1.032854 |
| scatter | HTTP first | D | 0.955536 | 0.974588 | 0.928135 | 1.003361 |
| scatter | HTTP first | Z | 1.018847 | 1.039161 | 0.989630 | 1.069841 |
| scatter | HTTP repeat | B | 0.953316 | 0.987324 | 0.934788 | 1.006892 |
| scatter | HTTP repeat | D | 0.944935 | 0.978644 | 0.926570 | 0.998040 |
| scatter | HTTP repeat | Z | 1.000755 | 1.036456 | 0.981306 | 1.056998 |
