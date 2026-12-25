# Predict generated anchor work before native capture

The [earlier controls](native.md) fix the generated graph, answers
and activation decisions. For each of the 16 eligible shapes,
[hand-count](components.py) the work of its two consumers before running
the release worker. This diagnostic uses knowledge of the intended
algorithm and has no holdout or performance claim. It can expose bugs
such as rechecking a bare prefix during replay or discarding hidden
witnesses with equal roots.

## Before and after

```mermaid
flowchart LR
  subgraph Before
    A[Generated graph] --> B[Enumerate expected bags and scalars]
    C[ARQ] --> B
  end
  subgraph After
    A --> D[Hand count per-component keys and witnesses]
    D --> E[Multiply rows and add discovery charges]
    E --> F[Predict scalar work]
    E --> G[Predict replay only when nonempty]
    B --> H[Check manual rows]
    E --> H
  end
```

One ordinary component has three closure keys and three prefix witnesses.
Two witnesses carry the same root. Their private leaf degrees are three,
three and two. One leaf therefore yields eight rows. Two fresh leaf
variables with the same predicate yield 22 rows within that component.
Each leaf posting is scanned once per witness on the replay pass, so
both together expose 16 leaf IDs. Joining two separate one-leaf
components also reads 16 leaf IDs, but their product has 64 rows.

For each component record its number of keys, prefix witnesses, output
rows, guard and degree probes, leaf variables and replay leaf IDs.
Combine components in syntax order. Add the paid discovery counters
through the first zero. Multiply the row counts. A zero answer needs no
replay. Width includes all projected variables even when a component
was never visited. The count of bare prefix probes is fixed separately
from the other probes. Bare components count each prefix on discovery
and scan it on replay. The remaining components repeat all guard and
degree lookups on replay.

The [frozen predictions](../../../bench/results/wd-anchors/work-plan.json)
cover 337 projected rows and 16 scalar replies. Empty products are part
of both denominators. These are logical operations on the small
generated graph, with no assumptions about physical I/O or CPU costs.

| Consumer | Passes | Closure keys | Prefix witnesses | Count calls | Leaf IDs | Cell writes |
|---|---:|---:|---:|---:|---:|---:|
| COUNT | 16 | 92 | 99 | 101 | 0 | 0 |
| SELECT | 30 | 178 | 192 | 129 | 44 | 1,159 |

Compare every field per control before aggregating. Retain any discrepancy.
The six ineligible controls must not report an anchored plan. Run the
arithmetic control and all 64 ordered triples of small fanouts without
a graph or worker.

```sh
python3 -B -m unittest docs.vldb.anchors.test_components
python3 -B -m docs.vldb.anchors.components "$OUT/work-plan.json"
cmp "$OUT/work-plan.json" bench/results/wd-anchors/work-plan.json
```
