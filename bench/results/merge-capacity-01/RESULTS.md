# All timing comparisons

Every entry uses 16 complete pairs. FO requests the filter on the prior and OO disables it. Both turn it off for the first target and the repeat. A ratio above one means more ID time after F. The geometric mean uses paired ratios. The pooled ratio divides total FO time by total OO time.

The median difference uses matched nanoseconds, converted to milliseconds. Losses count slower FO blocks. The omission range removes each block in turn. It is a sensitivity analysis. All individual comparisons appear in [pairs.tsv](pairs.tsv), including sums in the same temporal order.

## Active · types4 then Feature7

| MiB | Clock | FO/OO | Pooled | Median Δ ms | Slower | Ties | Omit one block |
|---:|---|---:|---:|---:|---:|---:|---:|
| 162 | Prior | 0.96102 | 0.96003 | -8.738 | 1 | 0 | 0.9567–0.9684 |
| 162 | Target | 0.91771 | 0.88783 | -1.124 | 6 | 0 | 0.9016–0.9756 |
| 162 | Repeat | 0.86340 | 0.83665 | -1.638 | 4 | 0 | 0.8460–0.9180 |
| 162 | Prior + target | 0.95630 | 0.95429 | -9.493 | 1 | 0 | 0.9519–0.9677 |
| 162 | All three | 0.94978 | 0.94696 | -11.896 | 1 | 0 | 0.9462–0.9646 |
| 163 | Prior | 0.97500 | 0.97492 | -10.562 | 3 | 0 | 0.9721–0.9776 |
| 163 | Target | 1.11175 | 1.11046 | +2.511 | 14 | 0 | 1.0923–1.1265 |
| 163 | Repeat | 1.04012 | 1.03943 | +0.703 | 14 | 0 | 1.0316–1.0545 |
| 163 | Prior + target | 0.98408 | 0.98394 | -6.397 | 3 | 0 | 0.9816–0.9873 |
| 163 | All three | 0.98672 | 0.98657 | -5.151 | 4 | 0 | 0.9844–0.9897 |
| 164 | Prior | 0.97587 | 0.97609 | -10.428 | 2 | 0 | 0.9689–0.9781 |
| 164 | Target | 1.39595 | 1.39545 | +7.365 | 16 | 0 | 1.3859–1.4163 |
| 164 | Repeat | 1.04225 | 1.04232 | +0.531 | 14 | 0 | 1.0357–1.0479 |
| 164 | Prior + target | 0.99799 | 0.99820 | -3.257 | 7 | 0 | 0.9909–1.0009 |
| 164 | All three | 0.99994 | 1.00012 | -2.716 | 7 | 0 | 0.9932–1.0027 |

## Held out · types4 then Feature3

| MiB | Clock | FO/OO | Pooled | Median Δ ms | Slower | Ties | Omit one block |
|---:|---|---:|---:|---:|---:|---:|---:|
| 162 | Prior | 0.96868 | 0.96860 | -10.010 | 0 | 0 | 0.9673–0.9714 |
| 162 | Target | 1.01368 | 1.01417 | +0.698 | 11 | 0 | 1.0048–1.0277 |
| 162 | Repeat | 0.85555 | 0.85459 | -3.831 | 2 | 0 | 0.8411–0.8712 |
| 162 | Prior + target | 0.97251 | 0.97242 | -7.826 | 0 | 0 | 0.9712–0.9756 |
| 162 | All three | 0.96420 | 0.96408 | -10.121 | 0 | 0 | 0.9629–0.9677 |
| 163 | Prior | 0.96624 | 0.96503 | -11.243 | 2 | 0 | 0.9584–0.9797 |
| 163 | Target | 1.22693 | 1.25567 | +5.258 | 14 | 0 | 1.1839–1.2537 |
| 163 | Repeat | 0.86172 | 0.82495 | -2.351 | 1 | 0 | 0.8502–0.8967 |
| 163 | Prior + target | 0.98872 | 0.98796 | -5.432 | 5 | 0 | 0.9809–0.9993 |
| 163 | All three | 0.97779 | 0.97533 | -6.259 | 4 | 0 | 0.9699–0.9918 |
| 164 | Prior | 0.97526 | 0.97574 | -8.430 | 1 | 0 | 0.9690–0.9807 |
| 164 | Target | 1.40108 | 1.40938 | +9.137 | 16 | 0 | 1.3649–1.4190 |
| 164 | Repeat | 0.82993 | 0.82053 | -3.702 | 1 | 0 | 0.8140–0.8524 |
| 164 | Prior + target | 1.00417 | 1.00475 | -0.096 | 8 | 0 | 0.9980–1.0075 |
| 164 | All three | 0.99055 | 0.99056 | -3.631 | 4 | 0 | 0.9843–0.9943 |

