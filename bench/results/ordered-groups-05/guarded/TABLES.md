# Weighted ordering and guarded recovery · complete results

See the [measurement rules](METHOD.md) and [interpretation](README.md). The first six queries form the primary cohort. The next six repeat prior requests on the new store. Each cohort, API and pass has its own estimates. Only process measurements cover both passes and both cohorts.

## Observed diagnostic work

Counters agree across APIs and diagnostic passes. Candidates count possible witness products. Hits count matched endpoint pairs. Uniform counts hits with constant complete order words on each side. F and S push one record per logical row. T pushes one per uniform hit and the full product otherwise. The F, S and T packed column reports the measured run count and distribution passes. X reports direct emission positions or the ordinary replay run count and passes. Z either emitted directly with the X counters or packed with the T counters. Timed processes had no traces.

| Query | Candidates | Inner | Hits | Uniform | Rows | T pushes | F, S, T packed | X | Z |
|---|---|---|---|---|---|---|---|---|---|
| strideok | 524288 | 128 | 256 | 160 | 16384 | 5536 | 5536 / 4 | direct 256 | direct |
| stridelate | 524288 | 128 | 256 | 160 | 16384 | 5536 | 5536 / 4 | replay 5536 / 4 | packed |
| fringeok | 450560 | 128 | 2560 | 640 | 12160 | 7040 | 7040 / 4 | direct 2048 | direct |
| fringelate | 450560 | 128 | 2560 | 640 | 12160 | 7040 | 7040 / 4 | replay 12129 / 4 | packed |
| singleok | 130048 | 127 | 16256 | 16256 | 16256 | 16256 | 16256 / 3 | direct 2032 | direct |
| tightwide | 524256 | 129 | 513 | 513 | 16377 | 513 | 513 / 3 | replay 16377 / 3 | packed |
| ridgeok | 131072 | 128 | 1024 | 1024 | 16384 | 1024 | 1024 / 3 | direct 1024 | direct |
| ridgelate | 131072 | 128 | 1024 | 1024 | 16384 | 1024 | 1024 / 4 | replay 16384 / 4 | packed |
| foldok | 131072 | 128 | 512 | 512 | 8192 | 512 | 512 / 2 | direct 1024 | direct |
| foldlate | 131072 | 128 | 512 | 512 | 8192 | 512 | 512 / 4 | replay 1024 / 4 | packed |
| denseok | 27648 | 128 | 6784 | 6784 | 20352 | 6784 | 6784 / 3 | direct 1024 | direct |
| denselate | 27648 | 128 | 6784 | 6784 | 20352 | 6784 | 6784 / 4 | replay 20352 / 4 | packed |

On this snapshot the F, S and T packed run counts all equal the weighted push count. The original packer already coalesces adjacent identical keys. A reduction in pushes leaves distribution and logical row expansion to do.

## All registered contrasts

Lower than one favors the numerator. Overall covers all six requests in the named cohort. Legal and declined refer to X eligibility. The four nonuniform requests and their legal and declined halves overlap the other primary sets. Each value is the geometric mean of 60 matched ratios of total query clocks within a block. Each individual request uses the same calculation on that request alone.

### Primary timing ratios

| Set or query | API | T/F | Z/T | Z/X | X/F | S/F | T/S | Z/F | T/X | X/S | Z/S |
|---|---|---|---|---|---|---|---|---|---|---|---|
| overall | Rust first | 0.995823 | 1.000048 | 0.060457 | 16.472407 | 0.999023 | 0.996797 | 0.995870 | 0.060454 | 16.488517 | 0.996844 |
| overall | Rust repeat | 0.986546 | 1.017341 | 0.068455 | 14.661525 | 1.000356 | 0.986194 | 1.003654 | 0.067288 | 14.656300 | 1.003296 |
| overall | HTTP first | 0.984951 | 1.002110 | 0.128626 | 7.673647 | 1.011438 | 0.973812 | 0.987029 | 0.128355 | 7.586871 | 0.975867 |
| overall | HTTP repeat | 1.003873 | 1.029714 | 0.153161 | 6.749111 | 1.001176 | 1.002694 | 1.033703 | 0.148742 | 6.741182 | 1.032488 |
| legal | Rust first | 1.008887 | 0.941933 | 0.988569 | 0.961292 | 0.999798 | 1.009091 | 0.950304 | 1.049511 | 0.961487 | 0.950497 |
| legal | Rust repeat | 0.996479 | 0.956270 | 0.962880 | 0.989639 | 0.996124 | 1.000356 | 0.952903 | 1.006912 | 0.993490 | 0.956611 |
| legal | HTTP first | 0.985129 | 0.964275 | 0.934392 | 1.016635 | 0.988285 | 0.996807 | 0.949935 | 0.969010 | 1.028686 | 0.961196 |
| legal | HTTP repeat | 1.005544 | 1.000920 | 0.934829 | 1.076635 | 1.002566 | 1.002971 | 1.006470 | 0.933970 | 1.073879 | 1.003894 |
| declined | Rust first | 0.978794 | 1.071282 | 0.030372 | 34.524527 | 0.998392 | 0.980370 | 1.048564 | 0.028351 | 34.580116 | 1.050253 |
| declined | Rust repeat | 0.975250 | 1.087657 | 0.035300 | 30.049417 | 1.005098 | 0.970303 | 1.060737 | 0.032455 | 29.897007 | 1.055357 |
| declined | HTTP first | 0.985928 | 1.043907 | 0.068692 | 14.983075 | 1.036892 | 0.950849 | 1.029217 | 0.065803 | 14.449983 | 0.992598 |
| declined | HTTP repeat | 1.000677 | 1.061462 | 0.083618 | 12.702836 | 1.000621 | 1.000056 | 1.062181 | 0.078776 | 12.694955 | 1.061522 |
| nonuniform | Rust first | 0.981656 | 1.062023 | 0.062733 | 16.618642 | 1.002916 | 0.978802 | 1.042541 | 0.059070 | 16.570330 | 1.039510 |
| nonuniform | Rust repeat | 0.984423 | 1.066118 | 0.072395 | 14.496915 | 1.003481 | 0.981008 | 1.049511 | 0.067906 | 14.446627 | 1.045870 |
| nonuniform | HTTP first | 0.975393 | 1.027371 | 0.129311 | 7.749481 | 1.010787 | 0.964984 | 1.002091 | 0.125866 | 7.666776 | 0.991396 |
| nonuniform | HTTP repeat | 0.998485 | 1.045831 | 0.155467 | 6.716851 | 0.996697 | 1.001794 | 1.044246 | 0.148654 | 6.739111 | 1.047707 |
| nonuniform_legal | Rust first | 0.979311 | 1.019093 | 0.990603 | 1.007476 | 1.008093 | 0.971449 | 0.998009 | 0.972044 | 0.999388 | 0.989997 |
| nonuniform_legal | Rust repeat | 0.980691 | 1.015251 | 0.961534 | 1.035478 | 0.998653 | 0.982013 | 0.995647 | 0.947090 | 1.036874 | 0.996990 |
| nonuniform_legal | HTTP first | 0.966214 | 0.993178 | 0.928397 | 1.033632 | 0.980961 | 0.984966 | 0.959622 | 0.934775 | 1.053693 | 0.978246 |
| nonuniform_legal | HTTP repeat | 0.995045 | 1.024231 | 0.931479 | 1.094127 | 0.999436 | 0.995607 | 1.019156 | 0.909442 | 1.094745 | 1.019731 |
| nonuniform_declined | Rust first | 0.984216 | 1.105314 | 0.033575 | 32.400871 | 0.998280 | 0.985912 | 1.087867 | 0.030376 | 32.456708 | 1.089742 |
| nonuniform_declined | Rust repeat | 0.988237 | 1.117007 | 0.039335 | 28.062938 | 1.008388 | 0.980016 | 1.103867 | 0.035215 | 27.829494 | 1.094684 |
| nonuniform_declined | HTTP first | 0.984362 | 1.065108 | 0.071093 | 14.747608 | 1.042144 | 0.944554 | 1.048451 | 0.066747 | 14.151215 | 1.006052 |
| nonuniform_declined | HTTP repeat | 0.999587 | 1.065555 | 0.086334 | 12.337113 | 0.995531 | 1.004074 | 1.065114 | 0.081023 | 12.392493 | 1.069895 |
| strideok | Rust first | 0.958141 | 1.004263 | 0.986921 | 0.974978 | 1.006165 | 0.952270 | 0.962226 | 0.982731 | 0.969004 | 0.956330 |
| strideok | Rust repeat | 0.968273 | 0.998079 | 0.974590 | 0.991610 | 0.995578 | 0.972574 | 0.966413 | 0.976466 | 0.996014 | 0.970705 |
| strideok | HTTP first | 0.945315 | 0.987971 | 0.920349 | 1.014771 | 0.978051 | 0.966530 | 0.933944 | 0.931555 | 1.037545 | 0.954903 |
| strideok | HTTP repeat | 0.992520 | 1.016354 | 0.930090 | 1.084573 | 0.998153 | 0.994356 | 1.008751 | 0.915125 | 1.086580 | 1.010618 |
| stridelate | Rust first | 0.964962 | 1.096187 | 0.031834 | 33.228179 | 0.993071 | 0.971695 | 1.057779 | 0.029040 | 33.460013 | 1.065160 |
| stridelate | Rust repeat | 0.975456 | 1.098597 | 0.039065 | 27.432225 | 1.014615 | 0.961405 | 1.071633 | 0.035559 | 27.037079 | 1.056197 |
| stridelate | HTTP first | 0.969762 | 1.054810 | 0.075297 | 13.585051 | 1.042891 | 0.929879 | 1.022915 | 0.071385 | 13.026338 | 0.980845 |
| stridelate | HTTP repeat | 0.989771 | 1.063700 | 0.095550 | 11.018504 | 1.009428 | 0.980527 | 1.052819 | 0.089828 | 10.915597 | 1.042987 |
| fringeok | Rust first | 0.997864 | 1.030444 | 0.995265 | 1.033135 | 1.010114 | 0.987873 | 1.028244 | 0.965861 | 1.022791 | 1.017948 |
| fringeok | Rust repeat | 0.990926 | 1.029021 | 0.954318 | 1.068495 | 1.001739 | 0.989206 | 1.019684 | 0.927404 | 1.066640 | 1.017913 |
| fringeok | HTTP first | 0.985645 | 1.001169 | 0.938291 | 1.051696 | 0.983964 | 1.001708 | 0.986797 | 0.937196 | 1.068836 | 1.002879 |
| fringeok | HTTP repeat | 0.997097 | 1.029828 | 0.934720 | 1.098551 | 1.000278 | 0.996820 | 1.026838 | 0.907647 | 1.098246 | 1.026553 |
| fringelate | Rust first | 0.999512 | 1.113104 | 0.035170 | 31.633836 | 1.002030 | 0.997487 | 1.112561 | 0.031596 | 31.569746 | 1.110307 |
| fringelate | Rust repeat | 0.998689 | 1.131176 | 0.039764 | 28.409979 | 1.003246 | 0.995457 | 1.129693 | 0.035153 | 28.318046 | 1.126037 |
| fringelate | HTTP first | 0.999071 | 1.076165 | 0.067881 | 15.839019 | 1.026916 | 0.972884 | 1.075165 | 0.063077 | 15.423866 | 1.046984 |
| fringelate | HTTP repeat | 1.005962 | 1.068531 | 0.078817 | 13.638018 | 0.987135 | 1.019073 | 1.074902 | 0.073762 | 13.815763 | 1.088912 |
| singleok | Rust first | 1.042728 | 0.844439 | 0.987478 | 0.891686 | 0.987173 | 1.056276 | 0.880520 | 1.169388 | 0.903272 | 0.891961 |
| singleok | Rust repeat | 1.022664 | 0.862567 | 0.967567 | 0.911686 | 0.992122 | 1.030785 | 0.882117 | 1.121729 | 0.918925 | 0.889121 |
| singleok | HTTP first | 1.013909 | 0.923903 | 0.944378 | 0.991927 | 1.002698 | 1.011180 | 0.936754 | 1.022161 | 0.989257 | 0.934233 |
| singleok | HTTP repeat | 1.024316 | 0.947284 | 0.935820 | 1.036864 | 1.008373 | 1.015811 | 0.970318 | 0.987898 | 1.028254 | 0.962261 |
| tightwide | Rust first | 0.966179 | 0.997293 | 0.024680 | 39.041664 | 0.998538 | 0.967593 | 0.963563 | 0.024747 | 39.098812 | 0.964974 |
| tightwide | Rust repeat | 0.945186 | 1.017882 | 0.027963 | 34.405157 | 0.997360 | 0.947688 | 0.962088 | 0.027472 | 34.496240 | 0.964635 |
| tightwide | HTTP first | 0.986436 | 1.008934 | 0.064573 | 15.412867 | 1.028388 | 0.959206 | 0.995248 | 0.064001 | 14.987409 | 0.967775 |
| tightwide | HTTP repeat | 1.000457 | 1.049397 | 0.077927 | 13.472619 | 1.013367 | 0.987260 | 1.049876 | 0.074259 | 13.294900 | 1.036027 |

