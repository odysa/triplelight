# SP²Bench replay

[Observed results](../../results/system-sp2-v1/README.md) cover Freiburg's
[SP²Bench queries](https://dbis.informatik.uni-freiburg.de/index.php%3Fproject=SP2B%252Fqueries.php.html)
on generated DBLP-like graphs. The [benchmark paper](https://arxiv.org/abs/0806.4627)
describes the generator and the motivation for each query. The local
contribution here is a controlled replay, independent result checks and
a storage interaction study. The [exact donor-selection model](donor-selection.md)
examines limits on projected reads. The [grouped Q4 variants](group_counts.md)
exercise bag and distinct counts on ordered comparisons.

## Verify the published observations offline

From the repository root, Python 3.11+ suffices for the audit.

```sh
python3 -B -m unittest discover -s bench/vldb/sp2
python3 -B bench/vldb/sp2/exact_release.py bench/results/system-sp2-v1
python3 -B bench/vldb/sp2/donor_report.py bench/results/system-sp2-v1
```

The commands replay the primary receipts and all follow-up checks. It checks assigned
order, boot, graph and query identity, release pins, controls, reference
agreement, typed signatures, visible failures, mirrored snapshots and
the byte decomposition. It recomputes `summary.json`, `cases.csv`,
`focus.json`, `factorial.json`, `requests.json` and the comparison tables from compressed journals.
Recomputing RDF results, cryptographic digests of the actual response
bodies and physical frame contents requires running the engines again.
Journals contain no upstream source, queries, graph or result rows.

## Run the engines

Use a Unix host with Python 3.12+, uv, curl, C++98-compatible c++/make,
JDK 21, Maven, shasum and Rust 1.100.0. Fetch the pinned commits if
your checkout lacks them. A new private directory holds the compilation
targets, generated graphs, dependency receipts and all trials.

```sh
git cat-file -e 3264a0346427baeb207b65ff92efc4a4353affb6^{commit}
git cat-file -e 55fd50c1e349afde8d337f4d089cff0f5493d42e^{commit}
git cat-file -e 5c838df5b9725d0ee24ce96ec23cebbe1f9074d1^{commit}
git cat-file -e 2239b075b6d66bd417cfca537db66f069cb14eff^{commit}
git cat-file -e a56ed96bcbee7751242d2638470a38ac35c59ae5^{commit}
nice -n 10 bash bench/vldb/sp2/replay.sh "$HOME/sp2-private-run"
```

The [Freiburg download page](https://dbis.informatik.uni-freiburg.de/index.php%3Fproject=SP2B%252Fdownload.php.html)
identifies the v1.01 fix for platform differences in v1.00. The replay
downloads the full archive and requires SHA-256
`6640506cf2e2d142ea3435b1b8cc3999879349ebcd1a3cdc601db831f5cb3d73`.
The distribution identifies the generator as BSD licensed and includes
`COPYING`. The script retains that file and records its SHA-256. It
compiles the supplied source without edits and leaves bundled binaries
unextracted. Compiler flags select native width, `-O2`, C++98 and
disabled floating-point contraction. Darwin maps `fopen64` to `fopen`.
The original pseudorandom generator initializes its 624-word state
with the corresponding indices. The CLI has no seed argument.

The requested sizes are generator targets. It finishes a batch before
terminating, so the actual counts exceed the labels. Despite the
distribution README's N-Triples description, the emitted prefix
declarations and abbreviated names require Turtle parsing. PyOxigraph
0.5.13 expands this into N-Triples in source order with blank-node
renaming disabled. The generator, parser, query and both graph hashes
are retained. Recheck them before pooling runs from other toolchains.

The standalone script stages the original and corrective revisions from Git, builds each
original Boolean probe and the locked release binaries once, and runs subjects
serially. The observed campaign used the same release flags and an
existing Cargo target for the CLI and SELECT binaries, touching Rust
inputs before each build. Boolean probes used fresh targets in both
cases. A future rebuild may differ in binary hash, timing and resource
use. Keep every raw run separate. `--seal` refuses to replace evidence.
If a process exits prematurely, its unfinished JSONL file remains in
`receipts`. The offline audit refuses to score a truncated panel.

## Structure

Before this study the WDBench embedded workers each admitted only a
SELECT result. In this study the two existing protocols are unchanged.

```mermaid
flowchart LR
  W[WDBench driver] --> I[ID SELECT worker]
  W --> O[Owned SELECT worker]
  W --> H[Loopback HTTP]
```

```mermaid
flowchart LR
  F[Freiburg archive] --> P[Private generator and query manifest]
  P --> T[Turtle]
  T --> J[Jena ARQ]
  T --> D[Graph relations]
  T --> N[Expanded N-Triples]
  N --> X[PyOxigraph]
  N --> B[Build and verify]
  B --> W[Existing ID, owned and HTTP workers]
  B --> A[Separate Boolean worker]
  B --> C[POS frame checker]
  J --> V[Offline audit]
  D --> V
  X --> V
  W --> V
  A --> V
  C --> V
```

`compile_ask.py` copies `ask.rs` only to staged, locked benchmark
packages. It tests true, false and a SELECT rejection on both frozen
revisions. The extra worker invokes `query_with` and consumes
`QueryResult::Boolean` directly. It never rewrites ASK as SELECT.
The timer ends before serializing the Boolean. Earlier SELECT-only
failures remain in the primary panel.

## Answer rules

* All 17 supplied query variants run without algebraic changes. The
  single-line pipe protocol replaces line endings with spaces. The
  source and framed query hashes are separately bound. The additional
  unsliced Q11 runs only in the reference pass.
* SELECT signatures preserve variable names, RDF kinds, lexical forms,
  datatypes, language tags, unbound positions and multiplicity. Missing
  literal datatypes mean `xsd:string` and language tags use lowercase.
  [RDF concepts](https://www.w3.org/TR/rdf11-concepts/#section-Graph-Literal)
  distinguish lexical term identity from value equality.
* At most one distinct blank node occurs per result row in this panel.
  Compare the ground bag and the multiset of per-node incidence bags,
  replacing the local identifier by a marker within each row. Any
  bijection preserves these bags. Conversely, pair nodes with identical
  incidence bags to obtain a bijection preserving every binding and
  duplicate. Multi-node rows are rejected as unverified.
* Q2 orders by projected integer year. Require a nondecreasing key
  sequence as well as bag equality. This permits permutations within
  tied years. For Q11, both external engines also evaluate the complete
  ordered stream. Compare rows 51 through 60 with the supplied page,
  check both boundaries for ties, and enforce sorted output. The
  projected string is the entire sort key, so splitting identical keys
  cannot change the projected answer.
* `relations.py` derives Q4 from distinct names grouped by journal.
  It hashes globally deduplicated ordered pairs a group at a time.
  Q5a intersects author names, Q5b intersects identities, and Q12a
  checks existence of Q5a. Q6 uses the first year per author, retaining
  publication and class multiplicity. For Q7, let `targets(S)` be typed
  documents reached via reference bags from S. For typed documents D,
  take `targets(all) − targets(D − targets(D))` and project distinct
  titles. This evaluates the two nested anti-joins without SPARQL
  execution. It shares a Turtle parser with PyOxigraph.

## Targeted correctness regression suite

The generated equality graphs are extra diagnostics. They are independent
of the upstream queries and remain outside benchmark completion rates.
Use `python3 -B bench/vldb/sp2/equality.py NEW_DIRECTORY` to inspect the
37 microqueries, generated N-Triples and manual expectations. They cover
homogeneous strings, mixed datatypes, repeated projections, language
tags, numeric promotion, unsupported literals, NaN, timezones, resource
identity and unbound operands. The [SPARQL equality rules](https://www.w3.org/TR/sparql11-query/#func-RDFterm-equal)
and [COALESCE](https://www.w3.org/TR/sparql11-query/#func-coalesce)
motivate separate tests of false and expression error. The fixture
records the observed false convention of both external implementations
for a plain string compared with an integer.

For a corrected release, supply its complete revision, executable
checksums and a new output path. This command selects empty controls.
Use `--release system` for the build and query preset in `policy.json`.

```sh
python3 -B bench/vldb/sp2/check_equality.py "$NEW_OUTPUT" \
  --release main "$FOLDER" --revision "$REVISION"
```

The 89 assigned requests comprise 26 SELECTs on both embedded workers
and all 37 variants on HTTP. The `--http-only` option limits a follow-up
to 37. Each row with `matches` carries the reference verdict, measured
status and complete answer digest or Boolean. The separate native ASK
suite uses the original frozen revisions only.

## Follow-up expression and range probes

`comparison.py` issues 34 ordered operand pairs via both VALUES and
stored triples. The nine Boolean projections are `=`, `!=`, `<`, `<=`,
`>`, `>=`, `sameTerm`, `IN` and `NOT IN`. An omitted binding records an
expression error. In [comparison.csv](../../results/system-sp2-v1/comparison.csv)
`Y` and `N` represent true and false, `E` an unbound expression and `?` an
incomplete response. Each cell is a vector in this operator order.
Scores separate cells where the external engines agree, split or fail.
Agreement with another implementation is an observation. Standards
interpretation is a separate step.

The `--windows` panel uses disjoint predicates for calendar-valid
and malformed inputs. Twelve items each have one February and two
March records. The dateTime series adds a fourth at leap-day
`24:00:00`, which contributes to March, with UTC and timezone-free
series kept separate. Bounds alternate between the canonical March 1
midnight and its end-of-February spelling. The malformed series adds
a February 30 row that should fail both ranges. Two joined GROUP BY
subqueries must return the correct counts per item. The typed
expectation and both independent engines check every result.

To check another release, use the same folder, SHA and empty control
settings used for the 89-case check above.

```sh
python3 -B bench/vldb/sp2/comparison.py "$NEW_MATRIX" \
  --release main "$FOLDER" --revision "$REVISION"
python3 -B bench/vldb/sp2/comparison.py "$NEW_WINDOWS" \
  --release main "$FOLDER" --revision "$REVISION" --windows
python3 -B bench/vldb/sp2/correction.py "$FOLDER" "$REVISION" \
  "$PRIVATE_RUN/graphs/10000" "$NEW_GRAPH_CHECK"
```

The last command checks the original 10k graph in a single pass. It
never enters the timing or throughput aggregates. The frozen report
pins both corrective query logic revisions and the individual worker
digests. Keep new experimental receipts separate.
