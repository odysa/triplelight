# When should a path join expand its matches?

A dependency review needs one ordered row per matching event and local
package. Many events share a supplier. Keeping matches grouped through
ordering let TripleLight encode **80,776 group entries** while still
returning **2,349,092 rows** per pass.

## Why the first implementation stayed experimental

The [first trial](ordered-groups-01/README.md) matched every reference.
Separate regression tests exposed two effects of reordering a general join.

- Checked `SUM` of the largest signed 64-bit integer, −1 and +1 returned that
  integer. Processing +1 before −1 overflowed and left the sum unbound.
- A fallback sort returned decimal `1.0` before integer `1`. These distinct
  terms tie numerically. The test checks the ordinary engine's stable order.

The [corrected implementation](ordered-groups-02/README.md) confines this
reordering to a final ordered ID projection over an eligible positive path
join. Variable sort keys must cover the projection. The engine checks bound
IRI keys and rejects ambiguous lexical ranks. Both regression tests then passed.

```mermaid
flowchart LR
    A[Before · general join] --> B[Reordered rows] --> C[Sort or aggregate]
    D[After · final ordered projection] --> E{Eligible and safe?}
    E -->|Yes| F[Publish ordered IDs]
    E -->|No| G[Discard tentative work and use ordinary input order]
```

## What repeated

Both trials used [40 actions with four equivalent spellings each](ordered-groups-01/source/README.md)
and identical [ordered answers](ordered-groups-01/answers.tsv). All 20,480
and 40,960 timed calls matched. Each trial also matched 5,120 diagnostics.
Only diagnostics traced operator use.

All arms shared a grouped path producer within a build. **A** expands for
ordinary sorting. **W** expands then packs keys. **F** encodes groups before
packed sorting. **M** also changes ordering by scanning a ranked mask.

[Trial 1](ordered-groups-01/PROTOCOL.md) used eight balanced blocks.
[Trial 2](ordered-groups-02/PROTOCOL.md) used 16, repeating each request
sequence with reversed arm orders and the same leading API. Both build and
schedule changed. Compare arms within trials only.

| Primary time ratio | Rust IDs first | Rust IDs repeat | HTTP first | HTTP repeat |
|---|---:|---:|---:|---:|
| [Trial 1](ordered-groups-01/screens.tsv) F/W | 0.619 | 0.614 | 0.886 | 0.859 |
| Trial 1 M/W | 0.478 | 0.458 | 0.822 | 0.810 |
| [Trial 2](ordered-groups-02/screens.tsv) F/W | 0.631 | 0.628 | 0.871 | 0.866 |
| Trial 2 M/W | 0.493 | 0.486 | 0.807 | 0.823 |

Each cell is the geometric mean of within-block total request time ratios.
Rust IDs includes row consumption and excludes JSON export. HTTP includes a
new loopback connection and the full body. The repeat reuses the worker.
Neither pass flushes OS caches.

## Where it breaks down

All primary comparisons met the limits for total time (<0.90), each project
(<1.05), p99 and worker peak RSS (≤1.05). Some [single-block omissions](ordered-groups-01/blocks.tsv)
in trial 1 breached the ripgrep or HTTP p99 limit. Trial 2 passed all deletion
checks, including [mirrored rosters](ordered-groups-02/mirrors.tsv), though
first-pass HTTP slowed 0.2–0.3% on ripgrep. M/F missed the secondary 10%
HTTP target on both passes in both trials.

Slower ordinary medians numbered **93 and 66 of 1,280**. Trial 2 had
[78 slower matched medians](ordered-groups-02/matched-losses.tsv).
Individual ratios above 1.5 reached [133 of 10,240](ordered-groups-01/spikes.tsv)
and [257 of 20,480](ordered-groups-02/spikes.tsv), peaking at 13.11× and 20.43×.

A post hoc intersection found **26 recurring losses**, all on ripgrep.
Nineteen of these also lost under matched reversals. Can a planner predict enough
reuse to justify grouping before seeing the answers? One serial caller on
a 258,028-triple graph with unique IRI results cannot establish a routing
rule, a billion-scale speedup, a competitor advantage or a default.

## Is the mask essential?

The [third trial](ordered-groups-03/README.md) keeps the corrected boundary.
It compares a lexical mask (M) with a sorted byte list (L) for the final
enumeration. Both consume the same physical incidence words and order
the factors before expansion. The list scans inner positions to construct
its offsets and entries. Its construction is part of the measurement.

The [eight balanced blocks](ordered-groups-03/screens.tsv) give these
geometric means of paired ratios. Below one favors the numerator.
W expands before sorting keys. The W, M and L times here all come from
the third trial.