### Primary losses out of 60 blocks

Counts use strict comparisons on integer durations. A suffix such as + 1t denotes one additional exact tie. The export retains both clocks and positions for each individual loss and group loss.

| Set or query | API | T/F | Z/T | Z/X | X/F | S/F | T/S | Z/F | T/X | X/S | Z/S |
|---|---|---|---|---|---|---|---|---|---|---|---|
| overall | Rust first | 17 | 41 | 0 | 60 | 29 | 21 | 29 | 0 | 60 | 27 |
| overall | Rust repeat | 13 | 46 | 0 | 60 | 28 | 13 | 33 | 0 | 60 | 33 |
| overall | HTTP first | 24 | 32 | 0 | 60 | 27 | 24 | 26 | 0 | 60 | 30 |
| overall | HTTP repeat | 28 | 34 | 0 | 60 | 36 | 28 | 37 | 0 | 60 | 30 |
| legal | Rust first | 23 | 8 | 29 | 9 | 28 | 31 | 10 | 52 | 8 | 8 |
| legal | Rust repeat | 27 | 4 | 18 | 19 | 30 | 31 | 5 | 35 | 24 | 5 |
| legal | HTTP first | 23 | 20 | 15 | 35 | 24 | 30 | 14 | 18 | 41 | 19 |
| legal | HTTP repeat | 33 | 23 | 9 | 53 | 33 | 30 | 26 | 11 | 50 | 19 |
| declined | Rust first | 16 | 55 | 0 | 60 | 29 | 19 | 54 | 0 | 60 | 51 |
| declined | Rust repeat | 15 | 60 | 0 | 60 | 36 | 10 | 60 | 0 | 60 | 55 |
| declined | HTTP first | 26 | 46 | 0 | 60 | 31 | 22 | 37 | 0 | 60 | 37 |
| declined | HTTP repeat | 30 | 49 | 0 | 60 | 35 | 25 | 47 | 0 | 60 | 41 |
| nonuniform | Rust first | 12 | 57 | 0 | 60 | 28 | 20 | 53 | 0 | 60 | 53 |
| nonuniform | Rust repeat | 19 | 59 | 0 | 60 | 32 | 15 | 59 | 0 | 60 | 57 |
| nonuniform | HTTP first | 21 | 44 | 0 | 60 | 26 | 21 | 39 | 0 | 60 | 37 |
| nonuniform | HTTP repeat | 26 | 46 | 0 | 60 | 31 | 26 | 45 | 0 | 60 | 43 |
| nonuniform_legal | Rust first | 18 | 42 | 27 | 34 | 30 | 18 | 28 | 19 | 33 | 30 |
| nonuniform_legal | Rust repeat | 16 | 42 | 22 | 42 | 29 | 14 | 27 | 16 | 42 | 34 |
| nonuniform_legal | HTTP first | 21 | 31 | 12 | 38 | 24 | 27 | 24 | 12 | 42 | 27 |
| nonuniform_legal | HTTP repeat | 29 | 35 | 12 | 54 | 37 | 28 | 33 | 7 | 52 | 31 |
| nonuniform_declined | Rust first | 22 | 58 | 0 | 60 | 28 | 20 | 57 | 0 | 60 | 57 |
| nonuniform_declined | Rust repeat | 22 | 60 | 0 | 60 | 36 | 21 | 60 | 0 | 60 | 59 |
| nonuniform_declined | HTTP first | 24 | 45 | 0 | 60 | 34 | 23 | 48 | 0 | 60 | 41 |
| nonuniform_declined | HTTP repeat | 25 | 50 | 0 | 60 | 27 | 28 | 52 | 0 | 60 | 47 |
| strideok | Rust first | 16 | 32 | 25 | 23 | 33 | 15 | 16 | 28 | 18 | 14 |
| strideok | Rust repeat | 19 | 32 | 22 | 29 | 33 | 18 | 16 | 26 | 26 | 15 |
| strideok | HTTP first | 15 | 37 | 18 | 35 | 20 | 22 | 18 | 16 | 37 | 21 |
| strideok | HTTP repeat | 27 | 29 | 15 | 46 | 34 | 28 | 28 | 16 | 45 | 27 |
| stridelate | Rust first | 20 | 54 | 0 | 60 | 27 | 20 | 49 | 0 | 60 | 49 |
| stridelate | Rust repeat | 16 | 57 | 0 | 60 | 35 | 15 | 56 | 0 | 60 | 54 |
| stridelate | HTTP first | 25 | 40 | 0 | 60 | 31 | 22 | 36 | 0 | 60 | 31 |
| stridelate | HTTP repeat | 22 | 48 | 0 | 60 | 31 | 19 | 44 | 0 | 60 | 39 |
| fringeok | Rust first | 31 | 44 | 30 | 41 | 27 | 29 | 40 | 20 | 43 | 35 |
| fringeok | Rust repeat | 24 | 44 | 19 | 45 | 30 | 25 | 37 | 10 | 48 | 39 |
| fringeok | HTTP first | 29 | 28 | 16 | 38 | 26 | 29 | 29 | 16 | 41 | 34 |
| fringeok | HTTP repeat | 29 | 33 | 16 | 50 | 34 | 28 | 37 | 9 | 48 | 37 |
| fringelate | Rust first | 29 | 57 | 0 | 60 | 31 | 28 | 58 | 0 | 60 | 57 |
| fringelate | Rust repeat | 28 | 60 | 0 | 60 | 30 | 27 | 59 | 0 | 60 | 58 |
| fringelate | HTTP first | 33 | 45 | 0 | 60 | 32 | 32 | 46 | 0 | 60 | 44 |
| fringelate | HTTP repeat | 31 | 47 | 0 | 60 | 31 | 30 | 49 | 0 | 60 | 48 |
| singleok | Rust first | 36 | 1 | 29 | 4 | 26 | 43 | 3 | 56 | 5 | 2 |
| singleok | Rust repeat | 41 | 1 | 18 | 6 | 23 | 43 | 1 | 56 | 9 | 2 |
| singleok | HTTP first | 32 | 13 | 17 | 33 | 31 | 33 | 11 | 33 | 30 | 13 |
| singleok | HTTP repeat | 37 | 10 | 14 | 31 | 29 | 40 | 18 | 30 | 32 | 11 |
| tightwide | Rust first | 15 | 33 | 0 | 60 | 29 | 18 | 18 | 0 | 60 | 27 |
| tightwide | Rust repeat | 6 | 35 | 0 | 60 | 28 | 9 | 11 | 0 | 60 | 12 |
| tightwide | HTTP first | 23 | 36 | 0 | 60 | 31 | 21 | 25 | 0 | 60 | 28 |
| tightwide | HTTP repeat | 32 | 28 | 0 | 60 | 33 | 23 | 30 | 0 | 60 | 24 |

