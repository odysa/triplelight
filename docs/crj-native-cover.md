# Minimum roots and matching-first scheduling in the engine

On the 48 eligible queries in the held synthetic split, a minimum-root
plan saved cursor events on 24, tied on 12 and used more on 12. Its
aggregate cost reached 17,191,371 events. Ordinary paired meeting used
149,682. A single dense case accounts for most of this gap. Running a
maximum matching first increased the aggregate to 151,152, with nine
losses and no wins on this split. These are instrumented local
experiments. Wall-clock benefits and billion-scale behavior remain open.

The [complete campaign](../bench/results/crj-native-cover/review.json)
contains both direction preferences, every alternative, pressure runs
and query-level differences. All three new policies are forced
experiments. Production selection is unchanged.

## What the comparison measures

A role is either a source with a forward cursor or a target with a
reverse cursor, even when the two IDs coincide. An event reads one edge
or observes the end of one adjacency list. The two directions use the
same deterministic ordering of logical IDs. A source search can reuse
its own discoveries across every assigned demand. A cover never
consults an unassigned traversal. All policies use the same BFS, graph
snapshot, cancellation mechanism and SPARQL row replay.

The [prior-work review](crj-related-work.md) discusses endpoint covers
in multiple-pair shortest paths, including Wang, Johnson and Sokol
(2005) and Dong et al. (SPAA 2025). The latter motivate the directed
bipartite baseline. This implementation adapts it to Boolean early
termination. It does not implement all of Orionet. Hopcroft–Karp and
Kőnig's theorem are standard. The contribution here is the controlled
comparison of root count, paid prefixes and actual physical traversal
in one engine.

### Before

```mermaid
flowchart LR
    rows[Bound endpoint rows] --> encounter[Encounter order]
    rows --> dependencies[Dependency schedules]
    encounter --> bfs[Resumable forward and reverse cursors]
    dependencies --> bfs
    bfs --> replay[Stable bag replay]
    fixture[Offline demand graph] --> python[Python unit cut model]
```

### After

```mermaid
flowchart LR
    rows[Bound endpoint rows] --> group[Group distinct pairs]
    group --> free[Resolve free cases]
    free --> plan[Iterative bipartite matching]
    plan --> marks[One plan bit per pair]
    marks --> one[Assigned cursor only]
    marks --> both[Matching first, then residual pairs]
    one --> bfs[Same resumable cursors]
    both --> bfs
    rows --> old[Existing schedules]
    old --> bfs
    bfs --> replay[Stable bag replay]
    fixture[Regenerated fixture] --> oracle[Independent unit cut]
    oracle --> audit[Check matching size and role counts]
    replay --> audit
```

`TL_CRJ=cover` and `TL_CRJ=cover-reverse` choose the two extreme
minimum-cardinality covers. The latter transposes only the planning
graph. Both assign a doubly covered edge to the preferred role and
visit demands in encounter order. The two controls tie on aggregate
event counts here. The unit tests also cover asymmetric role sets.

`TL_CRJ=matched` uses a stable partition of the distinct nonfree
demands. It runs maximum-matching edges first and then every remaining
edge, retaining ordinary paired rounds and meeting evidence. This
differs from the factor-specific `TL_CRJ_FACTOR=matching` policy that
operates on a rectangle and uses a selected exterior witness.

### Scope, work and memory

Explicit demand contains one edge per distinct observed pair. The
planner never enumerates a Cartesian product of endpoint domains.
A streaming producer with no complete demand list declines these
policies before any proof. A missing predicate has no positive-length
edges. A nullable identity first checks graph membership. Neither kind
of free demand can influence the set of active role edges. The original
bag remains untouched through grouping, search and verdict storage.
Budget refusal discards the batch and lets the ordinary evaluator handle
the whole input.

The matching graph stores insertion-ordered role directories and
linked demand ordinals. A queue becomes the augmentation stack after
each BFS. No recursion depends on path length. The maximum matching
takes `O((V+E) sqrt(V))` work after expected linear grouping, with
`O(V+E)` planning space. The final unsuccessful BFS marks all left
roles reachable from unmatched left roles along alternating paths.
Choosing the unmarked left roles and their marked right counterparts
gives a minimum cover. Every edge with a marked left endpoint leads to
a marked right endpoint. Every matched edge has exactly one endpoint
in the cover and every selected role is matched. Thus each edge has
an assigned role and exactly the matching cardinality of cursors open.

A fixed bit vector records either assignment direction or matching
membership. Planner buffers die before traversal. Their high water and
temporary growth overlap remain charged under the speculative batch
budget. Cursor state, verdicts, accepted-row bits and the original
input are charged separately under that same budget. `peak_bytes` is
operator accounting. Process RSS requires a separate measurement.
`matching_probes` counts inspected demand adjacencies, `matching_passes`
includes the final BFS and `matching_ns` is a subinterval of
`scheduler_ns`. None of these costs enter the paid event theorem.

## A quadratic separation in event ratio

For any `n >= 2`, use a complete directed graph on `n` vertices without
self-loops and a disconnected vertex `z` with only a self-loop. For
each clique vertex `s`, issue `(s,s)` followed by `(s,z)` on the
positive closure. The execution must preserve the input order and use
BFS adjacency lists sorted by the same IDs in both directions.