## Bypass · types3 then Feature7

| MiB | Clock | FO/OO | Pooled | Median Δ ms | Slower | Ties | Omit one block |
|---:|---|---:|---:|---:|---:|---:|---:|
| 162 | Prior | 1.00340 | 1.00301 | +1.076 | 11 | 0 | 0.9991–1.0142 |
| 162 | Target | 1.02952 | 1.02730 | -0.458 | 7 | 0 | 0.9922–1.0488 |
| 162 | Repeat | 0.97188 | 0.96709 | -0.194 | 7 | 0 | 0.9657–0.9929 |
| 162 | Prior + target | 1.00583 | 1.00515 | +2.606 | 9 | 0 | 0.9982–1.0170 |
| 162 | All three | 1.00377 | 1.00285 | +1.051 | 9 | 0 | 0.9962–1.0140 |
| 163 | Prior | 0.99630 | 0.99608 | -0.288 | 7 | 0 | 0.9936–1.0021 |
| 163 | Target | 0.98056 | 0.97943 | -0.967 | 5 | 0 | 0.9649–0.9987 |
| 163 | Repeat | 0.97705 | 0.97621 | -0.317 | 6 | 0 | 0.9682–0.9865 |
| 163 | Prior + target | 0.99495 | 0.99463 | +0.732 | 9 | 0 | 0.9926–1.0018 |
| 163 | All three | 0.99391 | 0.99356 | +0.026 | 8 | 0 | 0.9913–1.0010 |
| 164 | Prior | 1.00473 | 1.00501 | -1.748 | 7 | 0 | 0.9981–1.0076 |
| 164 | Target | 1.00046 | 1.00318 | -0.527 | 6 | 0 | 0.9897–1.0086 |
| 164 | Repeat | 0.98648 | 0.98631 | -0.298 | 5 | 0 | 0.9824–0.9912 |
| 164 | Prior + target | 1.00460 | 1.00486 | +0.597 | 8 | 0 | 0.9980–1.0078 |
| 164 | All three | 1.00370 | 1.00392 | -0.204 | 8 | 0 | 0.9973–1.0069 |

## Capacity interaction

Within each block, divide FO/OO at 164 MiB by FO/OO at 162 MiB. Above one means increasing capacity made FO relatively costlier. The numerator and denominator use different workers. The active target is the primary comparison.

| Panel | Clock | 164 / 162 | Above one | Ties | Range of block ratios | Omit one block |
|---|---|---:|---:|---:|---:|---:|
| active | Prior | 1.0155 | 8 | 0 | 0.9476–1.1835 | 1.0051–1.0201 |
| active | Target | 1.5211 | 16 | 0 | 1.1560–3.4050 | 1.4416–1.5492 |
| active | Repeat | 1.2072 | 14 | 0 | 0.8198–3.1703 | 1.1319–1.2387 |
| active | Prior + target | 1.0436 | 13 | 0 | 0.9622–1.2287 | 1.0323–1.0493 |
| active | All three | 1.0528 | 13 | 0 | 0.9702–1.3126 | 1.0374–1.0586 |
| bypass | Prior | 1.0013 | 6 | 0 | 0.9162–1.1407 | 0.9927–1.0073 |
| bypass | Target | 0.9718 | 7 | 0 | 0.5379–1.4138 | 0.9478–1.0109 |
| bypass | Repeat | 1.0150 | 7 | 0 | 0.9058–1.3386 | 0.9965–1.0228 |
| bypass | Prior + target | 0.9988 | 6 | 0 | 0.8687–1.1681 | 0.9884–1.0081 |
| bypass | All three | 0.9999 | 5 | 0 | 0.8738–1.1537 | 0.9904–1.0090 |
| heldout | Prior | 1.0068 | 7 | 0 | 0.9284–1.1561 | 0.9976–1.0122 |
| heldout | Target | 1.3822 | 16 | 0 | 1.0892–1.9583 | 1.3504–1.4043 |
| heldout | Repeat | 0.9701 | 7 | 0 | 0.5887–1.5380 | 0.9407–1.0029 |
| heldout | Prior + target | 1.0325 | 14 | 0 | 0.9825–1.1876 | 1.0230–1.0360 |
| heldout | All three | 1.0273 | 12 | 0 | 0.9693–1.1830 | 1.0177–1.0313 |

