# Embedded star joins with bounded group output

Streaming snapshot IDs completed **23 of 29** grouped queries within 2 seconds and 1 MiB of tracked working memory. Materializing the answer completed **18**. The ID consumer retained all 18 successes and reduced their combined engine time by 15.9%. Across all requests, successful queries per engine second **fell** from 1.994 to 1.376. Several early memory failures became longer scans that ran to the deadline.

## Latest comparison

[All 190 requests](stream1640.tsv) include diagnostics, failures and repeated trials. The full panel below has one observation per query and mode. Each mode ran in a separate resident process using the same release binary.

| Consumer | Complete | Memory limit | Timeout | Successful queries / engine s | Process peak RSS (MiB) | Time for shared 18 (ms) |
|---|---:|---:|---:|---:|---:|---:|
| Materialized groups | 18 | 9 | 2 | 1.994 | 246.06 | 3,214.057 |
| Stream IDs | 23 | 1 | 5 | 1.376 | 231.16 | 2,703.620 |
| Stream and decode IRIs | 22 | 1 | 6 | 1.093 | 302.94 | 3,428.648 |

The ID stream recovered 126, 138, 355, 533 and 137. Decoding missed the deadline on 126. On the nine previously memory-limited cases repeated twice, materialization completed 0/18, IDs 9/18 and decoding 8/18. ID mode timed out once on 126 in those repeats. Decoding raised both peak RSS and combined time on the shared 18. These data do not establish a general throughput improvement.

The stream holds one active center and accumulates products of logical leaf degrees along qualifying bridge edges. Ordered center visits allow emission at key changes. A proven singleton driver also allows traversal in the opposite direction. The callback receives a snapshot-local key and decimal count. The ordinary API retains its complete-result contract. A declined stream falls back before the first callback. A prefix followed by failure never counts as success.

## Earlier experiments

| Build and intervention | Control complete | Experimental complete | Experimental memory limits | Experimental timeouts |
|---|---:|---:|---:|---:|
| [Ordered center aggregation](groups1638.tsv) | 5 | 15 | 10 | 4 |
| [Budget-aware growth, singleton reversal and small-domain fallback](capacity1639.tsv) | 5 | 18 | 9 | 2 |

Each control disables group pushdown in its own experimental binary. The latest materialized baseline already includes the second round of improvements. Compare within each build. These trials do not compare against a release or an unmodified checkout of main.

In the separate 16 MiB panel, the median of three runs for 286 fell from 1,078.232 to 6.497 ms with tracked peak reservations of 5,465,664 and 32,656 bytes. Query 253 regressed from 851 ms to timeout in the additional 16 MiB probe. In the latest build, 168 exceeded the budget after fallback, while disabling that fallback made both 168 and 280 time out at two seconds.

## Scope and verification

* Local Apple M1 Max, macOS 27.0, Rust 1.100.0 release build, eight Rayon threads, 128 MiB graph cache budget. Requests ran serially, rotating mode order. No deliberate OS cache eviction. The input HDT had 1,253,567,798 triples and SHA-256 `d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f`.
* From 2,658 WDBench queries, 27 two-center basic graph patterns retained their triples and replaced the SELECT projection with a bridge key and COUNT(*) grouped by that key. [The roster](roster.tsv) includes a second grouping direction for 286 and 638. Results apply to these derived queries only. No HTTP, competitor, storage size or ingestion comparisons were run here.
* An independent HDT scan computed the expected IRI and integer count pairs. In 60-second diagnostics, 25 cases streamed with routing enabled. Of the four fallback cases, three completed by materialization. Repeating all four with small-domain fallback disabled yielded four complete streams. Together the 29 streams yielded **13,879,437 groups**. The sorted decoded TSV pairs matched the reference byte for byte. [Decoded commitments](decoded.sha256) use case key followed by SHA-256. The two configurations must not be counted as a single 29/29 run.
* Timed streams checked the ordered SHA-256 of snapshot ID and count pairs encoded as little-endian u64 against those diagnostics. Materialized successes were checked as unordered bindings with variable names and types. All 120 successes among 190 latest requests passed. Audit runs could overlap compilation and are excluded from timing claims.
* The largest case, 151, streamed 6,443,894 groups in diagnosis with 28,560 bytes of peak tracked reservations. It timed out in the two-second panel. Reservations exclude dictionary caches, decoded objects and consumer buffers. The decoder batches up to 1,024 IDs and counts (16 KiB of vectors). RSS measures the whole process.

## Replay the report

From the repository root run `python3 bench/vldb/check_embedded_groups.py` with Python 3.10 or newer. It checks [file hashes](SHA256SUMS), coverage, stream commitments and aggregate metrics. [Build identifiers](builds.tsv) refer to local research snapshots based on `cf38d3635ed2c0e258691b372c29123ea5b34760`. This results package excludes experimental engine sources, binaries, the private graph and raw answer bindings. Replaying the report cannot rerun the engine or independently regenerate the oracle.

Each TSV row records a zero-based trial and execution position, query key, mode, state, elapsed nanoseconds, peak reserved bytes, peak spilled bytes, reference group and solution counts, process RSS in bytes and answer digest. The latest file adds the path taken and delivered group count. RSS repeats per process. Throughput divides completed requests by the sum of all engine times including failures. Timing excludes materialized verification serialization and includes stream callbacks and hashing.

* In the first two files, `timed-0/1` disable/enable pushdown. `large-0/1` use 16 MiB. `long-1` is diagnostic. The capacity ablation uses `c` for capped growth, `s` for additional singleton reversal and `r` for additional routing.
* In the latest file, `base-1`, `ids-1` and `decode-1` are the three consumers above. Panel `large` repeats large outputs at **1 MiB**. Panel `route` disables small-domain fallback for four queries. Panels `audit` and `direct` are the two diagnostics.
