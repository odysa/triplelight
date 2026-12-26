# Reproducing the eight value-study inputs

The study uses **84 fixed SELECT requests**. The first four fixtures are
synthetic operator tests from [workload.py](../workload.py). The last four use
upstream data generators and existing repository query captures. These runs
do not constitute official benchmark scores, fresh driver mixes or an
entailment evaluation.

| Runner suite | Generator | Query source | Requests | N-Triples lines | Distinct triples in Jena |
| --- | --- | --- | ---: | ---: | ---: |
| `bsbm` | Synthetic BI, scale 1 | BI Q1, Q3, Q4 shapes | 3 | 9,207,080 | 9,207,080 |
| `bi11` | Synthetic BI, scale 11 | Same three shapes | 3 | 101,277,080 | 101,277,080 |
| `watdiv` | Synthetic star | C3-shaped star | 1 | 4,291,667 | 4,291,667 |
| `lubm` | Synthetic university | Triangle, scan, aggregate | 3 | 9,720,000 | 9,720,000 |
| `bsbm-pc28500` | BSBM tools 0.2, 28,500 products | [Explore capture](../../bsbm/README.md) | 20 | 10,102,032 | 10,102,032 |
| `bsbm100m` | BSBM tools 0.2, 284,826 products | [100M Explore capture](../../bsbm100q/) | 20 | 100,000,748 | 100,000,748 |
| `watdiv-sf100` | WatDiv v0.6, SF100 | [Basic templates](../../watdiv/README.md) | 20 | 10,997,468 | 10,914,314 |
| `lubm100` | UBA 1.7, 100 universities | [Plain RDF adaptations](../../lubm/README.md) | 14 | 13,879,970 | 13,409,395 |

[sources.json](sources.json) records generator archive locations and SHA-256
digests, the exact N-Triples byte counts and hashes, line counts, model sizes
and Jena backend. [oracle.tsv](oracle.tsv) records each query in runner order
with its UTF-8 SHA-256, row count, typed digest and unmodified Jena JSON digest.
Both manifests come from the packed study plans. The source hash covers line
order and duplicates. The graph size counts unique triples.

## Check a packed panel without the graphs

From the repository root, set `PANEL` to the directory containing the packed
`SUITE.json.gz` files. For example, to check the BI scale-11 plan, run

```sh
STUDY=bench/vldb/value_study
python3 "$STUDY/prep.py" bi11 --stage receipt --data "$PANEL"
python3 -m unittest discover -s "$STUDY" -p test_prep.py
```

This checks a plan against the manifests and the current query texts, including
the exact historical wire hashes. It cannot re-establish which graph bytes a
run consumed. The full data check below hashes the files themselves.

## Prepare local data and answers

Use POSIX, Python 3.12+, a JDK with `java` and `javac`, and a local Maven
cache containing the dependency plugin and the closure of
`org.apache.jena:jena-cmds:5.4.0`. The local replay recipe uses JDK 21.
Supply the generator archives listed in [sources.json](sources.json) under
their exact filenames in `ARCHIVES`. WatDiv also needs the dictionary and
headers described below. No preparation step downloads dependencies.

Set `DATA` to an absolute scratch directory outside the checkout. All eight
graphs together occupy 50,161,424,054 bytes. Leave additional room for
generator intermediates, answer files and one temporary TDB2 database.
Run one suite at a time. The Java heap limit is 14 GiB for the loader and
ARQ. Large result checks also need memory for Python's parsed bindings.

```sh
set -eu
STUDY=bench/vldb/value_study
mkdir -p "$DATA"
mvn -o -q -f "$STUDY/jena-pom.xml" dependency:build-classpath \
    "-Dmdep.outputFile=$DATA/jena.cp"
for suite in bsbm bi11 watdiv lubm bsbm-pc28500 bsbm100m watdiv-sf100 lubm100
do
    python3 "$STUDY/prep.py" "$suite" --data "$DATA" --archives "$ARCHIVES" \
        --boost-include "$BOOST_INCLUDE" --classpath "$DATA/jena.cp"
done
```

Each invocation prepares `SUITE.nt`, `SUITE.jena.log` and
`jena-SUITE/KEY.json` for [run.py](run.py) with the same `--data`.
Existing files are checked. The default stage creates missing inputs and
then verifies them. Use a fresh directory to replace a partial or changed
oracle. The separate stages support machines with different prerequisites.

* `--stage source` generates or verifies the graph. Only UBA conversion needs
  Jena in this stage. A pre-existing `SUITE.nt` needs no generator.
* `--stage oracle` checks the graph and produces a fresh oracle. It refuses to
  overwrite existing answers or a log.
* `--stage verify` checks graph bytes, the logged distinct count, successful
  query statuses, response sizes and typed answers without starting Jena.
  Add `--strict-wire` to require byte-identical JSON. Otherwise wire-only
  changes are reported, including changes in unordered row order.

## Generator details and limits

* The synthetic generators run deterministically. BI multiplies products,
  producers and reviewers by the scale, retaining ten offers and twenty
  reviews per product. The scale-11 queries are unchanged.
* BSBM uses the archive's built-in data seed 53223436 and
  `-fc -pc N -s nt` with the shipped dictionaries. The replay pins the
  original host's `America/New_York` timezone for Java calendar arithmetic.
  The smaller Explore capture documents driver seed 808080. Both scales
  reuse the checked-in SELECT texts, without assuming identical parameters.
* UBA uses seed and index 0 with the univ-bench OWL ontology. RIOT 5.4.0
  converts 2,007 files in numeric university and department order, in batches
  of 500. Each ontology's file subject becomes `file:///lubm/UniversityU_D.owl`.
  No inference runs. The fourteen queries use concrete classes where needed.
* WatDiv sets both generator seeds to 20261112. Its unbounded date predicates
  also use the local day. Replay freezes the two default upper bounds at
  2026-12-25, inferred from the original graph and saved-state timestamps in
  Eastern time. The generation log records only the two seed edits.
  The recorded build used Apple arm64, `clang++ -std=c++14 -O2 -w` and Boost
  1.92.0_1 headers. Set `BOOST_INCLUDE` to the directory containing `boost/`.
  The generator reads `/usr/share/dict/words` and its own name dictionaries.
  Both the words and `saved.txt` hashes are checked. C library random
  sequences and container iteration can vary by platform. If byte reproduction
  fails, use a copy of the verified graph. The twenty existing queries are
  fixed independently of the newly generated state.

## Independent answers

[ArqAnswers.java](ArqAnswers.java) runs SELECT with a 180-second timeout per
request. The two graphs above 100 million lines use fresh phased TDB2 loads.
The other six use an in-memory model. The replay sets four active processors,
a 1 GiB initial heap and a 14 GiB heap limit. These are replay settings.
The archived loader logs do not identify every original JVM flag.

The three smaller synthetic runs originally used the streaming SP² reference
worker, reading the N-Triples as Turtle and joining query whitespace into one
line. Replay uses the same Jena version through `ArqAnswers` with N-Triples
and the original multiline requests for all suites. Neither path asks
TripleLight for answers. The [runner](inputs.py) compares typed JSON bindings,
preserves duplicates and requires sequence equality for queries containing
`ORDER BY`. Ties, floating-point accumulation and limited unordered results
can vary. A typed mismatch fails verification even if a different ordering
would be legal under SPARQL.
