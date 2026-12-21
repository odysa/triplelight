# Minimum-root controls on weighted reachability products

Use `TL_CRJ_FACTOR=cells` with `TL_CRJ_SWEEP=row`, `column` or `auto`.
The opt-in `TL_CRJ=cover` and `cover-reverse` controls compare one-sided
retained traversals on a complete weighted product. Their objective is
the number of distinct roots opened. That objective ignores the work
inside each traversal. The prefix oracle uses the actual traversal
tapes to price discoveries and exhaustion.

## Before and after

```mermaid
flowchart LR
  subgraph Before
    A[Weighted endpoints] --> B[Orient product]
    B --> C[Staged policies decline]
    C --> D[Ordinary fallback]
    E[Sparse bag] --> F[Distinct edges]
    F --> G[Matching and alternating labels]
  end
  subgraph After
    H[Weighted endpoints] --> I[Orient product]
    I --> J[Choose smaller distinct shore]
    J --> K[Reserve and validate axes]
    K --> L[One decision per cell]
    L --> M[Sum positive masses]
    N[Sparse bag] --> O[Existing sparse matcher]
    L --> P[Retained one-sided cursor]
    O --> P
  end
```

After physical orientation, let `n` and `m` count distinct endpoint IDs
in each role. A matching with `min(n,m)` disjoint edges exists, so
any root cover uses at least this many vertices. The smaller shore
covers every edge and attains this bound. On ties `cover` opens the
oriented source roles and `cover-reverse` opens the oriented target
roles. The same RDF ID in both roles is two vertices. Multiplicities
do not affect this choice. This is the elementary complete-bipartite
special case of the matching lower bound.

The producer verifies strictly increasing IDs, positive masses and exact
axis totals before any cursor advances. For each distinct cell in the
oriented source-major sweep, test only the assigned direction. A retained
discovery settles a positive cell, and exhaustion without that discovery
settles a negative cell. A return to the root requires a positive-length
path even on overlapping axes. An inverse path and a column-first
orientation each exchange the physical permutations. A column-first
sweep also exchanges the two axes with their weights. A positive result
contributes the product of those weights once. The sum is bounded by
the checked witness bag size. The scan visits `n × m` cells but needs
no incidence graph, matching search or table of cell verdicts. Frontier
memory can still grow with reachable vertices. A refused reservation or
failed cell discards the speculation. Star paths retain ordinary
identity handling outside this control.

## Receipts and checks

A completed or attempted directed cover has `rectangle_cover` set to
`forward` or `reverse` in the CRJ dispatch record. This field is absent
from ordinary sparse cover records. `matched_pairs` records the known
matching size, `matching_passes` and `matching_probes` are zero, and
`opened_forward` and `opened_reverse` count actual cursor roots.
Distinct oriented endpoint counts are separate from `rows`, the full
witness multiplicity. On a policy refusal before loading, the planned
direction remains visible with zero opened roots and no factor subtotal.

The weighted integration test checks both decoded and raw-ID answers,
the planner receipt, tie handling, each strict inequality, inverse paths,
and refusals. The overlapping fixture has source masses `(2,1)` and
target masses `(1,2)`. Positive closure returns 7 witnesses, its inverse
returns 0, and the two star paths add 2 witnesses each. The unit tests
compare every three-vertex directed graph against transitive closure
and exercise a 128-by-128 product with only 32 KiB beyond the axis
reservation. No latency or universal work improvement follows.

```sh
cargo test --locked --features server,async --test query paths::weighted::
cargo test --locked -p triplelight-exec --lib path::crj::
```
