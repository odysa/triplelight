# How root order affects the OPTIONAL probe race

The [chain trial](chain.md) compares two ways to process repeated
children. Ten [generated controls](chain_fixture.py) give a chance
to predict their correction work exactly before running a native
worker. Each has a single mandatory predicate and object, a first
edge from the root and a continuation from its child. The graph
fits far below the largest representable term ID.

## Before and after

```mermaid
flowchart LR
  subgraph Before
    F[Observed forward probes] --> C[Check combined bound]
    R[Observed reverse probes] --> C
    W[Observed race probes] --> C
  end
  subgraph After
    G[Generated relations] --> D[All parent degrees and repeated children]
    D --> A[Predict both forced prices]
    A --> B[Possible race prices under every root order]
    B --> V[Validate native counters separately]
  end
```

## Prices

Write `A` for the number of first edges at live roots, `Y` for
the number of distinct continuation owners, `H` for the number
with degree above one and `P` for all incoming first edges to
those heavy owners. Count parents even if they later fail the
mandatory guard. The common baseline is excluded throughout.
If `A = 0` or the continuation predicate has at most one triple,
neither correction issues any probes. Otherwise the prices are

```text
F = 2A
R = 2Y + H + 2P.
```

Each active edge costs one seek and one degree query going
forward. Each owner costs one seek and one degree query going
backward. Every heavy owner adds a terminal miss, and each parent
adds a successful seek and one mandatory test. The known total
removes the terminal miss of the owner scan. The formula assumes
there is no terminal maximum ID and every parent needs just one
guard lookup. The [checker](chain_predict.py) counts these relations
from the generated input independently of the native traces.

## Exact set of possible race prices

The forward work is partitioned into indivisible root blocks of
prices `b_i = 2d_i` for positive first degrees. Before paying for
a block, the race gives the reverse stream that many additional
probes. If `R > F`, every order pays exactly `2F`. When both
prices vanish there is no correction. Otherwise the complete
set of attainable prices as the order varies is

```text
{ R + s | choose closing block j,
          s is a subset sum of all blocks except j,
          s < R ≤ s + b_j }.
```

The forward blocks before the closing block form just such a subset.
Conversely, put any feasible subset first, then the closing block.
Positive block prices keep the reverse scan unfinished until that
last grant. Ties finish in reverse before paying for the closing
forward block.

This criterion applies to unrestricted permutations, with the
membership and price of each block fixed. A dictionary can restrict
the orders that actually occur. It also assumes no probe discounts
from previously visited keys. It models logical operations only.

For each distinct closing size the checker sets bit zero, then shifts
and unions by each other block price to recover all subset sums.
Its bit vector has at most `F+1` bits. The procedure is
pseudopolynomial and used only on small generated controls.
The tests independently enumerate all permutations of at most five
blocks of price 2, 4 or 6 and every positive reverse price through
`F+1`.

## Frozen predictions

The [ten predictions](../../../bench/results/wd-chain/probes.json)
use the generated relations only. The fixture's remaining eight
cases exercise other syntax and are excluded from this narrower
cost formula. All 18 keep the original native correctness checks.

| Input | Forward | Reverse | Possible race |
|---|---:|---:|---:|
| Shared heavy owner | 128 | 259 | 256 |
| Late correction | 6 | 5 | 7 or 9 |
| Rare repeated child | 512 | 5 | 5 |
| Many singleton owners | 4 | 512 | 8 |
| Two light owners | 512 | 4 | 4 |
| Tied | 4 | 4 | 4 |
| Missing first edges, empty mandatory input or empty tail, four controls | 0 | 0 | 0 |

```sh
python3 -B -m unittest docs.vldb.wildcard.test_chain_predict
python3 -B -m docs.vldb.wildcard.chain_predict "$OUT/probes.json"
cmp "$OUT/probes.json" bench/results/wd-chain/probes.json
```