* The diagonal matching has size `n`. Omitting any source from a
  cover requires its diagonal target and `z`. Each remaining diagonal
  needs its own role, forcing at least `n+1` roles. Thus the unique
  minimum cover opens all `n` forward cursors. Every negative requires
  exhaustion. Each search pays `n(n−1)` edge events plus `n` list ends.
  Total work is **`n³`**.
* In ordinary paired meeting the first forward and reverse edges of each
  diagonal reach the same neighbor. Two rounds on the first negative
  discover the self-loop at `z` and then exhaust its only list. All later
  negatives share this proof. Total work is **`2n+4`**.
* For the offline meeting-prefix objective, each diagonal requires at
  least two events on its pair of roles. A single edge cannot return to
  its origin. These pairs are disjoint. Either `z` contributes its two
  additional events or all `n` forward searches exhaust, costing `n³`.
  The first event on each diagonal role and the two events at `z`
  attain the lower bound **`2n+2`**.

This comparison is exact for the stated certificate model. It counts
private cursor progress, including list ends. A graph-wide SCC index
or cross-root component transfer changes the evidence model. The
minimum cover has ratio `n³/(2n+2)` and meeting has ratio
`1+1/(n+1)`. At `n=256` both interfaces recorded 16,777,216 versus
516 events. The independent min-cut oracle also checks the closed form
at five small sizes.

## Evaluation

The [worker record](../bench/results/crj-native-cover/workers.json)
pins the two binaries and graph exporter. The same build supplied the
disabled control. Each policy ran in its own fresh process on each
surface. The 32 MiB experiment uses four deterministic fixtures. The
pressure pass repeats held and tradeoff at 1 MiB. Cache capacity is
32 MiB and the per-query timeout is 12 seconds. No system page-cache
eviction or timing claim is part of these diagnostics.

Both interfaces produced identical logical work and charges on every
matching request. The table gives completed event totals **per
interface** at 32 MiB. The held split was available during this
research and should be treated as a replay set.

| Policy | Tiny | Train | Held | Tradeoff |
|---|---:|---:|---:|---:|
| Meeting | 202 | 39,978 | 149,682 | 38,720 |
| Cover | 217 | 2,169,483 | 17,191,371 | 150,464 |
| Cover, reverse preference | 217 | 2,169,483 | 17,191,371 | 150,464 |
| Matching first | 224 | 40,716 | 151,152 | 38,720 |

All 3,840 attempts returned the independently generated typed bag and
passed the worker's order check. At 1 MiB, 26 speculative traversals per
interface declined for capacity, including three under each cover and
one under matching first. The ordinary evaluator recovered all results.
The ledger preserves each refusal and all fixed or repeated-slot
ineligibilities. It omits incomplete traversals from event comparisons.

The tiny private replay exports the actual ID-ordered graph. A separate
meeting worker aligns the original demand bag before reading any staged
trace. Published ledgers contain only aggregate work, fixture names and
fingerprints. Keep graph exports and per-event traces private.

## Reproduction

Use a clean checkout of the worker revision in `workers.json` for the
build. The capture and ledger scripts run from this documentation
revision. The following commands assume `BIN` and `WORK` are absolute
paths to empty local directories.

```sh
export CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 RAYON_NUM_THREADS=1
export CARGO_PROFILE_RELEASE_LTO=false CARGO_PROFILE_RELEASE_CODEGEN_UNITS=16
cargo +1.100.0 build --release --locked --features server --bin triplelight
cargo +1.100.0 build --release --locked --manifest-path bench/vldb/wdbench/Cargo.toml \
  --features spool --bin wdbench-ids --bin crj-graph
cp target/release/triplelight "$BIN/"
cp bench/vldb/wdbench/target/release/{wdbench-ids,crj-graph} "$BIN/"
```

A second build of every fixture with the pinned worker reproduced each
file of the original default V5 external build byte for byte. The
disabled arm receives no CRJ policy.

```sh
export RAYON_NUM_THREADS=1
for suite in tiny train held tradeoff; do
  dir="$WORK/$suite"
  python3 -B bench/vldb/crj/workloads/generate.py "$dir" --split "$suite"
  "$BIN/triplelight" build-disk "$dir/graph.nt" "$dir/store" --build-external
  "$BIN/triplelight" verify "$dir/store"
  for cap in 32 1; do
    case "$suite-$cap" in tiny-1|train-1) continue ;; esac
    for mode in ids http; do
      python3 -B bench/vldb/crj/trials.py "$dir" "$dir/store" "$WORK/$mode-$suite-$cap" \
        --mode "$mode" --main "$BIN" --release "$BIN" --diagnostics \
        --policies disabled forward reverse heuristic independent paired meeting cover cover-reverse matched \
        --cache-mb 32 --memory-mb "$cap" --timeout 12
    done
  done
done
for mode in ids http; do
  python3 -B bench/vldb/crj/cover_traces.py "$WORK/private-$mode" --mode "$mode" \
    --release "$BIN" --suite "$WORK/tiny" --store "$WORK/tiny/store"
done
python3 -B bench/vldb/crj/cover_ledger.py bench/results/crj-native-cover > "$WORK/checked.json"
cmp bench/results/crj-native-cover/review.json "$WORK/checked.json"
```
