# Does input route preserve a shared blank node?

This is an isolated semantic control for Oxigraph CLI 0.5.14. It was designed after a graph-equivalence gate failed in an HTTP pilot. That observation motivated the route hypothesis in [MECHANISM.md](MECHANISM.md). The pilot cannot by itself identify a cause. This kit contains no measured controls, HTTP client, server or performance test.

## Registered design

Two supplied synthetic graphs retain their exact ordinary bytes. The small graph has 835 triples, the expanded graph 6,547. Both have five blank nodes. Four generated two-triple controls vary padding and label position around the source-derived 32,768-byte threshold. Each document is loaded into three fresh stores. Within each document the load inputs are identical bytes. We rotate the starting route across the six documents and test each store once.

| Route | CLI arguments after `load --location db` | Source |
| --- | --- | --- |
| file | `--file graph.nt` | File with inferred format, as in the pilot |
| stdin | `--format nt` | Pipe containing the complete file bytes |
| explicit | `--format nt --file graph.nt` | File with explicit format |

After each load the direct CLI exports all triples using `SELECT ?s ?p ?o WHERE { ?s ?p ?o }` in SPARQL Results JSON, then `dump --format nt --graph default`. We run `optimize` and perform both exports again. All four observations count independently toward the gate. They share the same store, so they are correlated. The 18 stores produce 72 planned checks. Never drop a failed check or repair a graph. Failed loads or optimizations skip their dependent stages with explicit records. A failed observation alone does not suppress the other exports. There are no automatic retries. Each command has a 45-second subprocess timeout. The 32 MiB per-output decoding limit applies after capture.

## Replay

Use a trusted local installation on a Unix-like host with Python 3.12 or 3.14. Run from this directory. Pick a fresh absolute output path with an existing parent. Save standard output and error separately. Retain both printed hashes externally. The first command uses no native process. The second emits canonical plan bytes on stdout and its digest on stderr. Only `run` executes the native CLI.

```sh
python3.12 -IBS -Werror qa.py
python3.12 -IBS -Werror probe.py plan
PIN=e0df1396144233927594a82593d6b4dcb400d91c17165ac790f27d553aefa4b2
python3.12 -IBS -Werror probe.py run --pin "$PIN" --root "$FRESH" --ox "$OXIGRAPH"
python3.14 -IBS -Werror probe.py audit --pin "$PIN" --root "$FRESH" --receipt "$RECEIPT"
```

The default binary SHA-256 is `c16175c93b476022c92152ac58e33678d3fab9e92346d19aa5b90ed81fcc30d7`. A distinct local build requires `--binary-sha HEX` on all three `probe.py` commands. Use the resulting new plan digest and report this as a distinct replication. Both executable digest and exact version line are checked before loading. `audit` consumes the plan, raw captures, report, manifest and supplied pins. Neither stores nor a native binary are required to audit. The program verifies raw inventory, expected arguments, skip logic and hashes and recomputes every graph verdict. The receipt is an integrity check against the retained digest. It does not attest the host or executable's behavior.

Exit 0 means complete exact graph agreement. Exit 3 means a complete, reviewable record contains at least one mismatch or failed step. Exit 2 means invalid or incomplete evidence. Preserve partial directories and shell logs after interruption. Never overwrite or retry a refused run in place. Keep database files, command output and stderr private until reviewed for local details.

## Interpreting a mismatch

The inputs contain only simple IRIs and blank nodes in the default graph. The lexical parsers deliberately support this restricted alphabet. The grader validates the projected variables and RDF term kinds, matches named triples as a multiset, then checks every bijection of up to five blank nodes against the full remaining edge multiset. Arbitrary labels and row order are immaterial. Repeated triples, missing roles, mismatched predicates or broken self-loops fail.

Only after failure with exactly one excess blank does the grader try each possible pair of observed blanks as a hypothetical single name. Each successful hypothetical mapping is a witness in `report.json` using one-based source triple ordinals and subject or object positions. A witness never changes a verdict. Agreement of readers before and after optimization would narrow the location of an effect, but it cannot prove an internal mechanism. This design studies ordinary synthetic graphs, one CLI version and a single execution per cell. It gives no comparison of performance or general correctness across products.
