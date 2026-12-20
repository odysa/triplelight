# Fixed-endpoint property path controls

This synthetic experiment isolates a question in conjunctive path evaluation.
After a join binds many candidate sources, which of them reach one RDF term?
Each query returns the full `SELECT *` bag without a slice. The queries and
graph are original fixtures. Report them separately from WDBench.

## Reproduce

Build both revisions with the same options in separate release directories.

```sh
cargo build --locked --release --features server --bin triplelight --example embedded_bench
```

Run the following in the candidate checkout. Set `A` and `B` to the respective
release directories and `D` to a new directory on a local disk. Keep the same
Rayon setting for both builds and record it with the results.

```sh
export RAYON_NUM_THREADS=1
python3 bench/vldb/path_membership.py prepare "$D" --binary "$A/triplelight"
python3 bench/vldb/modes.py "$D/queries" "$D/store" "$D/pair.json" \
  --baseline "$A" --release "$B" --runs 5
python3 bench/vldb/path_membership.py verify "$D" "$D/pair.json"
python3 bench/vldb/mode_summary.py "$D/queries" "$D/pair.json"
```

`prepare` constructs a sorted N-Triples input, one immutable disk store and an
oracle. The Python oracle takes the full reverse closure from scratch and
joins it to a set of triples. It hashes typed bindings with duplicates after
projection. An independent forward walk checks that oracle in
`python3 -m unittest bench.vldb.test_path_membership`.

`modes.py` checks all starts and modes against one another. `verify` checks
the query and manifest hashes and compares all fourteen answers to the oracle.
On Linux, `mode_summary.py` additionally checks paired starts and sample
counts and reports the mean of the two warm medians per binary and mode.
Keep first-request measurements separate. Retain the raw report and oracle.

## Controls

The default `--items 128 --depth 96 --fan-in 192` generates 2,679 triples.
Increase each parameter independently to vary demand, shared work and
unrelated incoming edges. The same fan-in parameter controls the two wide outgoing lists. A small control with `--items 12 --depth 12
--fan-in 0` favors full reverse traversal.

| Query | Default rows | Purpose |
|---|---:|---|
| route | 54 | Shared successful chain, dead ring, and branching components |
| star | 55 | Zero-length match for a target without a returning walk |
| inverse, reversed | 54 each | Reverse the link or the entire closure |
| sequence | 54 | Project away the intermediate node, retaining duplicate rows |
| edge | 182 | One preceding edge, including the repeated-start group |
| missing | 0 | Anchor absent from the graph |
| dense | 0 | Complete disconnected component of 16 vertices |
| local | 10 | Cheap shallow searches and many unrelated incoming edges |
| quick | 147 | Direct witnesses |
| repeated | 128 | One distinct source, many left rows |
| single_dense | 0 | One source in a complete disconnected component |
| single_direct | 1 | One direct witness among unrelated outgoing and incoming edges |
| single_miss | 0 | One source and two disjoint wide neighborhoods |

## What the optimization tests

A bound input column, a fixed term, and a single predicate under `+` or
`*` permit stable in-place filtering. Either direction may be inverted.
If an incoming endpoint is unbound, the ordinary evaluator can still
enumerate endpoints. Other path expressions retain their existing plans.

The candidate alternates one index probe in each direction. The reverse
search accumulates witnesses from the target. The forward depth-first
search reuses successful and failed proofs across left bindings. A failed
component can be finalized at its [Tarjan root](https://doi.org/10.1137/0201010).
A reverse hit on a pending ancestor does not certify its descendants.
A complete reverse search resolves all remaining requests. A nonempty
walk returning to the target is required for `+` at the target itself.

Two index shortcuts reduce work without assumptions on the distribution of
term IDs. After a dead end, the next source key for that predicate proves
that all intervening IDs are sinks. A forward frame that already reaches
the root can skip active vertices when the active set fills a contiguous
ID range. The test requires that the number of distinct active vertices
equals the inclusive span. Both shortcuts stop short of the target so a
direct witness is never lost.

Each direction examines a vertex at most once per operator. Working memory
grows with distinct vertices touched, including the reverse frontier.
The query budget charges 192 bytes per vertex with a four-vertex minimum
and space for the seed, plus the input rows. This is an accounting estimate.
No global graph index or query result survives the operator. Long adjacency
lists can make per-edge seeks expensive relative to contiguous scans.
Measure shallow searches and high fan-in alongside shared paths.

Join-driven closure seeding has prior work in
[Optimizing navigational graph queries](https://doi.org/10.1007/s00778-024-00892-7).
[MillenniumDB](https://github.com/MillenniumDB/MillenniumDB/blob/50240404b9501b68b130f3f04d398587a16f7f15/src/query/executor/binding_iter/paths/any_walks/bfs_check.cc)
and [QLever](https://github.com/ad-freiburg/qlever/pull/2730) also implement
graph search for path existence. The comparison here measures the joint
effect of sharing positive and negative proofs across a bag of bindings and
interleaving reverse discovery in TripleLight. It cannot establish priority
or cross-engine performance.
