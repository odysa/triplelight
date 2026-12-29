# Reproducing weighted ordered projection

Can a join emit one counted tuple for a whole endpoint pair? If an order check fails, can it still use the witnesses it already found? This kit connects those two questions to a [specific experimental revision](weighted.patch.gz), [twelve synthetic requests](data/requests.tsv), [ordered answer commitments](data/expected.tsv) and an [embedded and HTTP driver](driver/README.md).

## Offline verification

Run in this directory with CPython 3.12. The first command requires only its standard library. The second checks three witness layouts per request and deliberate answer mutations. The third simulates the full driver with process launches and sockets blocked.

```bash
set -euo pipefail
python3.12 -IBS -Werror verify.py
python3.12 -IBS -Werror tests.py
python3.12 -IBS -Werror driver/test_driver.py
```

[verify.py](verify.py) regenerates **73,976 triples, 12 ordered answers, 179,577 rows and 23,525,259 compact JSON bytes**. It checks [all generated files](inputs.sha256), the stored tables and both patch digests. When the sibling `measurements` directory exists, it also links every call to its answer reference and checks all 240 diagnostic marker sequences. The parent replay checks the separate timing and process evidence.

The following commands export the full graph, individual query files and reference tables under a new private directory. Use one Bash session. The optional `--repository` check reads a full Git clone containing #784 and reconstructs both patched trees in memory. If Git is unavailable, omit that option. To export the 48 traced work comparisons, append `--effects "$work/observed-work.tsv"` to the verifier when measurements are installed.

```bash
umask 077
work=$(mktemp -d)
work=$(cd "$work" && pwd -P)
printf '%s\n' "$work"
python3.12 -IBS -Werror verify.py --repository "$(git rev-parse --show-toplevel)" --out "$work/data"
python3.12 -IBS -Werror grade.py --data "$work/data" --inputs
python3.12 -IBS -Werror grade.py --data "$work/data" --emit fringelate > "$work/example.json"
```

[fixtures.py](fixtures.py) builds the graph. [truth.py](truth.py) explicitly enumerates basic graph pattern witnesses, checks positive paths by search and sorts full solutions before projection. [diagnostics.py](diagnostics.py) recovers endpoint bags directly from the RDF predicates. It proves that paths in this graph connect disjoint terminal sets and expands counts by complete key. The ordered results must agree. [The tests](tests.py) add closed-form primary answers and compare the entire coalesced run sequence under three simulated layouts.

## What the inputs isolate

All twelve requests run twice per worker. The first six form a synthetic holdout designed after the earlier observed-order experiment. The final six preserve that study’s timed query texts, subgraph and compact answers. They run on the combined snapshot here. Keep the two cohorts separate. Counts below are for one request.

| Request family | Candidate products | Inner occurrences | Hits | Uniform hits | Rows | T pushes |
|---|---:|---:|---:|---:|---:|---:|
| strideok, stridelate | 524,288 | 128 | 256 | 160 | 16,384 | 5,536 |
| fringeok, fringelate | 450,560 | 128 | 2,560 | 640 | 12,160 | 7,040 |
| singleok | 130,048 | 127 | 16,256 | 16,256 | 16,256 | 16,256 |
| tightwide | 524,256 | 129 | 513 | 513 | 16,377 | 513 |
| ridgeok, ridgelate | 131,072 | 128 | 1,024 | 1,024 | 16,384 | 1,024 |
| foldok, foldlate | 131,072 | 128 | 512 | 512 | 8,192 | 512 |
| denseok, denselate | 27,648 | 128 | 6,784 | 6,784 | 20,352 | 6,784 |

A hit is a reachable endpoint pair. A push appends a complete key and its multiplicity. F already coalesces adjacent identical keys. T needs 41,921 pushes for 89,721 primary rows and 16,640 for 89,856 secondary rows. **All 48 traced T/F comparisons had identical coalesced run counts and scatter pass counts.** Weighting saves work before sorting in these comparisons. Every result occurrence still has to be emitted. See [the mechanism and its limits](PROOF.md) and the [per-request counts](data/diagnostics.tsv).

## Fresh strict Jena check

Provide a JDK 21 installation in `JAVA_HOME` and the [39 pinned jars](arq-classpath.sha256). Set `LIB` to a flat directory or a local repository root with the [Maven layout](arq-maven.paths). The classpath check reads only the listed jars and enforces their order and SHA-256 values. The historical replay used JDK 21.0.1+12-29 and Apache Jena ARQ 5.4.0. [WeightedReplay.java](WeightedReplay.java) checks the graph, requests and ARQ jar, uses a same-term model, requires strict semantics with optimization and value extensions disabled, and applies a 180-second timeout per query.

```bash
cp_arq=$(python3.12 -IBS -Werror verify.py --classpath "$LIB")
rc=0
"$JAVA_HOME/bin/java" -XX:ActiveProcessorCount=1 -Xmx1g -cp "$cp_arq" \
    WeightedReplay.java "$work/data" "$work/jena" \
    > "$work/arq.stdout" 2> "$work/arq.stderr" || rc=$?
printf '%s\n' "$rc" > "$work/arq.exit"
test "$rc" = 0
python3.12 -IBS -Werror grade.py --data "$work/data" --jena "$work/jena"
```

Preserve partial files on failure. [grade.py](grade.py) accepts JSON whitespace and object member ordering differences. It checks the projected variables in order, every typed IRI, row sequence and duplicates, plus the [status](jena/status.tsv) and [completion](jena/complete) format for Jena. For a separate implementation pass `--answers DIR` in place of `--jena DIR` with exactly one `NAME.json` per query. The offline verifier recreates the historical ARQ-format bytes from generated answers. It cannot certify a fresh Java execution.

## Source and verification boundary

Use the [driver instructions](driver/README.md) to measure a new campaign and normalize its evidence. The [patch verifier](patch.py) checks commit `4e5f3b3b7d0338440f83c8d9bd400ecc7e965207`, tree `477a87d032d4d3938a0aff198e37b8609c06faa5`, hunk context, Git object IDs, [applied file hashes](applied.sha256), source inventories and the measured tree `9c1ae16f4be014991492659d9481fbaf7c0956f4`. The [first release failed the structure check](history/README.md) and supplied no timings. The separate W3C checks each had one `cast/cast-decimal` failure.

Packaging checks matched the historical 12 raw Jena responses, all 610 worker assignments, 16 result tables, the graded summary and the five normalized TSV files. Packaging used offline replay and simulation. No new engine, Jena or compiler run occurred. The recorded campaign used one machine with competing CPU activity at both boundaries. These synthetic cases cannot establish natural frequency, broad conformance or a default policy.
