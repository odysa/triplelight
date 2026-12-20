# Applying fixed-endpoint path tests during joins

This synthetic experiment complements [the traversal controls](path_membership.md).
An earlier basic graph pattern binds the input of a closure with a fixed
endpoint. Each candidate either survives once or is rejected. An engine can
apply that decision while producing the binding. If the producer is independent
of prior rows, it can compute the surviving group once and repeat it in the
ordinary nested-loop order.

The sparse one-edge path semijoin retains first priority. The new producer
scan can use an index cursor for bound endpoints or test a predicate interval
in scan order. A fixed plan permits early filtering. A greedy plan waits
until at most one remaining pattern could follow, since a changed first row
could otherwise change its order. Other access paths can apply the same test
to flat rows before materializing individual solutions.

## Reproduce

Use equally built baseline and candidate release directories `A` and `B`.
Each needs `triplelight` and `examples/embedded_bench`. Set `D` to a new directory.
The default input uses 96 items, eight candidates per item and 3,193 triples.
These fixtures use complete `SELECT *` answers and are separate from WDBench.

```sh
cargo build --locked --release --features server --bin triplelight --example embedded_bench
export RAYON_NUM_THREADS=1
python3 bench/vldb/path_producers.py prepare "$D" --binary "$A/triplelight"
python3 bench/vldb/modes.py "$D/queries" "$D/store" "$D/pair.json" \
  --baseline "$A" --release "$B" --runs 5
python3 bench/vldb/path_membership.py verify "$D" "$D/pair.json"
python3 bench/vldb/mode_summary.py "$D/queries" "$D/pair.json"
python3 bench/vldb/path_producers.py pressure "$D" "$D/pressure.json" \
  --baseline "$A/triplelight" --binary "$B/triplelight" --memory-mib 1 --require-coverage
```

The paired summary requires Linux. Keep timing separate from `pressure`,
which starts new servers with trace logging and checks the input hashes.
Each successful result must match a Python oracle built from the edge set,
reverse reachability and ordinary bag joins. The pressure command allows
baseline memory refusals and requires all 16 candidate answers. Each server
must refuse the deliberately broad extra query with a memory-specific 503
and answer a recovery query on the same process. The report retains
binary hashes, observed plans and statuses. With the default sizes,
`--require-coverage` checks the sparse probe, bounded closure scan, fused
membership and late selection. Omit that flag for scale changes that alter
the optimizer choices.

Use `--items` and `--width` on `prepare` to change the number of bindings and
fan-out. Two candidates of every sixteenth item reach the sparse target.
The broad predicate gives each candidate a direct witness. The unfiltered
product has `items × items × width` rows and the selected product has
`items × ceil(items / 16) × 2` rows. Choose a budget large enough for the
selected results and smaller than the unfiltered three-column flat product.
These are query working-memory limits. Process RSS includes the server and
its separate disk block cache.

| Controls | Default rows per query | What they check |
|---|---:|---|
| edge_probe, edge, edge_all | 1, 12, 768 | Sparse semijoin priority and fallback on broad reachability |
| pair, inverse, hidden | 12 | Connected prefixes, both directions and projected duplicates |
| pair_all | 768 | Cost when the selection removes nothing |
| three, after | 12 | Three-pattern producer and a subsequent joined edge |
| product, product_inverse, product_hidden | 1,152 | Independent prefixes, reversed orientation and hidden keys |
| product_miss | 0 | Rejecting every candidate |
| constant, repeat, prior | 1,152 | Constant endpoint, repeated variable and early binding |

Run the offline controls with `python3 -m unittest bench.vldb.test_path_membership
bench.vldb.test_path_producers`.

## Isolate sparse edge lookup before a product

Use this synthetic suite with a baseline that already filters the producer
while scanning it. Older engines can materialize over a billion combinations
on the empty case before testing the path. Set `W` to a fresh directory and
use the two release directories above. Keep the default sizes for coverage.

```sh
python3 bench/vldb/path_products.py prepare "$W" --binary "$A/triplelight"
python3 bench/vldb/modes.py "$W/queries" "$W/store" "$W/pair.json" \
  --baseline "$A" --release "$B" --runs 5
python3 bench/vldb/path_membership.py verify "$W" "$W/pair.json"
python3 bench/vldb/path_products.py pressure "$W" "$W/pressure.json" \
  --baseline "$A/triplelight" --binary "$B/triplelight" --memory-mib 1 --require-coverage
python3 -m unittest bench.vldb.test_path_products
```

The defaults use 8,192 items and 32 colors. The Python oracle follows incoming
edges to find every valid key, then joins the resulting edges with independent
color, mode and member domains. Several paths lead to the same key. Only
different input edges can add witnesses. The control with a hidden key thus
returns the same item three times per color. The query with no hits can
avoid reading any of its 4,096 independent pool members.

| Controls | Default rows per query | What they check |
|---|---:|---|
| object, subject | 160, 128 | Both index directions and identity versus positive reachability |
| hidden, three | 160, 480 | Duplicate projected solutions and a third factor |
| miss | 0 | Empty selection before multiplying the other domains |
| broad, skew | 512, 512 | Fall back for a large closure or a high-degree accepted key |

The coverage check requires the sparse plan on the first five and the
ordinary evaluator on the last two. The pressure guard yields 262,208
three-column rows, so the default 1 MiB limit must reject it. As above,
both servers must answer the recovery query after that refusal. Vary
`--items` to scale the scanned edge domain or `--colors` to scale the
answer. Omit `--require-coverage` when changing these parameters.
