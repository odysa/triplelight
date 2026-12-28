# Owned Rust comparison protocol

## What the two runs measured

The primary quantity is the median of six paired ratios of whole worker time, O divided by P. Values above one favor TripleLight with persisted statistics. O/F and F/P separate the peer comparison and the work of deriving statistics on open. The roles are

* **F** opens a copy of the four-order TripleLight image with no statistics file. The marker requires a completed scan and successful write.
* **P** opens another copy of the same image, supplied with the statistics written by the independent F count process. The marker requires a persisted origin. The collector checks the file digest after each P process.
* **O** opens a copy of an optimized Oxigraph image read-only.

Both trials ran in sequence on the same Linux x86-64 boot with the same executable files, four logical CPUs on four distinct reported cores of an AMD EPYC-Milan processor and no visible CPU quota. The host reported 15.57 GiB memory and no swap. Each process tree ran under a fresh 12 GiB cgroup with zero swap and group OOM handling. The requested Rayon thread count was four. TripleLight used a 6,144 MiB cache target and Oxigraph used its native defaults. Opening and cache policies differ.

The full trial used all 20 labels. Its [arithmetic sensitivity check](omissions.tsv) evaluated the unchanged schedule and all 20 single and 190 double subtractions. For each subset subtract the sum of native times for all six calls of each selected label from each original worker wall time. Pair within each block before taking the median. Leave opening, serialization, drops, order, and all residual costs unchanged. There is no simulated cache adjustment. Removing one label always left the median above one.

The follow-up selected q010 and q013 after this analysis. Its declared test was whether the median remained strictly below one when those calls never ran. It built fresh stores from the same graph and issued only the remaining 18 labels in their original relative order. Each measured trial has its own six blocks. Do not pair across trials. The follow-up does not estimate a population effect, randomize the choice of omitted labels or establish a statistically significant reversal.

The retained labels also changed cost between runs. Across the six blocks, their native clocks summed to 932.3 ms for P and 714.7 ms for O in the full run. They summed to 880.5 ms for P and 743.9 ms for O in the rerun. These observed differences help explain why subtracting native clocks gave 0.897 while the rerun gave 0.994. The experiment cannot distinguish effects of execution history, the rebuild and ordinary timing variation.

## Source and operations

TripleLight used revision `0624fc78bb358a6cd7aa4eec6520fdae1989ffd5`. Both Rust programs used Rust 1.100.0, locked offline release builds for x86-64 Linux, mimalloc and the [same pass loop](../../vldb/passes.rs). The TripleLight build enabled the server feature for compatibility. The experiment used no HTTP listener. The [TripleLight example](../../../examples/embedded_bench.rs) and [Oxigraph worker](../../vldb/oxigraph/src/main.rs) had opening diagnostics changed to record nanoseconds and verify F, P or O. The query loop was unchanged. Oxigraph's Rust crate and loader CLI were both version 0.5.14.

The [captured SELECTs](../../bsbm/README.md) come from Explore seed 808080. The exact N-Triples file for 28,500 products has 2,621,082,809 bytes. Use the [published fixture identity](../../vldb/value_study/sources.json) under `bsbm-pc28500`. The source SHA-256 is `3a207c6725820036eec87d08dd414090d3548ac2839ca192414dad6e352f680e`. A similarly sized capture cannot substitute for this input.

1. Create both stores once per trial. TripleLight uses an external four-order disk build with a 4,096 MiB build budget and a separate verification pass. Oxigraph loads N-Triples and then optimizes the store. [Process records](processes.tsv) include the CLI version check, each preparation phase and each count and workload process.
2. Copy the relevant prepared image for each new process. Run two count checks in each of F, P and O, in that order. Each export must give the exact lexical integer count in an xsd:integer literal. F's count process creates the statistics reused by P. Its opening time includes this initial scan and write.
3. Start one fresh process per arm per block, serially. The six orders are FPO, POF, OFP, FOP, OPF and PFO. Every role appears twice at each position. In a process run two passes, invoking each requested label three consecutive times in ascending filename order in each pass. All calls export complete responses. The first call for a label can follow other queries, image copying and count checks. No cache flush or cold-start inference applies.
4. Allow 1,800 seconds per preparation or workload process and 600 seconds per count process, within a two-hour service limit. On a missing or failed process, answer discrepancy, changed control, OOM or incomplete receipt, stop and withhold all comparisons. No replacement block is permitted. Both runs completed all 26 processes. No timeout, discrepancy, OOM, refusal or missing output was recorded.

## Work before the measured blocks

The worker ratio excludes preparation, image cloning and the independent graph checks. Each gate below is a process containing two count calls. The F gate includes the initial statistics write needed by P. Opening, scanning and optimizing can change the state of system caches before the first measured block. The two engines perform different preparation work.

