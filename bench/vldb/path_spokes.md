# Matching path restrictions on multi-edge stars

A path test at one leaf can eliminate almost every center of a star. A
plan that expands the unrestricted leaves first can still materialize
their full product. The difficulty with reversing this order is that
the greedy planner estimates the next edge on the **first surviving
row** of its current prefix. Applying a test early can change the next
choice and hence the sequence presented to ORDER BY, OFFSET and LIMIT.

## Recovering the original sample

Suppose the star has one shared center and every other variable occurs
once. For a given center, each leaf contributes either an independent
ordered list or a Boolean condition. A prefix admits a center precisely
when every edge in the prefix has a match at that center.

If the first edge emits centers in increasing order, the first center
of the prefix is the **minimum of the intersection** of those edges'
center domains. Every remaining degree estimate depends only on this
center. Seeking that minimum on the unfiltered domains gives the same
choice as sampling the ordinary intermediate table. The previous minimum
is a lower bound for the next prefix, so a new edge only needs one seek
when it admits that minimum. A jump rechecks the earlier edges. Ties use
the original pattern order. The statistics planner can supply the order
directly when its work gate is met.

The operator probes a restricted leaf in reverse, merges its matching
centers in index order, then reads each remaining leaf only at those
centers. It checks required edges for presence and reads a second
restricted leaf before its siblings. The final product uses the original
order. Duplicate visible solutions through different leaves survive.

The greedy simulation spends at most one seek or degree lookup per 64
rows of the smallest input, capped at 4,096 total. A missing intersection
ends evaluation. Exhausting the allowance retains ordinary evaluation.
This plan is limited to fixed predicates and the existing small-plan
cutoff. It also declines free inverse leading edges, multiple shared
variables, prebound input, large reverse domains and high-degree probes.
The two-edge case still streams the companion whenever the order allows.

Ordered domain intersection and star planning are established techniques
in [Leapfrog Triejoin](https://openproceedings.org/2014/conf/icdt/Veldhuizen14.pdf)
and [structural SPARQL planning](https://openproceedings.org/2014/conf/edbt/Gubichev014.pdf).
Here intersection serves to recover an unfiltered planner sample before
moving a path restriction. Matching the existing engine's order for ties
and unsorted outputs is a local regression criterion. [SPARQL ordering](https://www.w3.org/TR/sparql11-query/#modOrderBy)
leaves some relative orders unspecified.

## Synthetic controls

The default graph contains 101,382 triples and 8,192 main centers. The
first center has one A neighbor, three B neighbors and no `late` edge.
The others have three A neighbors, two B neighbors and two `late` edges.
The restricted centers exclude the first. The independent Python oracle
joins the generated triples by center, counts repeated witnesses and
constructs typed answers.

| Cases | Rows each | Purpose |
|---|---:|---|
| poor, slice | 24, 1 | Misleading sample and a fully ordered page |
| jump | 48 | The earlier sample vanishes from a longer prefix |
| inverse | 12 | A fixed incoming edge and reversed path |
| hidden, center | 24, 12 | Hidden repeated witnesses and a second test on the center |
| double, wide | 8, 24 | Two leaf tests, including an 8,192-value run with two survivors |
| miss | 0 | No matching endpoint |
| broad, hub | 512, 512 | Broad closure and high-degree key fallback controls |
| split | 0 | Alternating disjoint domains exhaust the sample allowance |
| bound | 24 | Duplicate input bindings and an unbound projected variable |

The separate pressure pass checks every candidate answer and every
expected plan. The default `split` case stays below the optimizer work
gate even when statistics are enabled. A guard removes the final test
from `wide`. Its 98,304 five-ID solutions require at least 3,932,160
bytes. Both servers must refuse with a memory-specific HTTP 503 under a
1 MiB query budget and then answer `poor` correctly. This budget excludes
the server index cache.

## Reproduce

Build release directories `A` and `B` with
`cargo build --locked --release --features server --bin triplelight --example embedded_bench`.
Choose a fresh directory `W` per thread count. The statistics-disabled
run uses HTTP only because the embedded runner waits for statistics.
Each timing report records its own statistics setting.

```sh
export RAYON_NUM_THREADS=1
python3 -m unittest bench.vldb.test_path_spokes bench.vldb.test_modes_stats
python3 bench/vldb/path_spokes.py prepare "$W" --binary "$A/triplelight"
python3 bench/vldb/modes.py "$W/queries" "$W/store" "$W/pair.json" \
  --baseline "$A" --release "$B" --runs 11
python3 bench/vldb/path_membership.py verify "$W" "$W/pair.json"
python3 bench/vldb/path_spokes.py pressure "$W" "$W/pressure.json" \
  --baseline "$A/triplelight" --binary "$B/triplelight" --memory-mib 1 --require-coverage
python3 bench/vldb/modes.py "$W/queries" "$W/store" "$W/greedy.json" \
  --baseline "$A" --release "$B" --runs 11 --modes http --no-stats
python3 bench/vldb/path_membership.py verify "$W" "$W/greedy.json"
python3 bench/vldb/path_spokes.py pressure "$W" "$W/greedy-pressure.json" \
  --baseline "$A/triplelight" --binary "$B/triplelight" --memory-mib 1 --require-coverage --no-stats
```

Repeat the [two-edge star controls](path_stars.md) against these same
binaries to measure how much the shared planning step adds to smaller
queries. Keep each statistics setting and thread count separate.
