# DISTINCT controls on generated triples

This synthetic microbenchmark isolates solution cardinality, projection and duplicate handling. It makes no claim to model the distribution of a public suite. It requires Python 3, the TripleLight CLI and the `embedded_bench` example. The release directories can be built from independent worktrees with the same toolchain and flags.

```sh
cargo build --locked --release --features server --bin triplelight --example embedded_bench
RAYON_NUM_THREADS=1 python3 bench/vldb/distinct_tuples.py /tmp/tuple-run \
  --release target/release --baseline /path/to/base/target/release \
  --items 120000 --runs 5
```

Use a new output directory. The script writes `data.nt`, a directory of SELECT requests, `oracle.json`, one immutable four-order store built with the baseline when supplied, and `modes.json`. Omit `--baseline` for one candidate process per mode. Use `--generate-only` to prepare just the graph, requests and oracle. Select a subset via `--modes ids owned`.

Each subject has one category among 64 IRIs, another among eight IRIs and one of 17 typed integers. The first 4,096 subjects also receive one sample edge. Group pairs repeat every 512 subjects and projected triples every 8,704 subjects. The oracle uses those generated domains and multiplicities to compute SPARQL results independently of the engine. It checks unordered typed bags including variable names, unbound positions and duplicate rows. The two sliced grouping cases have constant projected values across all groups, so slicing is independent of encounter order. Unit tests cover the period boundaries and mismatched bags.

| Requests | Purpose |
|---|---|
| `index`, `filter`, `scalar` | Whole graph counts, a filter which retains every row, and a single argument control |
| `overlap`, `one-key`, `projected` | COUNT(DISTINCT *) over overlapping unions and lossy subqueries |
| `groups`, `singleton`, `repeated` | Grouped counts with many solutions per group, one per group and two identical inputs per group |
| `overlap-size`, `low-size`, `values-size` | Counts of full DISTINCT subquery outputs with many keys, few keys with missing bindings, and a Cartesian product |
| `flat`, `materialized`, `sparse` | Reordered three-column projections over joins, unions and a missing variable |
| `complete` | All pattern variables retained and an extra unbound variable |

`--group-controls` adds three queries and leaves the default controls intact. `groups-sparse` groups by two variables separated by another binding in the input and checks integer sums. `groups-values` also tracks distinct values through both a variable and a string expression. `singleton-sparse` retains the subject in a nonadjacent key and produces one group per item.

`--full-projections` adds `complete-all` and `partial-all`, each returning one row per item. This exercises large output transport and increases client memory during canonicalization. The default controls bound exported result sizes even as the input grows.

The [mode runner](modes.py) records two warmups and the requested number of timed samples per process in HTTP, owned and ID modes. With a baseline it runs A, B, B, A for each mode. HTTP includes loopback transport and serialization. Embedded measurements consume every returned row and exclude answer validation, serialization and result destruction. The report records binary, query and manifest digests. Linux HTTP peak RSS is a cumulative process high-water mark. Retain the oracle, mode report, build flags and hardware details together. Compare each mode and control separately.
