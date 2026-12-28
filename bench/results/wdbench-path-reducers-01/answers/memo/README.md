# Supplemental ARQ path diagnostics

The stock ARQ result remains **five of six panel queries** and 10,253 rows. The full mapped graph contains 1,253,567,798 triples. The original request for `c2rpqs/222` exceeded both the 1,800 s and 10,800 s stock budgets. Its comparison value comes from the earlier HDT supplement, with 10,782 rows, 6,553 distinct bindings and maximum multiplicity 28. Two different interventions can test that value. Neither increases stock coverage.

Run from this directory with Python 3.12 or later.

```sh
python3.12 -IBS -Werror replay.py
python3.12 -IBS -Werror test.py
```

Replay verifies the historical answer chain using the parent verifier, binds both exact public receipts by hash and checks `supplement.json`. The tests use invented commitments and temporary in-memory records only. Public replay checks attestations and arithmetic. The data holder must independently verify the input graph, compilation, queries and complete result streams. No graph, answers or request text are redistributed here.

## What a match establishes

The first modified-processor attempt stopped before all four requests. The class inventory listed seven products. Compilation also emitted `Smoke194.class`. The new inventory includes that eighth class. This correction leaves the query and processing code unchanged.

Each later method uses freshly started JVMs, the same augmented indexes with full mapped-graph fallback, Jena ARQ 4.3.2 and a 1,800 s query budget. In order, the controls are `c2rpqs/234` (outside the panel), `multiple_bgps/677` and `c2rpqs/117`. The first two run before the third. All three must match before issuing the target. Each successful request must have indexed activity. The private verification checks the complete typed multiset with two decoders against the historical commitment, including multiplicities. The public check also requires the controls' repeated binding statistics to agree. A failed preflight or final integrity check prevents method credit. Each method keeps its own outcome, including unissued requests. A target mismatch remains visible even if another method succeeds.

* **raw-memo** supplies identical request bytes to a modified ARQ processor. A match supports this processor and spelling. Only a successful target with positive `skipped_grounded_calls` demonstrates reuse.
* **equivalent**, when included, uses the stock processor on a different target request. The original alternatives of lengths one to four contribute the sum of the fixed-length witness counts. The rewrite expresses them as four bag-union branches whose intermediate variables are independent. Projection without deduplication preserves the sum. Joining the type edges with a single set of star-reachable classes contributes once per matching class. Multiplication by the two free outgoing patterns preserves every projected tuple's multiplicity. This argument depends on which witnesses are hidden in this specific query.

## Grounded path check

The modified executor intercepts two designated forward single-link stars. Other paths, unbound or non-IRI endpoints, different graph instances and keys longer than 192 UTF-16 code units use the standard stage. A grounded star contributes the current binding zero or one times on a fixed immutable graph, even with cycles or multiple walks. The memo holds only this bit and its exact key. Replaying the current binding preserves duplicate inputs and unrelated columns.

A miss exhausts and closes the standard stage, rejecting multiple outputs or a changed binding object. A direct-mapped table has 65,536 slots. Exact endpoint and predicate equality prevent collisions from creating false hits. The first hit of each polarity is rechecked using the same standard stage. A mandatory synthetic check compares both processors against an expected bag with cycles, reflexive reachability, repeated rows and colliding keys.

Replay checks that grounded requests sum to hits plus misses, misses sum to occupancy plus replacements, and hits sum to rechecks plus both kinds of reuse. Only the last two reuse counts represent avoided grounded calls. These counters provide no edge-visit, speed, memory or general correctness guarantee.
