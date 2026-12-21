# Simultaneous bounds on requests, views and terminal copying

The [first request guard](pos-terminal-results.md) increased vector
fragmentation on all 21 original placements. This follow-up limits
the total number of views to the previous baseline as well. The
primary comparison minimizes terminal copies over two fixed page
layouts, subject to both budgets from `baseline` on the same trace.
Ties prefer fewer submissions, then fewer views, then preserved
grant order. Singleton output still counts one view per span.

| Mode | Rule |
|---|---|
| baseline | Ordinary largest-prefix eviction and full staging |
| guard | Historical planned terminal policy, request limit per span |
| natural | Direct a natural terminal only when its view count cannot grow |
| strict | Same limit on every marked terminal |
| fixed | Optimize direct choices collectively with the original grants |
| early | Optimize over the same partition, changing grants by releasing each run at the last arrival |
| both | Select the feasible fixed or early result using the registered order |

The early layout keeps the same partition as the fixed layout. A
singleton that now completes immediately needs no grants. Both
layouts retain all other grants through their planned release times
even when submitting a terminal directly. Preserve refusals for any
layout whose smallest view or call count already exceeds its budget.
The fixed layout is always feasible.

Account for the separate per-span decisions, total views, nominal
calls, logical staging, layout changes, and metadata. Treat larger
views in `guard` as a known cost. Include the earlier 51 schedules
as development cases. The two fresh
[transfer families](../bench/vldb/packed_study/quota_inputs.py)
exercise terminal-heavy short chains and alternating large payloads
respectively. They use eight groups, widths 119 and 27 and seeds
4993 and 5003. Do not run these generators until the source is
frozen. Preserve every loss. Full-write and source-lifetime assumptions
remain those of the previous study.

The prospective claim concerns exact terminal selection on a fixed
layout and the minimum across these two layouts. Timing, physical
throughput and optimality over all output orders are outside scope.