### Primary calibration against both packed processes

Each triple counts faster than both / slower than both / between or tied. The three counts sum to 60. Spread is the geometric mean of max(S/F, F/S) within a block. This describes control variation and supplies no decision threshold.

| Set or query | API | S/F | Spread | T | X | Z |
|---|---|---|---|---|---|---|
| overall | Rust first | 0.999023 | 1.030688 | 31 / 9 / 20 | 0 / 60 / 0 | 24 / 20 / 16 |
| overall | Rust repeat | 1.000356 | 1.017058 | 39 / 5 / 16 | 0 / 60 / 0 | 20 / 26 / 14 |
| overall | HTTP first | 1.011438 | 1.072160 | 28 / 16 / 16 | 0 / 60 / 0 | 22 / 18 / 20 |
| overall | HTTP repeat | 1.001176 | 1.030406 | 22 / 18 / 20 | 0 / 60 / 0 | 17 / 24 / 19 |
| legal | Rust first | 0.999798 | 1.044925 | 20 / 14 / 26 | 47 / 4 / 9 | 45 / 3 / 12 |
| legal | Rust repeat | 0.996124 | 1.021810 | 24 / 22 / 14 | 34 / 17 / 9 | 53 / 3 / 4 |
| legal | HTTP first | 0.988285 | 1.093761 | 22 / 15 / 23 | 13 / 29 / 18 | 34 / 7 / 19 |
| legal | HTTP repeat | 1.002566 | 1.043425 | 19 / 22 / 19 | 3 / 46 / 11 | 26 / 11 / 23 |
| declined | Rust first | 0.998392 | 1.038863 | 34 / 9 / 17 | 0 / 60 / 0 | 3 / 48 / 9 |
| declined | Rust repeat | 1.005098 | 1.027377 | 41 / 6 / 13 | 0 / 60 / 0 | 0 / 55 / 5 |
| declined | HTTP first | 1.036892 | 1.090228 | 30 / 18 / 12 | 0 / 60 / 0 | 13 / 27 / 20 |
| declined | HTTP repeat | 1.000621 | 1.040688 | 23 / 18 / 19 | 0 / 60 / 0 | 9 / 37 / 14 |
| nonuniform | Rust first | 1.002916 | 1.034806 | 35 / 7 / 18 | 0 / 60 / 0 | 1 / 47 / 12 |
| nonuniform | Rust repeat | 1.003481 | 1.020984 | 36 / 10 / 14 | 0 / 60 / 0 | 1 / 57 / 2 |
| nonuniform | HTTP first | 1.010787 | 1.088076 | 32 / 14 / 14 | 0 / 60 / 0 | 11 / 27 / 22 |
| nonuniform | HTTP repeat | 0.996697 | 1.035719 | 25 / 17 / 18 | 0 / 60 / 0 | 8 / 36 / 16 |
| nonuniform_legal | Rust first | 1.008093 | 1.049802 | 34 / 10 / 16 | 17 / 24 / 19 | 20 / 18 / 22 |
| nonuniform_legal | Rust repeat | 0.998653 | 1.030306 | 37 / 7 / 16 | 13 / 37 / 10 | 19 / 20 / 21 |
| nonuniform_legal | HTTP first | 0.980961 | 1.114355 | 27 / 15 / 18 | 10 / 30 / 20 | 21 / 12 / 27 |
| nonuniform_legal | HTTP repeat | 0.999436 | 1.049166 | 23 / 20 / 17 | 2 / 48 / 10 | 19 / 23 / 18 |
| nonuniform_declined | Rust first | 0.998280 | 1.038926 | 32 / 14 / 14 | 0 / 60 / 0 | 1 / 55 / 4 |
| nonuniform_declined | Rust repeat | 1.008388 | 1.031263 | 31 / 14 / 15 | 0 / 60 / 0 | 0 / 59 / 1 |
| nonuniform_declined | HTTP first | 1.042144 | 1.106141 | 28 / 15 / 17 | 0 / 60 / 0 | 7 / 36 / 17 |
| nonuniform_declined | HTTP repeat | 0.995531 | 1.050569 | 22 / 15 / 23 | 0 / 60 / 0 | 3 / 42 / 15 |
| strideok | Rust first | 1.006165 | 1.063482 | 36 / 7 / 17 | 31 / 12 / 17 | 36 / 6 / 18 |
| strideok | Rust repeat | 0.995578 | 1.046638 | 34 / 11 / 15 | 25 / 20 / 15 | 37 / 8 / 15 |
| strideok | HTTP first | 0.978051 | 1.143073 | 34 / 11 / 15 | 18 / 30 / 12 | 28 / 7 / 25 |
| strideok | HTTP repeat | 0.998153 | 1.062281 | 25 / 20 / 15 | 9 / 40 / 11 | 24 / 19 / 17 |
| stridelate | Rust first | 0.993071 | 1.068319 | 32 / 12 / 16 | 0 / 60 / 0 | 5 / 43 / 12 |
| stridelate | Rust repeat | 1.014615 | 1.048415 | 35 / 6 / 19 | 0 / 60 / 0 | 1 / 51 / 8 |
| stridelate | HTTP first | 1.042891 | 1.141933 | 30 / 17 / 13 | 0 / 60 / 0 | 16 / 23 / 21 |
| stridelate | HTTP repeat | 1.009428 | 1.057972 | 32 / 13 / 15 | 0 / 60 / 0 | 10 / 33 / 17 |
| fringeok | Rust first | 1.010114 | 1.058548 | 18 / 18 / 24 | 11 / 35 / 14 | 13 / 28 / 19 |
| fringeok | Rust repeat | 1.001739 | 1.042757 | 27 / 16 / 17 | 9 / 42 / 9 | 16 / 32 / 12 |
| fringeok | HTTP first | 0.983964 | 1.107739 | 22 / 20 / 18 | 11 / 30 / 19 | 17 / 20 / 23 |
| fringeok | HTTP repeat | 1.000278 | 1.061660 | 21 / 18 / 21 | 7 / 45 / 8 | 13 / 27 / 20 |
| fringelate | Rust first | 1.002030 | 1.038859 | 25 / 22 / 13 | 0 / 60 / 0 | 1 / 56 / 3 |
| fringelate | Rust repeat | 1.003246 | 1.041552 | 21 / 16 / 23 | 0 / 60 / 0 | 0 / 57 / 3 |
| fringelate | HTTP first | 1.026916 | 1.100779 | 17 / 22 / 21 | 0 / 60 / 0 | 8 / 38 / 14 |
| fringelate | HTTP repeat | 0.987135 | 1.079794 | 19 / 20 / 21 | 0 / 60 / 0 | 3 / 40 / 17 |
| singleok | Rust first | 0.987173 | 1.062549 | 13 / 32 / 15 | 55 / 4 / 1 | 56 / 1 / 3 |
| singleok | Rust repeat | 0.992122 | 1.038625 | 10 / 34 / 16 | 50 / 5 / 5 | 58 / 1 / 1 |
| singleok | HTTP first | 1.002698 | 1.090733 | 16 / 21 / 23 | 22 / 25 / 13 | 42 / 6 / 12 |
| singleok | HTTP repeat | 1.008373 | 1.060708 | 10 / 27 / 23 | 20 / 23 / 17 | 39 / 8 / 13 |
| tightwide | Rust first | 0.998538 | 1.072156 | 35 / 8 / 17 | 0 / 60 / 0 | 29 / 14 / 17 |
| tightwide | Rust repeat | 0.997360 | 1.045366 | 48 / 3 / 9 | 0 / 60 / 0 | 42 / 5 / 13 |
| tightwide | HTTP first | 1.028388 | 1.098386 | 28 / 12 / 20 | 0 / 60 / 0 | 27 / 20 / 13 |
| tightwide | HTTP repeat | 1.013367 | 1.062915 | 22 / 17 / 21 | 0 / 60 / 0 | 26 / 20 / 14 |

### Secondary timing ratios

