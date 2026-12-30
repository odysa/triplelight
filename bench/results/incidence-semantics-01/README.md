# One RDF graph through three storage backends

**All 234 embedded calls matched the independent fixture oracle.** The same 39 SPARQL queries ran through the four-index V5 disk snapshot, the read-only compressed incidence snapshot (SEG) and the in-memory store, each with owned and ID-returning options. The comparison covered 3,246 result rows including Boolean answers. The 222 synthetic N-Triples records include four duplicates. The RDF graph has 218 distinct triples, 210 terms and 12 predicates.

| Native check | Observed result |
| --- | ---: |
| SPARQL calls matching the oracle, each backend | 78 / 78 |
| Exact prefixes across six orders, V5 and SEG combined | 5,484 |
| Seek and scan-from targets, including reverse jumps | 11,376 |
| Two-key adjacency lists | 1,912 |
| Ordered weighted SEG pages matching nested loops | 672 / 672 |
| Pages with denied scratch, still correct | 11 |
| Pages running window selection / sparse continuation / both | 8 / 5 / 2 |

The SPARQL checks use one executor with three storage implementations. The [independent Python oracle](fixture.py) computes each answer from lexical RDF triples using joins, multiset operations, filters and positive transitive closure. This fixture tests a specific set of semantics. It supplies no latency, scalability, external-engine or standards-conformance result.

## Offline replay for CI

From this directory run

```sh
bash verify.sh
```

The command needs only Bash and Python 3.12 or 3.14 with the standard library. Set `PYTHON` to select an interpreter. It checks the manifest, restores every measured result from [answers.tsv](answers.tsv) and [cells.txt](cells.txt), verifies all 234 per-call hashes and the original full response hash, and compares the results to regenerated expectations. It also checks coverage and counters from [orders.tsv](orders.tsv) and [pages.tsv](pages.tsv). Eighteen mutation controls cover altered answers, projections, blank labels, lexical forms, order, missing records, invalid admission, and graph changes. A valid permutation of an unordered bag must still pass the answer comparator.

The [wire model](wire.py) regenerates all 210 term assignments independently. A stored ID combines the kind tag with the zero-based position of its N-Triples spelling in the full sorted term set. Python rebuilds both ordered streams and the complete SEG image. It computes each predicate's object ranks, boundaries and stable inverse and chooses a global, unit-stride or paged encoding for each column. The 5,232-byte PSO and POS streams and 4,192-byte image must match [the writer commitments](streams.json). The image SHA-256 is `6d60e694e9940ddae81602a1f3139ab7a5ea593a4311f9e79d70eb4dd1c4c8bd`.

## Native reproduction

Use a 64-bit Unix host, Rust 1.100.0, the locked Cargo dependency cache, Bash, `patch`, `shasum`, and Python. Set `SOURCE` to the repository root at the revision that introduced this directory. [source.json](source.json) pins the input bytes. The local staging tree, before the evidence was added, had label `7366db823153fcab807f929a80ebc16cb3b814d3`. The runner checks all 584 copied inputs, including manifests, toolchain, lockfile and source resources. Documentation outside the source directories can change. Set `WORK` to a fresh external path whose parent already exists.

```sh
set -eu
export RUSTUP_TOOLCHAIN=1.100.0 PYTHON=python3.12
bash writer.sh "$WORK"
"$PYTHON" -IBS -Werror run.py run --source "$SOURCE" \
    --writer "$WORK/reader/rect" --out "$WORK/evidence"
python3.14 -IBS -Werror run.py replay --out "$WORK/evidence"
```

[writer.sh](writer.sh) restores [the historical sources](../incidence-history-01/README.md), applies [segmentation](../incidence-segments-01/README.md) and [streaming](../incidence-stream-01/README.md) and calls the [reader build](../incidence-reader-01/build.sh). The writer source manifest must hash to `38fadfab01cf7405e72768967a531f77b7f9d034d9c805d250ade199fd8feccc`. All 26 files must match. The original executable had SHA-256 `951eb8c18991ff8f57858e2901dccdacc2b188ef7bc262bb116a12df3cb2692d`. A fresh sibling build can have a different executable digest. It must match its own `programs.sha256`. For a separate trusted build supply `--writer-source PATH --writer-sha256 HEX` with the executable. The pinned original executable also accepts a separate `--writer-source PATH` alone. Build records give consistency checks. The caller must trust the compiler and executable.

The runner adds the [same integration test](semantics698.rs) only to a disposable workspace, clears inherited TripleLight flags, and runs the locked offline test with its own Cargo target and one Rayon thread. An unsuccessful run retains its log, status and partial artifacts in the output directory. A new run must reproduce the term assignments, complete writer bytes, dictionary digest, ordered storage coverage and page records. Only unordered SPARQL bags may change row order. The fresh receipt preserves the actual outcome digest.

## What was compared

1. The native test verifies the four V5 order headers and snapshot, resolves every graph term in both directions and checks injective IDs. The sorted PSO feed comes directly from the independently deduplicated lexical graph with those IDs. Both physical orientations are read back and compared before opening SEG. SEG receives just `graph.seg` and a byte-identical copy of V5's `dictionary.unified`. Memory imports the original N-Triples independently.
2. Raw SELECT IDs are decoded through the queried backend. ASK returns a Boolean in both modes. Projections, repeated solutions, blank identity within this single document, unbound cells, language tags and datatypes are checked. The suite covers repeated variables in all positions, unbound and shared predicates, chains, stars, a triangle, OPTIONAL, MINUS, UNION, VALUES, DISTINCT, paths, lexical, numeric and date filters, COUNT and grouped distinct counts. Only the two explicit ORDER BY cases compare sequences.
3. V5 and SEG scans cover SPO, SOP, PSO, POS, OSP and OPS. Every populated prefix of lengths zero to three participates, plus missing extensions at each depth. The test checks first keys, scans, counts, probes, seeks, restart suffixes and rank ranges. SEG must reject an incorrect degree before emission. V5 can decline unsupported rank operations before output.
4. The page oracle uses an explicit nested loop ordered by outer subject, shared object and inner subject. It includes diagonal pairs, sparse gaps, reversed roles, missing predicates, zero limits, partial runs, maximum offsets and scratch denial. Native assertions cover actual cursor and page cells. Offline replay checks their retained counters and coverage. The compressed dictionary bytes were compared live. The independent wire model checks the full term map.

## Evidence format

[run.json](run.json) and [verified.json](verified.json) preserve the original acquisition receipt and replay result. The original kit digest in the receipt predates this public wrapper. Each answer line gives backend, mode, case, status, projection, cardinality, SHA-256 of the original header and response rows, then flattened zero-based vocabulary indices. A dash in the final field denotes zero cells. The vocabulary itself contains the unbound marker `-`. [fixture.json](fixture.json) pins the generated graph, query suite and per-case counts.

Order records give backend, permutation, prefixes, seek targets and two-key tails. Page records give the two predicate names, sparse and admission flags, offset, limit, returned and skipped counts, admitted bytes, denial flag, selection rounds and frontier occurrences. Some offsets coincide on short or empty joins. All assignments remain in the recorded order.

## Measurement and release

The `kit` field of [run.json](run.json) identifies the acquisition inventory, taken before packaging the results. The release manifest also includes the receipt and this explanation. A second native run after adding ID checks, cancellation and workspace guards reproduced the earlier 234 outcomes and all 672 page checks byte for byte. The public receipt records this second run. The query fixture uses the unmodified SELECT pipeline. It tests weighted page primitives separately.