| Comparison | Rust first | Rust repeat | HTTP first | HTTP repeat |
|---|---|---|---|---|
| L/M | 0.993 | 0.998 | 1.015 | 0.999 |
| M/W | 0.472 | 0.472 | 0.821 | 0.819 |
| L/W | 0.468 | 0.471 | 0.834 | 0.819 |

All 2,560 diagnostics and 20,480 timed calls matched the ordered answers.
L missed its registered total time target (<0.90) in every cell. Its
first-pass HTTP p99 ratio was 1.112, above the 1.05 guard. Both direct
enumerators retained the advantage over W on this panel. The results
support ordering the factors before expansion and leave the choice of
representation open.

## Replay all three trials

Run here with Python 3.12. Replay needs no engine. Fresh measurements require
the experimental arms, diagnostic counters and framed `TL_EXPORT_PIPE`
support. The ordinary embedded file export alone cannot reproduce the trial.

```sh
set -eu
(cd ordered-groups-01/source && shasum -a 256 -c SHA256SUMS && python3.12 -IBS -Werror test_source.py)
for trial in ordered-groups-01 ordered-groups-02 ordered-groups-03
do
    (cd "$trial" && shasum -a 256 -c SHA256SUMS && python3.12 -IBS -Werror replay.py --self-test)
done
cmp ordered-groups-01/answers.tsv ordered-groups-02/answers.tsv
cmp ordered-groups-01/diagnostics.tsv ordered-groups-02/diagnostics.tsv
python3.12 -IBS -Werror - <<'PY'
import csv
from pathlib import Path

def losses(trial, table="losses"):
    with (Path(f"ordered-groups-0{trial}") / f"{table}.tsv").open() as f:
        return {
            (r["api"], r["phase"], r["pair"], r["key"])
            for r in csv.DictReader(f, delimiter="\t")
            if r["pair"] in {"FW", "MW"} and r.get("paired_loss", "1") == "1"
        }

first, second, matched = losses(1), losses(2), losses(2, "matched-losses")
both = first & second
assert (len(first), len(second), len(matched)) == (93, 66, 78)
assert len(both) == 26 and len(both & matched) == 19
assert all("-review-rg-" in key for _, _, _, key in both)
print("26 recurring losses, all on ripgrep, including 19 matched losses.")
PY
```

## What happens when the outer keys tie?

The [tied-key study](ordered-groups-04/README.md) separates counting
duplicate matches from proving that a hidden sort field cannot disturb
the visible answer. On eight large synthetic requests where counting
alone declined, the visibility check took 91–94% of the embedded time
of the simpler group packer **F**. Relative HTTP time ranged from
95% to 104% across two campaigns. The small cases include regressions.

The [proof](ordered-groups-04/theory/README.md) gives a concrete failure
case for repeating a list of answers in the wrong order. The
[driver](ordered-groups-04/driver/README.md) and
[answer kit](ordered-groups-04/answers/README.md) cover both studies.
The counting and visibility changes remain experimental patches.

## Can an ordered page use the search result directly?

A request for 32 rows can still reconstruct every matched endpoint pair
before sorting. The [word transfer experiment](ordered-pages-words-01/README.md)
passes each goal’s 128-bit set of matching roots directly to the page
operator. Across three page selections, Rust and HTTP, and two sweeps,
the equal-action estimate fell by 4.32% to 11.46% versus reconstructing
the pairs on the same build. Individual requests and some tail measures
got slower.

Deferring the reorder of those bits is a separate choice. It lost four
of twelve comparisons against eager reordering, including a 3.60% loss
on repeated stress HTTP requests. The
[protocol](ordered-pages-words-01/source/PROTOCOL.md) records the nine
initial Apache Jena cancellations and the retries that completed all
640 reference checks. The [replay](ordered-pages-words-01/METHOD.md)
covers 128,000 timed calls and 12,800 diagnostics. Both changes remain
experimental.

## What if a hidden order key changes the sequence?

The [order and recovery study](ordered-groups-05/README.md) first
checks the pairs reached by the join. On three cases with safe order
the check saves 5.13% to 5.75% in Rust compared with packed sorting.
HTTP takes 2.77% to 11.06% longer. A crossing discovered late costs up
to 17.76 times as much as packed sorting across the four estimates.

On a second graph, retaining the matched pairs avoids the expensive
restart. Packing them directly as weighted keys is at least as fast on
the four primary estimates. This experiment reduces pushes by 53.28%
on six cases while repeated HTTP takes 0.39% more time than the
unweighted control. Both studies preserve all losses and diagnostic
calls. Neither changes the default.