| Set or query | API | T/F | Z/T | Z/X | X/F | S/F | T/S | Z/F | T/X | X/S | Z/S |
|---|---|---|---|---|---|---|---|---|---|---|---|
| overall | Rust first | 0.938670 | 1.012392 | 0.110385 | 8.609011 | 1.004698 | 0.934281 | 0.950302 | 0.109033 | 8.568754 | 0.945858 |
| overall | Rust repeat | 0.929231 | 1.030999 | 0.098266 | 9.749392 | 1.010404 | 0.919663 | 0.958036 | 0.095312 | 9.649007 | 0.948172 |
| overall | HTTP first | 0.967738 | 1.013822 | 0.324555 | 3.022952 | 0.990499 | 0.977020 | 0.981113 | 0.320130 | 3.051948 | 0.990524 |
| overall | HTTP repeat | 0.977427 | 1.024675 | 0.311552 | 3.214695 | 1.018143 | 0.960010 | 1.001545 | 0.304050 | 3.157410 | 0.983698 |
| legal | Rust first | 0.939670 | 0.946818 | 0.955896 | 0.930745 | 1.007905 | 0.932300 | 0.889696 | 1.009588 | 0.923446 | 0.882718 |
| legal | Rust repeat | 0.930334 | 0.960808 | 0.914315 | 0.977642 | 1.012506 | 0.918843 | 0.893872 | 0.951610 | 0.965566 | 0.882832 |
| legal | HTTP first | 0.982812 | 1.001086 | 0.915651 | 1.074514 | 1.020059 | 0.963486 | 0.983880 | 0.914657 | 1.053384 | 0.964532 |
| legal | HTTP repeat | 0.976055 | 1.008702 | 0.908709 | 1.083458 | 1.008895 | 0.967450 | 0.984549 | 0.900870 | 1.073906 | 0.975868 |
| declined | Rust first | 0.937196 | 1.076784 | 0.062311 | 16.195393 | 1.001227 | 0.936048 | 1.009158 | 0.057868 | 16.175554 | 1.007922 |
| declined | Rust repeat | 0.927665 | 1.101023 | 0.055495 | 18.405061 | 1.008041 | 0.920265 | 1.021380 | 0.050403 | 18.258242 | 1.013233 |
| declined | HTTP first | 0.956723 | 1.024765 | 0.198889 | 4.929470 | 0.965237 | 0.991179 | 0.980417 | 0.194082 | 5.107005 | 1.015726 |
| declined | HTTP repeat | 0.979283 | 1.037012 | 0.190368 | 5.334538 | 1.024839 | 0.955548 | 1.015528 | 0.183574 | 5.205247 | 0.990915 |
| ridgeok | Rust first | 0.913800 | 1.027781 | 0.940257 | 0.998860 | 1.024960 | 0.891547 | 0.939186 | 0.914843 | 0.974536 | 0.916314 |
| ridgeok | Rust repeat | 0.894410 | 1.052299 | 0.959116 | 0.981306 | 1.017786 | 0.878780 | 0.941187 | 0.911449 | 0.964158 | 0.924739 |
| ridgeok | HTTP first | 0.983416 | 1.005482 | 0.903069 | 1.094941 | 1.001887 | 0.981564 | 0.988807 | 0.898145 | 1.092879 | 0.986944 |
| ridgeok | HTTP repeat | 0.967937 | 1.036090 | 0.932522 | 1.075439 | 0.993691 | 0.974082 | 1.002870 | 0.900039 | 1.082266 | 1.009237 |
| ridgelate | Rust first | 0.908446 | 1.091977 | 0.047851 | 20.731044 | 1.035673 | 0.877156 | 0.992002 | 0.043821 | 20.016980 | 0.957834 |
| ridgelate | Rust repeat | 0.886470 | 1.100459 | 0.043683 | 22.331718 | 1.002620 | 0.884153 | 0.975523 | 0.039696 | 22.273358 | 0.972974 |
| ridgelate | HTTP first | 0.943915 | 1.048221 | 0.170049 | 5.818506 | 0.977870 | 0.965276 | 0.989432 | 0.162226 | 5.950181 | 1.011823 |
| ridgelate | HTTP repeat | 0.967619 | 1.025652 | 0.161909 | 6.129603 | 1.021468 | 0.947282 | 0.992440 | 0.157860 | 6.000775 | 0.971582 |
| foldok | Rust first | 0.941333 | 1.062644 | 0.958958 | 1.043113 | 1.018395 | 0.924330 | 1.000302 | 0.902427 | 1.024272 | 0.982234 |
| foldok | Rust repeat | 0.938280 | 1.098022 | 0.864318 | 1.191983 | 1.026299 | 0.914236 | 1.030252 | 0.787158 | 1.161438 | 1.003852 |
| foldok | HTTP first | 0.959828 | 1.049246 | 0.884672 | 1.138383 | 1.032143 | 0.929937 | 1.007095 | 0.843150 | 1.102931 | 0.975732 |
| foldok | HTTP repeat | 0.979537 | 1.054022 | 0.896395 | 1.151784 | 1.023990 | 0.956588 | 1.032453 | 0.850453 | 1.124799 | 1.008265 |
| foldlate | Rust first | 0.919904 | 1.146514 | 0.052059 | 20.259374 | 0.998247 | 0.921520 | 1.054683 | 0.045406 | 20.294949 | 1.056535 |
| foldlate | Rust repeat | 0.911317 | 1.158661 | 0.048311 | 21.856467 | 1.013207 | 0.899439 | 1.055908 | 0.041696 | 21.571578 | 1.042145 |
| foldlate | HTTP first | 0.972372 | 1.032382 | 0.174187 | 5.763108 | 0.984808 | 0.987373 | 1.003859 | 0.168724 | 5.852014 | 1.019346 |
| foldlate | HTTP repeat | 0.995563 | 1.057423 | 0.184088 | 5.718645 | 1.030860 | 0.965760 | 1.052732 | 0.174091 | 5.547453 | 1.021218 |
| denseok | Rust first | 0.956601 | 0.836157 | 0.980038 | 0.816161 | 0.989476 | 0.966775 | 0.799868 | 1.172074 | 0.824841 | 0.808376 |
| denseok | Rust repeat | 0.954233 | 0.829153 | 0.944005 | 0.838137 | 1.002071 | 0.952261 | 0.791205 | 1.138517 | 0.836405 | 0.789570 |
| denseok | HTTP first | 0.996886 | 0.972396 | 0.955072 | 1.014969 | 1.028026 | 0.969709 | 0.969368 | 0.982184 | 0.987299 | 0.942941 |
| denseok | HTTP repeat | 0.982707 | 0.950419 | 0.903220 | 1.034059 | 1.009867 | 0.973105 | 0.933983 | 0.950339 | 1.023955 | 0.924857 |
| denselate | Rust first | 0.963463 | 1.040713 | 0.089156 | 11.246391 | 0.979296 | 0.983833 | 1.002689 | 0.085669 | 11.484164 | 1.023888 |
| denselate | Rust repeat | 0.968149 | 1.075927 | 0.076507 | 13.615146 | 1.009988 | 0.958574 | 1.041658 | 0.071108 | 13.480497 | 1.031356 |
| denselate | HTTP first | 0.974250 | 1.010281 | 0.253280 | 3.886074 | 0.965745 | 1.008807 | 0.984266 | 0.250703 | 4.023914 | 1.019178 |
| denselate | HTTP repeat | 0.979596 | 1.022951 | 0.226314 | 4.427819 | 1.008755 | 0.971094 | 1.002079 | 0.221237 | 4.389391 | 0.993382 |

### Secondary losses out of 60 blocks

Counts use strict comparisons on integer durations. A suffix such as + 1t denotes one additional exact tie. The export retains both clocks and positions for each individual loss and group loss.

| Set or query | API | T/F | Z/T | Z/X | X/F | S/F | T/S | Z/F | T/X | X/S | Z/S |
|---|---|---|---|---|---|---|---|---|---|---|---|
| overall | Rust first | 7 | 40 | 0 | 60 | 34 | 5 | 4 | 0 | 60 | 7 |
| overall | Rust repeat | 4 | 47 | 0 | 60 | 34 | 2 | 7 | 0 | 60 | 5 |
| overall | HTTP first | 18 | 35 | 0 | 60 | 27 | 19 | 26 | 0 | 60 | 28 |
| overall | HTTP repeat | 19 | 40 | 0 | 60 | 37 | 18 | 29 | 0 | 60 | 23 |
| legal | Rust first | 7 | 13 | 21 | 11 | 30 | 12 | 2 | 37 | 7 | 1 |
| legal | Rust repeat | 6 | 15 | 11 | 13 | 35 | 5 | 3 | 24 | 11 | 3 |
| legal | HTTP first | 22 | 31 | 17 | 42 | 34 | 18 | 24 | 14 | 38 | 20 |
| legal | HTTP repeat | 24 | 27 | 7 | 51 | 36 | 20 | 19 | 8 | 50 | 21 |
| declined | Rust first | 8 | 54 | 0 | 60 | 30 | 11 | 36 | 0 | 60 | 34 |
| declined | Rust repeat | 6 | 57 | 0 | 60 | 34 | 5 | 40 | 0 | 60 | 40 |
| declined | HTTP first | 20 | 37 | 0 | 60 | 25 | 24 | 30 | 0 | 60 | 29 |
| declined | HTTP repeat | 21 | 40 | 0 | 60 | 37 | 17 | 31 | 0 | 60 | 30 |
| ridgeok | Rust first | 9 | 37 | 19 | 25 | 33 | 11 | 15 | 16 | 24 | 12 |
| ridgeok | Rust repeat | 8 | 46 | 20 + 1t | 28 | 33 | 5 | 15 | 11 | 21 | 8 |
| ridgeok | HTTP first | 26 | 28 | 17 | 38 | 27 | 27 | 27 | 17 | 42 | 28 |
| ridgeok | HTTP repeat | 18 | 37 | 23 | 36 | 30 | 19 | 29 | 15 | 43 | 31 |
| ridgelate | Rust first | 7 | 50 | 0 | 60 | 36 | 9 | 26 | 0 | 60 | 23 |
| ridgelate | Rust repeat | 3 | 53 | 0 | 60 | 29 | 4 | 21 | 0 | 60 | 18 |
| ridgelate | HTTP first | 17 | 37 | 0 | 60 | 27 | 19 | 32 | 0 | 60 | 30 |
| ridgelate | HTTP repeat | 22 | 37 | 0 | 60 | 35 | 19 + 1t | 28 | 0 | 60 | 25 |
| foldok | Rust first | 17 | 39 | 21 | 37 | 33 | 20 | 28 | 17 | 31 | 25 |
| foldok | Rust repeat | 18 | 49 | 20 | 48 | 34 | 13 | 38 | 7 | 41 | 31 |
| foldok | HTTP first | 23 | 35 | 18 | 44 | 35 | 22 | 26 | 8 | 40 | 20 |
| foldok | HTTP repeat | 25 | 41 | 17 | 51 | 33 | 19 | 39 | 9 | 48 | 32 + 1t |
| foldlate | Rust first | 13 | 52 | 0 | 60 | 28 | 17 | 44 | 0 | 60 | 43 |
| foldlate | Rust repeat | 14 | 53 | 0 | 60 | 29 | 11 | 44 | 0 | 60 | 39 |
| foldlate | HTTP first | 21 | 41 | 0 | 60 | 28 | 27 | 32 | 0 | 60 | 33 |
| foldlate | HTTP repeat | 28 | 34 | 0 | 60 | 39 | 22 | 35 | 0 | 60 | 36 |
| denseok | Rust first | 19 | 3 | 27 | 2 | 30 | 22 | 2 | 55 | 3 | 0 |
| denseok | Rust repeat | 13 | 2 | 20 | 5 | 33 + 1t | 15 | 1 | 52 | 4 | 1 |
| denseok | HTTP first | 31 | 20 | 22 | 28 | 34 | 25 | 21 | 31 | 24 | 12 |
| denseok | HTTP repeat | 32 | 14 | 9 | 41 | 35 | 20 | 14 | 19 | 36 | 9 |
| denselate | Rust first | 24 | 42 | 0 | 60 | 28 | 24 | 30 | 0 | 60 | 36 |
| denselate | Rust repeat | 21 | 49 | 0 | 60 | 36 | 20 | 44 | 0 | 60 | 40 |
| denselate | HTTP first | 24 | 35 | 0 | 60 | 25 | 31 | 29 | 0 | 60 | 36 |
| denselate | HTTP repeat | 23 | 41 | 0 | 60 | 29 | 21 | 35 | 0 | 60 | 36 |

