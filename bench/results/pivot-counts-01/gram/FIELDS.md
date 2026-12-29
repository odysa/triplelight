# Reading the measurement packet

[aggregates.json](aggregates.json) uses nonnegative integers. Its top-level format number is 1. The fixed schedule lists build cutoffs in acquisition order for each of six blocks. Zero denotes E0, the fully precomputed arm. Sixteen and 64 denote H16 and T64. Read services followed the exact reverse of this sequence. Each of the 18 trial records gives one block and cutoff with three observations in the order build, cold and reopen. Records are stored by block and increasing cutoff. There are no retries or missing assignments.

## Trial observations

| Field | Units and meaning |
|---|---|
| `stages_ns` | Differences of successive cumulative child clock readings, starting at zero. Builds record open, census, Gram accumulation, publication and finish. Reads record open, load, answers and finish. |
| `total_ns`, `outer_ns` | Final child trace and enclosing supervisor elapsed time. The latter runs from immediately before process creation through the successful wait. The supervisor polls nominally every 50 ms for builds and 10 ms for reads. |
| `user_us`, `system_us`, `rss_kib` | Child CPU time rounded to microseconds and peak resident set in KiB, from wait4. |
| `blocks` | Child input and output block counters in that order. The group I/O file was unavailable. These counters cannot establish bytes transferred from a particular device. |
| `group_us` | Difference in cgroup CPU usage around the child, including supervision. |
| `peaks` | Running cgroup peak bytes before and after the child, including charged file cache. Each build has a fresh group. A read group spans cold and reopen, so its second peak may come from the first process. |
| `events` | Cgroup event deltas for low, high, max, OOM, OOM kill and group kill, in order. The private check also verifies zero swap peak and zero throttled CPU time. |
| `sample` | Sample count, maximum observed group current bytes, largest gap in ns including the first and last partial intervals, and number of samples reaching at least 99% of 12 GiB. |
| `output` | Maximum sampled staging bytes, peak logical bytes, peak allocated bytes and final allocated bytes. Only sidecar output paths count. Peaks include the final observation except for the staging field. Allocated bytes equal 512 times the file block count. Reads create no sidecar. |
| `pages` | Resident input snapshot and sidecar pages immediately before the phase. Pages are 4,096 bytes. The other guarded snapshot stayed at zero resident pages at each observation. |

Open includes snapshot access and row counts. Load includes file reading, reconstruction and validation. The answer interval ends with a flush of the 308 rows. The final read interval includes a manifest recheck, counter reporting and cleanup through the last trace. Validation performed by separate services or offline comparison scripts lies outside these clocks. The build creates a temporary file, syncs it and publishes through a hard link. Space accounting deduplicates inode aliases and excludes the preexisting store, unrelated logs and previous builds.

For treatment X and control E0, the reported ratio is the sixth root of the product of six X/E0 time ratios. All ratios use integer trace totals before rounding. A positive paired difference means more elapsed time. A read is a serial batch. Its rate is an amortized rate across this panel.

## Geometry and work

The `geometry` object describes the common snapshot and the archived moment checks. For P predicates, the number of directional slots is W = 2P. A pivot has one nonzero degree per touched feature. Its width k contributes k diagonal updates and k(k−1)/2 strict products. These give `diagonal_products` and `strict_products` over all pivots. The strict counts measure operations. In contrast, `strict_mass` sums the resulting values of the stored off-diagonal triangle, one copy of each unordered pair. In E0, twice this mass plus `diagonal_sum` equals the sum of squared total degrees. Equivalently this is `outgoing_square + incoming_square + 2 × cross_mass`, where the cross term sums outgoing times incoming degree at each pivot.

The earlier moment file has `sparse_entries` nonempty records. Folded feature supports bound the number of strict operations in `pair_count_bounds`. Disjoint occupied cells force `disjoint_pairs` strict zeros. A universal feature in a cell with a present partner forces each of the `forced_pairs` positive entries. The earlier comparison also tested a feature-rank projection and a second supplied weight vector. The public packet includes neither vector and makes no assumption about independence of the weights.

Each element of `arms` gives a cutoff and the geometry shared by its six files. Three width bands follow from differencing the two cutoffs and the full support totals. The verifier bounds strict operations in each band. Holding the number of pivots and total touches fixed, the sum of k(k−1)/2 is smallest when widths differ by at most one. It is largest when all but at most one width are at the band endpoints. Moving a unit from a smaller width to a larger one increases the sum, which proves both bounds.

| Field | Accounting |
|---|---|
| `deferred_pivots`, `deferred_features`, `deferred_pairs` | Number of pivots exceeding the positive cutoff, sum of their widths and sum of their strict product counts. All are zero in E0. |
| `explicit_pairs`, `matrix_nonzero` | Strict updates performed at build time and resulting nonzero stored cells. |
| `tiles`, `matrix_bytes` | Number of allocated 64 × 64 tiles at 1, 2, 4, 8 and 16 bytes per cell. With R = ceil(W/64), the matrix also charges 24 × R(R+1)/2 bytes for tile slots and 16R bytes for bounds. |
| `core_bytes` | Matrix bytes, 104W bytes for columns, diagonal and checking scratch, two bytes per deferred pivot and charged posting and jump capacities. The capacity column in the report is the residual of this subtraction. The cap excludes snapshot state, dictionary structures, allocation overhead and other process memory. |
| `file_bytes` | 62 header bytes, 16P census bytes, `diagonal_bytes` of encoded squares, W terminators, `posting_bytes`, `strict_bytes` and 32 footer bytes. Strict bytes include the nonzero count and encoded key gaps and values. |
| `requests`, `decoded_postings`, `matched_rows` | Recorded per-batch totals. An equal deferred pivot advances both cursors, so each match requires at least two decoded entries. |
| `panel_corrections` | Count of fragments for which the explicit part is less than the reference count. Obtained offline from the stored triangles and diagonal. |

## Coverage and prior measurements

`coverage` records the request census, number eligible in part, occurrences, unique pairs, whole cases and the inclusive row cap. Whole queries form a subset of the pair panel. The `moments_panel` and `moments_whole` vectors list certified within, certified above, unresolved within, unresolved above and point intervals. The first four categories partition the population. The last overlaps the first two. The unresolved split uses independent exact counts. Missing predicates yield zero. Repeated features use the diagonal.

`moments` records the earlier six-flag measurement with build then screen times. Its 192 cells each have W + 2 slots at 48 bytes per slot. File bytes equal 53 + 16P + 8 × 192 + 4 + 24 × sparse entries + 32. Its cgroup peak and max events include both processes. Neither its timing nor its slot accounting is a matched control for this study.

All count comparisons, sidecar reconstruction and moment checks ran separately from the timed executable. Individual rows, labels and underlying artifacts remain outside this packet. The public verifier checks the declared aggregate relations and the exact report bytes. Checksums detect changes relative to the distributed manifest. They do not authenticate the acquisition.
