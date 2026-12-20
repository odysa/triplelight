# Applying anchored path tests before expanding a star

A two-edge star has one shared center and a path test on a leaf.
If the target has a small reverse neighborhood, each viable leaf
gives an ordered interval of centers in the predicate-object-subject
index. A merge restores center and leaf order. For each surviving
center, the operator probes the companion predicate once. Two distinct
leaf bindings can produce the same projected row. Both must survive.

With two fixed targets, the first-hop degree gives a lower bound on
each candidate domain. The operator tries the smaller bound and tests
the second condition while producing the two leaf groups. It limits
both reverse discovery and matching edges by the smaller unfiltered
predicate interval and the available working memory. One high-degree
key can cause a fallback even when only a few keys are reachable.

The original unfiltered plan determines which leaf varies fastest
within a center. If the selected leaf comes first and a center repeats,
the operator retains just that center's matching companion values for
replay. A free inverse leading edge could put the leaf ahead of the
center, so it retains ordinary evaluation. The Rust tests compare row
order and slices against a general path with a missing extra alternative.

## Synthetic controls

These generated cases are independent of public query sets. The Python
reference uses a fresh forward search from each candidate term and joins
the input edges by center. Each ordinary query returns a complete typed
bag. The default `--items 16384` produces 116,237 triples.

| Cases | Default rows | Purpose |
|---|---:|---|
| forward, backward | 5, 5 | A constant companion in either orientation |
| outer, inner | 12, 8 | Both relative edge cardinalities and repeated centers |
| hidden | 12 | The projection hides a leaf with three distinct witnesses |
| center, miss | 11, 0 | A second filter on the shared column and an empty first test |
| double, late | 8, 8 | Two selective leaves versus a broad first test and selective second test |
| wide | 6 | A single center with 16,384 companions and only two passing values |
| broad, hub | 512, 512 | Fall back for a broad reverse frontier or a high-degree leaf |

The pressure check runs a separate pair of traced servers. The candidate
must answer all 12 queries. Baseline memory refusals are recorded. A guard
removes the second test from `wide`, so all 49,152 three-column rows are
required. Their IDs alone exceed 1 MiB. Both servers must refuse the guard
with a memory-specific HTTP 503 and then answer `outer` again. The limit
applies to query working memory. It excludes the server's index cache.

## Reproduce

Set `A` and `B` to the baseline and candidate release directories, each
built with `cargo build --locked --release --features server --bin triplelight
--example embedded_bench`. Use a fresh `W` for each thread setting.
The coverage check expects the default fixture and verifies both fallback
plans and every sparse-star plan.

```sh
export RAYON_NUM_THREADS=1
python3 -m unittest bench.vldb.test_path_stars
python3 bench/vldb/path_stars.py prepare "$W" --binary "$A/triplelight"
python3 bench/vldb/modes.py "$W/queries" "$W/store" "$W/pair.json" \
  --baseline "$A" --release "$B" --runs 11
python3 bench/vldb/path_membership.py verify "$W" "$W/pair.json"
python3 bench/vldb/mode_summary.py "$W/queries" "$W/pair.json"
python3 bench/vldb/path_stars.py pressure "$W" "$W/pressure.json" \
  --baseline "$A/triplelight" --binary "$B/triplelight" --memory-mib 1 --require-coverage
```

Use Linux for the paired summary. Vary `--items` to grow the unsuccessful
domain while holding the selective output sizes fixed. Omit
`--require-coverage` for size changes. Choose a budget that permits all
selected answers and remains smaller than 72 bytes times the item count.
