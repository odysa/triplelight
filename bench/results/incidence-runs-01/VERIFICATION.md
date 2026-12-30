# What the evidence establishes

## Inputs and release

The four cases use the [WDBench query revision](https://github.com/MillenniumDB/WDBench/tree/6767ee2612ad0cde510c3e2791f4ad7acf7794ab) and [Zenodo source HDT](https://doi.org/10.5281/zenodo.13741626) with the project's [derived-55-v1 transformation](https://github.com/odysa/triplelight/blob/96cf7081bb045ae27d9b2b97d36a5efa62eb83ab/bench/vldb/wdbench/README.md). The reader opened the same [numeric SEG image](https://github.com/odysa/triplelight/blob/96cf7081bb045ae27d9b2b97d36a5efa62eb83ab/bench/results/incidence-billion-01/README.md) of 1,253,567,798 triples and the same 3,086,177,252-byte dictionary throughout. The input wrapper kept all four original patterns and projected every variable. No pagination, row cap, grouping or result sampling was added.

[Design commitments](evidence/design.json) identify the historical `fs937` aggregate by staged Git **tree** `0086c2422eb3dc02898473defdff647b178ec3d5`. This tree combines the experimental projector, predicate-run cursor and separate weighted access work. Its identity is a source fingerprint. It does not name a public baseline commit. One release worker and one physical layout served all 40 assignments. The paired comparison leaves `TL_SEGMENT_STORE=1` and `TL_OPTIONAL_BAG=share` fixed.

The run used macOS arm64, Rust 1.100.0 in release mode, four Rayon threads, a 1 GiB working budget, a 6,144 MiB storage-cache setting and 120 seconds per query. Worker and verifier RSS ceilings were 8 GiB and 256 MiB. Exit-time RSS checks used Darwin `wait4`. The largest verifier reached 2,326,528 bytes. The 2,821 joint samples, about 200 ms apart, reached 1,756,446,720 bytes and can miss transient peaks. [Process counters](evidence/resources.json) follow [worker launch order](evidence/launch.txt). The screen ledger recorded zero spill bytes. Its allocation diagnostics were disabled in the paired workers. Regular-file writes by children were capped at zero. Frames streamed through pipes. The 247,713,499-byte deployment footprint recorded just before the summary includes the build and logs. Query scratch peaks and ingestion costs remain outside this measurement.

## From RDF triples to complete bags

An independent C++ reader followed the source HDT bitmap, using the same validated term translation. It sorted mapped objects per posting, deduplicated RDF triples and assembled reference postings independently of SEG. The duplicate-code count in [the translation receipt](evidence/codes.json) is zero. Input and translation are shared assumptions. The check does not independently establish lexical normalization.

For a subject with positive P17 degree a, let b, c and d be its P3761, P3793 and P1549 degrees. Write p(x) = max(1,x). For 373 a subject must satisfy P31/Q5, and u, v, w denote degrees for P106, P1449 and P646. The [degree histogram](evidence/degrees.json) omits subject identities. A zero triple in the second family records a group miss.

| Case | Rows per subject | Total rows | Unbound cells | Largest subject |
|---|---|---:|---:|---:|
| 185 | a p(a b) p(c) | 13,999,904 | 41,988,815 | 595 |
| 186 | [a p(d)]² | 16,250,854 | 31,975,274 | 17,161 |
| 187 | a p(b) p(c) | 13,999,822 | 27,992,254 | 80 |
| 373 | p(u v w) | 9,192,669 | 27,525,399 | 90 |

The formulas preserve every role. In 185 the optional pair contains a second P17 choice and a P3761 choice. A miss leaves both columns unbound. Equating the two P17 variables would erase 82 rows. In 186 the first P17 guarantees that the second finds a match. Their independent choices yield 2,031,570 rows with unequal values. The two P1549 roles likewise give 230,084 rows with unequal values. [Degree checks](degrees.py) recover these counts directly from the histogram.

At acquisition the comparator checked column identities, row counts, unsigned IDs, unbound positions, multiplicities and EOF. Every worker emitted subjects in increasing order. For projector results the last textual leaf varied fastest. For ordinary results the comparator accepted any order within a subject while requiring the complete bag. These are physical checks stricter than unordered SPARQL equality. Across the 35 accepted frames, including repeats, the original comparison processed 498,084,271 rows and 2,434,843,704 ID cells in 19,478,751,119 bytes. Across one reference per case there are 53,443,249 rows and 244,023,754 cells.

## Offline audit

The retained [reference inventory](evidence/refs.sha256) commits to the original posting files. The [reference checks](facts.py) recover query digests from structural declarations, check statistics and reconcile the degrees, masks and grouped counts. [Trace checks](traces.py) bound seeks and verify the same logical projector work across cursor settings. The [assignment checker](panel.py) fixes all 32 launches and the prerequisite screens. The [equality checker](capture.py) validates every recorded outcome against the reference and degree totals.

[Receipt replay](verify.py) cross-checks those results with the original diagnostics, clocks, resource records and both exit statuses. It reconstructs the per-worker files, individual verdicts and [paired audit](evidence/audit.json) in memory and requires all 235 hashes to reproduce the manifest digest `6a61ec6843c8e41a19795b115dc252ea83230551e0082f2a9b4d26c779e2958e`. [Mutation tests](test_receipts.py) exercise rejected edits outside the package hash check. The [synthetic checks](test.py) cover degree products, gap bounds, framing errors and incomplete workers.

This release audits the historical receipts. Degree histograms alone cannot establish equality of bindings. Repeating the full comparison requires the pinned source image, term mapping, posting references, executable and comparator. The retained evidence cannot recover discarded frames, replay resident memory or remeasure clocks.
