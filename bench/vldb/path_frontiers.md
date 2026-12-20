# Union membership and single-anchor property paths

Two synthetic suites isolate related uses of directed predicate alternatives.
They contain no WDBench data or query text.

* **Union** tests whether BGP candidates can reach a fixed target through
  alternating predicates. Most candidates feed a dead cycle with many exits.
  A second branch reaches the target through a shared suffix. The independent
  oracle merges edge sets, traverses backward from the target, then joins the
  matching edges with the input relation. The hidden middle term still
  contributes two solutions per qualifying pair. An alternative outside a
  closure preserves both routes, while duplicate arms inside the closure do
  not duplicate a pair.
* **Frontier** emits the full answer from one fixed endpoint. An independent
  stack search checks the set of reachable IDs in the requested orientations.
  Cases cover empty adjacency ranges with a late escape, overlapping arms,
  forward and inverse links, a dense component with one exit, a chain and
  a ring, a seeded irregular graph, and an identity outside the graph. One
  control repeats a closure in an outer union. Rust tests also compare
  traversal order against the general evaluator.

## Reproduce

Set `A` and `B` to matched release directories containing `triplelight`
and `examples/embedded_bench`. Use a new directory in `D` for both suites.
For isolated changes, run the loop once per matched pair with just the
corresponding suite.

```sh
cargo build --locked --release --features server --bin triplelight --example embedded_bench
export RAYON_NUM_THREADS=1
for kind in union frontier; do
  work="$D/$kind"
  python3 bench/vldb/path_frontiers.py prepare "$work" --kind "$kind" --binary "$A/triplelight"
  python3 bench/vldb/modes.py "$work/queries" "$work/store" "$work/pair.json" \
    --baseline "$A" --release "$B" --runs 5
  python3 bench/vldb/path_membership.py verify "$work" "$work/pair.json"
  python3 bench/vldb/mode_summary.py "$work/queries" "$work/pair.json"
  python3 bench/vldb/path_frontiers.py pressure "$work" "$work/pressure.json" \
    --baseline "$A/triplelight" --binary "$B/triplelight" --memory-mib 1 --require-coverage
done
python3 -m unittest bench.vldb.test_path_frontiers bench.vldb.test_path_producers
```

The summary requires Linux. The traced pressure run checks every successful
typed bag. Baseline budget refusals are recorded. The candidate must answer
every timed case. Both servers must reject a separate unfiltered query with
a memory-specific 503 and then answer another checked query. This budget
covers query working memory. Process RSS also includes the dictionary, disk
cache and output. The optional coverage check expects the default plans and
input sizes.

| Suite | Default parameters | Triples | Timed queries | Guard result size |
|---|---|---:|---:|---:|
| union | `--items 96 --width 8` | 5,122 | 11 | 73,728 triples of IDs |
| frontier | `--items 320 --width 40` | 8,899 | 15 | 102,400 pairs of IDs |

For union, items are producer keys and width is the number of candidate
edges per producer. The unfiltered product has `items² × width` rows.
The timed product and hidden cases each return 1,152 rows by default.
For frontier, items control ring and chain length. Width is the size of
the complete component. The unfiltered positive closure of the ring has
`items²` rows. Other cases hold their fanout and irregular graph fixed.
