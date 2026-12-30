# Strict RDF answer checks for two bounded incoming stars

**All 1,827 successful response commitments matched the Apache Jena term check on a reduced witness graph.** Apache Jena ARQ 5.4.0 evaluated both complete two-edge patterns over 1,531 retained RDF triples. Separate HDT and V5 rank oracles selected the pages on the 1,253,567,798-triple image. Jena did **not** evaluate the joins or determine the offsets on that full image.

| Evidence | Cases | Diagnostics matched | Measured calls matched | Memory limits | Unissued |
| --- | ---: | ---: | ---: | ---: | ---: |
| V5 policy sweep (mix) | 13 | 195 | 1,560 | 78 | 624 |
| V5 and SEG pilot (dual) | 3 | 72 | 0 | 18 | 0 |

Both acquisitions remained incomplete. The dual-layout pilot covers only cases 1, 7 and 12, using zero-based case numbers. Each API contributed 609 successful calls across the two studies. The 168,039 checked response rows include repeated worker calls. Only 12 response bodies are distinct, since two empty cases share a body. [The summary](summary.json) retains the denominators. This check adds no timing observations.

## Which answers were checked

WDBench multiple BGP 155 uses `?x1 P106 ?x2 . ?x3 P106 ?x2`. Query 158 replaces the second predicate with P279. Both are Wikidata direct properties. Each derivative uses LIMIT 127. The five standard offsets per pattern sample the beginning, middle, last complete page, short tail and past the end. Three more cross postings. The full counts are 3,798,059,560,441 and 368,869,491.

The requests have no ORDER BY. The experiment checks two reproducible physical orders, `x1 x2 x3` and `x3 x2 x1`, with terms ranked by N-Triples spelling including angle brackets. These are sufficient to match the observed answers. Other pages can be legal SPARQL answers.

1. The retained [direct HDT](hdt.json), [predicate table plus HDT dictionary](table.json) and [V5](v5.json) receipts agree on all 26 orientation pages. The HDT and V5 comparison also matched the 2,354 sampled row addresses and the induced order of 1,539 distinct projected IRIs. The direct HDT computation predates the engine acquisitions. It is independent of the V5 storage decoder. The table path shares the HDT dictionary. Neither is Apache Jena.
2. From the direct HDT pages, retain the union of the two edges supporting every selected binding. This gives [40 postings](edges.tsv). Evaluate the original two BGPs on that graph without query limits, row filters, VALUES or pre-bound variables. The complete ARQ outputs have 269,734 and 28,481 rows. Pack each tuple as three 20-bit lexical ranks, high field first. The sorted big-endian 64-bit streams in both orientations match independent Python posting products by SHA-256.
3. Translate each nonempty offset to the number of retained matches preceding its original first tuple. Both patterns project all variables, so a tuple fixes its two RDF triples, including a possible diagonal. Removing graph edges can only delete matches. The ordered reduced result is therefore a subsequence of the original. Every original page tuple keeps both supporting edges, so the page remains consecutive and in order. A short tail remains a tail. An empty past-end page maps to the end of the reduced result. This last case relies on the full-count oracle.
4. Each reconstructed SPARQL Results JSON document has to match the original response byte length and SHA-256. Raw worker bodies were absent from the retained bundles. Jena parses the byte-matched documents, then compares every bound node in projection order with the corresponding ARQ solution. All 7,062 orientation cells are IRIs. Literal, language and datatype distinctions are tested with negative controls, without credit for value equivalence. The full graph also contains non-IRI edges. These pages do not exercise their result semantics.

The answer check is post hoc. It establishes exact agreement for these bounded responses conditional on the full-image rank evidence. It cannot establish a full-image Jena result, completeness of either benchmark, or independent Jena validation of every database triple.

## Replay

Run `bash verify.sh` in this directory with Python 3.12 or 3.14. Set `PYTHON` to choose an interpreter. This verifies the saved Jena trace, reconstructs the original HDT transcript, both page and ordinal commitments, all response signatures and status counts, and rejects 13 mutations. It uses no Java or network.

For a fresh ARQ evaluation, use a local JDK 21 and the 39 already-installed jars in [jars.sha256](jars.sha256). Set `WORK` to a nonexistent external directory. The following command checks every runtime digest and performs both the positive run and an independent rejection run with one IRI changed to a literal of identical spelling.

```sh
python3.12 -IBS -Werror arq.py --jdk "$JAVA_HOME" --repository "$HOME/.m2/repository" --out "$WORK"
```

Use `--allow-other-jdk21` for a different JDK 21 build. The jar digests remain mandatory. The launcher uses one active JVM processor, a 192 MiB heap, strict ARQ and warning-fatal RIOT input parsing. The reference JVM emitted only SLF4J's no-provider diagnostic. The wrapper checks it separately from RDF parse failures. It saves both runs locally. No dependencies are downloaded.

To rejoin a full public acquisition ledger, run the corresponding command.

```sh
python3.12 -IBS -Werror ledger.py "$MIX/observations.json.gz" --sha256 815cbe93397074d6d7555422568b655773aabce8723eed8319f417fb142d6cde
python3.12 -IBS -Werror ledger.py "$DUAL/observations.json.gz" --sha256 e234f8cf2567e278c396c3421d03095861c2b76684d02a0d770f63b909c0a6a7
```

The projection was cross-checked against every retained call report. [audit.json](audit.json) records their digests. The original acquisitions remain the source of the timing, process and request evidence. The standalone replay does not repeat graph extraction or process monitoring.

## File conventions

- [edges.tsv](edges.tsv) contains property number, center entity number and comma-separated subject entity numbers from the Wikidata statements selected from [WDBench](https://doi.org/10.5281/zenodo.13741626), variant `derived-55-v1`. The IRI prefixes are in [proof.py](proof.py).
- [schedule.tsv](schedule.tsv) gives pattern, original offset and the two local offsets. [runs.tsv](runs.tsv) records case, orientation, original outer ordinal, inner posting start, degree, first local rank and length.
- [jena.tsv](jena.tsv) records the strict engine, input digest, four complete ordered join commitments, 26 page response and lexical hashes, and eight Java control checks.
- [bodies.tsv](bodies.tsv) gives case, response digest, bytes, rows, ordered and sorted-bag hashes. [jobs.tsv](jobs.tsv) gives panel, slot, API, arm, phase, block, case and one symbol per call. A plus matches the case commitment, `m` indicates a memory limit and a dash marks an unissued call.
