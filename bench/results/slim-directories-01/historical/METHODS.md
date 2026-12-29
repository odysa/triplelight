# How to read this Linux experiment

The unit of comparison is a paired block on the same synthetic input. This package contains one candidate binary pair, one clean binary pair and one schedule for each campaign. The runtime and input commitments are in [receipts/context.json](receipts/context.json). The [build protocol](receipts/build_protocol.md) and [query protocol](receipts/query_protocol.md) are the original registered texts. The build protocol uses the label `plan-small.json`. The actual frozen job list is [receipts/plan.json](receipts/plan.json). Local registration hashes establish file identity. They provide no independent timestamp.

## Storage and ingestion

The 51,360,362-byte N-Triples input contains 1,000,717 distinct triples. The panel stresses POS posting boundaries, short and long runs, missing pairs, skewed joins, a partial final frame and two single-column controls. The small smoke graph is excluded from all timings.

Ten blocks each scheduled five separate external builds in balanced positions. Each job requested four workers, four index orders, a 2 GiB advisory build budget and a 1 GiB cache. A hash read preceded each build, so the input could be warm. The driver used a 240-second timeout setting. The elapsed denominator is the monotonic build-process interval. It excludes input hashing and the separate verifier. Each job records triples per second and source bytes per second.

| Build | Query | Binary and image |
| --- | --- | --- |
| stock | stock | Clean build, legacy directories |
| unset | patch | Candidate with build switch unset, same six-file hashes as stock |
| literal | literal | Candidate with narrow literal directories on all four orders |
| repeat | repeat | As literal, with repeated entries compressed on POS |
| offsets | offsets | As repeat, with additional POS run offsets |
| Same offsets image | reuse | Same candidate binary with `TL_SLIM_RANGES=1` requested |

The writer used `TL_SLIM_V5` only for the last three physical formats. Verification ran with this switch unset. The `repeat` arm describes an encoding. The `repeat` pass describes the second query sequence on every arm.

[Image inventories](receipts/images.json) include the manifest, unified dictionary and OSP, POS, PSO and SPO indexes. Logical storage sums their byte lengths. Allocated storage sums their recorded file allocations. Each is divided by the same distinct triple count. All ten file inventories within each mode matched. The per-order checks include 3,910 frames, 3,001 repeated POS entries and 248 runs in the repeated formats. The offsets comparison records 495 endpoint decodes in directory validation. It supplies no query-path instrumentation.

[Load records](receipts/loads.jsonl) retain statuses, CPU and wall clocks, peak child RSS, I/O, sampled disk use, verifier sample offsets and inventory hashes. The disk array's field names are in `context.json`. The driver targeted 10 ms sampling. Files can disappear during a scan and peaks between scans can be missed. Treat the sampled high-water marks as observations. The verifier recorded exit status, a success line for the snapshot and file sizes, and sample counts. Its separate elapsed duration, peak RSS and temporary disk peak are unavailable. Its last sample offset is not an elapsed duration.

## Query protocol and workers

The first verified image of each mode served the read workload. Each of 12 blocks covered all six arms. Each cyclic shift of the Williams sequence ran once with embedded first, then reversed with HTTP first. Each arm occupied every position once per leading API, and each ordered neighbor pair occurred once per leading API. Pairing controls for the block. It cannot separate the effect of the leading API from sequence reversal, time or other machine variation.

There were 72 sessions and 144 fresh worker processes, one per interface in each session. A worker requested one Rayon thread and a 128 MiB cache. The controller called `fsync` and `POSIX_FADV_DONTNEED` on the six image files and checked residency with `mincore` immediately before launch. All 144 checks reported zero resident bytes. The observation spans multiple files. Executables, host caches and hardware caches were outside its scope. Startup statistics may load data. Each process ran q01 through q16 in fixed order, then again in the same order. Earlier requests may warm later ones. Read `fresh` as the first pass, with no per-query cold-cache guarantee.

