# Nonempty adjacency groups by predicate

This is a supplemental structural observation on the frozen WDBench
snapshot. A global triple count alone cannot price directories whose
width depends on the number of nonempty lists for each predicate.

```mermaid
flowchart LR
  subgraph Previous
    A[Production SPO and POS] --> B[Global size and peak counts]
  end
  subgraph Supplemental
    C[Same ordered streams] --> D[Nonempty prefix runs]
    D --> E[Predicate counts and fanout moments]
    F[100M rank sample] --> G[Check D alphabet and groups]
    E --> H[Reconcile per predicate]
    G --> H
  end
```

## Frozen scope and reproduction

Use Linux x86-64 with Python 3.11 or newer and the original binary
from [unified-scale-01](../../../results/unified-scale-01), suite
revision `a44025e88490064349b08208b640163865b54dde`. The runner
checks its digest. Supply the same store, the original result directory
including its sampled rows and D-fixed image, and a fresh destination.

```sh
python3 -B -m unittest test_population
bash census.sh "$suite/production-feed" "$store" "$primary" "$destination"
python3 -B population.py reconcile --root "$destination" | cmp - "$destination/summary.json"
```

Read strict SPO and POS once each. The producer checks monotonicity,
duplicates, zero IDs and row count. Match the reader digest and the
producer receipt to both [previous stream digests](../../../results/unified-bridge/protocol.json).
Group by the first two fields, carrying the last run across buffers.
The archived systematic 100M SPO sample is consumed as a third stream.
Check its previously recorded SHA-256 and the digest, three alphabets
and first-pair count of the D-fixed image. Only the first two alphabet
sizes have independent counts here. Never materialize the full graph.
Each count pass takes linear time, O(P) counters for P predicates and
a constant read buffer. Final key ordering adds O(P log P) work.

## Interpreting the evidence

The `columns` array contains [edges, distinct pairs] ordered by numeric
predicate ID. Its `fanouts` companion contains [singleton lists,
maximum list size, sum of unordered neighbor pairs within lists].
For a group of degree d its contribution to the last quantity is
d(d−1)/2. This counts potential two-edge fans before any query filters.
The population can be very different from that of executed joins.
The `key_digest` commits to sorted u64le predicate IDs. Equal keys and
per-predicate edge counts are required across the two complete passes.
For each predicate, an SPO list cannot contain more distinct objects
than there are POS lists, and conversely for subjects.

Do not line up the sample with full arrays by position. It can omit
predicates. This study measures no query speedup, admission or memory
by itself. Use the counts as inputs to explicit cost models, label the
dependence on historical observations, and confirm with independent
physical construction before making claims about memory or speed.

For a space reference, the [conditional counting study](occupancy.md)
bounds the number of labelled graphs compatible with the profile.
It separates the cost of assigning labels to predicates from that
of placing edges once those label sets are known.
