# BI Q4 and a one-ULP difference in AVG

The same [Q4 query](query.rq) returned one binding on each of two tiny graphs. The binding for `Feature0` had datatype `xsd:float` throughout. TripleLight #795 and Apache Jena ARQ 5.4.0 gave different **numerical** results. Both discrepancies remain strict answer mismatches.

| Input | Eligible prices | TripleLight file | TripleLight snapshot | Jena ARQ |
|---|---:|---:|---:|---:|
| [One offer](three-one-offer.nt), 7 triples | 3 | 5592407.0 | 5592407.0 | 5592406.5 |
| [Three offers](three.nt), 9 triples | 3 | 5592407.0 | 5592407.0 | 5592406.5 |

## Replay without an engine

Run `sh verify.sh` from this directory with Python 3.12 or 3.14. The verifier uses the standard library. `PYTHON=python3.14 sh verify.sh --extract NEW` also exports the original query, two graphs and distinct response bodies to a new directory.

The verifier checks the package file hashes and two pinned acquisition manifests. It reconstructs the exact fixture triples, calculates both reference values with rational arithmetic and checks every captured result as a typed SPARQL JSON binding. [stdout.json](stdout.json) stores each distinct successful byte string once. The query copy omits twelve trailing spaces. Extraction restores them before checking its original hash. Replay runs neither database.

## Why order cannot explain these answers

Both products have type `ProductType0`. Only Product0 has Feature0, so the inner DISTINCT yields one feature. The anti-join retains the offers on Product1. On the smaller graph, three lexical forms of a USD literal give three RDF terms. On the larger graph three distinct offers supply one equal price each. Here the string and float casts turn both bags into three copies of the exactly representable value 5,592,407. No ordering of this bag changes a left fold. There is only one group.

Assume round-to-nearest, ties-to-even binary32 operations. The first two prices add exactly to 11,184,814. Adding the third gives 16,777,221, midway between 16,777,220 and 16,777,222. The lower neighbor has the even significand. Dividing 16,777,220 by three and rounding at spacing 0.5 yields **5,592,406.5**. Keeping the exact total until after division gives **5,592,407.0**. The latter agrees with TripleLight's wide accumulator in `crates/triplelight-exec/src/expr/mod.rs` (`num_add`, `num_div_count`, `Num::term`). The former agrees with ARQ. These observations alone do not identify all intermediate operations or resolve conformance.

For equal positive integer inputs of this size, one or two copies cannot separate the policies. Scaling by a half commutes with rounding in the normal range. Three copies of any smaller positive integer have an exact binary32 sum, including 16,777,218 at the previous integer. Seven triples suffice and are minimal here for this query and a three-occurrence group on a simple RDF graph without inference. The group needs two type assertions and one feature assertion. A single offer-product edge then needs three price edges. With only three remaining edges, splitting them between those predicates yields at most two eligible pairs. The nine-triple variant keeps one price per offer.

The BI campaign has many **unequal** prices per group. There, accumulation order can affect numerical values. This control neither diagnoses every larger-case discrepancy nor changes any campaign score.

## Acquisition and its failed calls

The [first manifest](first.sha256) includes two mistaken attempts to open N-Triples files directly with `--disk`. Both commands [panicked opening the snapshot](disk-error.txt) with `NotADirectory` (OS error 20), exited 101 and wrote no result. The verifier checks those exit and empty-output commitments as well as the zero exit codes on file and ARQ queries. The [second manifest](retry.sha256) links back to the first and records the new snapshots and their query outputs. It has no separate query exit-code files. Only the rebuilt snapshots supply the disk answers in the table. The two panic messages agree after stripping an initial blank line and redacting the thread number. The packet omits raw logs and snapshot files. Their original hashes remain in the manifests.

The stock build used source tree `6ba4520e290aed681c2b696625ed3139e69e8577` at #795, executable SHA-256 `d8a7627e8401df384754bf5d2143dd2f6cf46ed2d875c06780e44921789d108a`. Build provenance and the panic classification are operator records. No latency comparison is made.

## Optional fresh reproduction

Use a separate scratch directory. Set `TL` to the stock executable, `JAVA_HOME` to JDK 21 and `M2` to an existing local Maven repository. Use absolute paths. [classpath.sha256](classpath.sha256) gives the jar digests and classpath order for ARQ 5.4.0. [jdk.sha256](jdk.sha256) records the original platform-specific Java tool digests. Offline verification checks the combined inventory only. No dependencies are fetched. Here is a Unix shell recipe from this directory.

```sh
set -eu
HERE=$(pwd)
sh verify.sh --extract NEW
(cd "$M2" && shasum -a 256 -c "$HERE/classpath.sha256")
CP=$(awk -v root="$M2" '{ print root "/" $2 }' classpath.sha256 | paste -sd ':' -)
cd NEW
E=$(pwd)
for f in three three-one-offer
do
  "$TL" query "$f.nt" "$(cat query.rq)" > "$f-file.srj"
  "$TL" build-disk "$f.nt" "$f.db"
  "$TL" query "$f.db" "$(cat query.rq)" --disk > "$f-snapshot.srj"
  "$JAVA_HOME/bin/java" -XX:ActiveProcessorCount=1 -XX:+UseSerialGC \
    -Xms32m -Xmx512m -XX:-UsePerfData -Djava.io.tmpdir="$E" -Duser.home="$E" \
    -Dfile.encoding=UTF-8 -Duser.timezone=UTC -cp "$CP" arq.arq \
    --data "$f.nt" --query query.rq --results=JSON > "$f-arq.srj"
done
```

Compare each typed binding with the extracted `triplelight.srj` or `jena.srj`, respectively. Keep any failed attempts separate.
