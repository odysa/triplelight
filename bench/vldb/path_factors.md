# Restricted stars and independent inputs

These synthetic SELECTs test an anchored path on one connected component
of a BGP. An early Cartesian product can exhaust a query budget before
the engine sees the path, even when the answer is empty.

## What is being tested

A reverse probe supplies a sparse set of matching center and leaf pairs.
At each surviving center, the degrees of its independent leaves multiply.
Summing those products counts the restricted component without expanding
any leaf run. A zero proves the entire join empty, even if the other
component has several patterns or internal equality conditions.

For nonzero counts the optimized product requires one other index
interval. Its variables must be fresh and distinct. Its exact cardinality
multiplies the restricted count for an answer-size check. The engine then
reads each factor once and replays their nested loops in the original
order. The [star controls](path_spokes.md) describe how the unrestricted
sample determines the order within a star.

The statistics plan must keep the two factors together. Greedy planning
either chooses the independent interval first, or keeps choosing star
arms while each connected estimate stays strictly below the independent
estimate with its cross-product penalty. The full input sizes bound each
arm's degree. If that bound cannot prove contiguity the operator declines.
The proof also declines when the reverse domain, edge hits or degree
probes exceed the corresponding work allowances.

## Controls

The default graph contains 81,443 triples. Its first star has 768 centers
and 768 members of the main independent interval. Two centers survive.
One has two peers. A second star has 36,866 centers and a singleton
partner. Its gate excludes the first two centers, so an unrestricted
scan can exceed the memory budget before a Cartesian product even starts.
The independent oracle traverses the path on Python triples, then enumerates
the full bag of remaining choices.

| Cases | Rows each | Purpose |
|---|---:|---|
| star, outer | 2,304 and 93 | Change the greedy choice of outer factor |
| pair, wide | 2,304 | Two independent columns and a reversed restriction |
| hidden | 2,304 | Repeated visible solutions through hidden witnesses |
| page | 3 | A fully ordered OFFSET and LIMIT |
| blocked, absent | 0 | No surviving center or no reachable key, each with a second join |
| gate, single | 0 and 1 | Change only the anchor on the larger star |
| repeated, shared | 3 | Equality within one pattern or across connected patterns |
| broad, hub | 768 | Reverse-domain and high-degree fallbacks |

The separate pressure pass asserts plan eligibility on the default
fixture. Its guard adds a wide leaf only at the two-peer center. That
produces 1,179,648 five-ID mappings, at least 47,185,920 bytes. Both
servers must refuse the guard under a 1 MiB query budget with a
memory-specific HTTP 503 and then answer the smaller outer case.

## Reproduce

Use release directories containing both binaries from
`cargo build --locked --release --features server --bin triplelight --example embedded_bench`.
Use a fresh directory `W` for each thread count. The second timing run is
HTTP only because the embedded benchmark always waits for statistics.

```sh
export RAYON_NUM_THREADS=1
python3 -B -m unittest bench.vldb.test_path_factors
python3 -B bench/vldb/path_factors.py prepare "$W" --binary "$A/triplelight"
python3 -B bench/vldb/modes.py "$W/queries" "$W/store" "$W/pair.json" \
  --baseline "$A" --release "$B" --runs 11
python3 -B bench/vldb/path_membership.py verify "$W" "$W/pair.json"
python3 -B bench/vldb/path_factors.py pressure "$W" "$W/pressure.json" \
  --baseline "$A/triplelight" --binary "$B/triplelight" --memory-mib 1 --require-coverage
python3 -B bench/vldb/modes.py "$W/queries" "$W/store" "$W/greedy.json" \
  --baseline "$A" --release "$B" --runs 11 --modes http --no-stats
python3 -B bench/vldb/path_membership.py verify "$W" "$W/greedy.json"
python3 -B bench/vldb/path_factors.py pressure "$W" "$W/greedy-pressure.json" \
  --baseline "$A/triplelight" --binary "$B/triplelight" --memory-mib 1 --require-coverage --no-stats
```

Repeat with four threads. Compare the [wide-star workload](path_spokes.md)
with the same releases to measure admission overhead on connected inputs.
