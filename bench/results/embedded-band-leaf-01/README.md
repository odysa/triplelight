# Choosing a compressed join projection after filtering

The [previous full run](../embedded-band-full-01/) lost three multi-pattern
queries at the two-second deadline. Here the same three completed in the
treatment only. The result is specific to a selected local embedded panel.
Keep this option experimental because reservations increased on half the panel.

| Original multi-pattern requests | Control | Observed demand |
|---|---:|---:|
| Complete out of 240 | 168 | 171 |
| Timeout | 72 | 69 |
| Request seconds including failures | 183.540 | 180.705 |
| Completed per second | 0.9153 | 0.9463 |
| Process peak RSS bytes | 239,665,152 | 241,745,920 |

Both arms used one release binary with a 16 MiB tracked operator budget and
128 MiB graph target per reader. The panel contains every multiple_bgps key
reported on the star route in the previous treatment, including cases that
cannot use the dictionary. It excludes the other 441 multiple_bgps queries.
This is a warm-cache comparison against an experimental control.

## Why count demand after intersection?

The compressed target partition already encodes degree band and rank.
A [band dictionary](../embedded-band-projection-01/) converts those coordinates
directly to a compact key. In a star join, a predicate with high global fanout
may contribute few requested values after guards, intersections and rank reuse.

The pilot selected the largest difference between edges and targets among
eligible leaves. On /282 the selected mapping served 22,808 values. The
smaller hot-band variant served 15,578 from its cache and slowed the query
from 1,612 to 1,694 ms. The trace also contains zero-use records from
candidates displaced during selection. They did not all hold reservations.

The new policy counts requested short-row values by predicate after guards
and shares counters across repeated arms. Only the first eligible predicate
to reach 8,192 values builds a dictionary, starting with the crossing row.
On /282 it served 511,398 values in the separate diagnostic. One dictionary
is allowed per star traversal. No query identifier enters the decision.
The measured configuration retains the existing singleton stripe path.

Only physical forward rows qualify. A candidate needs at least 16,384 edges,
at least twice as many edges as targets and at most 262,144 32-bit words
for keys and band offsets. The workspace includes control state and a
stream decoder. The traversal reserves for the largest candidate before
delivery. A short row still exposes the same degree and increasing term
sequence, so changing how rank values are resolved preserves the outer
product, duplicates and projected order. Longer rows use their regular cursor.

## Replaying the four multi-pattern deadline crossings

Five rounds in one fresh reader pair, alternating first position across
rounds. Both arms completed all 20 attempts. Total time fell from 31.45 to
26.13 seconds. This shows why one deadline crossing alone is weak evidence.

| Query | Control median ms | Demand median ms | Demand peak reservation bytes |
|---|---:|---:|---:|
| /385 | 1,503.780 | 1,488.080 | 20,368 |
| /282 | 1,423.451 | 991.448 | 780,628 |
| /283 | 1,634.974 | 1,050.188 | 762,148 |
| /122 | 1,648.088 | 1,619.607 | 471,048 |

/385 did not use the mapping. Its aggregate time rose slightly. /122
improved little in isolation. On 120 panel requests tracked peak reservation
increased, even though the overall maximum was unchanged. The logs do not
separate every unused reservation from actual construction. A future policy
should request optional bytes only at the crossing row and keep the original
row decoder available if the request fails. Fallback must never restart a
query after partial output.

## Answer checks

All 168 paired panel completions agree on count, bag screen and ordered ID
digest. An independent HDT scan verified all four diagnostic counts. The
complete sorted /283 result matched all 973,570 lexical pairs byte for byte
with duplicates retained. Other panel successes lack independent full
binding checks. See the [raw report](report.txt), [plan](plan.md) and
[reproduction instructions](reproduce.md).
