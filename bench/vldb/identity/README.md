# Jena 5.4.0 in-memory RDF identity controls

In this four-triple fixture, changing the in-memory Jena model changed the answer bag of **19 of 57 SELECTs**. Both input spellings gave the same result. This package preserves both runs, including the discrepancies.

## Offline CI

Run these commands from this directory with Python 3.9 or newer. They require only the standard library. [SHA256SUMS](SHA256SUMS) lists the checksums of all other packaged files.

```sh
python3 -IB -W error identity.py verify
python3 -IB -W error test_identity.py -v
```

The first command validates the registered inputs, Java edit, process receipts, full answer bytes, row sequences, typed bags and discrepancy sets. Its exit status measures reproduction. Use `verify --json` for individual discrepancy IDs. A separate `verify --strict` checks for zero discrepancies and **exits 1** on these preserved results. Exit 2 means the evidence or arguments were invalid.

To inspect or reuse the probes in another engine, extract into a new directory.

```sh
python3 -IB identity.py unpack controls-01
```

This writes the graphs, all 57 original UTF-8 queries and six isolated strict answers as SPARQL Results JSON. The full queries, original expressions and expected bags are also in [cases.json](inputs/cases.json). [index.tsv](inputs/index.tsv) maps IDs to test families.

## Six decisive controls

All triples have subject `h:s` and integer objects. Predicate `h:p` has only lexical form `3`, `h:q` only `03`, and `h:m` both. The two spellings have equal numeric values and distinct RDF terms. [raw.nt](inputs/raw.nt) writes the digits directly. [escaped.nt](inputs/escaped.nt) uses N-Triples Unicode escapes for the padded spelling.

| ID | Observation | Strict result | Default in memory | Same-term in memory |
|---|---|---|---|---|
| q005 | Inspect padded VALUES literal | A | A | A |
| q017 | Inspect object from `h:q` | A | A | A |
| q024 | Count objects and distinct terms at `h:m` | 2, 2 | 2, 2 | 2, 2 |
| q025 | Count `h:p` matches for ordinary integer 3 | 1 | 1 | 1 |
| q027 | Count `h:p` matches for padded integer 03 | 0 | **1** | 0 |
| q029 | Count `h:m` matches for ordinary integer 3 | 1 | **2** | 1 |

A is a single binding with `lex="03"`, `dt=<http://www.w3.org/2001/XMLSchema#integer>`, `identity="other"` and `numeric="equal"`. Counts are typed integers. [deciders.json](inputs/deciders.json) separates strict expectations from the default-model hypothesis. The verifier independently constructs all six answers and checks both sets against the original queries' registered expectations.

These controls distinguish term observation, object enumeration and bound probes. In particular, q027 and q029 project only integer counts. Differences in how the underlying object is serialized cannot by themselves explain those counts. The evidence isolates the effect of model choice along this execution path. It does not localize an internal operation or assess other Jena configurations.

## Coverage and scoring

Each model runs 57 queries on each of two encodings, for 228 primary answers. A second, fresh JVM loads the graph again for just the six controls in each model and encoding, for 24 additional answers. Each row below gives the **per-encoding** counts.

| Model | Panel | Exact | Other supported ties | Different bags |
|---|---|---:|---:|---:|
| Default (`value`) | Full | 34 | 4 | 19 |
| Same-term (`term`) | Full | 53 | 4 | 0 |
| Default | Six | 4 | 0 | 2 |
| Same-term | Six | 6 | 0 | 0 |

- Differences occur at q027–q041, q045, q047, q049 and q051. The 38 primary discrepancies and four repeats account for all 42 strict flags. The repeated panels duplicate observations, so the count of distinct affected queries remains 19.
- All 24 isolated answers match the corresponding full run byte for byte. Raw and escaped input yield identical answer bytes for every assignment within each model.
- q035 returns the padded term twice under the default model and once under same-term. q045 and q049 reverse the two triple patterns in a `sameTerm` filter. The default model returns a pair of ordinary terms in the first order and a pair of padded terms in the second. The same-term model returns no rows in both orders.
- q053, q054, q056 and q057 test tied language-tagged extrema. Observed winners lie within each column's candidate set and outside the stronger common first/last-row test. We keep this diagnostic separate from exact answers and from strict discrepancies. Winners outside the registered sets fail the check.

