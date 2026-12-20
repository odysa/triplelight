# Repeated endpoints in property paths

These synthetic controls isolate a closure whose endpoint variable occurs
twice. They are separate from WDBench. Each query returns every qualifying
binding, without a count, limit or distinct modifier.

For a simple positive closure, a vertex contributes once precisely when it
lies on a directed cycle, including a self-loop. Every vertex on that cycle
is both a subject and an object of the predicate. Seeking the intersection
of those ordered domains gives safe candidate ranks. An iterative
[Tarjan search](https://doi.org/10.1137/0201010) probes only the induced
subgraph. Once a frame reaches the traversal root, its lowlink cannot
decrease further. A successor structure over undiscovered ranks then lets
the cursor skip edges to already visited candidates. The first root seek
still checks for a self-loop. Before starting the search, the kernel reserves
space for marks and two stacks up to the candidate count. It falls back to
ordinary traversal if this reservation fails. No adjacency lists or reachability
pairs are stored in the search workspace. Disjoint domains, many singleton
components and long chains test different costs of that policy.

The output preserves the full evaluator's order. A forward positive
closure emits qualifying subjects in ID order. For an inverse step the
first appearance of an object in predicate-subject-object order matters.
Its earliest subject can lie outside the candidate set. An outer inverse
only swaps equal columns. A zero-or-more or zero-or-one closure contributes
every subject and object of the active graph once, even for an absent link.
A predicate occurring only as a predicate does not enter the domain.

## Reproduce

Use matched release directories in `A` and `B`, each containing
`triplelight` and `examples/embedded_bench`. Use a fresh path in `D`.

```sh
cargo build --locked --release --features server --bin triplelight --example embedded_bench
export RAYON_NUM_THREADS=1
python3 bench/vldb/path_diagonal.py prepare "$D" --binary "$A/triplelight"
python3 bench/vldb/modes.py "$D/queries" "$D/store" "$D/pair.json" \
  --baseline "$A" --release "$B" --runs 5
python3 bench/vldb/path_membership.py verify "$D" "$D/pair.json"
python3 bench/vldb/mode_summary.py "$D/queries" "$D/pair.json"
python3 bench/vldb/path_diagonal.py pressure "$D" "$D/pressure.json" \
  --baseline "$A/triplelight" --binary "$B/triplelight" --memory-mib 1 --require-coverage
python3 -m unittest bench.vldb.test_path_diagonal bench.vldb.test_path_producers
```

The summary requires Linux. The pressure replay uses separate servers with
trace logging. Every successful typed bag must equal a Python oracle that
runs a fresh forward traversal from each source or directly deduplicates
the graph domain. The paired report permits memory-budget refusals by the
baseline. The candidate must answer the entire suite. An additional query
asks for the full two-column ring relation. Both binaries must reject that
query with a memory-specific 503 and answer the self-loop query again.
The budget covers query working memory. Process RSS includes the disk cache.

The default input has 2,666 triples, using `--items 320 --width 32`.
The full ring relation contains 102,400 ordered pairs. Scaling `--items`
increases the ring quadratically in the unfiltered output and the Python
oracle. Keep the query budget smaller than 16 bytes per unfiltered pair
times the pair count and large enough for the selected answers.

| Cases | Default rows per query | Control |
|---|---:|---|
| ring, ring_inverse | 320 | Deep traversal and inverse order |
| chain | 0 | Long acyclic graph |
| dense | 32 | Complete directed component without self-loops |
| mixed, mixed_inverse | 169 | Partial cycles, self-loops, tails and incoming edges |
| loops | 320 | One self-edge per independent subject |
| sinks, absent | 0 | Disjoint endpoint domains and absent predicate |
| star, unknown, nullable | 666 | Graph identities including object-only vertices |
