# Fresh terms inside a join operand

A binding expression can have no free variables yet still be sensitive
to evaluation scope. Counting distinct generated terms makes that effect
observable without comparing unstable UUID strings or blank-node labels.
This question follows the [deterministic matrix](../matrix/README.md)
and does not occur in the original WDBench projections.

## Reproducer on an empty graph

```sparql
SELECT (COUNT(DISTINCT ?u) AS ?n) WHERE {
  VALUES ?x { <urn:a> <urn:a> }
  { BIND(UUID() AS ?u) }
}
```

By [SPARQL 1.1 evaluation of Join, LeftJoin and Extend](https://www.w3.org/TR/sparql11-query/#sparqlAlgebra),
the right group extends a single empty mapping. Its one generated term
joins both equal left solutions. The bag has two rows but the distinct
count must be one. Moving BIND outside the right group would instead
apply it to two rows. This test also fails in the older native releases
when an OPTIONAL right operand hides the binding behind a projection.

```sparql
SELECT (COUNT(DISTINCT ?u) AS ?n) WHERE {
  VALUES ?x { <urn:a> <urn:b> }
  OPTIONAL { SELECT ?u WHERE { BIND(UUID() AS ?u) } }
}
```

```mermaid
flowchart LR
  subgraph Before
    L[Two outer occurrences] --> R[Run independent expression per outer row]
    R --> D[Two different terms]
  end
  subgraph Reference
    I[One empty input solution] --> B[Allocate one term in the right operand]
    B --> J[Join with both outer occurrences]
    J --> S[One distinct term]
  end
  D --> C[Compare typed counts]
  S --> C
```

We use [UUID and STRUUID](https://www.w3.org/TR/sparql11-query/#func-uuid)
and [both BNODE forms](https://www.w3.org/TR/sparql11-query/#func-bnode).
For `BNODE("k")` the same label denotes the same blank node within a
solution, and different solutions allocate different nodes. The two-row
right-side and flat controls use different mappings. In the duplicate
left experiment the right operand has only one solution. We make no
assumption about comparing fresh terms across queries.

## Results

The [first eight CLI probes](first-eight.json) on `5fb726bc8` led to
the 48-query follow-up and remain a subset. Each constructor runs in
12 shapes. Under both JOIN and OPTIONAL we vary equal versus unequal
outer bindings, one versus two or zero right rows, and projection of
the right binding. A flat expression and reversed order complete the
controls. The [full diagnostic](diagnostic.json) contains all texts,
expected typed counts and differences. Repeating the entire experiment
gave byte-identical receipts.

| Evaluator | Matches / 48 | Differences |
|---|---:|---:|
| ARQ 4.3.2 default model | 36 | 12 |
| ARQ 4.3.2 index join strategy off | 48 | 0 |
| ARQ 4.3.2 optimizer disabled | 48 | 0 |
| ARQ 4.3.2 direct algebra reference | 48 | 0 |
| PyOxigraph 0.5.13 | 45 | 3 |
| TripleLight `6970eab1` in-memory and each HTTP / IDs / owned | 20 | 28 |
| TripleLight `5fb726bc8` in-memory | 20 | 28 |
| TripleLight `21b20ce9b` each HTTP / IDs / owned | 20 | 28 |

All 12 default ARQ differences involve OPTIONAL. PyOxigraph differs
only for `BNODE("k")` on the flat two-solution and both two-row right
cases, returning one in place of two. The historical native discrepancies
comprise 12 JOIN cases and 16 OPTIONAL cases. In the additional four
OPTIONAL cases the right expression sits inside a projection. Independent
evaluation per *probe* can still duplicate a generated term even when
local names remain hidden. No difference in ordinary binding counts
would expose this effect. These diagnostics identify affected versions
and cases. They do not establish a cause in an external evaluator or
measure performance.

The CLI and external reference probes run on the empty graph.
[The disk receipt](historical-disk.json) uses the existing six-triple
synthetic fixture to exercise the worker protocol. None of the queries
contains an RDF graph lookup. No actual generated identifiers enter
the answer comparison. The [structural release replay](structural.json)
agrees with the historical disk run on every result, including all
28 discrepancies per interface. It uses the same six triples and limits.
Original native executable hashes, jar digests and the earlier scope packet
remain unchanged.

## Independent right operand

At `474dde0c41a6da0a47fcd615e8b4559ccaf54444` all 48 controls agree
per interface with the [reference sequence](volatile.json). The same
release [preserves the deterministic cases](../integrated/README.md).
A projected subquery can hide the names of outer variables and still
evaluate a fresh expression too many times. Evaluating the inner bag
once before matching preserves the generated term across copies. Moving
the expression to the outer group must instead produce a fresh result
per mapping. These cardinality tests use counts of terms and their
distinct values. They cannot verify the randomness of an identifier.

## Replay

Use the [tool and releases from the earlier panel](../scope/README.md#replay)
with a fresh `work` directory. In the diagnostic, `native0` is the CLI
from `6970eab1b94a4c56be38da709698a2d6f0930c3f` and `native1` is
from `5fb726bc8dbf9309d6bd26a6edef24455a36da2e`. Ordered query and
expected-count SHA-256 is
`d28499585033c0d0694c3d7c62cdaf8ce10afb145778d326eafdef556bc2a734`.
The evaluation settings use the same helper and limits as the
[compatibility study](../matrix/README.md).
Set `structural` to the full server-enabled
`21b20ce9b388f4c7cdcbf27126a7e0c0274c3597` release.

```bash
set -eu
export RAYON_NUM_THREADS=1
uv run --isolated --with pyoxigraph==0.5.13 python -B -m docs.vldb.injection.fresh_terms \
    "$tool" "$work/fresh" "$old/triplelight" "$revised/triplelight" > "$work/diagnostic.json"
python3 -B -m docs.vldb.injection.fresh_probe "$work/disk" --release "$old" > "$work/disk.json"
python3 -B -m docs.vldb.injection.fresh_probe "$work/structural" --release "$structural" > "$work/structural.json"
python3 -B -m docs.vldb.injection.fresh_probe "$work/single" --binary "$revised/triplelight" > "$work/cli.json"
# Set volatile to the fourth server-enabled release above.
python3 -B -m docs.vldb.injection.fresh_probe "$work/volatile" --release "$volatile" > "$work/volatile.json"
python3 -B -m unittest docs.vldb.injection.test_fresh
shasum -a 256 -c bench/results/wd-injection-bounds/fresh/SHA256SUMS
```
