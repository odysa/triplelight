# External correctness check for the running example

PyOxigraph 0.5.13 matched all 252 training answers, including 22 empty
results. The [captured records](../../results/system-oxigraph-v1/checks.jsonl.gz)
cover 28 generated default graphs. Each row includes content hashes of
the N-Triples and SPARQL input, the engine version, status, expected
and actual typed bag digests and result cardinalities.

| Training family | Triples across four sizes | Queries | Rows |
| --- | ---: | ---: | ---: |
| Clustered | 4,663 | 36 | 4,782 |
| Interleaved | 4,663 | 36 | 4,782 |
| Sparse | 3,726 | 36 | 102 |
| Dense | 4,910 | 36 | 35,602 |
| Skew | 4,352 | 36 | 5,062 |
| Overlap | 4,515 | 36 | 3,633 |
| Disjoint | 4,620 | 36 | 202 |

The [generator](fixtures.py) emits graphs and query texts for sizes
1, 9, 23 and 257. Its oracle computes reachability by graph traversal
before projecting and expanding witness multiplicities. A [separate
test](test_fixtures.py) builds the full closure with Warshall's algorithm
and explicitly enumerates joined bags for sizes 1, 9 and 23.

The [external check](check_oxigraph.py) starts a fresh in-memory store
for each graph, checks the triple count and evaluates all nine statements
through the external SPARQL parser. SPARQL JSON canonicalization sorts
variables and serialized rows, retaining term types and duplicates. Each
COUNT contributes one row even for zero matches. Across all executions
there are 54,165 rows. The check exercises variable names on empty results,
plus paths with duplicate routes, inverse star with isolated overlapping
endpoints and repeated bindings from private witnesses. It covers only
the training grid and records no timings. The held graph family is absent.

```mermaid
flowchart LR
    subgraph Before
        A[Generated N-Triples] --> B[Graph traversal]
        A --> C[Tiny full closure]
        B --> D[Typed expected bags]
        C --> D
    end
    subgraph After
        A --> E[PyOxigraph store]
        F[Generated SPARQL] --> E
        E --> G[SPARQL JSON bags]
        D --> H[Compare and retain every outcome]
        G --> H
    end
```

Rebuild the archive stream with the pinned optional dependency and compare
it byte for byte from the root of the repository.

```sh
result=$(mktemp)
RAYON_NUM_THREADS=1 uv run --isolated --with pyoxigraph==0.5.13 python -B bench/vldb/system/check_oxigraph.py > "$result"
gzip -dc bench/results/system-oxigraph-v1/checks.jsonl.gz | cmp - "$result"
```

Without PyOxigraph, check the recorded digests against regenerated
graphs, query texts and answer bags.

```sh
python3 -B -m unittest discover -s bench/vldb/system -p test_oxigraph.py
```
