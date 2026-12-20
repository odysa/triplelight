# Property path memory lab

This untimed diagnostic uses synthetic graphs and original queries. It needs no
Wikidata dump or WDBench files. It separates queries with a small result and
large intermediates from controls whose complete output exceeds the budget.

## Run

Build the server in each checkout with `cargo build --locked --release --features server --bin triplelight`.
Use a fresh directory in `D`. Set `A` and `B` to release directories. Omit
`--baseline` to check one executable.

```sh
export RAYON_NUM_THREADS=1
python3 bench/vldb/path_lab.py "$D" \
  --baseline "$A/triplelight" --binary "$B/triplelight" --memory-mib 1
python3 -m unittest bench.vldb.test_path_lab
```

The runner builds both immutable stores with the first binary, then starts
a new server for each binary and scale with statistics, plan tracing and the
same working-memory budget. It checks all 25 reduced queries against complete
Python typed bags. Under pressure all 21 checks allow either the exact bag
or an explicit memory-limit rejection. Four further controls must receive
a memory-specific 503 under the current materializing protocol. Every
refusal is followed by a checked point lookup on the same process. A
crash, a partial result, a different HTTP error or a failed recovery fails
the run. Add `--require source source_join source_product` to require the
candidate to return those complete bags under pressure.

`report.json` includes binary hashes, oracle hashes, statuses, answer digests,
recovery results and plan labels. On Linux it includes the process high-water
RSS before and after each suite, including the cache. This measure can exceed
the budget for query working memory. The report records one diagnostic run.
For paired timings use `modes.py` on `$D/small/queries` and `$D/small/store`,
then run `path_membership.py verify "$D/small" REPORT`. The pressure
directory contains the 21 checked queries. The four refusal controls reuse
the identical queries from the reduced directory.

## Construction

Two disjoint directed rings have three and N vertices. Only two vertices in
the three-node ring have exits. The same successor relation has three
encodings, a direct link, an alternating forward and inverse link, and a
two-edge chain through a private middle node. A separate fan-out of
`min(32,N)` subjects touches only the large ring. One owner per vertex
supplies producer bindings. The defaults `--small 12 --items 320` give
236 and 12,180 triples. The pressure controls require
`16 × (N² + 9)` bytes of pair IDs to exceed the requested budget.

| Family | Cases | Complete result |
|---|---:|---|
| Point, domain, cycle and bound pair | 5 | One point, graph identities or one row per ring vertex |
| Two repetition types and three step encodings followed by exits | 6 | Six rows each |
| Alternative arms outside closure | 3 | Unfiltered bag, four direct matches, twelve closure matches |
| Nested closure with exposed or hidden middle witnesses | 2 | Eighteen rows each |
| Source, connected join and disconnected producer | 3 | Six, six and `6 × (N + 3)` |
| Simple and alternating product membership | 2 | `3 × (N + 3)` each |
| Full pairs or full expansion per input | 4 | `N² + 9` each |

The reference explicitly joins the components of a two-edge step and merges
the oriented alternative steps before reachability. It walks backward from
the exits to avoid generating a quadratic intermediate on the large graph.
Every witness is retained when it is projected away, and an outer union
counts matching routes separately. Unit tests cross-check the reduced
answers by forward search. The results characterize only the synthetic
inputs and the stated memory budget.

## Isolate source selection

The nine-query source suite focuses on a BGP followed by a nullable
traversal and an exit test. Two exit keys lie on several cyclic routes.
The reference walks forward from each source independently, intersects
with reachable exits, then joins with the producer. Each passing source
contributes both middle terms, even when projection hides them. The broad
exit control exercises the ordinary fallback.

Use a fresh directory in `W`. Both release directories also need
`examples/embedded_bench`, built with
`cargo build --locked --release --example embedded_bench --features server`.

```sh
python3 bench/vldb/path_sources.py prepare "$W" --binary "$A/triplelight"
python3 bench/vldb/modes.py "$W/queries" "$W/store" "$W/pair.json" \
  --baseline "$A" --release "$B" --runs 5
python3 bench/vldb/path_membership.py verify "$W" "$W/pair.json"
python3 bench/vldb/mode_summary.py "$W/queries" "$W/pair.json"
python3 bench/vldb/path_sources.py pressure "$W" "$W/pressure.json" \
  --baseline "$A/triplelight" --binary "$B/triplelight" --memory-mib 1 --require-coverage
python3 -m unittest bench.vldb.test_path_sources
```

The defaults `--items 64 --width 12` generate 3,153 triples. Each
of the product and hidden cases has 1,152 answers. Under pressure a
separate broad product has 49,152 four-column rows. Both servers must
reject that guard with a working-memory error and answer a known query
again. With `--require-coverage` the candidate must select the source
plan on the eight selective shapes and decline the broad fallback control.
Use default sizes for this plan check. The summary command requires Linux.
