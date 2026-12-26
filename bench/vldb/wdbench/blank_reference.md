# WDBench isolated blank references

This diagnostic asks which of 43 previously unresolved answers Apache Jena ARQ can
fully evaluate on the mapped HDT under the [isolated blank protocol](README.md#separate-blank-node-diagnostic).
The [registration](../../results/wd-blank-reference/registration.json) fixes each
query identity, comparison function, prior length, evaluation order and evidence
source before collection. It contains no new answer claims.

| Prior evidence | Targets | What it establishes |
| --- | ---: | --- |
| Mapped Jena completions rejected by the ordinary checker | 28 | Length and at least one blank term |
| HDT traversal for `paths/143` | 1 | Length, 99 blank nodes and a separate two-column bag digest |
| HDT path counts plus ten historical worker blank rejections | 14 | Length only from the independent reader, with seven first and seven repeat counts |

The 43 expected lengths sum to 899,924 rows. Of the 44 cases rejected for blank
terms by all ten historical worker schedules, 42 occur above. The independent
counts leave `c2rpqs/504` and `c2rpqs/507` unresolved. The added `paths/143`
case previously hit worker memory limits. The over-cap `c2rpqs/526` case and the
three separate positive HDT binding proofs remain outside this registration.

```mermaid
flowchart LR
  subgraph Earlier
    A[Completed blank-containing bag] --> B[Ordinary checker declines]
    C[Independent row count] --> D[Size evidence]
  end
  subgraph Diagnostic
    B --> E[Fixed cohort]
    D --> E
    E --> F[Original SELECT on mapped HDT]
    F --> G[Full typed validation and isolated renaming]
    G --> H[Independent length and witness checks]
    H --> I[Separate isolated-v1 reference]
    F --> J[Failures retained]
    G --> J
    H --> J
  end
```

## Collect on a local POSIX host

Use Python 3.11+, a JDK with Java 17 support and the WDBench
[Java dependencies](jena/pom.xml). The registered 32 runtime JAR hashes pin
hdt-jena 3.0.10 and ARQ 4.3.2, with slf4j-nop 1.7.30. Run from the repository
root. Set `CHECKOUT` to the verified query checkout containing `Queries/`, `HDT`
to the uncompressed Zenodo file, `FOQ` to its private index directory containing
`receipt.json` and `reverse.foq`, and `WORK` to a private absolute directory.

```sh
w=bench/vldb/wdbench
tool="$WORK/jena"
OUT="$WORK/blank-original"
python3 -B -m bench.vldb.wdbench.blank_scope "$CHECKOUT" |
  cmp - bench/results/wd-blank-reference/registration.json
WDBENCH="$CHECKOUT" python3 -B -m unittest bench.vldb.wdbench.test_blank_reference

# Only when provisioning an empty tool directory from a populated Maven cache
mkdir -p "$tool/lib"
mvn -o -B -ntp -f "$w/jena/pom.xml" \
  org.apache.maven.plugins:maven-dependency-plugin:3.8.1:copy-dependencies \
  -DincludeScope=runtime -DoutputDirectory="$tool/lib"

# Only if the FOQ does not yet exist
mkdir -p "$tool/classes"
javac --release 17 -cp "$tool/lib/*" -d "$tool/classes" "$w/jena/"*.java
python3 -B "$w/hdt.py" "$HDT" "$FOQ" --tool "$tool" --heap-mb 1536
```

An existing verified index avoids a graph-sized sort. Building one separately
needs roughly 45 GiB of free space at peak and leaves about 9.4 GiB. Collection
rehashes the HDT and FOQ and compiles three registered driver sources into a
fresh temporary classpath. Allow space for JVM scratch and Python JSON
processing in addition to the Java heap and mapped pages. The process does
not materialize a graph copy or retain result bodies. The heap cap does not
bound the full process tree or OS cache.

```sh
python3 -B -m bench.vldb.wdbench.blank_reference collect "$CHECKOUT" "$OUT" \
  --store "$HDT" --index "$FOQ" --tool "$tool" --heap-mb 4096
python3 -B -m bench.vldb.wdbench.blank_reference verify "$CHECKOUT" "$OUT"
```

Collection requires a new output directory. The worker verifies graph size and
both directions of the 55-term substitution on each startup. Three existing
typed controls run first, covering an empty bag and two small named answers.
A failed control leaves all 43 targets unattempted and returns exit code 2.
Otherwise every target receives its original query once, with the 28 previous
Jena completions first. The budgets are 100,000 rows, 32 MiB JSON, 60 seconds
plus two seconds of client grace and 300 seconds for a fresh worker to start.
The 4 GiB heap is a diagnostic choice, recorded in `runtime.json`. The remaining
15 cases previously timed out. Timeouts, overflows, missing blanks, discrepancies
and unsupported rows count against the full denominator. A clean exit means a
valid capture and passing controls, regardless of target coverage.

## Inspect the evidence

Each complete frame must have the expected projection, a fully typed unordered
bag with duplicates, a matching reported and independently recorded length,
and at least one blank node. A repeated blank in several cells is legal. A
single row linking different blank nodes makes the entire result
`unsupported_bnode`. A consistent bijection applies across all rows in a bag.
For `paths/143` the original HDT-specific digest is recomputed and checked in
addition to the ordinary isolated-v1 canonicalization.

`verify` reconstructs the selection and accepted answers from the pinned inputs,
`runtime.json` and `samples.jsonl`. It checks the reference byte for byte and
passes it through the same-graph runner. Raw terms and labels stay out of the
ledger, so reproducing the actual evaluation requires another collection.
An interrupted or truncated capture cannot verify. The reference includes
only passing targets. Use it solely with `run.py --isolated-bnodes` and preserve
its distinct provenance when combining disjoint proofs. Previous ordinary
scores, timings, size bounds and candidate-engine comparisons remain unchanged.
