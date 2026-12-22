# Account for discovery and replay in anchored products

The synthetic [ARQ controls](../../../bench/results/wd-anchors/controls-arq.json)
fix the term bags and scalar answers on one generated graph. The native
[control receipt](../../../bench/results/wd-anchors/controls-native.json)
pins the loader, graph, worker and evidence digest. The additional
[replay](accounting.py) uses these same attempts to check the work
identities below. We [fixed the 320 counters](work-plan.md) before the
native capture. We derived the decomposition below after capture.
No WDBench query receives credit from these attempts.

## Before and after

```mermaid
flowchart LR
  subgraph Before
    A[Generated graph] --> B[Expected term bags and integers]
    B --> C[Check answers and route]
  end
  subgraph After
    D[Original private replies] --> E[Recheck native receipt]
    F[ARQ control order and oracle] --> E
    E --> G[Pair admitted counts and projections]
    G --> H[Verify discovery and replay identities]
    G --> I[Check no replay on empty products]
  end
```

## Observed logical work

Two passes with different Python hash seeds each verified all 76
answers and execution choices. Both runs also matched all ten counters
for each of the two consumers on each of the 16 admitted shapes. The
numbers below cover one run.

The 14 nonempty products yielded 337 rows and 1,159 projected cells.
Discovery found 93 prefix witnesses, with 67 bare prefix lookups and
28 lookups for guards or leaves. The two empty products used six
discovery calls between them and neither needed a second pass. Across
all 16 products, the scalar made 101 count calls. Projection made 129
count calls and read 44 leaf IDs.

Fix an admitted shape with a nonempty answer. On one discovery pass
let U count bare prefix lookups and V count exact guard and leaf
lookups on components with spokes. A bare component has no guard or
leaf. It uses one count per closure key. The scalar performs
C = U + V count calls. Projection starts with the same discovery,
then replays it. Bare prefixes use scans during replay, and each
component with spokes repeats its guard and leaf counts. Projection
therefore performs P = U + 2V calls. Recover U = 2C − P and V = P − C.
The check requires 0 ≤ U ≤ number of closure keys and V ≥ 0. It also
requires twice the scalar number of closure keys, prefix probes and
prefix witnesses in projection. Equalities use the same immutable graph.

An empty product stops during discovery for both consumers. Its two
traces coincide and provide only U + V. Keep the sum as a separate
quantity. Every successful projection writes one ID per output cell
after initialization. The scalar produces a typed integer and reads
no leaf IDs. Replaying each leaf posting independently uses at most
the product of answer rows and leaf count in leaf IDs. These are
logical counts. Decoder bytes, dictionary memory, elapsed time and
answer delivery remain separate.

## Reproduction

Follow the [worker instructions](native.md) and retain the private
generated replies. Use the commands below with the same output directory.
The checker refuses mismatched answer, graph, activation and order digests.
[Work records](../../../bench/results/wd-anchors/controls-work.json)
contain only the generated control labels and counters.

```sh
P=bench/results/wd-anchors
cmp "$OUT/generated.json" "$P/controls-native.json"
python3 -B -m docs.vldb.anchors.accounting "$OUT/generated" "$OUT/work.json"
cmp "$OUT/work.json" "$P/controls-work.json"
python3 -B -m unittest docs.vldb.anchors.test_accounting
```
