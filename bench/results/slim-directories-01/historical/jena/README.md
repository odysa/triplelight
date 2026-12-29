# Independent Apache Jena check of the POS boundary fixtures

Apache Jena ARQ 5.4.0 returned the expected bindings for **32 of 32 query executions** in one JVM. Each graph ran the same 16 queries once. The comparison covered 59 ordered solution rows with 48 URI terms and 20 typed integer literals. The only JVM diagnostics were three SLF4J lines about the missing logging provider. They are preserved in `receipts/java.stderr`.

| Graph | Distinct triples loaded | Correct queries | Rows | URI terms | Integer literals |
| --- | ---: | ---: | ---: | ---: | ---: |
| small | 36,109 | 16/16 | 28 | 21 | 10 |
| full | 1,000,717 | 16/16 | 31 | 27 | 10 |

The fixtures target predicate–object postings near 256-row frame boundaries, a globally known object absent under the target predicate, one-triple postings, skewed intersections, a partial last frame and two controls with only one bound column. For example, ARQ returned zero for the absent pair, 824 and 8,179 for the two skewed joins and subjects 819 through 825 in the final seven-row slice. This check establishes agreement between ARQ and the frozen answer key for these inputs. It gives no performance measurements or evidence of a particular storage access path. Validating an implementation against the same key remains a separate check.

## Check the included evidence

Run from the directory containing this file. Only Python 3.12 and its standard library are needed to replay the evidence. On Linux, `sha256sum -c SHA256SUMS` also works.

```sh
set -eu
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror grade.py
python3.12 -IBS -Werror tests.py -v
```

The first check covers every distributed file except the manifest itself. The grader reconstructs the two frozen input manifests from the original graph digests and the raw question, reference and geometry texts in `receipts/inputs.json`. It then rechecks each JVM observation against its exact ordered answer. The replay reads no generated graph and invokes no generator. The tests alter receipts in memory to exercise rejection of missing answers, order changes, duplicated bindings, shifted query IDs, changed literal spellings, datatype loss and other mismatches.

## Rerun ARQ offline

Use an existing JDK 21 installation and a local Maven repository containing the 39 jars in `runtime.sha256`. The first two paths in that list are relative to `JAVA_HOME`. The remaining 39 are relative to the repository root, in classpath order. Every artifact is checked by SHA-256 before launch and again after the process exits. The recorded run matched all 41 digests. Only the Java launcher executes because source-file mode compiles the checker inside the JVM.

```sh
set -eu
work=$(mktemp -d)
mkdir "$work/data"
for scale in small full; do
  python3.12 -IBS -Werror panel.py generate "$scale" "$work/data/$scale"
done
python3.12 -IBS -Werror run.py "$work/data" "$work/attempt" \
  --jdk-home "$JAVA_HOME" --repository "$HOME/.m2/repository"
python3.12 -IBS -Werror grade.py "$work/attempt/receipts"
```

To reproduce on a different JDK 21 build, append `--allow-other-jdk21` to the launcher command. The launcher records the actual binary hashes and whether they match. The JVM still checks its major version, and the exact same 39 jar hashes are required. Supply a new output directory on each attempt. The driver retains the source snapshot, JVM stderr, exit code, raw observations and grading report there. The input N-Triples occupy 53,200,084 bytes in total.

## What was checked

1. The launcher verifies each graph's byte length and SHA-256, the complete fixture manifests and the query and reference texts. It sets a two-GiB heap ceiling, one active processor and serial GC. The graph bytes can be recreated using the pinned generator. No dependency downloads are performed.
2. `SlimJena.java` uses a fresh in-memory default model for each graph. It hashes the N-Triples stream during strict RIOT parsing and reports the loaded model size. It reads the query files directly and hashes their unmodified bytes before SPARQL 1.1 parsing. It has no code to read the reference answers.
3. The checker consumes every binding in ARQ result order, recording the projected variable names, RDF kinds, URI strings and original literal lexical and datatype strings. The narrow fixture permits URI terms and `xsd:integer` literals. Language strings, blank nodes, unbound variables and nested triple terms lie outside this fixture.
4. `grade.py` checks the exact projection and complete row sequence, including duplicates. It rejects numeric coercion, reordered answers and missing or extra bindings. Comparison is independent of JSON object member order. The ordered URI checks exercise the concrete sort order of these ASCII fixtures.
5. `receipts/observations.jsonl` contains the engine header, both graph fingerprints and every typed answer. `context.json` binds the observed bytes to the launcher and source hashes. `report.json` records each case's query, reference and result digests. `summary.json` gives counts and an attempt ledger. The recorded run had one attempt and no failed queries.
