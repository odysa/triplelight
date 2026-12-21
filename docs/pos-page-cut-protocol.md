# Registered control study of simultaneous page prices

The [irregular page replay](pos-frame-transfer-results.md) used a
quadratic vacancy price and separate exact per-run page minimum.
This follow-up tests whether enforcing that exact capacity **inside**
the price minimization and charging exact simultaneous pages can
tighten the lower bound. It is a controls-only investigation. The
Linux holdout, execution defaults and all previous campaigns remain
outside this study.

## Cases and decisions

Retain all six previous development journals and all seven descriptor
proposals. Group only proposals that choose exactly the same ranks.
Archive all 42 labels, including matches and admission vetoes.
Count each distinct placement once within each input for the main
comparison. Evaluate the direct and staged terminal rules separately.
The prior 496-page staged pool gives a feasible upper bound for
both. Do not mix in equal-slot upper witnesses.

Use the prior inline account with 36-byte entries, integer scale
$2^{46}$ and its frozen multiplier for the starting vacancy price.
It dominated the directory floor on the control suite in the
preceding study. This is a development choice. No transfer to the
synthetic 96-chain case or the Linux capture is assumed.

| Arm | Exact individual cap | Instantaneous capacity prices | Vacancy price |
|---|---|---|---|
| Prior | Separate minimum | None | Frozen |
| Coupled cap | Inside partition minimum | None | Frozen |
| Fractional | Inside | Unrounded joint bytes | Zero |
| Pages | Inside | Exact separate pages | Zero |
| Joint | Inside | Exact separate pages | Adjustable from frozen |

Keep integer support values, feasible upper witnesses, per-iteration
values and the complete best nonnegative price vectors. Retain
individual regressions even if taking the maximum across arms
recovers the prior result. Compare aggregate certified pairs, cases
matching the upper witness, and gaps by placement and terminal mode.
Report search effort independently of any physical storage metric.

## Feasibility and search

A pending prefix consumes 512 times the sum of separate ceilings for
its payload and directory. Charge a nonnegative integer per byte at
each event. A retained event pays for the occupancy after append. A
direct terminal releases its prefix and pays nothing at its own
arrival. A staged nonsingleton pays for the entire appended run at
its last event before release. A singleton always bypasses the pool.
All other pending prefixes also pay at that event. The fractional
control replaces charged pages with the raw body and entry bytes.
Both check individual intervals using the exact separate page cap.

The coupled cap arm uses one point. For the remaining arms, try at
most 40 projected supergradient steps. Start the two static arms
with the feasible upper count times the integer scale divided by
the total byte capacity over all events, rounding down. Start
joint time prices at zero. Use the feasible gap times a factor
starting at 3/2 and decaying by 23/25 per step, in units of $2^{-20}$.
Scale vacancy gradients by the squared norm of the ordinary induced
time prices $4\sum_i x_i^2$. Project prices onto nonnegative integers.
Stop when the rounded bound closes the gap, the projected norm is
zero or the iteration budget expires. Search optimality is not
required. Every reported witness must be a valid lower bound.

Check the order of pairwise cost changes on the nonsingleton
intervals, exact prefix occupancy and minimum values by a separate
small-instance implementation. At control scale verify each best
point independently and refuse a lower bound above a feasible
witness. Freeze the algorithm and controls before examining any
newly produced bound.
