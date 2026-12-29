# Ordered answer verification

Each graph has the same [27 requests](requests.tsv). Twenty-four form a matched synthetic panel. Three exercise the same Cargo dependency graph at both scales. Report the Cargo control separately and count it once when combining workloads.

| Scale | Triples | Ordered rows | Compact JSON bytes | Recorded ARQ matches |
| --- | ---: | ---: | ---: | ---: |
| [Small](small/manifest.json) | 1,112 | 5,844 | 963,675 | 27/27 |
| [Large](large/manifest.json) | 14,184 | 250,836 | 35,017,563 | 27/27 |

## Offline replay

Run from this directory with Python 3.12 and the standard library.

```sh
set -eu
shasum -a 256 -c SHA256SUMS
python3.12 -IBS verify.py
python3.12 -IBS tests.py
work=$(mktemp -d)
python3.12 -IBS generate.py --scale small --out "$work/small"
python3.12 -IBS generate.py --scale large --out "$work/large"
python3.12 -IBS grade.py --data "$work/small" --emit front1g
```

[The generator](generate.py) rebuilds both RDF and SPARQL inputs and copies the pinned answer and diagnostic tables. [The verifier](verify.py) recomputes every ordered result. One evaluator enumerates full basic graph pattern bindings, tests positive reachability, sorts the solutions and projects last. The other computes transitive closure by intermediate vertices, orders reachable endpoint pairs and expands evidence multiplicities. Multiple paths to one endpoint count once. Each evidence binding contributes its own row.

The [small](small/expected.tsv) and [large](large/expected.tsv) tables commit to compact SPARQL JSON in column order `y, name, suffix`, with exact ASCII IRIs and every duplicate. Both SHA-256 columns cover these same bytes. The verifier also regenerates the recorded ARQ 5.4.0 JSON layout and compares every size and hash to the respective `jena.tsv`. Each `jena.complete` binds that table to the graph, query roster and case count. This offline check needs no Java process.

## Matched controls

Within each synthetic profile the two path predicates differ by degree-preserving endpoint exchanges. The visible frequencies can change despite identical hit counts and response sizes. Grouped order tests whether one name prefix has different reachable sets. Inserting hidden endpoint x **after** y forces fallback on unequal outer keys. Placing x **before** y separates those groups and changes the sequence while preserving the projected bag. The diagnostics report structural counts even for cases requiring fallback.

## Cargo provenance

[cargo.tsv](cargo.tsv) contains 129 package records and 234 directed links from [TripleLight’s Cargo.lock at 76f65594](https://github.com/odysa/triplelight/blob/76f65594c748b46f2fdf55487949f77fc8361a87/Cargo.lock). Supplier indices are zero-based, with `-` for an empty list. To rederive this projection, supply the exact original lock to `python3.12 -IBS verify.py --lock "$LOCK"`. The same option works with the generator. It checks the lock digest before resolving dependency references. No package code executes.

A direct consumer supplies one witness for each intermediate release. The grouped case yields 1,692 rows from 931 positive pairs. Four package names have unequal masks, with 904 occupied positions across all names. This is one lockfile control.

## Jena classpath

For a fresh independent replay, set `JAVA_HOME` to JDK 21 and `LIB` to a directory containing the [39 listed JARs](arq-classpath.sha256). They are external dependencies. From this directory, verify the hashes and export the ordered classpath.

```sh
set -eu
export JAVA_HOME LIB
CP=$(python3.12 -IBS - "$LIB" <<'PY'
import hashlib, os, pathlib, sys
paths = []
for row in pathlib.Path("arq-classpath.sha256").read_text().splitlines():
    digest, name = row.split("  ", 1)
    path = pathlib.Path(sys.argv[1]).resolve() / name
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise SystemExit(f"JAR mismatch for {name}")
    paths.append(str(path))
print(os.pathsep.join(paths))
PY
)
export CP
```

Use the generated inputs above. [CountReplay.java](CountReplay.java) uses a same-term model, strict mode, disabled optimization and a 180-second ARQ query limit. Each output directory must be new.

```sh
for scale in small large; do
    "$JAVA_HOME/bin/java" -XX:ActiveProcessorCount=1 -Xmx512m -cp "$CP" \
        CountReplay.java "$work/$scale" "$work/jena-$scale"
    python3.12 -IBS grade.py --data "$work/$scale" --jena "$work/jena-$scale"
done
```

The grader checks all completion receipts, variable order, RDF types, lexical values, counts and positions. It accepts whitespace differences in fresh JSON. Use `--answers DIR` for a directory containing only one NAME.json per request when receipts are unavailable.