| Process | Full ms | Peak RSS MiB | Cgroup peak MiB | Rerun ms | Peak RSS MiB | Cgroup peak MiB |
|---|---:|---:|---:|---:|---:|---:|
| version | 19.31 | 21.2 | 1.7 | 19.98 | 21.3 | 1.7 |
| build | 9891.10 | 716.0 | 2054.7 | 9567.40 | 698.8 | 1845.2 |
| verify | 1610.25 | 1158.8 | 1156.1 | 1641.55 | 1159.2 | 1156.2 |
| load | 31890.33 | 3336.6 | 3848.9 | 31874.09 | 3272.5 | 4335.8 |
| optimize | 8371.58 | 36.1 | 1872.1 | 8947.43 | 36.7 | 1872.2 |
| gate-F | 685.92 | 88.5 | 85.8 | 647.73 | 82.5 | 79.8 |
| gate-P | 31.96 | 34.4 | 27.8 | 36.33 | 34.3 | 27.8 |
| gate-O | 7509.12 | 62.1 | 51.4 | 7265.22 | 61.8 | 51.1 |

## Strict answer evidence

The [reference ledger](reference.tsv) records row counts, ordering rules and canonical typed SHA-256 values. The 20 SELECT commitments match the [published Jena ledger](../../vldb/value_study/oracle.tsv) for this fixture. The full list has 170 rows in one pass over distinct labels. The shorter list has 160. The order-sensitive labels are q001, q004, q007, q010, q013, q016, q019, q022 and q023. Keep the exact sequence even within ties. Seven order-sensitive labels remain in the shorter run.

Before projection, the private review checked the 20 saved Jena exports and every candidate binding vector. Sort projected variable names. In that order encode each row as an array of JSON term objects with explicit nulls for unbound variables. Preserve lexical values, term types, language tags and datatypes. Sort object keys, use compact separators and escape non-ASCII characters. Sort encoded rows bytewise only when ordering is immaterial. Retain duplicates. The typed hash starts with the JSON list of sorted column names using the default Python separators, followed by a newline before each encoded row. Wire bytes can differ. The [streaming verifier](../../vldb/verify_select.py) documents the encoding. A separate in-memory decoder compared complete term vectors against the saved references.

The [call ledger](calls.tsv.gz) has one ordered line per assigned export, including count processes. The ordinal is one-based per label within the process. Each line retains its observed row count and typed commitment. The public checks enforce the complete schedule, expected grade, worker clocks, resource fields and recorded exit status for each process. A digest comparison cannot independently establish the response body, underlying graph, executable, original reference JVM, process isolation or clock accuracy. Repeating collection requires the exact source graph, prepared binaries, controller and operating environment. Those materials and the original logs and responses are outside this packet.

## Clocks and reductions

* The whole worker interval starts before process launch and ends at wait4. It includes attachment to the cgroup, request loading, open, statistics readiness, query execution, export, destruction and teardown. Copying and offline grading fall outside it. TripleLight's readiness loop polls every 10 ms. Opening time includes that poll.
* The native clock includes parsing through materializing and consuming owned rows. Serialization and file writes follow. A separate timer covers result destruction. Residual time equals worker time less opening, native time and drops. The lower panel of the figure groups opening, drops and residual as other worker time.
* For each label in each block compare first-call time, the median of calls 3–6 and the six-call sum. Compute the geometric mean of the paired label ratios for each of those quantities separately. The [block table](blocks.tsv) also gives ratios of worker, native-sum and opening time. Positive signed differences and ratios above one favor the denominator. Win counts also refer to the denominator. Ties count separately. Medians of six observations average the two middle values before display rounding.
* The [results](results.json) include nearest-rank percentiles for all native calls, first calls, and calls 3–6 pooled by arm and trial. A worker-second rate divides completed workload calls by summed worker time. It is a serial rate with startup, export and teardown. The input rates use registered triples divided by the named preparation intervals. The separate verification pass is outside build time. Prepared storage size and temporary disk high-water marks were not measured here.
* Times are integer nanoseconds except the wait4 CPU totals in microseconds. Peak resident set size is in KiB. All cgroup memory values are in bytes. Remaining charges and file pages can differ from resident memory. Cgroup read-byte counters were unavailable. A dash marks unavailable or inapplicable fields. The two trials and the calculations on the first trial are kept separate.

## Reproducibility boundary

The public reader uses only Python's standard library. Run `python3.12 -IBS -Werror replay.py` inside this directory to check the local manifest and reproduce all derived artifacts byte for byte. Add `--pin DIGEST` to check the manifest against a separately retained SHA-256 and `--oracle ../../vldb/value_study/oracle.tsv` to check the original repository snapshot. Trust the reader code independently. The local manifest alone checks consistency. Use `--emit blocks.tsv`, `--emit omissions.tsv`, `--emit results.json` or `--emit mix.svg` to send a regenerated product to standard output.