### Secondary calibration against both packed processes

Each triple counts faster than both / slower than both / between or tied. The three counts sum to 60. Spread is the geometric mean of max(S/F, F/S) within a block. This describes control variation and supplies no decision threshold.

| Set or query | API | S/F | Spread | T | X | Z |
|---|---|---|---|---|---|---|
| overall | Rust first | 1.004698 | 1.044606 | 52 / 4 / 4 | 0 / 60 / 0 | 51 / 2 / 7 |
| overall | Rust repeat | 1.010404 | 1.033095 | 56 / 2 / 2 | 0 / 60 / 0 | 52 / 4 / 4 |
| overall | HTTP first | 0.990499 | 1.080640 | 32 / 9 / 19 | 0 / 60 / 0 | 21 / 15 / 24 |
| overall | HTTP repeat | 1.018143 | 1.059017 | 33 / 10 / 17 | 0 / 60 / 0 | 23 / 15 / 22 |
| legal | Rust first | 1.007905 | 1.056770 | 45 / 4 / 11 | 48 / 6 / 6 | 57 / 0 / 3 |
| legal | Rust repeat | 1.012506 | 1.049701 | 52 / 3 / 5 | 43 / 7 / 10 | 55 / 1 / 4 |
| legal | HTTP first | 1.020059 | 1.086294 | 31 / 11 / 18 | 13 / 33 / 14 | 30 / 14 / 16 |
| legal | HTTP repeat | 1.008895 | 1.070508 | 28 / 12 / 20 | 6 / 47 / 7 | 32 / 12 / 16 |
| declined | Rust first | 1.001227 | 1.058641 | 47 / 6 / 7 | 0 / 60 / 0 | 15 / 25 / 20 |
| declined | Rust repeat | 1.008041 | 1.042787 | 53 / 4 / 3 | 0 / 60 / 0 | 10 / 30 / 20 |
| declined | HTTP first | 0.965237 | 1.113189 | 29 / 13 / 18 | 0 / 60 / 0 | 21 / 20 / 19 |
| declined | HTTP repeat | 1.024839 | 1.070718 | 31 / 9 / 20 | 0 / 60 / 0 | 22 / 23 / 15 |
| ridgeok | Rust first | 1.024960 | 1.090393 | 45 / 5 / 10 | 29 / 18 / 13 | 41 / 8 / 11 |
| ridgeok | Rust repeat | 1.017786 | 1.082723 | 52 / 5 / 3 | 25 / 14 / 21 | 41 / 4 / 15 |
| ridgeok | HTTP first | 1.001887 | 1.160049 | 24 / 17 / 19 | 10 / 30 / 20 | 17 / 12 / 31 |
| ridgeok | HTTP repeat | 0.993691 | 1.074712 | 35 / 12 / 13 | 13 / 32 / 15 | 22 / 22 / 16 |
| ridgelate | Rust first | 1.035673 | 1.091599 | 50 / 6 / 4 | 0 / 60 / 0 | 24 / 13 / 23 |
| ridgelate | Rust repeat | 1.002620 | 1.063922 | 53 / 0 / 7 | 0 / 60 / 0 | 31 / 10 / 19 |
| ridgelate | HTTP first | 0.977870 | 1.145290 | 34 / 10 / 16 | 0 / 60 / 0 | 18 / 20 / 22 |
| ridgelate | HTTP repeat | 1.021468 | 1.095092 | 30 / 12 / 18 | 0 / 60 / 0 | 25 / 18 / 17 |
| foldok | Rust first | 1.018395 | 1.137021 | 32 / 9 / 19 | 17 / 25 / 18 | 22 / 15 / 23 |
| foldok | Rust repeat | 1.026299 | 1.107097 | 37 / 8 / 15 | 9 / 38 / 13 | 14 / 23 / 23 |
| foldok | HTTP first | 1.032143 | 1.128622 | 27 / 12 / 21 | 10 / 34 / 16 | 27 / 13 / 20 |
| foldok | HTTP repeat | 1.023990 | 1.099101 | 29 / 13 / 18 | 5 / 44 / 11 | 14 / 25 / 21 |
| foldlate | Rust first | 0.998247 | 1.111816 | 39 / 9 / 12 | 0 / 60 / 0 | 10 / 37 / 13 |
| foldlate | Rust repeat | 1.013207 | 1.104831 | 41 / 6 / 13 | 0 / 60 / 0 | 11 / 34 / 15 |
| foldlate | HTTP first | 0.984808 | 1.121761 | 27 / 15 / 18 | 0 / 60 / 0 | 17 / 22 / 21 |
| foldlate | HTTP repeat | 1.030860 | 1.098661 | 26 / 16 / 18 | 0 / 60 / 0 | 19 / 30 / 11 |
| denseok | Rust first | 0.989476 | 1.075226 | 33 / 14 / 13 | 55 / 0 / 5 | 58 / 0 / 2 |
| denseok | Rust repeat | 1.002071 | 1.061095 | 39 / 7 / 14 | 55 / 4 / 1 | 59 / 1 / 0 |
| denseok | HTTP first | 1.028026 | 1.112409 | 20 / 16 / 24 | 27 / 19 / 14 | 38 / 11 / 11 |
| denseok | HTTP repeat | 1.009867 | 1.095407 | 20 / 12 / 28 | 15 / 32 / 13 | 42 / 5 / 13 |
| denselate | Rust first | 0.979296 | 1.082526 | 28 / 16 / 16 | 0 / 60 / 0 | 16 / 22 / 22 |
| denselate | Rust repeat | 1.009988 | 1.062507 | 33 / 14 / 13 | 0 / 60 / 0 | 7 / 31 / 22 |
| denselate | HTTP first | 0.965745 | 1.137919 | 24 / 19 / 17 | 0 / 60 / 0 | 19 / 24 / 17 |
| denselate | HTTP repeat | 1.008755 | 1.082686 | 30 / 14 / 16 | 0 / 60 / 0 | 14 / 25 / 21 |

## Order sensitivity

These are six-request totals. Earlier and Later compare the numerator launching before or after its denominator. Rust leads and HTTP leads split by API execution order. Forward and Reversed refer to the first and second block of each matched reversal pair. Each split has 30 blocks. Slower counts pairs whose geometric mean exceeds one. Omit min and max give an additional sensitivity check over all 30 choices of a single pair to remove. The export includes every position and mirror for all sets and queries.

