# Checking OPTIONAL multiplicity after renaming all constants

How much of a scalar COUNT comparison can we also check as a
complete bag? The [independent HDT reference](factor_hdt.md)
declines a bag above its serialization limits. We generated
a small graph for each of its 47 registered SELECT templates
so every bag and projection could be checked. None of these
generated observations counts as an additional WDBench answer.

## Before and after

```mermaid
flowchart LR
    subgraph Before
        A[Large original graph] --> B[Independent count]
        B --> C{Complete bag fits?}
        C -->|yes| D[Check terms]
        C -->|no| E[Compare length only]
    end
    subgraph After
        F[47 registered query templates] --> G[Rename IRIs consistently]
        G --> H[Four graph variants per template]
        H --> I[Explicit joins and projection]
        H --> J[Independent HDT loops]
        H --> K[ARQ and native SELECT]
        H --> L[Native factorized COUNT]
        I --> M[Compare complete bags and lengths]
        J --> M
        K --> M
        L --> M
    end
```

## Generated data and expected answers

The [generator](factor_hdt_transfer.py) assigns each template
and variant a fresh namespace. Within one template each IRI
has one replacement across all triple positions. Variable
names, repetitions, grouping and clauses stay unchanged.
Every predicate is fixed. The namespaces keep facts from
other cases invisible, so the 963 triples can share one graph.

* **Absent** adds no facts.
* **Mandatory** adds two valuations of the required variables.
* **Repeated** adds two valuations of the first OPTIONAL group
  at the first mandatory valuation and one of every later
  group there.
* **Partial** fills each group at the first valuation and
  omits the final atom of each group at the second.

These prescriptions generate sets of facts. Repeated
predicates can create other matches. Two disconnected
mandatory components can give four combinations. Even
in the mandatory variant a required atom can satisfy an
optional atom. We compute the answers from the resulting
facts each time.

For each triple pattern, scan the facts and bind every
matching variable with consistent term equality. Build the
relation for each conjunction independently by joining
compatible mappings. For every left input occurrence, emit
each compatible extension, or the original occurrence once
when none exists. Project onto required variables by dropping
the private OPTIONAL columns from every result occurrence.
This retains duplicate projections under the SPARQL
[projection rule](https://www.w3.org/TR/sparql11-query/#defn_algProjection).
All generated terms are IRIs. The separate HDT fixture
covers typed literals, language tags and blank nodes.

## Results

| Variant | Bags | Rows | Rows with unbound slots | Projections with duplicates | Excess projected rows |
|---|---:|---:|---:|---:|---:|
| Absent | 47 | 0 | 0 | 0 | 0 |
| Mandatory | 47 | 110 | 106 | 1 | 2 |
| Repeated | 47 | 187 | 53 | 47 | 79 |
| Partial | 47 | 122 | 53 | 10 | 14 |
| Total | 188 | 419 | 212 | 58 | 95 |

The [aggregate receipt](../../results/optional-hdt/transfer.json)
contains digests of the graph, generated templates, full
typed bags and projected bags. Excess counts occurrences
after the first occurrence of each distinct projected mapping.
The HDT interpreter, ARQ and native executor agreed with the
explicit computation on all 188 complete SELECT * bags.
ARQ and the native executor also agreed on all 188 SELECTs
projecting the mandatory variables only. The HDT interpreter
recognizes SELECT * only. The direct factorized COUNT was
active and exact on all 188 mirrors, including the empty
inputs. Rebuilding twice gave identical receipts.
These controls test multiplicity on the generated data.
They do not reproduce the original graph's degree distribution.

## Reproduction

Use the [verified Jena dependencies](factor_hdt.md), the
[pinned checkout](README.md), the loader at
`6970eab1b94a4c56be38da709698a2d6f0930c3f` and the embedded
worker at `09689f67fdbb7281f0d06e391067beb90e9215e9`.
Prepare the two native tool directories with their revision
and checksums as in the [worker comparison](factor_compressed_verified.md).
Only the template checkout and the included receipt hashes
are needed from WDBench. The HDT, reverse index and four-order
native snapshot are built in temporary storage from generated
triples. No original snapshot is opened.

```sh
B=bench/vldb/wdbench
P=bench/results/optional-hdt
R=bench/results/vldb-wave75
nice -n 10 python3 -B "$B/factor_hdt_transfer.py" "$CHECKOUT" "$R" \
  "$TOOL" "$LOADER" "$WORKER" "$OUT/transfer.json"
cmp "$P/transfer.json" "$OUT/transfer.json"
python3 -B -m unittest discover -s "$B" -p test_factor_hdt_transfer.py
```
