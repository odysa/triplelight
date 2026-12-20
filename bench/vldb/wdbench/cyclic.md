# Isolate cyclic join costs

This driver builds two small synthetic RDF graphs. It needs the
[embedded ID worker](src/main.rs), the CLI builder and Python 3.10+.
No production data or query log is involved. The cases test fixed
mechanisms. They cannot establish improvements on the full WDBench
corpus.

## Separate the changes

Use an unchanged worker at `662f63d6` as A, built with the shared
output limit. Build a fresh B for each operator on this base. Keep the
worker toolchain, features, thread count and builder fixed within each
comparison. For the COUNT extension of the suffix operator, use the
SELECT-only revision as A. Build instructions also appear in
[join_limits.md](join_limits.md).

```bash
set -eu
w=bench/vldb/wdbench
work=$(mktemp -d)
cargo build --release --locked --bin triplelight --target-dir "$work/build"
cargo build --release --locked --manifest-path "$BASE/$w/Cargo.toml" --target-dir "$work/a"
cargo build --release --locked --manifest-path "$CANDIDATE/$w/Cargo.toml" --target-dir "$work/b"
for threads in 1 4; do
    for budget in 1 8; do
        python3 "$w/cyclic.py" "$work/$SUITE-rows-$threads-$budget" \
            --builder "$work/build/release/triplelight" \
            --baseline "$work/a/release/wdbench-ids" \
            --candidate "$work/b/release/wdbench-ids" \
            --suite "$SUITE" --operation rows --threads "$threads" \
            --memory-mb "$budget" --runs 5
    done
done
```

Set `BASE` and `CANDIDATE` to absolute checkout paths. Set `SUITE`
to `suffix` or `paired` as appropriate. To measure aggregate execution
separately, use `--operation count --memory-mb 1` with a fresh output
path. All counts return one typed integer. COUNT runs the one-witness suffix
query once because its projected and full forms yield identical aggregate
queries. Each invocation requires a
new directory and keeps its generated graph, disk store and measurements.
For a short check use `--runs 1`.

## Suffix cases

```mermaid
flowchart LR
  subgraph Before
    A[Fixed prefix] --> B[Leaf bindings]
    B --> C[Intersect remaining edges for every leaf]
    C --> D[Charge and append complete rows]
  end
  subgraph After
    E[Fixed prefix] --> F{Leaf closes all incident triples}
    F -->|No| C
    F -->|Yes| G[Evaluate remaining edges once]
    G --> H[Charge copies and replace only the leaf slot]
    G --> I[COUNT multiplies exact factors]
  end
```

The 10,943-triple graph has 64 roots, each reaching a shared set of
256 leaves through two edges. An independent triangle has 32 branches
per root, of which zero, one or five rejoin their own root. All other
branches reach the next root, so a global domain check cannot decide
whether the intersection succeeds. A different order may change the
cost. The required result always includes the multiplicity of every
leaf and matching branch.

| Case | Expected row count | Property |
| --- | ---: | --- |
| `suffix-5-abxcd` | 81,920 | Five witnesses per root and leaf |
| `suffix-1-abxcd` | 16,384 | One witness per root and leaf |
| `suffix-1-acd` | 16,384 | Three projected columns, 256 copies of each distinct row |
| `suffix-0-abxcd` | 0 | Every local intersection is empty |
| `dependent-skew` | 319 | One leaf has 64 neighbors. Each of the other 255 has one |

The final control has a genuine dependency on the leaf. Sharing the
suffix there would change the answer. The five-witness case requires
81,920 × 5 × 8 bytes of logical IDs. At 1 MiB the rows operation must
refuse it. At 8 MiB both workers must produce every row.

## Paired cases

```mermaid
flowchart LR
  subgraph Before
    A[Root and first attribute] --> B[Enumerate possible partners]
    B --> C[Intersect second attributes for each partner]
  end
  subgraph After
    D[Merge source runs and unary restriction] --> E[Store one record per source and attribute pair]
    E --> F[Group record indices by attribute pair]
    F --> G[Sum squared group sizes]
    G --> H[Return COUNT or test exact output space]
    H --> I[Merge admitted partners in trie order]
  end
```

The 105,147-triple graph has 8,192 sources. Two variables may select
the same source. Each pair must have both attributes in common.
A group of `g` sources shares one attribute. Within the group, `k`
consecutive sources also share the other. A hit therefore contributes
`k` bindings for each of the 8,192 sources. Unreachable padding triples
keep the ordinary traversal order fixed.

| Cases | Expected row count | Property |
| --- | ---: | --- |
| `paired-g1-k1`, `paired-g16-k1`, `paired-g128-k1` | 8,192 each | One valid partner after varying the first fanout |
| `paired-g128-k2` | 16,384 | Two valid partners |
| `paired-g128-k8` | 65,536 | Eight valid partners |
| `projected-step1` | 19,115 | Inverse edges and repeated projected bindings |
| `projected-step2` | 5,462 | Same inverse edges with only even-numbered sources |
| `skewed-source` | 8,208 | One source has 17 second-attribute values |
| `asymmetric` | 7,680 | The second arm uses a different predicate and a shifted key |

In the projected cases the second attribute is normally shared by two
consecutive sources. Every third source has an additional binding
shared only with itself. The last two cases exercise the original
traversal on skew or a missing symmetry. The eight-partner case needs
2 MiB for the four-column output, so only that case must refuse row
materialization at 1 MiB. Both workers must complete at 8 MiB.

## Report without combining unlike outcomes

Each result in `measurements.json` identifies the binaries, input,
queries and store manifest by SHA-256. The driver sets the worker's
Rayon thread count, uses a 32 MiB cache and a 20 s deadline, and runs
four fresh processes in ABBA order. Each block repeats the fixed
sequence twice for warmup (indices −2 and −1) then `--runs` times for
measurement. The OS page cache is uncontrolled. The shared
`join_limits.exercise` routine checks all complete typed bags against
independently generated bindings and requires the same raw response
digest for a case throughout the run. A null expected answer requires
`memory_limit` on both sides. Unexpected failures, restarts and wrong
answers prevent a completed receipt.

Report per-case `ids_ns` through complete ID consumption or explicit
refusal, preserving separate tables for successful rows, counts and
refusals. `wall_ns` includes the protocol and body transfer. Neither
timer includes the Python answer check. `worker_cpu_s` includes process
startup, serialization and warmups. `peak_kib` describes the entire
worker via Linux `VmHWM`, and is null where unavailable.