For these probes the verifier compares projected columns and unordered multisets of bindings. It preserves duplicates, missing bindings, lexical forms, datatypes and IRIs, folds language tags to lowercase, and treats plain strings as `xsd:string`. It records row sequence and wire digests separately. Blank nodes and unexpected result formats are rejected. The verifier covers this SELECT fixture only.

## Original capture

[ArqAnswers.java](source/ArqAnswers.java) is the unchanged value-study helper. The [single Java edit](source/same-term.patch) replaces `ModelFactory.createDefaultModel()` with `ModelFactory.createModelSameTerm()` for file inputs. The collector applies exactly this substitution in a separate compile directory and verifies both source hashes. The class name, query execution, N-Triples reader and JSON formatter stay unchanged.

The recorded runtime was OpenJDK 21.0.1+12-29 with Apache Jena 5.4.0. [protocol.json](protocol.json) contains the original ordered argument arrays, environment, file hashes for five JDK components, and 39 ordered dependency hashes. The two placeholders stand for the JDK directory and full absolute classpath. Each model used a distinct compile step and four independent JVMs in order `escaped-full`, `escaped-six`, `raw-full`, `raw-six`. For example, the compiler and first six-query invocation expand to

```sh
"$JAVA_HOME/bin/javac" -J-XX:ActiveProcessorCount=1 -J-XX:+UseSerialGC -J-Xint -J-Xmx1g \
  -proc:none -cp "$CLASSPATH" -d classes ArqAnswers.java
"$JAVA_HOME/bin/java" -XX:ActiveProcessorCount=1 -XX:+UseSerialGC -Xint -Xmx1g \
  -Duser.timezone=UTC -Dfile.encoding=UTF-8 -cp "classes:$CLASSPATH" ArqAnswers \
  escaped-six/graph.nt escaped-six/answers escaped-six/q005.rq escaped-six/q017.rq \
  escaped-six/q024.rq escaped-six/q025.rq escaped-six/q027.rq escaped-six/q029.rq
```

Each process receives only `LANG=C`, `LC_ALL=C`, `PATH=/usr/bin:/bin` and `TZ=UTC`. Each SELECT has a 180-second limit and each subprocess a 300-second watchdog. Receipt durations are preserved for provenance only. This is a correctness experiment.

[record/value.jsonl](record/value.jsonl) and [record/term.jsonl](record/term.jsonl) contain process statuses, stdout, stderr and every original answer as a UTF-8 string. [grades.tsv](record/grades.tsv) has per-answer checksums. [origin.json](record/origin.json) records fingerprints of the source audit and study. Private path metadata, binaries and dependency archives are excluded. The portable archive is verified against [assets.json](assets.json) independently of those original audit files.

## New JVM capture

Use a POSIX host, a complete JDK 17 or newer, Maven and a writable directory for a new run. Set `JAVA_HOME` to the chosen JDK. The Maven step may fetch dependencies. Use its offline mode if already cached.

```sh
RUN_ROOT="$(mktemp -d)"
mvn -q -f source/jena-pom.xml dependency:build-classpath "-Dmdep.outputFile=$RUN_ROOT/jena.cp"
python3 -IB -W error capture.py --java-home "$JAVA_HOME" \
  --classpath "$RUN_ROOT/jena.cp" "$RUN_ROOT/fresh-01"
```

Save the printed `ledger_sha256` separately. To verify again without Java, substitute that independently recorded digest below.

```sh
python3 -IB -W error identity.py replay "$RUN_ROOT/fresh-01" "<ledger_sha256>" --json
```

The collector requires every registered dependency checksum and restores the recorded classpath order. It fingerprints the installed JDK before and after the run. The replay reports JDK differences and wire changes separately. Changed typed bags, incomplete results or inconsistent control outcomes fail reproduction. The ledger covers `environment.json`, `value.jsonl` and `term.jsonl`. Keep `work/` private and review failed-process logs for host paths before sharing. Retain partial folders on interruption. Each retry requires a new folder.

## Boundary with the value study

The study's `prep.py` invokes the same Java source with different JVM settings. BSBM, WatDiv, LUBM, bsbm-pc28500, watdiv-sf100 and lubm100 use file inputs. The bi11 and bsbm100m suites pass a TDB2 directory, which takes the untouched `tdb.getDefaultModel()` branch. None of those suites was rerun here. Preserve existing oracle hashes and grades. Any comparison on a study corpus needs a separately identified paired capture and its own reference hashes.