## First-target controls

Each row divides two first-target ratios in the same block. Adjacent-capacity comparisons use the same query panel. Cross-panel comparisons hold capacity fixed.

| Numerator | Denominator | Ratio of ratios | Above one | Ties | Omit one block |
|---|---|---:|---:|---:|---:|
| active 163 | active 162 | 1.2114 | 13 | 0 | 1.1317–1.2350 |
| active 164 | active 163 | 1.2556 | 15 | 0 | 1.2394–1.2794 |
| bypass 163 | bypass 162 | 0.9524 | 6 | 0 | 0.9254–0.9753 |
| bypass 164 | bypass 163 | 1.0203 | 8 | 0 | 0.9982–1.0365 |
| heldout 163 | heldout 162 | 1.2104 | 12 | 0 | 1.1714–1.2435 |
| heldout 164 | heldout 163 | 1.1419 | 12 | 0 | 1.1158–1.1647 |
| active 162 | bypass 162 | 0.8914 | 7 | 0 | 0.8635–0.9452 |
| heldout 162 | active 162 | 1.1046 | 9 | 0 | 1.0381–1.1220 |
| active 163 | bypass 163 | 1.1338 | 14 | 0 | 1.1088–1.1675 |
| heldout 163 | active 163 | 1.1036 | 11 | 0 | 1.0671–1.1288 |
| active 164 | bypass 164 | 1.3953 | 16 | 0 | 1.3777–1.4145 |
| heldout 164 | active 164 | 1.0037 | 8 | 0 | 0.9796–1.0211 |

## Latency, throughput and memory

Each row reports the first target over 16 processes. Nearest-rank p50 uses the eighth ordered time. Both p95 and p99 select the maximum here. Service QPS divides 16 calls by their summed ID seconds. Worker QPS covers all 48 calls including startup, answer export and teardown, excluding gaps between workers. Peak RSS is the largest wait4 reading in that cell.

| Panel | MiB | Arm | p50 ms | p95 = p99 ms | Service QPS | Worker QPS | Peak RSS MiB |
|---|---:|---|---:|---:|---:|---:|---:|
| active | 162 | OO | 25.864 | 64.468 | 35.39 | 6.375 | 193.17 |
| active | 162 | FO | 24.326 | 28.303 | 39.87 | 6.731 | 193.47 |
| active | 163 | OO | 22.582 | 27.981 | 43.59 | 6.716 | 194.11 |
| active | 163 | FO | 25.148 | 29.347 | 39.26 | 6.791 | 193.30 |
| active | 164 | OO | 17.352 | 20.954 | 55.96 | 6.811 | 193.33 |
| active | 164 | FO | 24.887 | 27.356 | 40.10 | 6.811 | 194.33 |
| heldout | 162 | OO | 28.661 | 34.119 | 34.18 | 6.501 | 207.36 |
| heldout | 162 | FO | 29.031 | 35.059 | 33.70 | 6.693 | 207.28 |
| heldout | 163 | OO | 26.195 | 56.030 | 35.54 | 6.235 | 207.30 |
| heldout | 163 | FO | 29.827 | 70.370 | 28.30 | 6.431 | 207.50 |
| heldout | 164 | OO | 21.938 | 38.466 | 42.61 | 6.375 | 207.52 |
| heldout | 164 | FO | 30.102 | 48.331 | 30.24 | 6.465 | 206.08 |
| bypass | 162 | OO | 25.754 | 41.066 | 36.36 | 7.165 | 198.59 |
| bypass | 162 | FO | 26.721 | 42.394 | 35.39 | 7.127 | 198.70 |
| bypass | 163 | OO | 26.533 | 33.027 | 37.00 | 7.226 | 198.42 |
| bypass | 163 | FO | 26.267 | 30.581 | 37.77 | 7.268 | 199.48 |
| bypass | 164 | OO | 26.000 | 32.916 | 37.40 | 7.257 | 199.19 |
| bypass | 164 | FO | 26.013 | 38.454 | 37.28 | 7.258 | 199.73 |

[Profiles](profiles.tsv) covers every clock and arm. [Processes](processes.tsv) includes opening tails. [Effects](contrasts.tsv) includes separate estimates by first arm. [Sensitivity](sensitivity.tsv) gives all matched ratios, every block omission, four contiguous four-block means and four cycle omissions for the [effects](contrasts.tsv), [interactions](crossings.tsv) and [controls](controls.tsv). Join using the effect identifier. Repeated cycle values describe the same group of four blocks.

[Return to the main comparison](README.md).
