# Synthetic property-path stress

This is a generated microbenchmark for anchored closure joins and short path
slices. All triples, query texts and reference answers are created locally.
Keep its results separate from standard benchmark suites.

Build the candidate and provide a similarly built baseline release directory.
Each directory needs `triplelight` and `examples/embedded_bench`.

```sh
cargo build --locked --release --features server --bin triplelight --example embedded_bench
RAYON_NUM_THREADS=1 python3 bench/vldb/path_stress/run.py /tmp/path-run \
  --release target/release --baseline /tmp/baseline/release --runs 5
```

The output directory must be new. The default creates 240,000 items, a
4,096-category tree and a disconnected cycle. Every fifth item gets a
second category. Change `--items` to scale the edge relation with a fixed
hierarchy. For a quick correctness run use `--items 5000 --runs 1`.
`--generate-only` writes `data.nt`, a `queries/` directory compatible with
`bench/vldb/modes.py`, and `oracle.json` with the input hash and typed
reference digests.

The full command builds one four-order immutable base with the baseline
binary when provided. It runs `modes.py` on that base with statistics and
records all warm-up and timed samples in `modes.json`. Default modes are
HTTP and embedded IDs. Use `--modes http ids owned` for all three. A
baseline gives ABBA process order in each mode. A run fails on differing
answers or disagreement with the independent Python oracle.

* Leaf, small, middle, dense, cycle, missing, positive and optional count
  category-edge witnesses under a path. The Python traversal deduplicates
  reached categories, then adds their incoming edge counts. Two matching
  categories of one item contribute twice.
* Forward cases bind the source of a repeated walk. Subject joins put the
  shared variable on the first edge's other endpoint. Tiny and direct
  exercise a small first relation and a lone anchored closure.
* Chain returns a deterministic slice of a single-successor path. Fan and
  inverse-fan vary which end starts the walk. Projecting the common hub
  makes every possible slice the same typed multiset regardless of IDs.
* Add `--joined-slices` to exercise a subject lookup, an object-key merge
  and a dense scan under the same offset and limit. At the default scale
  the two fan joins select 49 and 720 chain positions respectively. The
  engine can choose a different access path at smaller scales.

The shapes intentionally vary which work a physical plan can avoid.
Timing includes full result consumption. Build time and graph generation
are excluded. A candidate and baseline can agree on a wrong answer, so
check that the final oracle confirmation was printed before using results.
