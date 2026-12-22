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

## Generated measurements

Each of two runs started 90 fresh processes on one generated graph
of 1,156 triples. The [retained receipt](../../../bench/results/wd-chain/calibration.json)
was byte-identical across runs, with SHA-256
`259c70c0c0c0341b6f449a724e421f1e9c11726a1438c69dfe4ffe2e4a0acc27`.
Each of 18 cases has an explicit bag oracle, the original executor,
two forced directions, the race and the race with a packed root
source. All 90 typed scalar answers matched each time. Every opt-in
attempt activated its intended route. The original 18 stayed off.
The [checks](test_chain_calibration.py) verify ordering, worker,
generated graph, ledger, complete process shutdown, observed
strategies, probe identities and the possible prices above.

The following totals include common setup. Subtract the shared
column for comparison with the correction-only predictions. All ten
forced price pairs and race prices agreed with the pre-run relation
calculation. The late case paid the higher of the two feasible prices.

| Case | Shared | Forward | Reverse | Race | Lower forced price |
|---|---:|---:|---:|---:|---:|
| blank | 7 | 9 | 12 | 11 | 9 |
| bound_only | 7 | 11 | 14 | 15 | 11 |
| empty | 0 | 0 | 0 | 0 | 0 |
| global_only | 7 | 7 | 7 | 7 | 7 |
| heavy | 131 | 259 | 390 | 387 | 259 |
| late | 7 | 13 | 12 | 16 | 12 |
| lexical | 7 | 11 | 16 | 15 | 11 |
| many_owners | 5 | 9 | 517 | 13 | 9 |
| missing_link | 5 | 5 | 5 | 5 | 5 |
| missing_tail | 6 | 6 | 6 | 6 | 6 |
| ordinary | 7 | 11 | 14 | 15 | 11 |
| private | 9 | 13 | 17 | 17 | 13 |
| rare | 5 | 517 | 10 | 10 | 10 |
| repeated | 9 | 13 | 17 | 17 | 13 |
| reused | 7 | 11 | 12 | 15 | 11 |
| reversed | 7 | 11 | 14 | 15 | 11 |
| tie | 5 | 9 | 9 | 9 | 9 |
| two_light | 5 | 517 | 9 | 9 | 9 |
| All 18 | 236 | 1,432 | 1,081 | 582 | 416 |

The race used fewer probes than forward in **two** cases, more in
**eleven**, with five ties. Against reverse it won four, lost five
and tied nine. It matched the cheaper forced price in seven cases
and exceeded it in eleven. The common-setup bound gives
`2 × 416 − 236 = 596` probes. The observed total was 582.

Three cases explain the aggregate. Removing `rare`, `two_light`
and `many_owners` after inspection gives 389 forward, 545 reverse
and **550** race probes on the other 15. Separately, the shared
heavy owner accounts for 128 of the 166 probes paid above the
per-case minimum. Even after removing that case, the race used
195 probes against 157 for the per-case minimum. These omissions
describe concentration only. All 18 cases remain in the results.

The packed variant kept the same forward and reverse corrections
in every case. Sixteen admitted requests delivered 90 root IDs.
The ordinary race had paid one seek per key and one final miss per
request. Substituting the packed iterator removed 106 counted seeks.
This leaves 476 scalar probes **plus** the packed operations. These
numbers cannot establish time or bytes saved in the decoder.

The four enabled modes each reserved 32 or 64 bytes at their peak
for root descriptors. The ordinary query ledger ranged from zero
on `empty` to 132,608 bytes on `heavy`. The ordinary peak was smaller
on `empty`. Query reservations exclude fixed stack state, storage
pools and result serialization. They cannot be read as process
resident memory. This generated comparison has no latency claim.

### Reproduction

Use the [pinned worker](chain.md#pinned-execution-source) and loader
`6970eab1b94a4c56be38da709698a2d6f0930c3f`, a fresh private folder
for each process series and a separate output path for each. Archive
both outcomes even on failure. The supplied receipt fixes the binary
and generated store hashes. A new build or platform may change those
hashes. Compare the ordered attempt records and work separately from
the binary provenance.

```sh
SHA=95abebae96eaef164df374dae41237e50dbc41fe
for sample in one two
do
    python3 -B -m docs.vldb.wildcard.chain_fixture "$OUT/$sample.json" \
        --worker "$WORKER" --loader "$LOADER" --revision "$SHA" --private "$OUT/$sample"
done
cmp "$OUT/one.json" "$OUT/two.json"
python3 -B -m unittest docs.vldb.wildcard.test_chain_calibration
```
