# Evidence boundaries and reconstruction

## Captures

One macOS arm64 boot hosted three serial studies, two rebuild panels and a native rank-reader ablation. The processes used one Rayon thread and a 180-second watchdog. No CPU affinity or host-wide cache state is inferred. Each rebuild panel has the same 50-slot schedule. Each arm appears once per position in a five-round Latin square for each input. Case order alternates between rounds. This controls position without balancing every predecessor. The rank experiment uses a four-round Williams design per case and native arm. Every method occupies every position once and follows each other method exactly once.

The input is a unique SPO-ordered stream of little-endian 64-bit ID triples. The real cases are complete P106 and P106/P279 extracts. Preparation of these files falls outside the measurement. The initial TLRECT02 executable has version tag 04 and the revised executable tag 10. The tag identifies an implementation, whereas both produce format TLRECT02. The revision adds a path that consumes sorted subject order directly for object stars and changes validation of the inverse ordering. The native four- and six-index controls use the same V5 adapter binary across the rebuild panels. The adapter has a nominal 128 MiB cache.

Physical contents of the [initial](data/initial/plan.json), [revised](data/revised/plan.json) and [rank](data/rank/plan.json) studies can be linked by the published input, certificate, image and binary digests. The manifests correspond to the public projection of the measurements. Rank readers use the original native images and a separate adapter patch. They compare four modes in the same binary. The rebuild panel's V5 reader remains the prefix version.

## What each clock covers

* A digest read immediately before building warms the input. The builder clock includes loading IDs, constructing the index and syncing its output. It excludes initial RDF parsing, dictionary work and sorting. The V5 primary figure `index_bpt` excludes the 96-byte adapter envelope. `bytes_per_triple` includes it. Neither figure includes a term dictionary. Initial open follows authentication of the image. Native programs restore V5 files and TLRECT02 validates its index. A separate digest read precedes every rank-reader job. No cold-start measurement is available.
* Each rebuild runs separate processes for scan count, jump count, view creation and pages, followed by native probe count where available. The first open belongs to the scan process. For each count method there is one first call and three further calls. Repeated time is the median of the latter three. Cumulative times add one method's own open and the first k calls to that method. These sums exclude process overhead. The sensitivity metric `best_count` uses the fastest complete strategy per slot and per metric. This is an optimistic retrospective choice. No selector was timed. On 155 the native repeated-property implementation uses the same loop for scan, jump and probe.
* A page process builds its directory once. Every page uses a fresh vector with capacity reserved before the kernel timer. The timer excludes writing and flushing the resulting file. `pages_open_view_seven_ns` sums open, directory creation and seven kernels in that process. Compare the process elapsed time in `pages_process_ns` for the broader boundary. The corresponding native rank columns are `open_view_seven_ns` and `wall_ns`.
* RSS is the operating system's per-child maximum. The scratch watcher samples allocated blocks at about 10 ms intervals. It can miss short-lived and unlinked files. The revised builder sampled zero temporary disk for both dual-star layouts, versus median 320.45 MB and 446.42 MB for A on cases 155 and 158. Input files, published images, certificates and page outputs are separate. The rank and rectangle scratch fields also have different meanings. Avoid converting a reported zero scratch value into a total memory claim.

## Correctness and coverage

The factor certificate orders matched centers numerically. For each center it contains the two sorted leaf lists and their lengths. Their Cartesian product denotes all full bindings at that center. The prior source verification checked exact leaf IDs against the inputs. Every scalar and view call must match the expected cardinality, matched centers and largest product. Each distinct image within each rebuild panel produced one certificate after timing, which was checked against the verified digest. Each duplicate points to an earlier matching receipt in that panel. This gives 10 fresh certificate comparisons and 40 image-based reuses per panel. The rank-reader study reuses the prior image proofs.

The seven widths are all 127. For count N, offsets are 0, 1, 1023, floor(N/2), N−68, N and 2^64−1. Four full pages, the short tail and two empty pages produce 576 triples of IDs across 450 distinct ranks. Every page digest must match the corresponding reference from the certificate. These checks cover the specified numerical order. They do not require an application to use the same arbitrary result order. Six-order full-index checks were disabled in these timing plans. The public audit checks recorded digests and numerical consistency. It cannot independently reconstruct a billion-triple graph or a full solution bag from these records.

## Recalculation

All time fields ending in `_ns` use nanoseconds. A [marginal median](expected/arm-medians.csv) aggregates the five independent builds of one treatment without division. [Paired results](expected/paired.csv) summarize same-round divisions and differences, keeping the two cases separate. Win counts use strict improvement. Repeated calls within one process supply one per-slot summary. A zero reference leaves a ratio unavailable. The ranges in `lo_ratio` and `hi_ratio` are observed extrema. Neither five Latin rounds nor four Williams rounds warrant a claim about population percentiles.

[Rank medians](expected/rank-medians.csv) and [rank pairs](expected/rank-paired.csv) use the four common method positions across four rounds per case and physical layout. For each metric, the [separate-study comparison](expected/unpaired.csv) reports the smallest median among four fixed native methods and the median of each round's lowest cost. These two sensitivities allow different methods to win on different metrics. They never splice parts of two methods into one cost.

## Recreate the public projection

The public CSV files contain the original observations and result columns in a normalized line-ending format. Rebuilding the projection requires both original five-arm extracts with the small per-slot JSON records and the original four-mode rank output. The first two inputs below point to extract directories with each original plan and slot directories in their parent. The third contains the rank plan, job records, and tables. Set the three environment variables to those paths and choose a fresh output directory.

```sh
set -eu
python3.12 -IBS -Werror sanitize.py "$INITIAL_EXTRACT" "$REVISED_EXTRACT" "$RANK_OUTPUT" projected
diff -r data projected
```

[The sanitizer](sanitize.py) checks source receipts, image references, plans, page and certificate digests. It projects the [reviewed CSV columns](columns.json) and restricts text values to known experiment labels and digest syntax. It omits free disk readings, absolute paths, commands, raw boot and host identifiers and wall-clock timestamps. The scope file records equality checks made before removing machine-specific values. The workload key called `directory` is a case, arm, round, position and method label. The code retains numeric times, counts, memory, scratch, faults, status and work records. It recomputes the public plan digests after projection. A changed schema or incomplete run causes the exporter to stop. Preserve failures separately when collecting a new study.

The comparison here is deliberately limited to these completed panels. The checksum manifest protects the exported files against accidental drift. Recomputing statistics is independent of the measurement harness. Repeating the experiments still requires the matching Rust implementations, data extraction procedure, native rank adapter, and capture drivers.
