# Synthetic OPTIONAL controls

This is a hand-written stress workload. It contains no queries or data from a
standard benchmark. The fixture generator and oracle use Python's standard
library. Run from the repository root with two release directories built from
the versions under comparison. For each checkout, build the binaries with
`cargo build --locked --release --features server --bin triplelight --example embedded_bench`.

```sh
export RAYON_NUM_THREADS=1
base=/path/to/base/target/release
candidate=/path/to/candidate/target/release
work=/tmp/optional-fixture
python3 bench/vldb/test_optional.py
python3 bench/vldb/optional.py prepare "$work" --items 20000 --binary "$base/triplelight"
python3 bench/vldb/optional.py run "$work" "$work/unlimited.json" \
  --binary "$base/triplelight" --candidate "$candidate/triplelight" --runs 5
python3 bench/vldb/optional.py run "$work" "$work/budgeted.json" \
  --binary "$base/triplelight" --candidate "$candidate/triplelight" --runs 5 --query-memory-mib 64
python3 bench/vldb/modes.py "$work/queries" "$work/store" "$work/modes.json" \
  --baseline "$base" --release "$candidate" --runs 5
python3 bench/vldb/optional.py verify-modes "$work" "$work/modes.json"
```

Use a new path for `prepare`. It writes N-Triples, SELECT queries and a manifest
with checksums and independent typed bag answers. It builds one four-order
immutable store for both binaries. The default 20,000 item graph has groups
of 200 items, a sparse integer field, and two edges of varying degree. Integer
lexical forms include leading zeros. Use at least ten items. At larger scales
allow for the oracle, server and client to hold the largest result separately.

| Query | Check |
|---|---|
| control, bound | Required edge alone and both endpoints already bound |
| sparse, guarded | Missing scalar field, also with an OPTIONAL expression |
| adjacent | Repeated group keys with zero to six matches |
| two, fused | Independent edges whose multiplicities multiply |
| nested | A missing first value leaves both endpoints of the next edge unbound |
| mixed | Inverse, free, forward and incompatible bound keys, including duplicate free inputs |
| standalone | Sliced subquery evaluated independently and joined to eight left rows |

`run` starts one stats-enabled server at a time. For each case it drains the
full HTTP result, then repeats with OFFSET equal to the expected cardinality.
The latter reduces response costs and can benefit from a planner shortcut.
Report both timings. The first two requests per variant appear in `warmup_ms`
and are excluded from the median. Only the first case starts with a fresh
server. The output columns on stdout are binary label, query, rows, median
full milliseconds and median OFFSET milliseconds. Each distinct full response
must have the same typed row order within and across binaries. The separate
untimed oracle comparison ignores order, retains duplicates and distinguishes
unbound cells, IRIs and typed literals. Order stability is an engine control,
not a SPARQL guarantee for SELECT without ORDER BY.

A separate fresh server always runs the 1 MiB rejection check. It must return
HTTP 503 for a free-edge expansion of at least 65,536 rows and then correctly
answer a one-row lookup in the same process. The memory setting limits query
working memory. On Linux the JSON also records the server's cumulative process
high-water mark in KiB, including startup, indexes and response buffers.

Use the separate `modes.py` ABBA run for timing comparisons across HTTP, owned
and ID results. It runs the original full queries without a memory limit. Its
`queries[name].answer` should equal `answers[name].bag` in the fixture manifest.
