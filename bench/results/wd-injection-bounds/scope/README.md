# Nested OPTIONAL correctness packet

This diagnostic grew out of an attempted query-containment proof. A
counterexample to an unsafe proof rule also revealed different typed rows
in two older TripleLight builds. The four graphs are deliberately tiny.
These are correctness experiments, with no speed or incidence estimates.

## Geometry and outcome

The [SPARQL 1.1 LeftJoin definition](https://www.w3.org/TR/sparql11-query/#evalLeftJoin)
requires independently evaluated operands. For a minimal reproducer load
the following N-Triples into an otherwise empty graph.

```turtle
<urn:a> <urn:r> <urn:c> .
<urn:b> <urn:p> <urn:d> .
<urn:b> <urn:p> <urn:e> .
<urn:e> <urn:q> <urn:d> .
```

```sparql
SELECT * WHERE {
  ?x <urn:r> <urn:c>
  OPTIONAL {
    <urn:b> <urn:p> ?y
    OPTIONAL { ?x <urn:q> <urn:d> }
  }
}
```

The inner optional succeeds on both middle solutions with `?x=<urn:e>`.
Neither solution is compatible with `?x=<urn:a>`. The final bag must
therefore have just one mapping with `?y` unbound. Restricting `?x` to
`<urn:a>` inside the inner optional changes two successful matches into
two fallbacks. Both then join the outer solution. A similar issue can
change MINUS's test for disjoint domains. This example is a shortened
form of `nested-conflict` in [mutations.py](../../../../docs/vldb/injection/mutations.py).

```mermaid
flowchart LR
  subgraph Before
    L[Outer binding] --> P[Probe nested group with that binding]
    P --> M[Conflict turns into inner miss]
    M --> F[Two spurious rows]
  end
  subgraph Corrected
    R[Independent right operand] --> I[Two successful inner matches]
    I --> C[Compatibility with outer binding]
    C --> T[One outer fallback]
  end
  T --> V[Check complete typed bags and scalar companions]
  A[ARQ and hand or W3C answers] --> V
```

The main panel comprises 25 bag probes, including the two approved
[W3C nested optional tests](https://w3c.github.io/rdf-tests/sparql/sparql10/algebra/index.html#nested-opt-1),
and 22 separately labeled `COUNT(*)` companions for star projections.
Compare typed results after sorting variable names and row encodings,
retaining language, datatype, unbound positions and duplicates. Scalar
comparisons include the integer literal value, so two one-row replies can
differ. The original eight-probe [exploration](nested-historical.json)
is a subset of the 47, never a second independent sample.

| Engine and code | Interface | Matches | Differences |
|---|---|---:|---:|
| ARQ 4.3.2 | in-memory model | 47 | 0 |
| `6970eab1b94a4c56be38da709698a2d6f0930c3f` | HTTP / IDs / owned, each | 30 | 17 |
| `03cd429ad75f5120386414fb57d1bf4e54f81444` | debug in-memory CLI | 30 | 17 |
| `4f8e296d3c7aba9f972e68018217c4f593dc7f16` precommit source | debug in-memory CLI | 47 | 0 |
| `4f8e296d3c7aba9f972e68018217c4f593dc7f16` | release IDs / owned, each | 47 | 0 |

Older outputs agree with one another, including all 17 disagreements
with the hand and ARQ references. These comprise conflict, two omitted
groups, ordinary nested join, UNION, disjoint and intersecting MINUS,
[W3C nested-opt-1](https://w3c.github.io/rdf-tests/sparql/sparql10/algebra/index.html#nested-opt-1),
another nested conflict, their eight scalar companions, and an outer
projection. The W3C flat control and its scalar agree. [native-main.json](native-main.json)
includes observed synthetic rows on every discrepancy, and pinned
query, graph and typed answer digests for W3C inputs. [arq.json](arq.json),
[native-fixed.json](native-fixed.json), [disk-historical.json](disk-historical.json)
and [fixed-embedded.json](fixed-embedded.json) contain the other receipts.

Two build issues occurred. The first Rust 1.100.0 attempt scoped
`certainly_bound` too narrowly. Moving the helper to the shared
`scope.rs` made the original check compile. The corrected debug binary
was built from that source immediately before the commit. Its SHA-256
is `83fa6e9c47aeae679e3ba1c03e401be5812881843a64afcc8ada99a7c5019963`.
The first release CLI lacked `--features server`. Both embedded workers
ran on the first graph before the HTTP startup failure aborted collection.
No partial successes are counted. [startup.json](startup.json) records
the stderr and binary checksums. Both embedded workers then ran on all
graphs from fresh stores using the explicit `--embedded` option.

## Additional proof mutations

[mutations.json](mutations.json) holds 18 pairs of tiny source and target
queries with the proposed count inequality. Seventeen pairs refute a
weakened premise. Examples drop a sequence witness, introduce DISTINCT,
reverse a link, collapse alternatives, or multiply dependent factors.
Plain projection preserves duplicates and serves as a positive control.
These paired probes overlap the later nested tests.

* In-memory TripleLight `6970eab1` agrees with the expected counts except
  on `nested-conflict` and `two-omissions`. Both targets return two
  rather than one.
* ARQ 4.3.2's in-memory model differs on `term-lexical` and
  `predicate-only`. A term-level interpretation distinguishes `"01"`
  from `"1"` with the same integer datatype. A variable-variable zero-step
  path uses active subjects and objects, so a predicate-only term cannot
  supply the identity. In each case the target returns one row where
  the fixture predicts zero. See [RDF term equality](https://www.w3.org/TR/rdf11-concepts/#section-Graph-Literal)
  and [property path evaluation](https://www.w3.org/TR/sparql11-query/#propertyPathPatterns).
  Model loading and evaluation are bundled. These observations alone
  cannot attribute a cause, or implicate a different ARQ backend.

## Replay

Run at the checkout root. Use the [pinned tool](../../wdbench-hdt-tail/registration.json)
as `tool`, with all 32 jars in `$tool/lib` and the JDK on PATH. Set
`scratch` to a fresh directory. The `old` and `fixed` release folders
each contain `revision` with the full source hash, `triplelight`,
`wdbench-ids`, `wdbench-owned` and `checksums` from
`shasum -a 256 revision triplelight wdbench-ids wdbench-owned`.
Use `cargo +1.100.0 build --locked --release --features server` in the
engine checkout for a full CLI and `cargo +1.100.0 build --locked --release --features owned --bin wdbench-ids --bin wdbench-owned`
in `bench/vldb/wdbench`. Generated executable digests are host dependent.
Disk builds use the external builder with a 256 MiB advisory budget and
one loader. Worker options include an 8 MiB cache, 128 MiB query budget,
5 s timeout, 3 s grace, 8 MiB result budget and 100,000 row limit.
No optional engine knobs are set. The in-memory CLI uses a fresh process
per query with a 15 s timeout. The Java worker uses one active processor,
serial GC, a 768 MiB heap and 5 s query timeout.

```bash
set -eu
export RAYON_NUM_THREADS=1
work="$scratch/scope"
mkdir -p "$work/w3c"
pin=56076c0efec4c353efcae2971be8f6005294ac64
source="https://raw.githubusercontent.com/w3c/rdf-tests/$pin/sparql/sparql10/algebra"
while read -r hash file; do
    curl --fail --location "$source/$file" --output "$work/w3c/$file"
done < bench/results/wd-injection-bounds/w3c.sha
python3 -B -m docs.vldb.injection.mutations "$old/triplelight" "$tool" "$work/pairs" > "$work/pairs.json"
python3 -B -m docs.vldb.injection.nested "$old" "$work/early" --w3c "$work/w3c" > "$work/early.json"
run_scope() {
    python3 -B -m docs.vldb.injection.scope_probe "$work/$1" --w3c "$work/w3c" "$2" "$3" > "$work/$1.json"
}
run_scope arq --arq "$tool"
run_scope native-main --binary "$before_debug_cli"
run_scope native-fixed --binary "$after_debug_cli"
run_scope disk-historical --release "$old"
run_scope fixed-embedded --embedded "$fixed"
python3 -B -m unittest docs.vldb.injection.test_scope
```

The W3C materials remain upstream. [The pinned inventory](../w3c.sha)
verifies all six original files before any query is read. The runner
normalizes query whitespace and checks the original XML solutions.
Derived count queries are local companions, not W3C tests.