| Cohort | API | Pair | Earlier | Later | Rust leads | HTTP leads | Forward | Reversed | Slower /30 | Omit min | Omit max |
|---|---|---|---|---|---|---|---|---|---|---|---|
| primary | Rust first | T/F | 1.008719 | 0.983091 | 1.002682 | 0.989010 | 0.989392 | 1.002295 | 9 | 0.984995 | 0.998551 |
| primary | Rust first | Z/T | 1.007387 | 0.992762 | 0.991495 | 1.008674 | 1.008729 | 0.991441 | 22 | 0.998285 | 1.011110 |
| primary | Rust first | Z/X | 0.061367 | 0.059560 | 0.060238 | 0.060677 | 0.062899 | 0.058110 | 0 | 0.060119 | 0.061267 |
| primary | Rust first | S/F | 0.995659 | 1.002398 | 1.005014 | 0.993067 | 0.999432 | 0.998614 | 14 | 0.996581 | 1.000885 |
| primary | Rust first | T/S | 0.993052 | 1.000556 | 0.997679 | 0.995915 | 0.989955 | 1.003686 | 10 | 0.987342 | 0.999957 |
| primary | Rust first | Z/F | 0.996815 | 0.994927 | 0.994155 | 0.997589 | 0.998029 | 0.993717 | 12 | 0.994492 | 0.997951 |
| primary | Rust first | Z/S | 0.994494 | 0.999200 | 0.989195 | 1.004553 | 0.998596 | 0.995096 | 14 | 0.995300 | 0.999356 |
| secondary | Rust first | T/F | 0.940340 | 0.937003 | 0.940774 | 0.936571 | 0.935006 | 0.942349 | 2 | 0.936118 | 0.941291 |
| secondary | Rust first | Z/T | 1.016498 | 1.008301 | 1.003466 | 1.021397 | 1.019375 | 1.005456 | 18 | 1.009531 | 1.017282 |
| secondary | Rust first | Z/X | 0.112005 | 0.108788 | 0.109484 | 0.111293 | 0.110986 | 0.109786 | 0 | 0.110108 | 0.110796 |
| secondary | Rust first | S/F | 0.996214 | 1.013255 | 1.001404 | 1.008003 | 1.001847 | 1.007557 | 17 | 1.002003 | 1.007900 |
| secondary | Rust first | T/S | 0.921676 | 0.947058 | 0.939455 | 0.929135 | 0.933282 | 0.935281 | 2 | 0.930760 | 0.937267 |
| secondary | Rust first | Z/F | 0.951589 | 0.949016 | 0.944034 | 0.956611 | 0.953121 | 0.947491 | 2 | 0.948204 | 0.952449 |
| secondary | Rust first | Z/S | 0.948139 | 0.943583 | 0.942711 | 0.949016 | 0.951364 | 0.940384 | 3 | 0.943299 | 0.949431 |
| primary | Rust repeat | T/F | 0.983902 | 0.989198 | 0.985743 | 0.987350 | 0.992450 | 0.980677 | 7 | 0.985655 | 0.987958 |
| primary | Rust repeat | Z/T | 1.015170 | 1.019518 | 1.012763 | 1.021941 | 1.016442 | 1.018242 | 24 | 1.015865 | 1.018572 |
| primary | Rust repeat | Z/X | 0.069051 | 0.067864 | 0.068032 | 0.068881 | 0.069659 | 0.067272 | 0 | 0.068167 | 0.068857 |
| primary | Rust repeat | S/F | 1.003357 | 0.997365 | 1.001508 | 0.999206 | 0.995454 | 1.005283 | 17 | 0.999429 | 1.001751 |
| primary | Rust repeat | T/S | 0.983925 | 0.988469 | 0.984258 | 0.988134 | 0.996982 | 0.975523 | 6 | 0.985040 | 0.987309 |
| primary | Rust repeat | Z/F | 1.005090 | 1.002220 | 0.998323 | 1.009014 | 1.008768 | 0.998566 | 16 | 1.002258 | 1.004941 |
| primary | Rust repeat | Z/S | 1.003889 | 1.002704 | 0.996820 | 1.009815 | 1.013375 | 0.993319 | 20 | 1.002138 | 1.004891 |
| secondary | Rust repeat | T/F | 0.930751 | 0.927714 | 0.933567 | 0.924915 | 0.927395 | 0.931071 | 0 | 0.927277 | 0.931025 |
| secondary | Rust repeat | Z/T | 1.033038 | 1.028965 | 1.024213 | 1.037830 | 1.032308 | 1.029692 | 24 | 1.027992 | 1.034276 |
| secondary | Rust repeat | Z/X | 0.100713 | 0.095879 | 0.097234 | 0.099310 | 0.099617 | 0.096934 | 0 | 0.097985 | 0.098905 |
| secondary | Rust repeat | S/F | 1.008610 | 1.012201 | 1.013334 | 1.007482 | 1.010522 | 1.010285 | 18 | 1.008542 | 1.012370 |
| secondary | Rust repeat | T/S | 0.925714 | 0.913652 | 0.921283 | 0.918047 | 0.917738 | 0.921592 | 1 | 0.916605 | 0.921943 |
| secondary | Rust repeat | Z/F | 0.959122 | 0.956952 | 0.956172 | 0.959904 | 0.957357 | 0.958716 | 3 | 0.955612 | 0.959471 |
| secondary | Rust repeat | Z/S | 0.949712 | 0.946634 | 0.943590 | 0.952776 | 0.947388 | 0.948956 | 2 | 0.944882 | 0.950808 |
| primary | HTTP first | T/F | 0.973315 | 0.996725 | 0.988990 | 0.980928 | 0.966673 | 1.003573 | 10 | 0.980079 | 0.987776 |
| primary | HTTP first | Z/T | 1.012894 | 0.991441 | 0.992721 | 1.011587 | 1.014589 | 0.989784 | 19 | 0.999096 | 1.009619 |
| primary | HTTP first | Z/X | 0.128387 | 0.128865 | 0.129373 | 0.127883 | 0.137062 | 0.120709 | 0 | 0.127972 | 0.129360 |
| primary | HTTP first | S/F | 1.037271 | 0.986248 | 0.987881 | 1.035556 | 0.977430 | 1.046628 | 13 | 0.987977 | 1.014957 |
| primary | HTTP first | T/S | 1.001637 | 0.946760 | 1.001123 | 0.947247 | 0.988994 | 0.958863 | 12 | 0.968864 | 0.995853 |
| primary | HTTP first | Z/F | 0.982381 | 0.991698 | 0.981791 | 0.992294 | 0.980776 | 0.993321 | 10 | 0.983917 | 0.989506 |
| primary | HTTP first | Z/S | 0.964815 | 0.987045 | 0.993836 | 0.958223 | 1.003423 | 0.949068 | 15 | 0.972897 | 0.995891 |
| secondary | HTTP first | T/F | 0.954584 | 0.981072 | 0.966202 | 0.969276 | 0.970758 | 0.964726 | 8 | 0.962170 | 0.973622 |
| secondary | HTTP first | Z/T | 1.011983 | 1.015664 | 1.002110 | 1.025670 | 1.018809 | 1.008859 | 19 | 1.009651 | 1.019440 |
| secondary | HTTP first | Z/X | 0.320961 | 0.328188 | 0.323256 | 0.325859 | 0.326236 | 0.322882 | 0 | 0.323827 | 0.326004 |
| secondary | HTTP first | S/F | 1.015320 | 0.966285 | 0.979878 | 1.001236 | 0.985969 | 0.995050 | 13 | 0.982506 | 0.997884 |
| secondary | HTTP first | T/S | 0.982498 | 0.971573 | 0.986043 | 0.968080 | 0.984572 | 0.969526 | 10 | 0.970710 | 0.981951 |
| secondary | HTTP first | Z/F | 0.990891 | 0.971433 | 0.968240 | 0.994158 | 0.989017 | 0.973273 | 11 | 0.972637 | 0.987660 |
| secondary | HTTP first | Z/S | 0.980988 | 1.000153 | 0.988123 | 0.992931 | 1.003091 | 0.978115 | 11 | 0.987061 | 0.992820 |
| primary | HTTP repeat | T/F | 0.993901 | 1.013946 | 0.996098 | 1.011709 | 1.008654 | 0.999116 | 18 | 1.001789 | 1.006403 |
| primary | HTTP repeat | Z/T | 1.002271 | 1.057909 | 1.053182 | 1.006769 | 1.014877 | 1.044768 | 19 | 1.011809 | 1.032405 |
| primary | HTTP repeat | Z/X | 0.155486 | 0.150871 | 0.156412 | 0.149978 | 0.151457 | 0.154884 | 0 | 0.150843 | 0.153805 |
| primary | HTTP repeat | S/F | 1.005145 | 0.997223 | 0.994673 | 1.007722 | 1.005350 | 0.997020 | 19 | 0.999200 | 1.004545 |
| primary | HTTP repeat | T/S | 1.001367 | 1.004023 | 1.001433 | 1.003957 | 1.003286 | 1.002102 | 10 | 0.999051 | 1.004199 |
| primary | HTTP repeat | Z/F | 1.010735 | 1.057193 | 1.049073 | 1.018558 | 1.023659 | 1.043845 | 17 | 1.015923 | 1.038093 |
| primary | HTTP repeat | Z/S | 1.011665 | 1.053740 | 1.054691 | 1.010753 | 1.018212 | 1.046965 | 15 | 1.015225 | 1.035664 |
| secondary | HTTP repeat | T/F | 0.982748 | 0.972135 | 0.987470 | 0.967486 | 0.978297 | 0.976558 | 11 | 0.971365 | 0.983772 |
| secondary | HTTP repeat | Z/T | 1.024939 | 1.024411 | 1.012552 | 1.036943 | 1.011815 | 1.037699 | 19 | 1.018516 | 1.029225 |
| secondary | HTTP repeat | Z/X | 0.314241 | 0.308886 | 0.309640 | 0.313476 | 0.305981 | 0.317224 | 0 | 0.309659 | 0.312828 |
| secondary | HTTP repeat | S/F | 1.045334 | 0.991660 | 1.006326 | 1.030099 | 1.000127 | 1.036484 | 19 | 1.010715 | 1.022212 |
| secondary | HTTP repeat | T/S | 0.983510 | 0.937071 | 0.981262 | 0.939217 | 0.978172 | 0.942184 | 6 | 0.954258 | 0.966474 |
| secondary | HTTP repeat | Z/F | 1.009119 | 0.994028 | 0.999864 | 1.003229 | 0.989855 | 1.013373 | 15 | 0.996489 | 1.005033 |
| secondary | HTTP repeat | Z/S | 0.962308 | 1.005562 | 0.993579 | 0.973915 | 0.989729 | 0.977703 | 11 | 0.976366 | 0.990142 |

