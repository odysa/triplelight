# Charging shared adjacency reads and private traversal work

A traversal may reach the same adjacency cell as several searches from
different roots. Reusing the read saves one type of work. Queueing the
value and checking it against the other frontier still cost time for
each search. How should a join pay for both?

## Implementation

The [demand-order scheduler](crj-demand-order.md) picks a sink of the
current dependency graph. A role is a direction and a root. Several
demands may use one role. The [round](../crates/triplelight-exec/src/path/crj/search/sink/prices.rs)
snapshots the next cell and residual cost for each distinct role
before any search moves. Prices live with the query. A direction is
part of the cell key. A table growing beyond the budget causes the
existing refusal path to run, with the input still intact.

```mermaid
flowchart LR
  subgraph Before
    D[Sink] --> R[All distinct roles] --> N[Deliver one event per role]
  end
  subgraph After
    S[Sink] --> Q[Snapshot offers]
    Q --> P[Group by oriented cell]
    P --> G[Credit each cell once]
    G --> E[Credit private events]
    E --> V[Advance fully paid events]
    E --> H[Carry residual cell balances]
    H --> Q
  end
```

For a price pair $(\alpha,\beta)$ the objective is $\alpha U+\beta E$.
Here $U$ counts distinct logical cells and $E$ counts cursor events
including list endings. The implementation supports private price zero
or one. Integrality means that a partially funded private event cannot
survive a round. The [proof and checker](crj-posting-oracle.md#mixed-prices-with-arbitrary-order)
include an additional private price of three.

Let $d$ be the maximum distinct roles in one funded component. Any
chronological solution must buy one of its offers. Each offer receives
the same increase, summing the shared and private parts. Thus summing
the minimum increases bounds the offline price from below. The online
price is at most $d$ times this lower bound. This statement uses the
same proof rules online and offline. It does not bound wall time, page
faults or an engine with different indexes.

## A price sweep over ten WDBench requests

Set `TL_CRJ=bid4-4` in a fresh worker for width four and prices
$(4,1)$. Replace the first four with one for the narrow window. Each
suffix below uses the same workload. Lower values in the last column
indicate less work under the **same** illustrative price throughout.

| Width four suffix | Distinct cells | Events | Repriced at $4U+E$ |
|---|---:|---:|---:|
| `events` | 170,001 | 541,232 | 1,221,236 |
| `items` | 70,598 | 527,558 | 809,950 |
| `1` | 133,818 | 506,908 | 1,042,180 |
| `4` | 104,898 | 490,869 | 910,461 |
| `16` | 83,778 | 500,041 | 835,153 |

The minimum number of events and the minimum repriced cost select
different policies. **Optimizing online at the target price loses to
pricing cells alone** in this sample. In particular, the grouped
discount for `bid4-4` was just 48 units, split across 75 rounds with
posting overlap. The algorithm committed 914,288 units, of which 3,827
went unused. In the cells-only arm, 452,275 rounds had zero price and
still required scheduler work. A controller based on wall time would
also need to value those rounds.

The [five-price intersection](crj-posting-oracle.md#cross-price-certificates)
and an exact directional oracle put the **sum of per-query mixed optima**
at price $(4,1)$ between 480,606 and 809,030. The upper end includes
choosing a different feasible witness for each request. The exact
mixed optimum is unknown at this scale. Small graphs permit evaluating
all 73,728 priced orders in the [finite experiment](../bench/results/crj-posting-oracle/sink/price-checks.json).

The [worker ledger](../bench/results/crj-posting-oracle/sink/bids.jsonl)
covers 130 runs including controls. All typed answers match and each
of the 100 priced runs reproduced all 16 independently predicted counters.
The [reproduction commands](crj-posting-oracle.md#worker-check-for-mixed-component-prices)
identify the measured source and private inputs. These are diagnostic
measurements on a selected batch. No default changes.
