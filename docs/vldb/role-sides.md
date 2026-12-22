# The endpoint map determines the physical order

An entire search is scoped to one predicate and a fixed traversal
schedule. Its forward and reverse dictionaries never exchange
cursors. Make orientation part of the dictionary's element type,
so a suspended cursor cannot resume under the opposite orientation.
The [source](https://github.com/odysa/triplelight/commit/695cc7f39f6cc77c58f9f61bd36651e020e91e82)
is an isolated relation worker.

```mermaid
flowchart LR
  subgraph Before
    A[Forward map] --> B[Cursor with order]
    C[Reverse map] --> D[Cursor with order]
  end
  subgraph After
    E[Forward map] --> F[Cursor parameterized by forward]
    G[Reverse map] --> H[Cursor parameterized by reverse]
    F --> I[Resume in SPO]
    H --> J[Resume in OPS]
  end
```

The paired step still pays each side. Only the initial lookup,
row open, row advance and direction-specific counters used the
order. Retirement removes the same key on the same schedule.
The map type fixes all of these choices at compile time.
A physical **order** here specifies an interface. A compressed reader
can synthesize that order on demand.

## Registered comparison with the preceding worker

Retain the [borrowed row](role-borrowed-trial.md) and run the same 96
width controls with `--borrowed`. Rebuild every image, compare all
weighted answers, per-direction work and all non-clock result fields,
including the register and discovery charges. Keep every failed
comparison. A 24-byte cursor reduction is expected for every
representation on the pinned 64-bit target. Report enclosing
cursor, pair and executable sizes separately. This is a type-layout
experiment. It makes no speed, allocation, or resident memory claim.
The explicit cost of specialization includes any increase in code size.

| Item | SHA-256 |
|---|---|
| Control worker | `fa7e4480b0c53d6ea34923d3b2dfcae368579858e20930c018a2bdd75d3b6c57` |
| Specialized worker | `aac5bdf1cc892cd2f0e3e6943740937ebb3de88d7d94413d7398dbda1775dce3` |
| Common role driver | `b17d3ebd418f57799bfd01179586b1f4a9da2e4412c8dd4faa698e5b33651bef` |
