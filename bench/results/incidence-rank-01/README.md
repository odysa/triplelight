# Building and reading one shared index on 100 million triples

**Can the same bytes support cheaper construction and ordered recovery?** All 14 timed builders reproduced one 706,883,848-byte object-star image exactly (7.06883848 index bytes per triple). Adaptive ranking cut construction time and memory relative to the earlier builder. A specialized reader reduced full export time in all six orders. The extra optimization that skips queue operations had mixed results.

This study uses the [earlier Linux projection](../incidence-linux-01/README.md) with 100 million preassigned SPO triples and 7,777 predicates. The timed work excludes extraction, dictionary construction and initial sorting. There is no additional storage reduction, SPARQL join timing or HTTP result here.

## Construction

Each cell represents one process. The source file started cold in the first block and warm in the second. Both blocks ran on the same boot. Times include reading, construction and persistence through file sync. RSS is the child's high-water mark in decimal GB.

| Builder | Cold s | Warm s | Cold RSS GB | Warm RSS GB |
|---|---:|---:|---:|---:|
| source, earlier src04 | 26.061 | 25.710 | 2.928 | 2.928 |
| dual-stars, src13 | 32.427 | 31.523 | 1.619 | 1.619 |
| dual-split | 32.304 | 33.718 | 1.626 | 1.626 |
| dual-rank8 | 31.171 | 29.452 | 1.626 | 1.626 |
| dual-intern | 28.711 | 28.947 | 1.626 | 1.626 |
| dual-rank11 | 23.256 | **21.440** | 1.626 | 1.626 |
| dual-ranked | **22.508** | 22.173 | 1.626 | 1.626 |

The original aligned builder in src13 uses the per-predicate subject order already present in SPO. It sorts unique objects and looks up their ranks. Separating subject and object arrays alone (`dual-split`) still lost to source in both conditions. A stable numeric object sort also yields the inverse row order needed by the index. The 11-bit radix variant was faster than the 8-bit variant cold and warm. Bounded interning with an 8-bit fallback improved on 8-bit sorting but still trailed source.

The adaptive builder (`dual-ranked`) retains the small-pair path below 64 rows. It can use already ordered input, a dense object range, bounded interning or an 8- or 11-bit radix pass. The receipts identify the selected builder. They do not count internal choices by predicate. Against source, wall time fell 13.6% cold and 13.8% warm, and peak RSS fell about 44.5%. Its input phase took longer in both cases. In the cold run its read phase rose from 6.651 to 7.585 s while construction fell from 17.328 to 12.776 s. Adaptive construction still took 3.4% longer than fixed 11-bit ranking when warm. The [build table](expected/construction.csv) preserves all ratios and throughputs.

## Full ordered exports

Each mode read the **same earlier image** in a fresh process per order. All starts used warm image pages. The narrower scan clock includes ordered iteration, strict ordering checks and buffered file output through flush. Wall time also includes process startup, image load, validation and teardown. Neither export requests a durable sync.

| Mode | Six wall times summed, s | Six scan times summed, s | Direct queue insertions |
|---|---:|---:|---:|
| legacy, general reader | 154.426 | 114.044 | outside counter scope |
| direct, aligned spans and binary heap | 138.603 | 98.705 | 337,841,835 |
| radix, monotone queue | 129.616 | 89.021 | 337,841,835 |
| winner, reuse the current minimum | 128.267 | 88.349 | 231,606,283 |

The direct path applies to unbounded full orders on aligned object stars. PSO and POS already iterate predicate by predicate. All three specialized modes use the same queue-free path there. Their time differences give a useful check on run variation. The four remaining orders merge up to 7,777 predicate cursors. Within those orders the radix queue beat the binary heap four times in wall and scan time.

The winner optimization keeps emitting from one cursor while its next key still precedes its nearest competitor. It saved 106,235,552 queue insertions (31.45%). It reduced total wall time by only 1.04% against radix. It won three of four merge orders but cost **11.3% more scan time on SPO**. OSP scan time fell 12.9%. The summed scan difference between winner and radix on the two queue-free orders was about 1.0%. The evidence for a general win from bypass alone is weak.

