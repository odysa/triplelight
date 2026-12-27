# Sparse COUNT inputs

Recreate the exact synthetic workload for the [sparse peer comparison](../../results/sparse-peer-01/). The kit generates one N-Triples graph, 15 SPARQL SELECT queries, typed expected results and a manifest. It needs Python 3.12 and the standard library. It runs offline and does not start an RDF engine.

For new measurements see the [Rust, Python and HTTP workers](methods/README.md).
The [comparison guide](../../../docs/competitors.md#sparse-count-with-oxigraph) separates
all three interfaces and accounts for the failed HTTP launch.

## Generate and check

Run these commands in this directory. Choose a fresh output directory. The generator refuses to overwrite an existing one.

```sh
python3 -IBS generate.py
python3 -IBS generate.py --out sparse-input
python3 -IBS generate.py --check sparse-input
python3 -IBS test_generate.py
```

The first command checks the construction, all counts and the registered manifest digest in memory. The write command creates 18 files and reads each back. The check command compares all 18 files byte for byte. The tests parse the serialized triples and query patterns independently, then count how many subjects contain each value.

To check an engine's responses, save each SPARQL Results JSON document in a separate directory under its query stem. For example, `q-holes.rq` needs `q-holes.json`.

```sh
python3 -IBS generate.py --check sparse-input --answers responses
```

Each result must bind only `?n` in exactly one row, using the canonical decimal string for an `xsd:integer` literal. The checker rejects duplicate JSON keys, alternate datatypes, missing answers and incorrect values. Both zero-count queries must return a row. The graph admission check is separate and expects 53,375 triples.

## Construction and counts

The graph contains 27 subjects and a single predicate. Each of the first 26 subjects has eight frames of 256 distinct, increasing integer objects. The last subject has the integers 1 through 127. This gives 26 × 8 × 256 + 127 = 53,375 triples. All terms come from the generator.

Each pattern joins on the same object variable. Within a subject every object occurs once, so the count is the cardinality of the intersection of the participating integer sets. For the pure progressions, steps 6 and 8 meet every 24 integers, giving 64 matches per frame and 512 overall. The rare and defeat constructions have identical values on this eight-frame fixture and use distinct subjects. The 15 query texts are distinct.

Use `plan.json`'s `order` array for a forward sweep and its exact reverse for a reverse sweep. The table gives the forward order, subject suffixes and exact counts checked against the retained Apache Jena ARQ 5.4.0 responses.

| Index | Query stem | Subjects | Count |
|---|---|---|---|
| 1 | q-holes | 000, 001 | 504 |
| 2 | q-sparse-native | 002, 003 | 512 |
| 3 | q-mix | 004, 005 | 469 |
| 4 | q-early | 006, 007 | 240 |
| 5 | q-late | 008, 009 | 512 |
| 6 | q-rare | 010, 011 | 505 |
| 7 | q-defeat | 012, 013 | 505 |
| 8 | q-hidden | 014, 015 | 504 |
| 9 | q-sealed | 016, 017 | 320 |
| 10 | q-gap | 018, 019 | 0 |
| 11 | q-residue | 020, 021 | 0 |
| 12 | q-irregular | 022, 023 | 182 |
| 13 | q-pure | 024, 025 | 512 |
| 14 | q-small | 000, 026 | 22 |
| 15 | q-three | 000, 001, 025 | 504 |

## Input identity

| File | SHA-256 |
|---|---|
| `graph.nt` (3,947,080 bytes) | `1d3dfe1e25e0a34b1348bb67e1153bdab28a41e75b8b4047a9b70a4725fdd326` |
| `expected.json` | `aef2d16a802cbb01fd39e79049341d4db07c0496d7ac66f144bf6c70868117bc` |
| `plan.json` | `d5c3feb7a1592543d0febf71ccdde5225e32eba8420ee5e04c093d533304c36a` |

The manifest binds the graph, every query file, expected results, order and subject sizes. Its `source` field retains the original generator's digest for byte identity. This standalone implementation specializes the formulas to the registered eight-frame scale. The expected results are computed by set intersection. Canonicalizing all 15 archived ARQ results under their query stems gave the same bytes as `expected.json`. No Java installation or archived graph is needed to generate the fixture.
