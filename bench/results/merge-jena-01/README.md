# Independent answer check for the merge experiments

**All 3,036 recorded assignments agree with Apache Jena ARQ 5.4.0.** The comparison covers 16,368 ordered rows and 49,104 RDF terms. There are **four distinct queries on one synthetic graph**. Jena evaluated each once after the experiments. Repeated requests test agreement across modes, policies and cache states. They do not give 3,036 independent tests of SPARQL semantics.

| Released experiment | Rust ID | Rust owned | HTTP | Before | Timed | After | Matched |
|---|---:|---:|---:|---:|---:|---:|---:|
| [Request](../merge-request-01/README.md) | 336 | 336 | 336 | 72 | 864 | 72 | 1,008 |
| [Crossover](../merge-crossover-01/README.md) | 1,056 | 0 | 0 | 144 | 768 | 144 | 1,056 |
| [Capacity](../merge-capacity-01/README.md) | 972 | 0 | 0 | 54 | 864 | 54 | 972 |
| **Total** | **2,364** | **336** | **336** | **270** | **2,496** | **270** | **3,036** |

The mode columns and phase columns each partition the same assignments. [Coverage](coverage.tsv) breaks them down by query. The [ordered answers](answers.tsv) list every returned country IRI and the exact lexical forms of the two `xsd:integer` counts.

| Query | Assignments | Countries | Products per country | Distinct makers per country |
|---|---:|---|---:|---:|
| [types4](queries/types4.rq) | 728 | All ten | 4,400 | 1,100 |
| [types3](queries/types3.rq) | 532 | All ten | 3,300 | 1,100 |
| [feature7](queries/feature7.rq) | 1,560 | CA, US | 22,000 | 275 |
| [feature3](queries/feature3.rq) | 216 | CH, DE, GB | 22,000 | 275 |

## Verify the recorded answers offline

Keep all four packets next to one another under `bench/results`. From this directory run either command with a standard CPython installation including `lzma`. Verification reads the public files only. It uses no Java, graph files, engine, Python packages or network access.

```bash
PYTHON=python3.12 bash verify.sh
PYTHON=python3.14 bash verify.sh
```

[Verification](verify.py) checks the local inventory and the [33 input commitments](inputs.sha256) relative to `bench/results`. These pin precisely the consumed files in the three neighboring packets. Their own verifiers cover the wider acquisition and performance claims. Use `--results DIR` to specify another parent directory of those three packets.

1. Restore the original Jena JSON by decompressing [each body](capture/answers). Check the [source manifest](source.sha256) and the original [capture manifest](capture.sha256) against their pinned digests. The latter uses logical names. `Supplier.java` and `source.sha256` are at packet root, `answers/*.srj` are stored losslessly as `capture/answers/*.srj.gz`, and the other files are in `capture/`. Check both [exits](capture/exit.tsv), all seven [ledger](capture/ledger.tsv) lines, body lengths and byte hashes. The [Java log](capture/java.stderr) records the missing SLF4J provider warning.
2. Check the two [graph](../merge-request-01/source/graph.json) [receipts](../merge-crossover-01/source/graph.json) and three store commitments. For each pinned multiline template, strip each line and join lines with one ASCII space, exactly as in acquisition. The four templates have no comments or strings sensitive to this folding. Compare the result byte for byte with the Jena query. Match every assignment to one session turn and check the sent digest. The request experiment hashes the query directly. Crossover and capacity prepend the policy byte and one tab, outside the SPARQL text.
3. Require a successful reply, matching worker receipt and committed body for each assignment. All 56 HTTP processes record expected SIGTERM shutdown after their replies. All 788 embedded workers record zero exit. Decode the raw TripleLight JSON and Jena JSON separately. Reject duplicate keys, unexpected fields, unbound variables, incorrect datatypes and non-string lexical forms. Compare projected variable order and the entire binding sequence including multiplicity, IRI strings, literal spellings and datatypes. JSON indentation and object key order have no significance. No sorting or numeric conversion occurs before equality. Recompute the recorded order and bag digests as additional checks.
4. Require that no session turn remains unmatched and rebuild both TSV files in memory. [Mutation tests](tests.py) exercise damaged captures, terms, headers, row order, multiplicity, query bytes, frames, failed replies, body commitments, digests and omitted or repeated assignments.

To check four additional uncompressed result files named `types4.srj`, `feature7.srj`, `types3.srj` and `feature3.srj` in an otherwise empty directory, run `bash verify.sh --answers DIR`. For those additional files the verifier checks answer equality only. File provenance requires a separate record of the run.

## Why the projection is exact

[Supplier.java](Supplier.java) reads all **13,974,446,481 uncompressed N-Triples bytes** with strict RIOT parsing and checks the SHA-256 and predicate census. It builds a same-term RDF graph for the four predicates used anywhere in the queries. It receives no TripleLight code, answer values or expected country lists.

| Input statements | Count |
|---|---:|
| `rdf:type` | 880,080 |
| `bsbm:productFeature` | 2,596,000 |
| `bsbm:producer` | 880,000 |
| `bsbm:country` | 121,000 |
| All other predicates | 96,800,000 |
| **Total** | **101,277,080** |

Call the full default graph G and the retained graph H. H contains 4,477,080 distinct triples. Every triple pattern in these four queries has a constant predicate in the retained set. Every match in G therefore survives in H, and every match in H is a match in G since H is a subset. This preserves the full solution multiset for each pattern. The same inputs to the `IN` filters, joins and nested projections yield the same multisets, including repeated products. Grouping by country and applying `COUNT` and `COUNT(DISTINCT ...)` therefore yield the same groups and counts. Each country IRI identifies one output row, so `ORDER BY ?country` also fixes the same sequence.

This proof applies only to the pinned queries. A variable predicate, additional dataset, entailment rule or path over excluded predicates could invalidate it. Jena ran in strict SPARQL 1.1 mode with a 180-second timeout per query. The capture used one projected in-memory graph. It gives no Jena performance comparison. The original experiments used their own arithmetic checks. This later check leaves the [earlier screening failures](../merge-request-01/evidence/prior.json), including six Q4 answer failures outside these ledgers, unchanged.

The graph receipts bind the generator, stream hash and a reference fixture. The released acquisition metadata agree on the store manifest, sizes and sample commitment. Offline checking cannot independently recover every byte of the original running store, prove which process produced the records or establish correctness on other inputs.

## Optional independent execution

See [Reproduction](REPLAY.md) for graph generation, the exact Java runtime commitments and a separate raw-stream replay. The public check above needs none of these resources.