Across all six orders, winner took 83.06% of legacy wall time. The median of the six matched wall ratios was 81.91%. These are distinct statistics on six different tasks. There is one run per mode and order, so neither estimates run-to-run variance. [Per-order measurements](expected/exports.csv) retain losses. [Matched comparisons](expected/matched.csv) separate the four merge orders and two predicate-first controls. Ratios divide method time by baseline time.

The [earlier native six-index block](../incidence-linux-01/expected/order_summary.csv) took 79.887 s for six exports. Winner still took 1.61 times as long. This is a cross-block comparison on the same input. The four- and six-index controls were outside this rotation.

## Measurement and checks

- The cold construction sequence was dual-stars, dual-rank8, dual-intern, source, dual-ranked, dual-rank11, dual-split. The warm sequence reversed it. All use automatic encoding. The earlier source uses a different executable and publication path. Compare the src13 variants to isolate the ranking changes.
- The order sequence was SPO, PSO, POS, OSP, SOP, OPS. The first mode sequence was winner, direct, legacy, radix. Rotate left once for each next order. Six orders give an incomplete second rotation.
- All 24 exports matched the historical digest for their order. The standalone comparator checked six first outputs directly against the numeric source, streaming SPO and sorting numeric permutations for the other five. The remaining 18 matched their first output byte for byte. This covers 57.6 GB of candidates, counting each once. The six comparator processes are excluded from producer times.
- All 44 children exited zero without stderr. Linux residency checks found zero cold or full warm residency on the first attempt. These prelaunch observations concern the input files alone. Maximum export RSS was 1,419,796,480 bytes. No allocated scratch blocks were observed by the roughly 10 ms sampler. It excludes adjacent staging, images and output files, and can miss transient or unlinked allocations.
- [All process records](data/runs.csv) include the measurement counters, cache observations and proof links. `same` records successful equality checks. A comparator row repeats its candidate's digest. The comparator tests tuples independently. [Historical pins](anchors.json) bind the projection, source inventories, plans and reports.

## Reproduce

Run here with CPython 3.12 or 3.14. The first block is offline and needs no graph or compiler.

```sh
set -eu
sh verify.sh
work=$(mktemp -d)
python3 -IBS -Werror study.py "$work/replayed"
diff -r expected "$work/replayed"
```

For an additional check against both companion releases, run `sh verify.sh --kit ../incidence-linux-kit-01 --prior ../incidence-linux-01`. An auditor holding the restricted capture can run `python3 -IBS -Werror extract.py "$ARCHIVE" "$work/projected"` and compare it with `data/`. The extractor validates all 231 inventory entries and reads the two uppercase manifests in memory to avoid filesystem name collisions.

For a new Linux acquisition, first prepare the [pinned SPO projection](../incidence-raw-kit-01/README.md#linux-sample-from-native-ids). Follow the [Linux controls](../incidence-linux-kit-01/README.md) for memory, disk and isolation. Use absolute paths for `SPO` and an existing private `WORK` directory. Each destination must be new.

```sh
export RUSTUP_TOOLCHAIN=1.100.0
python3 -IBS -Werror ../incidence-history-01/restore.py "$WORK/history"
python3 -IBS -Werror ../incidence-raw-kit-01/raw.py check linux100 "$SPO"
python3 -IBS -Werror acquire.py --source "$SPO" --history "$WORK/history" --out "$WORK/trial"
```

The adapter checks source manifests, compiles src04, src13 and the comparator with Rust 2024, optimization level 3 and one code generation unit, then runs their tests. It creates and verifies a fresh untimed reference image. It reconstructs only the six accepted digest lookups needed from the earlier order report. The original Python trial drivers run with those inputs, one Rayon thread, a 13 GiB address limit and deadlines of 900 s for builds and 480 s for exports or reference checks. New tools and the lookup have local fingerprints. Retain local logs privately. Failed checks preserve their diagnostics and rejected files. Only complete success produces new `data/` and `derived/` tables. The public replay was checked against historical receipts. The new acquisition wrapper has not been timed on the large input.