## Legal and crossing interactions

For each block divide the legal time ratio by its crossing partner's ratio. Take the geometric mean of those quotients. Matched uses block totals for the two primary or three secondary profile pairs. The singleton and capacity controls have no crossing partners. The two members of a pair can also differ in ordering work.

| Cohort | Profile | API | T/F | Z/T | Z/X | X/F | S/F | T/S | Z/F | T/X | X/S | Z/S |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| primary | fringe | HTTP first | 0.986562 | 0.930312 | 13.822633 | 0.066399 | 0.958174 | 1.029627 | 0.917810 | 14.858069 | 0.069298 | 0.957874 |
| primary | fringe | HTTP repeat | 0.991187 | 0.963779 | 11.859431 | 0.080551 | 1.013315 | 0.978163 | 0.955285 | 12.305138 | 0.079492 | 0.942733 |
| primary | fringe | Rust first | 0.998351 | 0.925739 | 28.298734 | 0.032659 | 1.008067 | 0.990362 | 0.924213 | 30.568789 | 0.032398 | 0.916817 |
| primary | fringe | Rust repeat | 0.992227 | 0.909692 | 23.999579 | 0.037610 | 0.998498 | 0.993720 | 0.902621 | 26.382107 | 0.037666 | 0.903979 |
| primary | matched | HTTP first | 0.981563 | 0.932467 | 13.058918 | 0.070088 | 0.941291 | 1.042784 | 0.915275 | 14.004704 | 0.074460 | 0.972361 |
| primary | matched | HTTP repeat | 0.995457 | 0.961219 | 10.789230 | 0.088686 | 1.003922 | 0.991568 | 0.956852 | 11.224532 | 0.088339 | 0.953113 |
| primary | matched | Rust first | 0.995016 | 0.921994 | 29.503967 | 0.031094 | 1.009830 | 0.985330 | 0.917399 | 32.000158 | 0.030791 | 0.908469 |
| primary | matched | Rust repeat | 0.992364 | 0.908904 | 24.444506 | 0.036898 | 0.990346 | 1.002038 | 0.901963 | 26.894499 | 0.037258 | 0.910756 |
| primary | stride | HTTP first | 0.974790 | 0.936634 | 12.222904 | 0.074698 | 0.937826 | 1.039415 | 0.913022 | 13.049813 | 0.079650 | 0.973552 |
| primary | stride | HTTP repeat | 1.002777 | 0.955489 | 9.734058 | 0.098432 | 0.988831 | 1.014104 | 0.958143 | 10.187514 | 0.099544 | 0.968965 |
| primary | stride | Rust first | 0.992931 | 0.916142 | 31.002284 | 0.029342 | 1.013185 | 0.980010 | 0.909666 | 33.840043 | 0.028960 | 0.897828 |
| primary | stride | Rust repeat | 0.992637 | 0.908503 | 24.948064 | 0.036148 | 0.981238 | 1.011617 | 0.901814 | 27.460628 | 0.036839 | 0.919057 |
| secondary | dense | HTTP first | 1.023234 | 0.962501 | 3.770808 | 0.261181 | 1.064490 | 0.961243 | 0.984864 | 3.917719 | 0.245358 | 0.925197 |
| secondary | dense | HTTP repeat | 1.003175 | 0.929096 | 3.991000 | 0.233537 | 1.001103 | 1.002070 | 0.932046 | 4.295575 | 0.233280 | 0.931019 |
| secondary | dense | Rust first | 0.992877 | 0.803446 | 10.992332 | 0.072571 | 1.010396 | 0.982662 | 0.797724 | 13.681479 | 0.071824 | 0.789516 |
| secondary | dense | Rust repeat | 0.985626 | 0.770641 | 12.338761 | 0.061559 | 0.992161 | 0.993414 | 0.759564 | 16.011047 | 0.062046 | 0.765565 |
| secondary | fold | HTTP first | 0.987099 | 1.016335 | 5.078857 | 0.197529 | 1.048066 | 0.941829 | 1.003223 | 4.997229 | 0.188470 | 0.957214 |
| secondary | fold | HTTP repeat | 0.983903 | 0.996783 | 4.869394 | 0.201408 | 0.993337 | 0.990503 | 0.980737 | 4.885110 | 0.202760 | 0.987316 |
| secondary | fold | Rust first | 1.023295 | 0.926848 | 18.420604 | 0.051488 | 1.020183 | 1.003050 | 0.948439 | 19.874466 | 0.050469 | 0.929675 |
| secondary | fold | Rust repeat | 1.029586 | 0.947664 | 17.890690 | 0.054537 | 1.012922 | 1.016452 | 0.975702 | 18.878718 | 0.053841 | 0.963255 |
| secondary | matched | HTTP first | 1.027269 | 0.976893 | 4.603833 | 0.217978 | 1.056796 | 0.972060 | 1.003532 | 4.712728 | 0.206263 | 0.949599 |
| secondary | matched | HTTP repeat | 0.996705 | 0.972700 | 4.773424 | 0.203103 | 0.984443 | 1.012455 | 0.969495 | 4.907395 | 0.206312 | 0.984816 |
| secondary | matched | Rust first | 1.002639 | 0.879302 | 15.340627 | 0.057470 | 1.006670 | 0.995995 | 0.881622 | 17.446376 | 0.057089 | 0.875780 |
| secondary | matched | Rust repeat | 1.002877 | 0.872650 | 16.475764 | 0.053118 | 1.004429 | 0.998455 | 0.875161 | 18.880144 | 0.052884 | 0.871302 |
| secondary | ridge | HTTP first | 1.041848 | 0.959227 | 5.310635 | 0.188183 | 1.024560 | 1.016874 | 0.999369 | 5.536371 | 0.183672 | 0.975412 |
| secondary | ridge | HTTP repeat | 1.000329 | 1.010177 | 5.759532 | 0.175450 | 0.972807 | 1.028292 | 1.010510 | 5.701506 | 0.180354 | 1.038757 |
| secondary | ridge | Rust first | 1.005893 | 0.941211 | 19.649668 | 0.048182 | 0.989657 | 1.016406 | 0.946758 | 20.877007 | 0.048685 | 0.956653 |
| secondary | ridge | Rust repeat | 1.008958 | 0.956236 | 21.956126 | 0.043942 | 1.015126 | 0.993924 | 0.964802 | 22.960985 | 0.043287 | 0.950426 |

## Latency and serial throughput

Nearest-rank quantiles over the six requests in each cohort use 360 calls per arm and API pass. The four duration columns are milliseconds. QPS divides the number of calls by total query seconds. The export includes every individual request and subset.

| Cohort | API | Arm | Calls | p50 | p95 | p99 | Max | QPS |
|---|---|---|---|---|---|---|---|---|
| primary | Rust first | F | 360 | 1.6905 | 2.4130 | 2.6864 | 2.9442 | 569.3 |
| primary | Rust first | T | 360 | 1.6604 | 2.3845 | 2.7630 | 9.2341 | 569.9 |
| primary | Rust first | X | 360 | 4.1365 | 69.1778 | 81.2942 | 140.3922 | 34.3 |
| primary | Rust first | Z | 360 | 1.7669 | 2.2905 | 2.5863 | 2.6322 | 571.7 |
| primary | Rust first | S | 360 | 1.7077 | 2.3791 | 2.7313 | 3.0714 | 569.7 |
| secondary | Rust first | F | 360 | 0.6916 | 1.1087 | 1.3550 | 1.6633 | 1396.3 |
| secondary | Rust first | T | 360 | 0.6349 | 1.0893 | 1.3276 | 1.4772 | 1486.7 |
| secondary | Rust first | X | 360 | 2.2196 | 15.4390 | 18.5607 | 20.6430 | 161.9 |
| secondary | Rust first | Z | 360 | 0.6581 | 1.0537 | 1.2790 | 1.4643 | 1469.8 |
| secondary | Rust first | S | 360 | 0.6991 | 1.1115 | 1.3352 | 1.4909 | 1389.4 |
| primary | Rust repeat | F | 360 | 1.4856 | 1.8333 | 1.8989 | 2.1737 | 664.3 |
| primary | Rust repeat | T | 360 | 1.4533 | 1.8901 | 1.9824 | 2.0312 | 673.4 |
| primary | Rust repeat | X | 360 | 4.6581 | 49.7330 | 57.5992 | 78.9767 | 45.1 |
| primary | Rust repeat | Z | 360 | 1.4944 | 1.8810 | 1.9577 | 2.2997 | 661.9 |
| primary | Rust repeat | S | 360 | 1.4488 | 1.8196 | 1.9183 | 1.9629 | 664.1 |
| secondary | Rust repeat | F | 360 | 0.6127 | 0.8179 | 0.8670 | 0.9327 | 1717.2 |
| secondary | Rust repeat | T | 360 | 0.5466 | 0.7863 | 0.8653 | 0.9272 | 1847.5 |
| secondary | Rust repeat | X | 360 | 6.8933 | 14.0927 | 16.0455 | 18.5600 | 175.7 |
| secondary | Rust repeat | Z | 360 | 0.5707 | 0.8230 | 0.8878 | 0.9484 | 1791.7 |
| secondary | Rust repeat | S | 360 | 0.6191 | 0.8170 | 0.8540 | 0.8977 | 1699.0 |
| primary | HTTP first | F | 360 | 3.9927 | 5.4808 | 6.5228 | 7.6958 | 237.5 |
| primary | HTTP first | T | 360 | 3.9558 | 5.3863 | 6.4348 | 10.3127 | 240.9 |
| primary | HTTP first | X | 360 | 6.5605 | 75.6486 | 88.6501 | 112.8457 | 30.8 |
| primary | HTTP first | Z | 360 | 4.0640 | 5.2138 | 5.6218 | 6.1283 | 240.9 |
| primary | HTTP first | S | 360 | 3.9980 | 5.4680 | 10.4150 | 37.4063 | 229.6 |
| secondary | HTTP first | F | 360 | 2.9239 | 4.5377 | 6.2210 | 13.4832 | 336.0 |
| secondary | HTTP first | T | 360 | 2.8148 | 4.5157 | 5.2137 | 6.0365 | 347.8 |
| secondary | HTTP first | X | 360 | 7.3797 | 18.8637 | 22.0171 | 24.8394 | 111.4 |
| secondary | HTTP first | Z | 360 | 2.8767 | 4.4050 | 4.9334 | 5.7115 | 343.5 |
| secondary | HTTP first | S | 360 | 2.8808 | 4.3796 | 5.1636 | 6.4595 | 339.7 |
| primary | HTTP repeat | F | 360 | 3.4296 | 4.0418 | 4.2838 | 7.9051 | 285.4 |
| primary | HTTP repeat | T | 360 | 3.4165 | 4.0942 | 4.3907 | 9.9791 | 284.3 |
| primary | HTTP repeat | X | 360 | 9.4348 | 50.1277 | 56.6462 | 60.8560 | 42.2 |
| primary | HTTP repeat | Z | 360 | 3.5158 | 4.0991 | 8.9280 | 17.4344 | 272.1 |
| primary | HTTP repeat | S | 360 | 3.4670 | 3.9815 | 4.2354 | 4.3187 | 284.9 |
| secondary | HTTP repeat | F | 360 | 2.6244 | 3.2618 | 3.5755 | 6.5272 | 400.7 |
| secondary | HTTP repeat | T | 360 | 2.5275 | 3.2212 | 3.3789 | 3.5600 | 410.2 |
| secondary | HTTP repeat | X | 360 | 6.4878 | 16.4770 | 18.2635 | 21.5666 | 124.8 |
| secondary | HTTP repeat | Z | 360 | 2.5850 | 3.2139 | 3.4590 | 9.1360 | 399.8 |
| secondary | HTTP repeat | S | 360 | 2.6107 | 3.3101 | 4.1807 | 9.4062 | 392.3 |

