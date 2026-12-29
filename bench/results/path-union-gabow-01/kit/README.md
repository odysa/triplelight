# Sparse lowlink versus paged Gabow

This is a preregistered synthetic crossover on one local LP64 machine. The primary questions concern positive returns, workspace admission and physical neighbor probes. Latency is exploratory. Neither a default change nor a real-graph speed claim follows from this experiment.

## Treatment and controls

| Arm | Binaries | TL_PATH_UNION | Role |
|---|---|---|---|
| K | K | sparse | 16-bit active lowlink stack |
| G | G | sparse | paged Gabow with bit stacks |
| U | K | unset | ordinary fallback control |
| W | G | unset | ordinary fallback control |

Each executable directory contains `triplelight` and `wdbench-ids`. Use identical build options, architecture and compiler. Four distinct executable hashes are mandatory. Both sources derive from commit `56228c321436fb82d59cb467b9b6cee4ba511db8`. The fixed 20-file inventories differ in Fresh, sparse search and pressure tests. `study.py` pins their hashes, both cumulative patch hashes and the incremental patch hash. Supply that incremental patch as `--diff`. Each source argument accepts either the source root for file-by-file checks or the exact inventory file for digest-only binding. The latter relies on separate build provenance. Repeat `--history` to bind both applied cumulative patches, build receipts or previous publication seals. History pins record path, length and digest. Supplying the optional source bridge `identity.json` also checks base, incremental patch, both overlays and cumulative hashes, then binds its 642-file source digests. This establishes artifact identity, while the mapping from executable to compiled source still relies on build provenance. Inspect the registration before launch.

Run from this directory in a single uncontended session. Reserve a fresh directory name under an existing parent. Keep external seals outside it. Only `run` starts native processes.

```sh
set -eu
umask 077
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror tests.py
python3.12 -IBS -Werror study.py freeze --work "$WORK" \
  --k-bin "$K_BIN" --g-bin "$G_BIN" --k-source "$K_SOURCE" --g-source "$G_SOURCE" \
  --diff "$DIFF" --history "$K_PATCH" --history "$G_PATCH" --history "$IDENTITY" > "$WORK.seal"
PIN=$(cat "$WORK.seal")
rc=0
python3.12 -IBS -Werror study.py run --work "$WORK" --seal "$PIN" > "$WORK.receipt" || rc=$?
if test -s "$WORK.receipt"; then
  python3.12 -IBS -Werror study.py report --work "$WORK" --seal "$PIN" \
    --receipt "$(cat "$WORK.receipt")" > "$WORK.report.json"
else
  python3.12 -IBS -Werror study.py report --work "$WORK" --seal "$PIN" > "$WORK.partial.json" || true
fi
exit "$rc"
```

The report can also be rebuilt with Python 3.14 and compared bytewise on the same host. No binaries, patch files or source roots are needed for replay. The receipt binds launch records, raw diagnostics, clocks, worker receipts, response and error bytes, and snapshot manifests. Derived reports, transient scratch and the store are excluded. An external copy of both digests protects against a rewritten local archive. A missing acquisition receipt permits partial inspection only. Keep failed directories. Never resume, retry a label, replace a failing observation or discard an entire failed run.

## Frozen workload

| Profile | Triples | MiB | Arms | Cases, timed | Workers | Assigned |
|---|---:|---:|---|---:|---:|---:|
| stress | 184,852 | 1 | K G U W | 5, 0 | 8 | 40 |
| fan | 663,220 | 64 | K G | 8, 8 | 36 | 544 |
| ordinary | 6,547 | 64 | K G U W | 27, 11 | 72 | 1,624 |

The three RDF inputs occupy 56,997,876 bytes. Snapshots are shared within each profile. The expected capture is well below 350 MiB using deduplicated responses. This is an input and expected output estimate, with no filesystem quota. The challenge and ordinary graph and answer bytes reproduce the earlier sparse tests. Probe measurements are limited to fresh diagnostic sessions. All treatment and control diagnostics set `TL_PATH_UNION_TRACE=1`. Controls must have no diagonal marker, as must every timed sample.

