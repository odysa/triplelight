# Compact answers for an edge with a path test

A fixed-endpoint `+` or `*` path over one link can filter the subjects or
objects of an edge. Each surviving edge contributes one solution. A plain
SELECT can emit two term IDs in one array and flatten it in place. The
same semijoin supplies ordinary rows inside more complex expressions and
retains the existing short-slice merge.

Subject probes and scans of a fixed predicate emit subjects first and
objects second, both by ID. Object probes group by object instead. To
restore subject order, a query that projects only objects may still need
the hidden subjects. In contrast, when only subjects are visible, sorting
the subjects alone suffices. Each duplicate remains a separate answer.

The trace records the projected width in `edge_ids` and bytes per buffered
match in `edge_bytes`. If the reverse search exceeds its bound, the
ordinary flat BGP applies the membership test. That fallback can still
project its two ID slots in place. It has no `edge_ids` tag. A computed
projection, extra projected variable, single optional hop, LIMIT or
DISTINCT retains the existing evaluation of the full expression.

## Synthetic controls

This is a generated diagnostic workload. Each of 8,192 subjects has ten
consecutive keys in a ring of 128. The default graph has 172,213 triples.
The Python reference computes reverse reachability anew for each target
and retains all matching edges, including repeated projected values.
The paired runner checks typed bags. Rust tests separately check the
order of both columns and solutions against the ordinary evaluator.

| Cases | Rows each | What they exercise |
|---|---:|---|
| probe, flip | 1,280 | Object probes, a cycle and both column orders |
| hidden, objects | 1,280 | Each endpoint projected alone, with different ordering requirements |
| miss | 0 | An absent target |
| scan, subject | 30,720 | A predicate scan and subject probes over the same answers |
| witness | 30,720 | One ID per accepted edge, preserving repeated subjects |
| column | 81,920 | A single visible column spanning the entire predicate |
| broad | 1,280 | A wide reverse search and in-place permutation on the flat fallback |
| alias, step | 1,280 | Computed projection and single optional hop controls |

The separate pressure run checks every candidate answer against the oracle
under a 1 MiB query working-memory budget. It records any memory refusals
on the baseline. A guard projects both columns of `column`. The 81,920
pairs alone require 1,310,720 bytes. Both servers must return HTTP 503 with
a memory error and answer a subsequent `probe` correctly. This budget
excludes the index cache and response encoding.

## Reproduce

Build both release directories `A` and `B` using
`cargo build --locked --release --features server --bin triplelight --example embedded_bench`.
Use a fresh `W` for each thread setting. Run the summary on Linux.

```sh
export RAYON_NUM_THREADS=1
python3 -m unittest bench.vldb.test_path_edges
python3 bench/vldb/path_edges.py prepare "$W" --binary "$A/triplelight"
python3 bench/vldb/modes.py "$W/queries" "$W/store" "$W/pair.json" \
  --baseline "$A" --release "$B" --runs 11
python3 bench/vldb/path_membership.py verify "$W" "$W/pair.json"
python3 bench/vldb/mode_summary.py "$W/queries" "$W/pair.json"
python3 bench/vldb/path_edges.py pressure "$W" "$W/pressure.json" \
  --baseline "$A/triplelight" --binary "$B/triplelight" --memory-mib 1 --require-coverage
```

To vary the answer size, set `--items` on `prepare`. The exact plan
checks assume the default size. Omit `--require-coverage` for other sizes,
and choose a query budget large enough for the one-column answer while
smaller than 160 bytes times the item count.
