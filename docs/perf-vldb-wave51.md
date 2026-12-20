# Wave 51 · Repeated endpoints in property paths

A query such as `?x :p+ ?x` asks which vertices lie on a directed
cycle. A self-loop counts. On a ring of 320 vertices the full positive
closure contains 102,400 ordered pairs. Only 320 qualify. At a 1 MiB
query budget, computing the diagonal directly let both the forward and
inverse queries return all 320 answers.

```mermaid
flowchart TD
  subgraph Before
    A[Unbound path endpoints] --> B[Enumerate reachable pairs]
    B --> C[Keep equal endpoints]
  end
  subgraph After
    D[One incoming row with a repeated free endpoint] --> E{Path}
    E -->|Zero or more, or optional| F[Distinct subjects and objects]
    E -->|Positive single link| G[Intersect subject and object IDs]
    G --> H[Find cyclic components by ordered seeks]
    H --> I[Restore first occurrence order]
    E -->|Other| B
  end
```

Every member of a directed cycle occurs in both endpoint domains.
The positive-link operator intersects those ordered domains and runs
an iterative [Tarjan search](https://doi.org/10.1137/0201010) over
candidate IDs. Once the current lowlink reaches the search root,
a successor index lets it skip already visited ranks. It checks the
root for a self-loop before skipping. The search keeps one mark per
candidate and two stacks bounded by the candidate count. It seeks
edges directly and stores only the qualifying IDs. If the search workspace would exceed its budget,
the evaluator can fall back to ordinary traversal.

An inverse step needs the earliest incoming edge for each qualifying
object, including predecessors outside the candidate set. An outer
inverse only swaps equal columns. Zero-or-more and optional paths
contribute the active graph's subject and object domain once, even
for an absent link. The [controls](../bench/vldb/path_diagonal.md)
explain the eligibility and ordering rules.

## Complete results

The [four reports](../bench/results/vldb-wave51/) compare `a421b583`
with `03143b7e`. The latter includes a witness-replay reservation
change for joined paths. These isolated single-path queries do not use
that join. The integrated tree at `9c1b47a5` retains the measured
cycle search and contains later changes to joined path handling. The
fixture has 2,666 triples. Each cell sums milliseconds
over the indicated queries. For each query and binary we average the
two process medians from an ABBA sequence. Every process performs two
warmups and 11 timed calls per query. HTTP includes draining the body.
The Rust timers include walking every returned row. They exclude
verification, serialization and result destruction. The ID-mode timer
also excludes decoding.

| Cases | Rayon threads | HTTP A → B | Owned terms A → B | IDs A → B |
|---|---:|---:|---:|---:|
| All 12 | 1 | 42.009 → 6.108 | 39.680 → 1.152 | 39.531 → 1.122 |
| All 12 | 4 | 39.518 → 6.502 | 37.972 → 1.541 | 37.411 → 1.095 |
| Nine positive closures | 1 | 14.923 → 4.144 | 11.552 → 0.495 | 11.464 → 0.662 |
| Nine positive closures | 4 | 12.751 → 4.319 | 9.989 → 0.706 | 9.662 → 0.492 |

The identity shortcuts account for much of the overall reduction.
At four threads the nullable alternative alone fell from 22.953 to
0.745 ms over HTTP. The positive-closure subset excludes all three
identity shortcuts. It includes cycles, an acyclic chain, disjoint
domains, self-loops and an absent predicate. The four-thread ring
fell from 2.422 to 0.056 ms for IDs, while self-loops fell from
0.127 to 0.075 ms.

Of the 72 combinations of query, mode and thread count, two slowed down.
The absent-predicate query with owned results rose from
5.302 to 5.414 µs at one thread and from 5.427 to 10.678 µs at four.
Both four-thread candidate process medians exceeded both baseline
medians. Two starts per binary and one small synthetic graph limit
generalization. Large-graph scaling and comparisons
with other engines remain open.

## Correctness and pressure

Every timed answer matched a [Python oracle](../bench/results/vldb-wave51/oracle.json) that checks each source
independently or enumerates the graph domain. These checks compare
typed bags. Separate Rust tests check first-occurrence order and
slices, and compare cycle search with transitive closure on all
65,536 directed graphs on four vertices.

The pressure tests used separate traced servers with a 1 MiB working
memory limit. Both thread settings gave the same outcomes. A answered
8 of 12, refusing the forward and inverse rings, forward mixed graph
and zero-or-more ring. B answered all 12. Its traces show nine
`path-cycles` plans and three `path-identity` plans. Both servers
refused the full two-variable ring query with a memory-specific HTTP
503, then answered the self-loop query again. The limit covers query
working memory. These receipts do not measure peak process RSS.

## Reproduce

One n2-highmem-4 Linux boot, shared with
[Wave 43](perf-vldb-wave43.md), release builds, statistics enabled
and a 6,144 MiB disk cache target. From a clone containing both
revisions, use separate release directories. The baseline builds the
four-order store read by both versions.

```sh
set -eu
work=$(mktemp -d)
git worktree add --detach "$work/a" a421b583f27c1a0478c4c92c5c321f033e3f0a30
git worktree add --detach "$work/b" 03143b7e2fcb6c7ae20982d607240446e24e2f67
for rev in a b; do
  (cd "$work/$rev" && cargo build --locked --release --features server \
    --target-dir "$work/build-$rev" --bin triplelight --example embedded_bench)
done
A="$work/build-a/release"
B="$work/build-b/release"
cd "$work/b"
python3 -m unittest bench.vldb.test_path_diagonal bench.vldb.test_path_producers
for t in 1 4; do
  export RAYON_NUM_THREADS=$t
  D="$work/data-$t"
  python3 bench/vldb/path_diagonal.py prepare "$D" --binary "$A/triplelight"
  python3 bench/vldb/modes.py "$D/queries" "$D/store" "$work/modes-$t.json" \
    --baseline "$A" --release "$B" --runs 11
  python3 bench/vldb/path_membership.py verify "$D" "$work/modes-$t.json"
  python3 bench/vldb/mode_summary.py "$D/queries" "$work/modes-$t.json"
  python3 bench/vldb/path_diagonal.py pressure "$D" "$work/pressure-$t.json" \
    --baseline "$A/triplelight" --binary "$B/triplelight" \
    --memory-mib 1 --require-coverage
done
```