* **Stress** first varies maximum depth from 65,535 to 65,536 at a fixed 65,536 candidates and one survivor. Predict direct K success then a 65,535-slot K refusal, and direct G success on both. The 179,616-candidate chains contrast depth 64 and 40,960. A 64-way star stresses the reverse slot lookup. The generator independently checks every chain arc, endpoint membership, maximum depth, isolated self-loop and star. There are no timed challenge controls. A classified memory limit on the four chain cases is admissible evidence of failure and never an answer. Correct fallback after a decline is a match with no direct credit.
* **Fan** uses four disjoint graphs of sizes 32, 128, 512 and 1,024. At each size p sends 0 to every positive rank, q sends 1 to 0 and each i ≥ 2 to 1 through i−1. The reversed query interchanges the two labels in the path expression on the same data. Every vertex reaches 0, and 0 reaches all vertices including itself via 1. An independent byte verifier checks edge legality, sorted uniqueness, exact degrees, query templates and sorted IRI answers. No transitive pairs are materialized. Fixed-width labels encourage rank order. The measured counters test that assumption. The generic closure is omitted here to bound work on a large dense graph. No claim compares against it on fan.
* **Ordinary** is a negative control for specialization. It includes mixed cycles, skew, acyclic graphs, eight arms, empty domains, duplicate links, blank nodes, order, windowing and unsupported forms. Eleven predetermined cases are timed. Truth comes from independent positive searches and the graph definitions. The checker enforces typed unary cells, multiplicity, blank-node bijection, ID row count and specified order. Slower cases remain in every summary.

## Physical predictions

With numerical discovery order, the root issues n−1 logical seeks. Child 1 needs its hit and a terminal miss. Child i ≥ 2 under K performs i seeks because rank 1 can lower its lowlink only to position 1. Under G that first hit collapses its root stack to zero, so the next probe jumps to a fresh rank. The final child has no such rank. Hence the isolated logical totals are n(n+1)/2 and 3n−4. These are predictions, never read directly from the engine.

Each logical seek touches two predicates unless the first probe exactly matches the requested lower bound. Predict physical `edge_seeks = 2 * logical_calls - early_hits`. With p first, both algorithms have n−2 early hits. With q first, K has 1+(n−3)(n−2)/2 and G has one. Report signed observed-minus-predicted errors for both orders on both APIs. A mismatch can reflect actual rank or arm order and is evidence against the stated conditional mechanism on this capture. Never filter it. Signed G minus K costs cover all accepted pairs with a separate both-match indicator.

A nonempty search corroborates the binary assignment. Subtract the logged stack and two fresh hierarchies from the SCC workspace. The remainder must be 2 bytes per 64-rank head for K, 4 for G. K reserves 14 bytes per slot. G precharges two hierarchical bitsets and 24 bytes per 512-slot page header, then 8 bytes per allocated slot. Replay checks a feasible capacity against active high water and query budget. Exact G capacity is unlogged. A full G stack can also mean a late page refusal. Empty domains and refusals before admission lack this layout witness. Partial candidate counts are lower bounds. Component peaks include ID construction overlap and distinct search and materialization phases, not all engine allocations, disk cache or process RSS.

## Timing and failures

Use K without the selector for a serial external four-order build and verify once per profile. Keep one Rayon worker, 32 MiB configured cache, 10 s engine timeout, 3 s client grace, 30 s startup, 180 s per setup step, 100,000 rows and 32 MiB response cap. HTTP checks a typed startup count. Embedded checks the ready frame. Each arm, block and API gets a fresh process. Services run serially. Every timed process visits one predetermined order twice. First denotes first occurrence within that process, repeat the second pass. No OS cache flush occurs. Readiness, diagnosis, builds and verification can warm caches.

The eight blocks pair each Williams row with its mirror. The API order alternates, HTTP mirrors IDs, and each pair reverses its query sequence. Each query has the same sequence in corresponding arms and equal mean position. Each fan query starts exactly one block per arm and API. The first timed order comes from an independent digest permutation, never the diagnostic order or observed cost.

The IDs native clock includes query execution and consuming ID rows, stopping before typed serialization. HTTP native time covers a new loopback connection through complete body read. Wall includes the client exchange. Answer checking and receipt writes are outside both. Keep APIs, first and repeat separate. Report nearest-rank p50/p95/p99, serial count divided by summed request time, block totals and geometric means of paired ratios. These are service rates without concurrency or inter-request overhead. K/G > 1 favors G. U/W captures selector-off build drift. U/K and W/G measure within-build effects. Per-case ratios, all native losses, signed probe deltas and worker RSS remain available. Eight pairs give descriptive tails only.

Preflight checks all scheduled diagnostic rows. Unexpected worker exits, mismatches, trace violations or cross-arm invariant failures withhold timings for that profile. A failed timed call suppresses all ratios for the profile. Partial prefixes and designated failures are accounted separately. Missing or contradictory records can invalidate replay. A valid pressure acquisition may still contain memory failures. Check coverage, direct matches and every hypothesis separately. No trace is inferred from an uninstrumented timed request.
