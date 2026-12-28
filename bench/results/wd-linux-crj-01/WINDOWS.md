# Exploratory deletion-window sensitivity

Run `python3 -B window_qa.py` beside `replay.py`. This supplement leaves the registered score and release pins intact. It uses the full-sweep native clocks for 1,236 common verified cases. Positions are inclusive and one-based over all 2,658 assignments. Holes retain their positions and contribute no common clocks.

The original **maximum saving** removes one nonempty interval of at most 10 positions maximizing deleted M minus S in nanoseconds, including the sign. This extension computes both this objective and **minimum remaining ratio** at every exact width and every upper bound. Both break ties by earliest (first, last). The script counts a gap only when both chosen residual ratios are defined and the latter is strictly smaller. Every comparison has 3,533,811 possible intervals. Four leave a zero denominator and are excluded from the ratio objective only.

For remaining clocks x and y, x/y = 1 + (x - y)/y when y > 0. Minimizing x - y identifies whether any window can produce a strict reversal, since a negative difference requires y > 0. It need not minimize x/y because y varies. A zero difference alone could be 0/0. Ratio comparisons use integer cross-products.

| M/S cap 10 | Registered interval and remaining M/S | Minimum-ratio interval and remaining M/S | Caps with strict gap |
|---|---|---|---:|
| Embedded IDs | 596–602 · 1.107857411 | 596–598 · 1.107801136 | 2,309 / 2,658 |
| HTTP | 589–598 · 1.070569822 | 588–597 · 1.070553285 | 1,610 / 2,658 |

The first strict reversal occurs at width 2,562 for IDs (45–2606, 39 residual matches) and 1,717 for HTTP (587–2303, 455 residual matches). These thresholds describe one contiguous deletion in this fixed order. They give no uncertainty bound, no protection against arbitrary subsets and no claim for unverified requests or service throughput. The auxiliary M/N HTTP comparison already starts below one, so its first cap at or below one is not a reversal.

Two independent in-memory integer scans agreed for all six contrasts and all exact and capped widths. The tiny reference controls use a common denominator and recompute retained sums by slicing each roster. They cover ties, holes, zero clocks, opposite decisions and ratios differing below floating-point resolution.
