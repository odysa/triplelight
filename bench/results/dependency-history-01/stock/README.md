# Stock path closure diagnostic

This is a separate instrumented run of the stock evaluator at #764. It explains a difference in work between two equivalent path expressions on the dependency history. It supplies no elapsed-time comparison. Use the adjoining spelling experiment for performance.

## Public replay

Keep `../generator/` alongside this directory. Run here with Python 3.12 and its standard library.

```sh
shasum -a 256 -c SHA256SUMS
(cd ../generator && shasum -a 256 -c SHA256SUMS)
python3.12 -IBS -Werror replay.py
python3.12 -IBS -Werror test.py
```

The generator has 145 candidate panels. The 66 empty panels issue no queries. Each of 79 active panels has six spellings, giving 474 requests per pass. The forms **v/t/u** ask `?x p+ ?y` and **w/i/z** ask `?y ^p+ ?x`. The pairs v/w, t/i and u/z use VALUES, x-first tickets and y-first tickets respectively. VALUES uses integer slots and tickets use padded IRI slots. The panels span overlapping families and successive graph states.

`replay.py` regenerates 5,108 dependency triples, the roster and the positive-slot reference. It computes positive-length closure independently by BFS in both directions for the appropriate predicate. It reconstructs projected bindings in slot order, retaining repeated endpoint pairs and the exact slot types. It verifies the spelling reference inventory digest and every per-query fingerprint. The graph and roster determine the demands. The observed route witness supplies the branch choices. The replay derives and compares **all 1,896 rows** of `counters.tsv` in exact order and regenerates `summary.tsv`.

## What changed

The table gives one spelling per direction for one API and one pass. All three spellings within each direction had identical per-panel counter vectors on both APIs and both passes. Those repetitions do not multiply the evidence.

| Across 79 panels | Direct | Inverse |
|---|---:|---:|
| Demand slots / positive result rows | 2,685 / 1,541 | 2,685 / 1,541 |
| Distinct roots summed within panels | 379 | 580 |
| Closure invocations / memo reuses | 2,025 / 660 | 2,025 / 660 |
| Invocations on the CSR branch | 1,946 | 1,909 |
| Returned closure endpoints | 124,598 | 12,812 |
| Snapshot step calls / neighbor replies | 7,713 / 13,477 | 601 / 812 |
| Reconstructed edges across all closures | 216,905 | 23,935 |

The inverse form returned fewer closure endpoints on 78 panels. On **alternate-20-add** the count rose from 2 to 21 and snapshot neighbor replies from 2 to 44, with zero result rows either way. Inverse used more distinct roots on 46 panels, tied on 12 and used fewer on 21. Root count alone misses the large differences in expansion size. This comparison describes the recorded paths and order. It does not isolate the cost of CSR construction, predict a speedup or establish a general direction rule.

## What the instrumentation saw

Each API used one separate process with two passes over lexicographically sorted request keys, first embedded Rust IDs, then loopback HTTP. The 128 MiB cache setting and one Rayon thread follow [methods](../methods/README.md). CRJ was unset. The embedded and HTTP workers received fresh copies of the same store. Each ran 948 queries. The instrumentation affects execution and these workers must be kept separate from performance runs.

* `MECH185 B` records input size `n` and presence of a path budget. All budget flags are zero. This says nothing about system memory limits. `D` records the resolved pair in execution order. `E` records output count `result_rows`.
* `C` records direction, predicate, root, closure cardinality, branch and two snapshot counters. `calls` counts those records. There was one per distinct ordered pair within each query. `reused` counts subsequent occurrences with no closure event, including nonconsecutive repeats. `roots` counts distinct oriented sources within a query. `returned` sums closure cardinalities, including repeated work for the same source with different targets.
* `csr` counts observed calls via compressed sparse row adjacency. On the snapshot branch `visits` counts actual step calls and `adjacent` counts the neighbor entries returned by those steps. The CSR branch bypasses these two counters. Its zero placeholders convey no information about internal CSR visits or edge reads.
* `total_visits` and `total_edges` reconstruct a conventional traversal for each observed closure, expanding each reachable vertex and the root once and summing their directed degrees. They include CSR calls. They are graph-model quantities. Physical reads, internal CSR edge visits and construction work were not measured.
* `routes.tsv` records one symbol per demand in order. `s` denotes snapshot, `c` CSR and `.` reuse. The four API/pass instances of each key had identical routes and ordered typed fingerprints. The projection requires that equality before keeping one witness per key. It does not infer dispatch policy from the graph. Each fingerprint hashes compact ASCII JSON of the ordered bindings array with sorted object keys and no trailing newline.

At acquisition, the private check verifies every input pair and closure event in sequence, response inventory, projection, and every ordered RDF binding, including lexical value, datatype and multiplicity. It covers 36,984 result rows across 1,896 queries. The public projection omits response bodies and raw worker logs. Public replay verifies consistency with the graph, typed commitments and branch witnesses. It cannot independently attest that the workers ran.

## Collect a new diagnostic

Use the [methods setup](../methods/README.md) for the exact source, toolchain and Jena prerequisites. Use separate clean source trees `SOURCE` and `DIAG` at commit `21bdaff90aadda0d3c76e6be420c0e9c1ad6a151`. Supply absolute paths in the variables below. Reserve fresh names outside these packets for work, targets and outputs. First build the ordinary store with the unmodified source. The spelling oracle uses JDK 21 and Jena 5.4.0 with same-term semantics.

```sh
set -eu
(cd ../methods && shasum -a 256 -c SHA256SUMS)
python3.12 -IBS -Werror ../methods/prepare.py generate "$W"
python3.12 -IBS -Werror ../methods/prepare.py verify "$W"
python3.12 -IBS -Werror ../methods/prepare.py oracle "$W" spelling --classpath "$JENA_CP"
sh ../methods/build.sh "$SOURCE" "$BASE"
python3.12 -IBS -Werror ../methods/prepare.py store "$W" "$BASE/workers"
gzip -dc instrument.patch.gz | git -C "$DIAG" apply --check -
gzip -dc instrument.patch.gz | git -C "$DIAG" apply -
sh ../methods/build.sh "$DIAG" "$TRACE"
python3.12 -IBS -Werror capture.py "$RAW" "$EXPORT" --collect "$W" "$TRACE/workers"
for name in counters.tsv routes.tsv summary.tsv
do
    cmp "$name" "$EXPORT/$name"
done
```

The exact diagnostic patch requires bound endpoints and one positive link. Use it only on this workload in the disposable source tree. The capture calls the stock spelling session runner with its own instrumentation. It requires the expected typed answers, schedule, event shapes and identical routes across repetitions. Preserve any errors or differences as new outcomes. Do not overwrite this evidence or publish private session files. To recheck a completed private capture, run `python3.12 -IBS -Werror capture.py "$RAW" "$NEW_EXPORT"` with a fresh output path and no collection flag.
