# Scope under duplicate and partial bindings

This follow-up to the [47-probe packet](../scope/README.md) isolates
what changes when a join's incoming mappings include duplicates, conflicts
or missing fields. The [plan](plan.json) and [generator](../../../../docs/vldb/injection/matrix.py)
fix the six-triple graph, right-side denotations and expected typed bags.
The local expected-series digest was computed before observing engine
results. Optimizer interventions and empty-graph reductions are exploratory.

## Experimental design

The inputs are seven left `VALUES` bags including repeated rows, `UNDEF`,
compatible bindings, conflicting bindings and mixtures. Each is crossed
with 24 small right operands under JOIN, OPTIONAL and MINUS. The right
operands include nested left joins, overlapping UNION, MINUS with shared
or disjoint variables, successful and error BIND, locally evaluated
FILTER and EXISTS, projected subqueries, DISTINCT and deterministic
ORDER BY with LIMIT and OFFSET. Each input also has two filters at the
root of OPTIONAL and four correlated EXISTS or NOT EXISTS conditions.
We retain every `SELECT` and a separate `COUNT(*)` companion. This yields
$7(24\cdot3+6)=546$ bag questions and 546 scalar questions. The expected
bags contain 1,362 rows, including 68 empty results. The largest has 16 rows.

```mermaid
flowchart LR
  subgraph Before
    B[Six triples] --> A[One query against a model]
    A --> O[Observed result]
  end
  subgraph Added
    R[24 independent right operands] --> C[Compatibility and shared-domain tests]
    L[7 left bags] --> C
    C --> E[Expected bag and count]
    R --> I[Check each right bag alone]
    G[Same 1092 requests] --> D[ARQ default]
    G --> N[Index strategy off]
    G --> S[Optimizer off]
    G --> F[Algebra reference]
    G --> X[PyOxigraph and TripleLight]
  end
  D & N & S & F & X & E --> Y[Preserve every disagreement]
```

