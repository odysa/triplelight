# Narrow direct state and simultaneous capacity

This registration uses the [Small implementation](https://github.com/odysa/triplelight/tree/ddefb5d39539837e1625949ccd6fc0e40bd3f8fb/bench/vldb/unified)
and the independent [peak forecast](https://github.com/odysa/triplelight/blob/4541120293140c1b32196486147079824b49605f/docs/vldb/role-small.md).
Use the [Finger experiment](role-ordered-probes.md) as the paired control.

```mermaid
flowchart LR
    subgraph Before
      L[Two ranked 128-bit masks] --> H[48-byte direct state]
      H --> P[Peak selection bytes]
      T[Tables] --> Q[Separate maximum]
    end
    subgraph After
      A[Larger positive owner factor] --> B{Width}
      B -->|up to 16| C[Two 16-bit masks]
      B -->|17 through 128| D[Two 128-bit masks]
      B -->|over 128| E[Retained map]
      C --> M[Register literal cuts]
      D --> M
      E --> M
      M --> U[Acquire, change or retire a cursor]
      U --> V[Charge selection, headers and tables together]
    end
```

A shared class with two selected literals still takes one rank.
The missing class takes one rank but never registers. Choose one width
for both directions before the first cursor opens. Widen exactly to
128 bits for each probe. The returned rank always fits its factor,
and a union of previous legal subsets remains legal. The full
literal cut advances even on discarded alias arrivals. No reset,
search, payment, refusal or event-order change is intended.

For occupied payload, charge live selection entries, open direct
headers and occupied table entries. For usable capacity include the
selection setup peak with old and new buffers both charged on growth.
Thereafter take the maximum sum at a common cut. Every cursor
acquisition, change in metered table payload and retirement updates
both prices. The empty search has setup costs only. Exclude common
factors, queues, other cursor fields, hash control bytes and internal
resizes, allocator overhead and instrumentation. No RSS or elapsed
ranking follows.

## Locked comparison

Replay the same 46 packet and image pairs by row count then name,
star before plus. Use `--guard small`, with every other option and
job in the Finger registration unchanged. Keep all 2,208 assignments,
including refusals, with 420 seconds per invocation. Check weighted
answers independently and compare paired decisions, work, table
charges, lookup, setup and folding. Any discrepancy or failed arm
remains in the denominator. Check both peak measures against the
prediction at each slot, including the wide fallback. Widths 17
through 127 use the original masks. They are absent from the measured
cohort. Boundary tests supplement the cohort with promotions at
16, 17, 128 and 129 classes.

| Component | SHA-256 |
|---|---|
| Worker | `1e98e807fb611d5e9bbaaa01d2ab5853742364cdbdca4bd25ac8416120e3fb52` |
| Role driver | `558122c5499514c72f9a490a8cc33d6fcb58a0423ce535efd8d119ec18d1bf4b` |
| Schedule | `ee494a79a2d5f4ed5f07cd52bc46b90cc47cd5b81eb2a23425e9a35f4b605346` |