## Whole-process time and memory

Every row covers 60 processes with 24 calls each. Wall and peak RSS report medians of process observations. Max peak is the largest process peak. Wall QPS divides calls by summed process seconds. Drop sums the separate native result destruction clocks.

| API | Arm | Calls | Wall ms | Wall QPS | Peak MiB | Max peak MiB | Drop ms |
|---|---|---|---|---|---|---|---|
| Rust | F | 1440 | 87.44 | 261.8 | 19.33 | 20.30 | 1.193 |
| Rust | T | 1440 | 85.42 | 265.4 | 19.49 | 20.19 | 1.179 |
| Rust | X | 1440 | 454.49 | 52.2 | 305.12 | 343.72 | 1.415 |
| Rust | Z | 1440 | 86.33 | 265.2 | 19.54 | 20.05 | 1.222 |
| Rust | S | 1440 | 91.26 | 259.1 | 19.47 | 20.11 | 1.223 |
| HTTP | F | 1440 | 138.96 | 173.7 | 18.30 | 19.48 | n/a |
| HTTP | T | 1440 | 137.63 | 174.4 | 18.31 | 19.11 | n/a |
| HTTP | X | 1440 | 509.18 | 47.1 | 327.92 | 356.25 | n/a |
| HTTP | Z | 1440 | 138.24 | 172.8 | 18.26 | 19.47 | n/a |
| HTTP | S | 1440 | 138.40 | 172.0 | 18.44 | 20.42 | n/a |

Ratios divide matched process measurements and take the geometric mean over 60 blocks. Higher counts blocks in which the numerator exceeded the denominator. Query sums all 24 query clocks per process. The process-level measures include both cohorts.

| API | Pair | Peak RSS | Higher /60 | Wall | Higher /60 | Query | Higher /60 |
|---|---|---|---|---|---|---|---|
| Rust | T/F | 1.006996 | 31 | 0.986217 | 28 | 0.975782 | 5 |
| Rust | Z/T | 1.004841 | 34 | 1.004279 | 37 | 1.010928 | 49 |
| Rust | Z/X | 0.064059 | 0 | 0.196864 | 0 | 0.071460 | 0 |
| Rust | X/F | 15.795844 | 60 | 5.031078 | 60 | 13.804222 | 60 |
| Rust | S/F | 1.003387 | 33 | 1.010797 | 35 | 1.001888 | 30 |
| Rust | T/S | 1.003597 | 28 | 0.975682 | 19 | 0.973943 | 3 |
| Rust | Z/F | 1.011872 | 42 | 0.990436 | 28 | 0.986444 | 17 |
| Rust | T/X | 0.063751 | 0 | 0.196025 | 0 | 0.070687 | 0 |
| Rust | X/S | 15.742517 | 60 | 4.977339 | 60 | 13.778211 | 60 |
| Rust | Z/S | 1.008455 | 34 | 0.979857 | 28 | 0.984586 | 16 |
| HTTP | T/F | 0.999621 | 30 | 0.995351 | 26 | 0.984285 | 18 |
| HTTP | Z/T | 1.000096 | 28 | 1.008887 | 36 | 1.018284 | 41 |
| HTTP | Z/X | 0.056659 | 0 | 0.272560 | 0 | 0.181109 | 0 |
| HTTP | X/F | 17.644455 | 60 | 3.684314 | 60 | 5.534138 | 60 |
| HTTP | S/F | 1.004099 | 29 | 1.006980 | 27 | 1.006967 | 30 |
| HTTP | T/S | 0.995541 | 28 | 0.988451 | 26 | 0.977474 | 16 |
| HTTP | Z/F | 0.999717 | 27 | 1.004197 | 25 | 1.002281 | 30 |
| HTTP | T/X | 0.056654 | 0 | 0.270159 | 0 | 0.177857 | 0 |
| HTTP | X/S | 17.572434 | 60 | 3.658775 | 60 | 5.495845 | 60 |
| HTTP | Z/S | 0.995636 | 29 | 0.997236 | 28 | 0.995346 | 27 |

## Exploratory fixed-choice bounds

This post hoc calculation holds the measured clocks fixed and allows one T or Z choice per case across 60 blocks. Counts requires equal choices for cases with matching work counts. Case permits all 64 assignments. The minimum product of block totals gives the most favorable possible ratio under each rule. Both packed denominators remain fixed. The Z column lists cases assigned to Z by that minimum. All others use T.

Test/F and Test/S evaluate each mirror pair using a choice selected on the other 29 pairs, divided by F and S respectively. Same counts how often the reduced assignment agreed with the full-data minimum. The procedure changes no registered result. It measures neither dispatch cost nor generalization to unseen cases.

| Cohort | API | Rule | Choices | Z | Over F | Over S | Test/F | Test/S | Same /30 |
|---|---|---|---|---|---|---|---|---|---|
| primary | Rust first | counts | 16 | singleok, tightwide | 0.956958 | 0.957894 | 0.958675 | 0.959613 | 29 |
| primary | Rust first | case | 64 | singleok, tightwide | 0.956958 | 0.957894 | 0.958675 | 0.959613 | 29 |
| primary | Rust repeat | counts | 16 | singleok | 0.958497 | 0.958156 | 0.958497 | 0.958156 | 30 |
| primary | Rust repeat | case | 64 | strideok, singleok | 0.958185 | 0.957844 | 0.958982 | 0.958640 | 28 |
| primary | HTTP first | counts | 16 | singleok | 0.969285 | 0.958324 | 0.970554 | 0.959579 | 29 |
| primary | HTTP first | case | 64 | strideok, singleok | 0.966788 | 0.955855 | 0.980204 | 0.969120 | 15 |
| primary | HTTP repeat | counts | 16 | singleok | 0.997336 | 0.996165 | 0.997336 | 0.996165 | 30 |
| primary | HTTP repeat | case | 64 | singleok | 0.997336 | 0.996165 | 0.997336 | 0.996165 | 30 |
| secondary | Rust first | counts | 8 | denseok, denselate | 0.913190 | 0.908920 | 0.913190 | 0.908920 | 30 |
| secondary | Rust first | case | 64 | denseok | 0.904144 | 0.899916 | 0.904144 | 0.899916 | 30 |
| secondary | Rust repeat | counts | 8 | denseok, denselate | 0.909787 | 0.900420 | 0.909787 | 0.900420 | 30 |
| secondary | Rust repeat | case | 64 | denseok | 0.893821 | 0.884618 | 0.893821 | 0.884618 | 30 |
| secondary | HTTP first | counts | 8 | denseok, denselate | 0.963849 | 0.973094 | 0.963849 | 0.973094 | 30 |
| secondary | HTTP first | case | 64 | denseok | 0.962563 | 0.971796 | 0.968372 | 0.977661 | 26 |
| secondary | HTTP repeat | counts | 8 | denseok, denselate | 0.972287 | 0.954961 | 0.972287 | 0.954961 | 30 |
| secondary | HTTP repeat | case | 64 | denseok | 0.967485 | 0.950244 | 0.967485 | 0.950244 | 30 |
