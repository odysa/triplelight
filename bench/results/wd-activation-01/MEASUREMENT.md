# Measurement notes

## Assignment and controls

The source revision is `f852799d7b308a8193d610461858b5ba64f0f06b`. The diagnostic driver used the registered ten-case CRJ subset, one outstanding request at a time. The selected corpus case numbers are 234, 129, 133, 125, 126, 143, 124, 132, 127 and 123 in that order. The query names in this release are public benchmark ordinals. The same executable per interface served all seven policies. The graph check in each receipt was cardinality only, at 1,253,567,798 triples. The private inventory also bound the same store manifest, query schedule and reference bundle across passes.

Within each interface the driver used one sweep per policy. Rust ran observe, forward, reverse, heuristic, paired, independent and meeting. HTTP ran that sequence in reverse, alternating interfaces globally. The driver checked a shared boot throughout and used four Rayon threads. Each worker had a 12 GiB cgroup memory limit, a zero swap limit, 6 GiB cache and 1 GiB query budget. The request timeout was 60 seconds with 2 seconds of grace.

The driver requested file-cache eviction before each sweep. All six mapped store files initially had zero observed resident pages on every sweep. This observation excludes caching outside those files and does not establish per-query coldness. Files could warm within a sweep. There was one observation per policy, interface and query. No repeated-run uncertainty or service-time ranking can be inferred.

## What constitutes activation

* **Observe** counts distinct endpoint demands, reports eligibility, then lets ordinary evaluation proceed. Its zero traversal counters are structural. They do not measure the cost of ordinary evaluation.
* **Forward** and **reverse** choose opposite one-sided searches. **Heuristic** compares the two endpoint degrees, choosing forward on ties. **Independent** resets both search sides for a new distinct pair. **Paired** advances both retained sides. **Meeting** additionally considers their contact.
* In this archive an activated batch has an eligible record, no fallback and positive traversal events. A fixed endpoint is ineligible. The logged fallback flag counts explicit fallback reports. An eligibility record alone does not establish traversal. Neither activation nor worker success establishes a complete answer.
* Across the 14 sweeps, 140 of 154 batch records are eligible. Of these, 20 are observer records and 120 have witnessed traversal. Twelve of the 120 belong to incomplete assignments. All 14 extra records are fixed rejections. There are no anchor handoffs. The plan counters and event totals are separate.

## Counter dictionary

The diagnostic wrapper retained `scheduler_ns` and `probe_ns` in the existing [trace projection](../../vldb/wdbench/paired_trace.py). The following definitions refer to the frozen revision and its CRJ [reader](../../../crates/triplelight-exec/src/path/crj.rs), [search](../../../crates/triplelight-exec/src/path/crj/search.rs) and [telemetry](../../../crates/triplelight-exec/src/path/crj/telemetry/mod.rs). Only the fields actually retained by this projection are available.

| Field | Unit and interpretation |
| --- | --- |
| strategy, eligible, reason, fallback | Requested and reported policy, eligibility, dispatch reason and explicit fallback flag |
| inverse, plus | Path direction flag and nonempty path requirement. These differ from search scheduling direction. |
| rows | Input solution mappings with multiplicity. This includes fixed rejections in totals. The eligible_rows column excludes them. |
| sources, targets, pairs | Distinct endpoint counts and distinct demanded endpoint pairs within a batch. Sums do not deduplicate across batches. |
| events, edges | Logical traversal events and those that returned a neighbor. Repeated visits remain charged. Neither measure counts unique graph edges. |
| seeks, counts | Seek calls and separate count calls. In this capture seeks equal events. Only heuristic issued count calls. |
| rounds | Scheduler rounds. Single-sided modes recorded one event per round, bidirectional modes two. This is a checked property of these observations. |
| peak_bytes | Batch reservation high-water mark in bytes, including charged input and scratch. The aggregate uses a maximum. This is separate from process memory. |
| scheduler_ns, probe_ns | Internal elapsed nanoseconds. Probe intervals cover instrumented storage operations, including count calls. The scheduler field is the saturating difference between metered resolution time and probe time. |

For fresh pairs the resolution clock surrounds the search operation. Interning the pair, committing the decision, bag replay, unrelated query operators, response serialization and client work need not be covered. The residual includes traversal logic, certificate handling and instrumentation. It does not isolate scheduler instructions or measure the overhead introduced by turning instrumentation on.

In each group, `internal_ns` sums scheduler and probe nanoseconds. `scheduler_share` divides summed scheduler nanoseconds by this sum and is a fraction in the TSV. The README converts it to a percentage. The diagnostic rates are summed scheduler nanoseconds per round and per event, plus summed probe nanoseconds per seek or count call. Zero denominators stay blank. Integer counts and timers are retained exactly. Derived ratios are printed to nine decimal places.

## Workers, answers and memory

The 14 lines of the observations file contain one sweep each. Each sample retains its segment number, answer status, available row or byte counts, plan information, per-request resource snapshot and ordered batch list. `result_rows` belongs to complete typed answers. `id_rows` is the embedded worker's announced count and can exist even on rejection. Byte counts refer to completed response bodies. Blanks are unavailable values.

Worker-ready and final observations cover 20 segments. The six HTTP byte-limit stops each created a second segment. A worker exit of −15 is recorded separately from the enclosing sweep's status and from an individual query's outcome. The ready snapshot for the second meeting HTTP segment recorded current memory 1,228,247,040 bytes and peak memory 1,228,177,408 bytes. The 69,632-byte inversion is retained and tested. Treat these readings as separate samples and do not infer a precise instantaneous bound from them.

Cgroup memory fields are bytes. Peak values are cumulative within a segment. Per-request counter deltas include major page faults and memory-limit events. The unreported read-byte counters remain null. Page residency is in pages of 4,096 bytes, with logical file lengths retained separately. No per-request latency, event tape, offline oracle or query-specific competitive ratio is included.