- Embedded values use the Rust worker's reported `owned` elapsed nanoseconds. The original separate `drop_ns` column is retained. The verifier reconstructs and hashes every native timing line.
- HTTP values span opening a new local connection, sending the form-encoded SPARQL POST and receiving the complete body. Each response had HTTP 200, the SPARQL JSON media type and a checked content length. The saved bytes cover the payload. Wire framing was outside the capture.
- Process readiness runs from immediately before spawn to observation of the statistics-ready marker. The HTTP controller also checked the listener. Polling and scheduling can affect these clocks. The worker interval includes startup and shutdown. Embedded execution may already be underway when the controller reads the marker.
- The 90-second worker limit included startup and capped the nominal 320-second readiness and 60-second per-request allowances. HTTP bodies had a 64 MiB cap. All embedded workers exited 0. All HTTP workers were deliberately sent SIGTERM after completion and reported −15.
- Linux 6.8 exposed eight x86-64 CPUs of the AMD EPYC-Milan family. Cgroup snapshots before and after both campaigns reported `cpu.max` of `max 100000`, a 12 GiB memory limit, disabled swap and zero memory event counts. The logs agreed on a single boot. Maximum RSS is per process. Cgroup peak usage, query scratch peaks and host isolation were unmeasured.

## Replaying the evidence

The release checks every original response file against its index before deduplication. The 4,608 payloads total 849,600 bytes and have 16 distinct byte strings totaling 2,950 bytes. [The compressed indexes](receipts/indexes.jsonl.gz) expand to the exact 72 original index streams in schedule order, 64 lines each. Each `sha256` resolves to `receipts/bodies/<sha256>.json`. [Session records](receipts/sessions.jsonl) bind the index and worker output hashes, treatment, source image, process metrics, exit codes, grades and failure lists.

Offline replay checks each occurrence against the [separately sealed Jena package](jena/README.md). ARQ 5.4.0 evaluated the 16 full-scale questions once independently. The same 31 rows are the reference for each of the 288 complete passes. The comparison checks raw query identity, projection, ordered bindings, multiplicity, URI strings and typed integer lexical forms. It covers the terms present in this panel. The included small-graph ARQ checks add no TripleLight observations.

The source audit checked 771 build files, 6,929 query files and eight analysis files against the private source commitments. The handoff omitted 288 writable database side files, four per embedded session (`CURRENT`, `LOCK`, `stats-0.v1` and `wal.log`). Every indexed response was present. Machine paths, host identifiers and process IDs were excluded. Binary identities, boot agreement, file checks and process observations come from captured records. The release omits executables, store files and the full graph. Replay checks the arithmetic and answers without re-executing either engine.

## Reading the tables

- [Build summary](tables/build_summary.tsv), [60 build pairs](tables/build_blocks.tsv) and [six build contrasts](tables/build_contrasts.tsv) preserve all scheduled jobs. Build ratios use geometric means of ten matched wall-time ratios.
- [Timings](tables/timings.tsv), [workers](tables/workers.tsv), [summary](tables/summary.tsv), [blocks](tables/blocks.tsv) and [contrasts](tables/contrasts.tsv) preserve the original result tables. Each interface, pass and arm has 192 calls. Quantiles use nearest rank, including p50. Serial QPS divides the count by summed reported call times in seconds. It excludes startup and controller gaps. Worker medians and maxima cover 12 processes per arm and API and appear on both pass rows. They describe the same workers.
- A query ratio is the geometric mean over 12 blocks of the arm's 16-call sum divided by the control's corresponding sum. The p99 ratio divides two pooled nearest-rank values within that comparison. Ratios above one and positive time deltas indicate losses. Every [matched call comparison](tables/pairs.tsv) is shown, including ties and losses. The 5,376 pairs reuse observations across seven contrasts.
- [Per-label](tables/by_query.tsv) and [sensitivity](tables/sensitivity.tsv) tables are post hoc arithmetic checks. They report ratios by leading API, recompute block ratios omitting one label at a time and recompute geometric means omitting one block at a time. These calculations preserve observed clocks and change no primary estimate. Omitting a label arithmetically cannot undo its cache effects.

This is a single synthetic fixture with correlated measurements. Neither answer agreement nor elapsed time establishes which shortcut was taken. The experiment cannot estimate general workload prevalence, billion-scale effects, concurrent service throughput or an isolated causal effect of a code revision.
