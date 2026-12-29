# Reproduce the observed-order study

These synthetic cases ask whether a reachability join can omit a hidden sort key while preserving the visible sequence. The [proof and checks](PROOF.md) explain when the shortcut is safe and why the paired queries also change work in the packed baseline. The [driver recipe](driver/README.md) collects new embedded Rust and HTTP results. The [archive replay](../README.md) checks the recorded campaign.

## Offline verification

Run here with CPython 3.12. The generator uses only the standard library and has no external data dependency.

```sh
set -eu
umask 077
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror verify.py
python3.12 -IBS -Werror tests.py
python3.12 -IBS -Werror driver/test_driver.py
```

The verifier regenerates **25,047 RDF triples, 36 SPARQL queries and 140,370 ordered rows**. It checks [all input hashes](inputs.sha256), exact compact JSON commitments, historical Jena response bytes and the three paired interventions. With the parent measurements installed it also checks 24 traced packed-baseline calls against the permissible run and pass counts. No compiler, database, remote access or clock experiment is needed.

To export all inputs into a fresh directory, run the following commands in the same shell. The optional `--repository` argument reconstructs the patched Git tree in memory from a local full clone containing #783. Without Git, omit the argument or call `generate.py --out "$work/data"` directly.

```sh
work=$(mktemp -d)
printf '%s\n' "$work"
python3.12 -IBS -Werror verify.py --repository "$(git rev-parse --show-toplevel)" --out "$work/data"
python3.12 -IBS -Werror grade.py --data "$work/data" --inputs
python3.12 -IBS -Werror grade.py --data "$work/data" --emit knotflip > "$work/example.json"
```

[fixtures.py](fixtures.py) specifies the graph and query family. [truth.py](truth.py) enumerates every basic graph pattern witness, evaluates positive paths by search and sorts complete solutions before projecting the output. Multiple walks between two endpoints establish one path fact. Each pair of witnesses still contributes a result occurrence. [diagnostics.py](diagnostics.py) independently computes closure by intermediate vertices and expands weighted hit cells. The two ordered answers must agree. A third calculation in [tests.py](tests.py) checks the six timed cases in closed form.

The [full roster](data/requests.tsv) includes twelve extra admissions under X, eleven crossing refusals, four shared admissions with V, one refusal for an exposed key, one 129-position capacity control and seven pagination controls. It includes tied and inactive positions, unequal lexical padding, descending directions, a cycle and alternate walk, duplicate boundaries, a truncated tail and an empty page. Only [six cases](data/timed.tsv) contribute to the reported timings.

- [expected.tsv](data/expected.tsv) records the header, byte count, exact compact JSON hashes and diagnostic expressions. Each binding must contain the prescribed IRIs, including multiplicities and order. The two SHA-256 columns coincide in this fixture. Additional W, M and U predictions in this retained fixture are outside the four-arm campaign.
- [diagnostics.tsv](data/diagnostics.tsv) includes the bag hash after ascending tuple sort. `unique_keys` counts distinct complete ORDER BY tuples. `distinct` counts distinct lane terms. `runs` models inner emission positions. The packed baseline reports its own coalesced run count. `first_wrong` locates the first difference after dropping a hidden interleaved key in the full sequence. Values −1 and −2 mark identical sequences and exposed keys, respectively.
- [segments.py](segments.py) compares the segmented 128-bit test with a scalar threshold calculation. [pairs.py](pairs.py) derives the feasible packed pass counts. These checks concern the fixed panel and the specified traversal order.

## Fresh strict Jena replay

Set `JAVA_HOME` to a JDK 21 installation and `LIB` to a flat directory of the [39 pinned jars](arq-classpath.sha256). The historical check used JDK 21.0.1+12-29 and Apache Jena ARQ 5.4.0. Use fresh output paths. The [launcher](ObservedReplay.java) checks the graph, query text, ordered SELECT form and ARQ jar. Strict mode disables optimization and value extensions. Each query has a 180-second limit. The separate grader checks all typed rows and the completion marker.

```sh
cp_arq=$(python3.12 -IBS -Werror verify.py --classpath "$LIB")
rc=0
"$JAVA_HOME/bin/java" -XX:ActiveProcessorCount=1 -Xmx512m -cp "$cp_arq" \
    ObservedReplay.java "$work/data" "$work/jena" \
    > "$work/arq.stdout" 2> "$work/arq.stderr" || rc=$?
printf '%s\n' "$rc" > "$work/arq.exit"
test "$rc" = 0
python3.12 -IBS -Werror grade.py --data "$work/data" --jena "$work/jena"
```

Keep partial outputs and all failed attempts. The historical [status ledger](jena/status.tsv) and [completion record](jena/complete) cover 36 successful answers. `verify.py` recreates their exact bytes from the independently calculated rows using the historical JSON formatting. This offline comparison cannot attest to a fresh Java execution. For another implementation use `grade.py --data "$work/data" --answers DIR` with exactly one `NAME.json` per case. Whitespace and object field order may differ. Variable order, term types, bindings, sequence and multiplicities must agree.

## Source and verification boundary

[The study patch](observed.patch.gz) decompresses to the five-file change measured on revision `799baa1f914c002aadba277f1fc5f6147225a443`. [patch.py](patch.py) checks the public base tree, hunk context, old and new blob prefixes, full [applied SHA-256 values](applied.sha256) and patched tree `cf2f94d056bd111822b0c6dad4ea3d58b6d22c81`. The two benchmark framing files are unchanged. The driver separately checks a 612-file source fingerprint before registration.

This package retains the original generator, reference code, Java launcher and score reduction. The new driver adapts input paths, local receipts and source checks for portable reruns. Packaging verification checked all historical Jena responses, all 208 worker assignments, all 15 original result tables and a full simulated campaign. No new compiler, TripleLight or Jena run occurred during packaging.
