# Sparse producers of path witnesses

This synthetic experiment tests a BGP followed by a nullable path and an
anchored path. A single input can supply several distinct middle terms,
including its own source through a zero-length path. Projecting out the
middle term preserves that multiplicity.

The baseline propagates witnesses backwards and tests the source column
during BGP evaluation. The candidate uses the same proof to probe the
source predicate directly. It merges hits in the ordinary scan order and
keeps only subject-object pairs with a matching companion. A variable
companion is read in the original nested-loop order as the witnesses are
replayed. The same loop handles an independent unary pattern by fixing
the companion prefix for the entire run.

## Reproduce

Use equally built baseline and candidate release directories `A` and `B`.
The timed comparison uses complete responses. The pressure run starts
separate HTTP servers with plan tracing, checks typed answers and requires
memory refusal followed by successful recovery on each server. Set `D` to
a fresh path. This workload is separate from WDBench.

```sh
cargo build --locked --release --features server --bin triplelight --example embedded_bench
export RAYON_NUM_THREADS=1
python3 -m unittest bench.vldb.test_path_witness_pairs
python3 bench/vldb/path_witness_pairs.py prepare "$D" --binary "$A/triplelight"
python3 bench/vldb/modes.py "$D/queries" "$D/store" "$D/pair.json" \
  --baseline "$A" --release "$B" --runs 11
python3 bench/vldb/path_membership.py verify "$D" "$D/pair.json"
python3 bench/vldb/path_witness_pairs.py pressure "$D" "$D/pressure.json" \
  --baseline "$A/triplelight" --binary "$B/triplelight" --memory-mib 1 --require-coverage
python3 bench/vldb/modes.py "$D/queries" "$D/store" "$D/greedy.json" \
  --baseline "$A" --release "$B" --runs 11 --modes http --no-stats
python3 bench/vldb/path_membership.py verify "$D" "$D/greedy.json"
python3 bench/vldb/path_witness_pairs.py pressure "$D" "$D/greedy-pressure.json" \
  --baseline "$A/triplelight" --binary "$B/triplelight" --memory-mib 1 --require-coverage --no-stats
```

## Controls

The default graph has 36,864 centers and 113,994 triples. Python traverses
forward from each candidate and joins against independent edge lists. The
oracle compares typed multisets. Executor tests compare complete row order
and slices. The probe trace reports surviving input pairs before companion
fan-out and witness expansion. The enclosing path trace reports output rows.

| Cases | Default output rows | Purpose |
|---|---:|---|
| edge, subject, once | 12, 6, 6 | Either key position, reverse paths and zero-or-one |
| both, peer, hidden | 28 each | Equal and unequal arm sizes, duplicate hidden witnesses |
| reverse, scalar, disjoint | 12, 12, 0 | Inverse edge, fixed leaf and empty center intersection |
| product | 12,288 | Independent unary run with repeated ambiguous sources |
| small | 6 | Smaller domain and recovery after memory refusal |
| near, late, late_hidden | 3 each | Forward replay within its allowance, exhaustion and projected duplicates |
| hub, broad | 2,048, 1,025 | Popular source and unselective suffix |

The 512-row test predicate allows 32 labels and 512 edge visits. Both
replay controls use three labels and two reverse edge visits. The ambiguous
source has two witnesses plus 480 or 600 dead neighbors. In the latter case
the sparse probe succeeds and replay declines. The ordinary evaluation
must recover all three rows, with no partial output from the abandoned plan.

With the defaults, `--require-coverage` expects a probe on the sparse
cases and fallback on hub and broad. A leading inverse arm may need
leaf-major order, so either plan is allowed for reverse. Scaling `--items`
can change eligibility. Use a positive memory budget below the size of
the additional unfiltered four-column output. The budget applies to
query working memory and excludes the server and disk block cache.