[SPARQL algebra](https://www.w3.org/TR/sparql11-query/#sparqlAlgebra)
evaluates each operand with its own scope. For each left mapping, the
reference enumerates every right mapping equal on their shared bound
variables. JOIN keeps every such union. OPTIONAL contributes the left
mapping once if none survive. MINUS removes it only on a compatible pair
with a nonempty shared domain. Missing bindings are absent from that
domain. A FILTER at the root of OPTIONAL applies to the merged candidate.
An extra nested group keeps a local filter inside that group. In the
standalone EXISTS probes, a bound left variable is substituted into a
single triple pattern. An unbound slot leaves that variable free. For
sliced subqueries the chosen `?y` values are distinct IRIs in a total
order, or the LIMIT is zero.

All 24 right operands also run independently under all four ARQ settings.
This checks the hand-specified denotations separately from the outer
composition. Each comparison includes projected variable names, unbound
slots, RDF term kinds, datatype, lexical forms and duplicate multiplicities.
Scalar equality includes the typed numerical value, not just a row count.

## Pinned outcomes

| Evaluator | Exact matches / 1,092 | Bag differences | Scalar differences |
|---|---:|---:|---:|
| ARQ 4.3.2 default model | 1,015 | 42 | 35 |
| ARQ 4.3.2, only `ARQ.optIndexJoinStrategy` off | 1,092 | 0 | 0 |
| ARQ 4.3.2, optimizer disabled | 1,092 | 0 | 0 |
| ARQ 4.3.2, `Algebra.execRef(Algebra.compile(q), model)` | 1,092 | 0 | 0 |
| PyOxigraph 0.5.13, default store | 1,092 | 0 | 0 |
| TripleLight `6970eab1`, each HTTP / IDs / owned | 962 | 67 | 63 |
| TripleLight `4f8e296d3`, each IDs / owned | 1,092 | 0 | 0 |

The initial [ARQ run](arq.json.gz) and the additional default JVM in the
[settings study](switches.json.gz) agree on the entire ordered series.
All four ARQ settings match every isolated right operand. Altering one
setting eliminates every recorded default discrepancy on this matrix.
It establishes sensitivity to that setting on the pinned in-memory
model. The matrix cannot identify a unique internal implementation cause
or estimate behavior in WDBench, on another backend or in another version.
The alternative ARQ settings share code and data. The direct algebra,
independent Python bag construction, PyOxigraph and TripleLight checks
have different dependencies.

| ARQ default context | Bag differences | Scalar differences |
|---|---:|---:|
| JOIN → projected DISTINCT | 2 | 2 |
| JOIN → DISTINCT retaining `?x` | 4 | 4 |
| JOIN → local EXISTS | 5 | 5 |
| JOIN → local NOT EXISTS | 5 | 5 |
| JOIN → locally filtered partial table | 6 | 6 |
| JOIN → filling an unbound field by OPTIONAL | 5 | 5 |
| JOIN → nested join conflict | 4 | 4 |
| OPTIONAL → filling an unbound field | 5 | 4 |
| OPTIONAL → local BIND | 6 | 0 |

For instance, binding an unbound field too early changes a BIND expression
testing `BOUND` even when the row count is unchanged. Seven of the 42
disputed bag probes have an agreeing scalar companion. No ARQ difference
occurred in an outer MINUS or standalone correlated EXISTS case. The older
TripleLight differences comprise 70 JOIN and 60 OPTIONAL requests. They
include 67 disputed bag probes, four with an agreeing count. The two
disagreement sets differ. The successful embedded run on `4f8e296d3`
used a release without a server. Its earlier [HTTP startup failure](../scope/startup.json)
belongs to the smaller packet. There is no 1,092-query HTTP result for
that binary.

## Empty-graph reductions

[empty-arq.json](empty-arq.json) includes the full reduced text,
hand-computed answers, all settings and every disagreement. These six
post hoc questions are a separate set. One needs no stored triples.

```sparql
SELECT ?x ?y WHERE {
  VALUES ?x { <urn:a> <urn:a> }
  { SELECT DISTINCT ?y WHERE { VALUES ?y { <urn:b> } } }
}
```

The right subquery has one row. Both equal left solutions join it.
The expected result contains `(<urn:a>, <urn:b>)` twice. The pinned
default model emits that row once. The separate reference, index-strategy
off and optimizer-off runs each emit two. Another pair moves a filter
between a group and its outer context.

```sparql
SELECT ?x WHERE {
  VALUES ?x { <urn:a> }
  { VALUES ?x { UNDEF } FILTER(!BOUND(?x)) }
}
```

Here the local filter sees an empty mapping and accepts it. Joining
gives one row. Removing the inner braces applies the filter after joining,
so it sees the bound term and returns no rows. Default ARQ gives the
opposite sizes in this reduced pair. In total five of the six reduced
questions differ in default ARQ, two differ on the historical
`6970eab1` CLI, and all six match on each of the other ARQ settings,
PyOxigraph and the `4f8e296d3` CLI. These are reduced examples, without
a claim of minimality.

## Evidence and replay

[queries.json.gz](queries.json.gz) contains every label, single-line query
and expected JSON answer. For each setting we commit the complete ordered
series of statuses and typed digests. Exact matches reuse the corresponding
reference digest. Every difference also has its complete observed body.
[Historical native](historical.json.gz), [corrected embedded](fixed-embedded.json)
and [Oxigraph](oxigraph.json) receipts use the same ordering.
[The archive reader](../../../../docs/vldb/injection/matrix_archive.py)
reconstructs every cell, checks ordered SHA-256 commitments and expands
the matrix as JSON Lines. Equivalence is unordered within each complete
typed bag. These are local diagnostics with no performance claims.

Use the source root, Java jars and release folders from
[the first packet](../scope/README.md#replay). Each command needs new
scratch space. ARQ runs in fresh serial JVMs, one per setting with a
768 MiB heap. The direct algebra reference has a 120 s process limit
for this tiny batch, the regular model has an additional 5 s per request.
Worker limits match the first packet, including a 128 MiB query budget.

```bash
set -eu
export RAYON_NUM_THREADS=1
out="$scratch/matrix"
mkdir -p "$out"
base=bench/results/wd-injection-bounds/matrix
python3 -B -m docs.vldb.injection.matrix | cmp - "$base/plan.json"
python3 -B -m docs.vldb.injection.matrix_probe "$out/arq" --arq "$tool" > "$out/arq.json"
python3 -B -m docs.vldb.injection.matrix_arq "$tool" "$out/switches" > "$out/switches.json"
uv run --isolated --with pyoxigraph==0.5.13 python -B -m docs.vldb.injection.matrix_probe "$out/ox" --oxigraph > "$out/ox.json"
python3 -B -m docs.vldb.injection.matrix_probe "$out/historical" --release "$old" > "$out/historical.json"
python3 -B -m docs.vldb.injection.matrix_probe "$out/corrected" --embedded "$fixed" > "$out/fixed.json"
python3 -B -m docs.vldb.injection.minimal "$tool" "$out/reduced" > "$out/empty-arq.json"
uv run --isolated --with pyoxigraph==0.5.13 python -B -m docs.vldb.injection.minimal "$out/empty-ox" > "$out/empty-ox.json"
python3 -B -m docs.vldb.injection.minimal "$out/old" --binary "$old/triplelight" > "$out/empty-old.json"
python3 -B -m docs.vldb.injection.minimal "$out/fixed" --binary "$fixed/triplelight" > "$out/empty-fixed.json"
python3 -B -m docs.vldb.injection.matrix_archive "$base/switches.json.gz" > "$out/rows.jsonl"
python3 -B -m docs.vldb.injection.matrix_archive "$out/switches.json" | cmp - "$out/rows.jsonl"
python3 -B -m unittest docs.vldb.injection.test_matrix
shasum -a 256 -c "$base/SHA256SUMS"
```

Use `--release` on a full build with server support for an additional
three-interface comparison. Leave each earlier receipt unchanged.
