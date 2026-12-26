# Aggregate input order and numeric limits

This **retrospective diagnostic** freezes 120 previously observed SELECTs
over [ten triples](source.nt). It makes no throughput comparison. The
[registration](registration.json) records the originating Rust fixture,
historical binary hashes and revisions, settings, and Jena provenance.
Replaying the answers needs only Python 3.11+, this directory and the
repository's [typed result checker](../../run_queries.py). It needs no
working Git history, private data, Java runtime or database.

```bash
s=bench/vldb/value_study/stress
python3 -B "$s/challenge.py"
python3 -B -m unittest discover -s "$s" -p 'test_challenge.py'
```

[Each row](cases.tsv) identifies the exact query bytes and four short
response IDs. [The dictionary](bodies.json) retains all 16 distinct UTF-8
bodies, their full SHA-256 values and their typed bag signatures. The
120 × 4 mapping preserves duplicates, including different empty-binding
projections. The checker regenerates every query, validates every digest
and replays all six pairs. If the original collection is available,
`--original DIR` also checks the raw files and Jena log.

## What changed

| Pair | Strict matches / 120 | Signed numeric matches / 120 | Boundness changes | Decimal precision changes |
| --- | ---: | ---: | ---: | ---: |
| main vs legacyU | 120 | 120 | 0 | 0 |
| main vs U | 27 | 27 | 45 | 0 |
| Jena vs main | 40 | 44 | 7 | 13 |
| Jena vs U | 6 | 58 | 52 | 2 |

The same U executable produced legacyU and U. Its layout and adaptive
settings changed together. The 93 main/U differences comprise 45 integer
sums that became unbound and 48 double results that changed value. No
shared bound term changed datatype. All eight cases with an ordered
subquery agree between main and U. Jena is another observation here.
All strict failures retain their original verdict.

* Each family has 15 wrappers and four forms (SUM, SUM with AVG, SUM
  DISTINCT and SUM of an expression). Every outer aggregate returns one
  row. The original strict check uses typed bags. `result_order_only`
  independently checks row sequences. The `ordered` wrapper applies
  descending order and LIMIT **inside** a subquery.
* [The model](folds.py) enumerates distinct input permutations and
  separately records a descending left fold. Only `multi` duplicates
  each term, and DISTINCT removes that duplication. These are possible
  arithmetic results. They neither identify an engine's actual iteration
  order nor impose a required fold order on SPARQL.
* For 1, −1 and the signed 64-bit maximum, two of six checked addition
  orders overflow at an intermediate step even though the final exact
  sum fits. With doubled inputs all 90 distinct orders overflow. The
  exact doubled sum is 18,446,744,073,709,551,614. The three affected
  queries are separate from the possible prefix overflows. An unbound
  sum is consistent with an overflow path only when that path exists.
  Its cause is unknown from the answer alone.
* For −10¹⁸, 10¹⁸ and 5 the exact sum is 5. Binary64 left folds give
  0 or 5, and duplicated inputs give 0, 5 or 10. The report retains
  exact rational sums, averages and signed residuals. Decimal precision
  changes require two different truncations of the exact average.
  Observed decimal averages use 10 fractional digits in main and 24
  in Jena.
* Signed numeric sensitivity requires the same one-row projection and
  bound variables. It compares integers and decimals exactly and finite
  floating values as exact rationals after conversion to their declared
  precision. Floating negative zero stays distinct. There is no epsilon.
  Unknown numerics are unavailable. An unbound value differs from zero.
  Flags can overlap and must not be added as disjoint categories.

## Recreate the inputs and reference

Use a new output directory on a private volume. The following commands
assume Bash, a local JDK 21 and a populated Maven cache. This collection
used Jena ARQ 5.4.0 through the [Fuseki POM](../../yago_http/pom.xml).
[The classpath ledger](classpath.sha256) lists Maven artifact paths in
the original order. The checksum gate checks all 86 JARs, their
concatenated binary hashes, the POM and [Java source](../ArqAnswers.java).
The original class digest records the historical compilation only.

```bash
set -euo pipefail
umask 077
export LC_ALL=C
s=bench/vldb/value_study/stress
python3 -B "$s/challenge.py" --write-inputs "$work"
mkdir "$work/classes"
mvn -o -q -f bench/vldb/yago_http/pom.xml dependency:build-classpath \
    "-Dmdep.outputFile=$work/jena.cp"
python3 -B "$s/challenge.py" --classpath "$work/jena.cp"
cp_jena=$(cat "$work/jena.cp")
"$JAVA_HOME/bin/javac" -cp "$cp_jena" -d "$work/classes" bench/vldb/value_study/ArqAnswers.java
"$JAVA_HOME/bin/java" -Xmx700m -XX:ActiveProcessorCount=1 -cp "$work/classes:$cp_jena" \
    ArqAnswers "$work/source.nt" "$work/jena" "$work"/*.rq > "$work/oracle.log"
python3 -B "$s/challenge.py" --candidate freshARQ "$work/jena" --save "$work/new-arq.json"
```

For the original binaries use `collect.py "$work" main --binary "$main"`
with Python, then repeat with names `legacyU` and `U` and their shared
binary. These names require exact historical binary hashes. The
collector uses a fresh four-order external store for each run, verifies
it, sets two Rayon threads, and executes each unchanged SELECT once.
The CLI's six-second deadline is per SELECT.

## Compare a later build

```bash
python3 -B "$s/collect.py" "$work" fixed --binary "$binary" --revision "$revision" --layout source
python3 -B "$s/challenge.py" --candidate fixed "$work/fixed" --save "$work/diagnostic.json"
python3 -B "$s/challenge.py" --check "$work/diagnostic.json"
```

Supply the full release revision. To isolate the layout choice, use the
same executable and a separate name with `--layout legacy`. Repeat
`--candidate LABEL DIRECTORY` to compare multiple captures together.
Each directory's parent must contain the unchanged graph and SELECTs.
Raw directories without a collection receipt are marked with null
metadata. Their file contents alone cannot authenticate how they ran.
The optional collector retains failed stdout, timeouts and blocked
slots. A nonzero exit warrants inspecting that receipt with the same
comparison command. An absent, unreadable or failed answer is incomplete.

A saved report carries raw candidate bodies, all case-level outcomes and
comparisons. Keep its SHA-256 separately. Offline replay checks internal
consistency and the frozen registration. It cannot authenticate new
inputs on its own. No absolute paths or response times enter the report.
