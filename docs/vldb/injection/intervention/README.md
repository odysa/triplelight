# A trace intervention for cached component counts

[Previous study](../hydration/README.md) ·
[Recorded schedule](../../../../bench/results/wd-product-probes/intervention/README.md) ·
[Baseline interpreter](../../../../bench/vldb/crj/reference/volume/VolumeCount.java)

**Question.** How much numerical graph work can we omit without invalidating
later memoized answers? An omitted component can be a cache hit, a cache
writer, or the reason why another entry was displaced. A component's scalar
answer alone is insufficient to justify charging its cold enumeration cost.

We test an intervention on the independent HDT reference used to audit
WDBench counts. An exact count need not identify a single projected RDF
term. All original typed statuses, row caps, worker failures and HDT
timeouts remain in their original ledgers. These experiments leave the
TripleLight query engine and its defaults unchanged.

### Before

```mermaid
flowchart LR
  Q[Historical commands] --> D[Ordinary component count]
  D --> C{Result cache}
  C -->|hit| N[Exact scalar]
  C -->|miss| W[Enumerate HDT]
  W --> U[Install entry]
  U --> N
  N --> Q
```

### After

```mermaid
flowchart LR
  A[Fresh baseline] --> B[Exit checks and post-command images]
  P[Earlier verified counts] --> F[Predict before each response]
  A -->|previous successful counts| F
  F --> G[Eligible flat seeds]
  B --> G
  G --> R[Fresh intervention JVM]
  R --> C[Same key registration and root lookup]
  C --> H[Emit hit or install proved miss]
  C --> E[Enumerate all other work]
  H --> S[Byte-level cache and semantic metadata digest]
  E --> S
  B --> T[Check each decision and interval]
  S --> T
```

### What is decided when

1. Authenticate the entire prior capture and its direct-count dependencies.
   Preserve its command tape exactly, including 77 previously scheduled
   retries. Reissue them even if the new primary now succeeds. An unlisted
   new failure never earns a retry.
2. In a fresh JVM, record a complete count, deterministic refusal, deadline
   stop or phase-window skip for each scheduled attempt. Record every
   abandoned prefix's counters and resulting cache image.
3. Build the hint tape once in baseline order. Before revealing each
   baseline result to the algebraic ledger, propose flat seed values from
   the 2,003 earlier counts and successfully observed prior requests only.
   The [quotient](../factor_span.py) calculation uses exact rational
   arithmetic. No clock, row cost, partial result or future size enters
   this prediction. Identical repeated successes must agree.
4. **Retrospective selection.** Use the proposed hints only on complete,
   strictly positive baseline attempts with matched Java and Python plans.
   Hold back every control, empty answer and refusal. On all other requests
   use the unchanged ordinary loop. The success gate intentionally observes
   the current baseline outcome, making this a controlled intervention.
   Frozen hints and predicted work intervals are hashed before replay.
5. In another fresh JVM on the identical graph, compare every issued
   command with the original. Repeat an observed timeout at its exact
   ordinal of `VolumeMeter.check()` and an observed window skip at entry.
   Label these `recorded_timeout` and `recorded_window`. They remain
   incomplete. A real replay deadline, different image, broken bound,
   changed control, count disagreement or mismatched deterministic exit
   invalidates the comparison. Keep the failed prefix and associated logs.

### Why this identifies a cache-preserving effect

Fix a graph, decoder, dictionary mapping, input order, cache capacity,
positive flat hint facts and baseline stops. Assume deterministic edge
order, completed setup and no resource failure outside the recorded model.
After each attempt let `S` consist of both arrays of the direct-mapped
result cache, the complete mapping from structural edge signatures to
integers, the endpoint codes and absent counter, and the path compilation
map. The traversal queue has no live entries and all visited bits are
clear between attempts.

**Conditional invariance.** Reissuing the baseline with the policy above
gives the same exits, numerical results, cache probes, hits, writes and
`S` after every command, interpreting the prescribed stops as the
corresponding interrupted exits.

* Start with empty maps and zero arrays. An ordinary command from equal
  states has the same order of counters, explicit checks, edge visits
  and cache events. A timeout matches at the same check, even if the
  last result was installed just beforehand. A phase skip touches no
  state. Traversal cleanup occurs even when an exception unwinds the queue.
* A replaced seed uses the same metadata registration, including predicate
  and endpoint lookups, and creates no descendant cache requests by the
  flatness check. For an anchored root, perform the same direct-map
  lookup. On a hit, compare its stored scalar with the predicted one.
  On a miss, fill the same slot with the same key and exact value. For a
  root with no memoized call there is no result-cache transition.
  No persistent semantic data comes from visiting the omitted edges.
* A successful positive product in the admitted one-branch grammar
  visits every seed. The same multipliers in the same order keep the
  same nonzero values and arithmetic checks. Removing graph work only
  decreases or preserves the affected resource counters. Unreplaced
  seeds therefore start with the same semantic state. Induct first
  over these seeds, then over the whole command sequence.

The comparison enforces the claim at each boundary. A fresh SHA-256
digest covers integer and length-framed UTF-8 records in big-endian order,
including every element of each cache array. Route keys use explicit pair
types, predicate-variable markers and link directions. The snapshot orders
signatures by assigned ID, codes by label, and rules by their encoded keys.
It checks the live queue size and complete visited bitmaps separately.
The zero-array digest is independently generated in Python. This is an
empirical consistency check, with the usual finite-digest caveat. It
excludes allocator layout, stale queue slots, retained page capacity,
JIT and OS page state. The current root and loop flags are overwritten on
entry to a traversal. None of those omitted fields supplies a result to a
later attempt. Resource use and wall times may differ.

### Estimand and limits

For each baseline attempt let `D = 1 + searches + visits`. Keep the unit
intercept on both arms. The attempted-work delta is the difference in
searches plus visits, counting every failure in both denominators.
Elementary operations have no fitted wall-clock exchange rate. The
[earlier conservation constraints](../hydration/conservation.py) predict
a closed interval for each eligible success. The reported observed delta
must fall inside every interval. The checker separately requires identical
cache counters and no growth in checks, traversals, discoveries or peak
queue size. A sum of work savings says nothing by itself about throughput.

The 58-pair follow-up omits the check-position intervention. Its fixed
answers and hints were selected on a previous epoch, so their assignment
does not depend on whether the fresh pair succeeds. Run two clean JVMs
on this smaller roster in historical order. Charge each independent
deadline and keep each request in the table. Cold result caches coexist
with a potentially warm HDT, including pages touched by compulsory input
hashing. Fixed arm order, the shared machine and extra full-cache scans
preclude a controlled speed comparison.
