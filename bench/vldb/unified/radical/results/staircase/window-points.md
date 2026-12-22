# Sparse reversal results and a stronger control

The [registered design](../../study/fixtures/window-points.md)
ran on source `bd31b2b73f5fcdd18f821ef80ca2f4155bdc6264` after
registration `e397903febf3f345707c6ce99a7bd39b2b240c07`.
The [20 controls](window-controls.jsonl) and [12 separate synthetic
transfers](window-unseen.jsonl) account for all 128 successful worker
calls. The 96 ordered service intervals matched every expected output,
the independent raw-cycle prices, per-direction movement costs,
line manifests by size, admission bounds and restored image bytes.
These are shared-host structural measurements with logical prices.
No timing comparison or external graph transfer was performed.

## Registered comparison

The [control totals](window-controls.txt) and [transfer totals](window-unseen.txt)
subtract the cheaper of ordinary posting service and the oracle's
whole-subject reversal including restoration. Both alternatives receive
free selection. Pay all compiler work in addition to Window service.
All alternatives charge the same replay record traffic, excluded here.

| Synthetic inputs | Lower service before planning | Lower service after planning | Joint cut beats individual choices before planning |
|---|---:|---:|---:|
| 20 deliberate controls | 12 | 6 | 1 |
| 12 new sequences | 8 | 6 | 3 |

The theoretical sharing example at four inverse requests per group
saves 16 bytes, but its planning costs 6,990. A strict improvement
would require 437 identical intervals under reuse. Three requests
per group save nothing, and five let each group pay independently.
In the new sequences the extra benefits of the joint cut over individual
choices are 1,312, 3,296 and 16 bytes. Both policies solve the network
to audit the optimum, so these comparisons concern service alone.

The hash-collision control charges 88,100 vector bytes against 23,088
on the same-size spread control. Their input prices differ slightly
because the locations of the probes also differ. The 65,537-row
example needs 898 bytes of planner vectors at peak for three requests
repeated 1,000 times. Its opening requires 24,922,000 nominal bytes,
far above both the 912,000 canonical service price and the 144,588
price after planning. The opening is shared by these alternatives.
It remains a material expense for an isolated query.

## Post hoc answer-cache control

A fixed trace gives the optimizer information that also benefits an
immutable reader. This comparison was **added after** the registration.
The [receipt calculation](../../study/fixtures/window_cache.py)
consumes only the stored results. It assumes no new observations and
involves no worker rerun. On the first execution, serve the original
trace in order. For R > 1 write each *computed* answer to a u32 array
at that position and reread it on subsequent executions. The price
besides the shared replay traffic is the ordinary posting price divided
by R, plus 4QR if R > 1. The additional vector fits in 4Q bytes.
At R=1 use the ordinary reader directly.

In [this comparison](window-cache.txt) the cache beats Window including
planning on **all 12 transfers and 17 of 20 controls**. The empty
control ties. Only the two opposite orders of the same duplicate-heavy,
one-pass control favor Window. This answer cache also eliminates any
advantage of repeated identical windows in the ordinary immutable
setting once the answers are retained across them.

## A dominance argument for this specific compiler

There is a stronger reason to avoid the proposed flips on fully known
slot requests. For this implementation, a compiler returning exact
answers can achieve no greater vector capacity and no greater charged
traffic for every valid trace. The only observable service is the
ordered sequence of mapping outputs. The image is immutable between
requests, and the input targets used to verify answers are excluded
from planning decisions.

1. Keep the same sparse demand table and the same inverse-group
   discovery. The path supplies every original pair (x,y) needed for
   the group's assignment step. In the existing u32 group field for
   forward x, store y. In the field for backward y, store x. The
   unassigned sentinel remains available because N fits u32. Group
   suppression still works. All of these reads and writes are already
   charged. Omit price collection, dirty incidence construction and
   the cut.
2. The compiler already probes each remaining forward source once for
   its baseline price. Save its value in the same row. At most Q
   additional whole 16-byte row stores are needed. There is no
   extra lookup.
3. Follow the original trace to emit a four-byte computed answer per
   position in place of a 12-byte direction-bearing instruction.
   Keep the original trace and charge 12 bytes on every replay in
   both cases. Check equality only when serving. The replacement saves
   at least 8Q bytes of compiler writes. At N ≥ 2 each mapping in
   Window consumes at least a 16-byte permutation probe, whereas each
   replay consumes a four-byte answer. Hence savings are at least
   8Q + 12QR, strictly covering the extra 16Q for Q > 0. Movement
   and restoration disappear. At N=1 return zero without any probes
   or materialization. The empty case is immediate.

This proof is about a particular plan that has already discovered
every requested mapping. It makes no priority claim for caching or
memoization, no comparison to unknown future requests, and no claim
about a decoder capable of answering arbitrary requests between moves.
In particular, the maximum-closure optimum for legal reversals is
insufficient evidence that reversal should be used.

```sh
python3 -B study/fixtures/window_points.py results/staircase/window-controls.jsonl
python3 -B study/fixtures/window_points.py results/staircase/window-unseen.jsonl
python3 -B study/fixtures/window_cache.py
```
