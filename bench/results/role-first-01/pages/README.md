# Predecessor gaps in a bounded position table

**Citations drives the aggregate gain.** At a 128 KiB table budget the 10-bit `fill` policy beat the single-entry `local` policy in all ten ordinary block sums on both layouts. The median local/fill count ratios were 1.15141 on role and 1.16305 on joint. With citations omitted, both ratios fell to about 0.985. Local had the lower paired median on nine of thirteen individual products per layout.

This is exploratory **same-workload tuning**. Earlier models and measurements on these products informed the choice of arms. The balanced run measures the selected alternatives on that same corpus. It supplies no held-out estimate of the best policy or width.

## Offline replay

Run here with Python 3.11 or newer. Keep the [First package](../README.md) and its [Links study](../links/README.md) in place. Only the standard library is needed. All ten arms were timed afresh. The prior study supplies control counters, and its timings never enter the estimates.

```sh
python3 -IB pages_replay.py
python3 -IB test_pages.py
python3 -IB pages_replay.py --pilot
python3 -IB pages_replay.py --calls
python3 -IB pages_replay.py --json
python3 -IB pages_replay.py --predictions
python3 -IB pages_replay.py --diagnostics
python3 -IB pages_replay.py --losses
```

The first command checks both inventories, all predictions and both registered report digests. Add `--source "$CHECKOUT"` with a checkout at `e24c24d40fd675d78c278349b3e1c80dd48bbc5e` to verify selected worker source files. The output flags emit the normalized pilot, normalized registered calls, original summary, work predictions, post hoc sensitivity and individual slots where fill was slower. Each loss names the baseline and both slots. One call can contribute to several comparisons.

| Historical record | SHA-256 |
| --- | --- |
| Worker | `0edf5360af891f571900ab434c88154354fc3f89bf61f1aff40ec3eda34282fa` |
| Plan | `97d7096b3657373a3c92149138257f77f0f2fcda063f382c06de521c8f5c8d69` |
| Pilot inventory | `5b6901726bebd4cc914acfb29373d15af8e778ddc24e85ea3719fad175314840` |
| Pilot calls | `cc74e1c1fd553497250b620196fce16b5d35d6a86c6ea61610a3b88d6cd680f1` |
| Registered inventory | `930e24a122d76d2afb26d139b6f50020d5d6664937054ac5a92306b7bba9275c` |
| Registered calls | `21a8a83eb151d786033d4ba37bec89bb923359e5d610d907835b0d5e186f502b` |
| Summary | `1b65a75fe662fd46636d931072884760af5353e06e4b931fc7f631fb303a1127` |

The [plan and start record](registry.json.gz) bind 550 requests to 6,050 assignments. The [pilot](pilot.jsonl.gz) used the calibration slot numbers of skew, expanded-label, compact-subClassOf and citations on both layouts. Its 80 calls and its normalized ledger form a separate inventory. The [registered run](calls.jsonl.gz) seals the start record, 550 new calibrations and 5,500 scored calls. Only blocks 1 through 10 contribute to the summary. All 6,130 calls passed. Every receipt retains its phase, process fields and worker output. Replay restores empty stderr and canonical key-sorted JSON with a final newline. Gzip timestamps are zero.

## What the ablations change

For a complete sorted posting list the first lower bound is the domain minimum. After each endpoint, the lower bound becomes that identifier plus one. The [page codec](../../../vldb/unified/hybrid/reach/links/pages.rs) stores the difference between the next endpoint and this bound. The [cursor](../../../vldb/unified/hybrid/reach/heads.rs) advances by one even on a hit or a refused write. This requires traversal from the start of the list. An arbitrary seek or inverse prefetch can lack the correct predecessor.

Each page covers 16 positions in one direction. One 32-bit header combines an exact block tag and 16 validity bits. The table uses separate pages for the two directions. A wider gap needs more words per page and leaves fewer pages at fixed capacity. A tag or gap that cannot be encoded falls back to decoding. If no pair of pages fits, lookups are bypassed.

| Arm | Representation and admission |
| --- | --- |
| FX | First with reciprocal learning and the original position reader. |
| local | [Single entries](../../../vldb/unified/hybrid/reach/links.rs) storing the current endpoint on a miss. |
| both, empty | Also attempt the inverse write. Empty skips occupied inverse slots. |
| pinned | Single entries with no replacement of occupied slots. |
| pin, replace | 10-bit gap pages. Pin keeps a conflicting page. Replace evicts it on an encodable miss. |
| fill | 10-bit gap pages. On conflict, replace only at offset zero with at least eight positions remaining including the current one and fewer than eight valid slots in the old page. |
| fill12, fill16 | The same fill rule with 12-bit or 16-bit gaps. |

The strongest admission comparison holds the 10-bit format fixed across pin, replace and fill. Comparing fill to local changes both the layout and admission rule. Comparing any linked arm to FX also changes the cursor and miss path.

The [worker](../../../vldb/unified/trial/reach.rs) uses weighted positive paths, Meeting, the selected guard, positions, retirement and a separate 131,072-byte reciprocal learner budget. The link budget is 131,072 bytes per count. Both exclude other structures. Each request permits 4,194,304 records, 1,048,576 owner keys and 524,288 mask words. The [launcher](../../../vldb/unified/trial/resources.py) starts a fresh process with a 420 s timeout, `LC_ALL=C`, `RAYON_NUM_THREADS=1`, `TL_FIBER_GAP=bounded`, `TL_FIBER_WALK=both` and `TL_SUCCINCT_CUTS=span`. File caches may persist.

## Registered results

The 55 products share 39 images. Per layout, 13 ordinary products cover citations, GO-basic, 10M skew and five requests on each of two YAGO views. Ten synthetic supplemental products per layout and nine role controls stay outside the ordinary pools. Within every product each arm occupies each order position once, and every ordered pair appears once as immediate neighbors across the ten scored blocks.

Eligibility requires 100 successful scored calls per product with positive count time. All products qualified. Within each block sum the metric over products, using maxima for peak records, peak RSS, mask bytes, retained learning bytes and link payload and capacity. Divide matched sums before taking medians. Ratios above one favor the denominator. A zero denominator in any block gives a null ratio. The original summary retains all 45 pairings across four pools and 55 products. For the two wider pages the table below recomputes baseline/fill from the block vectors to keep the orientation consistent.

| Baseline divided by fill | Ordinary role | Ordinary joint | Supplemental role | Supplemental joint |
| --- | ---: | ---: | ---: | ---: |
| FX | 1.27862 | 1.29381 | 0.93248 | 0.93216 |
| local | 1.15141 | 1.16305 | 0.98811 | 0.99688 |
| both | 1.23630 | 1.24088 | 1.01672 | 1.01742 |
| empty | 1.15468 | 1.16431 | 1.01729 | 1.01791 |
| pinned | 1.09113 | 1.08630 | 0.98399 | 0.99537 |
| pin | 1.05303 | 1.05128 | 0.99888 | 0.99745 |
| replace | 1.10475 | 1.11115 | 1.00387 | 1.00447 |
| fill12 | 1.01281 | 1.01323 | 0.99807 | 0.99978 |
| fill16 | 1.04661 | 1.05355 | 0.99805 | 0.99746 |

Ordinary median count sums were 481.51 ms and 416.59 ms for local and fill on role, and 460.59 ms and 394.46 ms on joint. Count includes lazy allocation, search, payment and learning. Image opening and reader preparation are separate. Including both gives median local/fill ratios of 1.06905 and 1.07587. Process wall ratios were 1.06483 and 1.07151.

| Ordinary work per block | Role local | Role fill | Joint local | Joint fill |
| --- | ---: | ---: | ---: | ---: |
| Visited positions | 671,340 | 671,340 | 685,284 | 685,284 |
| Decoded positions | 594,594 | 471,126 | 604,433 | 483,209 |
| Refused writes | 813 | 93,532 | 885 | 95,256 |
| Logical search bytes | 571,883,550 | 481,645,078 | 548,952,384 | 463,087,576 |
| Maximum link capacity in bytes | 131,072 | 131,040 | 131,072 | 131,040 |

Fewer refusals alone did not predict fewer decodes. On ordinary role, fill16 refused only 373 writes but decoded 505,449 positions. Logical bytes measure reader work and cannot establish physical disk traffic.

## Sensitivity and individual losses

Citations accounted for a median 83.84% and 85.13% of ordinary local count time on role and joint. Fill won all ten blocks on citations itself. Across the 130 ordinary matched slots per layout, fill lost 76 to local on role and 73 on joint. Local won all ten joint expanded-neighbors comparisons. FX had a lower paired median on 11 of 13 ordinary products per layout, every supplemental product and all nine role controls.

| Post hoc local/fill count comparison | Role median | Joint median | Blocks favoring fill, role and joint |
| --- | ---: | ---: | --- |
| All products and blocks | 1.15141 | 1.16305 | 10/10 and 10/10 |
| Omit block 4 | 1.15162 | 1.15765 | 9/9 and 9/9 |
| Omit citations | 0.98486 | 0.98490 | 1/10 and 4/10 |
| Omit both | 0.98433 | 0.98070 | 1/9 and 3/9 |

Leaving out any single block puts the ordinary joint median between 1.15765 and 1.16845. Leaving out citations also brings pin/fill to 1.00153 and 0.99796. The diagnostics retain every leave-one-product and leave-one-block count median. These checks describe sensitivity on this host.

### Joint citations in block 4

The largest gaps between wall and child CPU time occurred in three consecutive slots, 2744 through 2746. This table includes their immediate neighbors. Times are milliseconds.

| Slot | Arm | Elapsed count | Process wall | Child CPU | Wall minus CPU |
| ---: | --- | ---: | ---: | ---: | ---: |
| 2743 | pin | 481.938 | 488.452 | 365.130 | 123.322 |
| 2744 | local | 2,371.402 | 2,405.497 | 500.407 | 1,905.090 |
| 2745 | replace | 5,084.965 | 5,252.968 | 513.014 | 4,739.954 |
| 2746 | FX | 1,989.897 | 2,157.957 | 541.834 | 1,616.123 |
| 2747 | fill | 345.209 | 353.711 | 347.145 | 6.566 |

The count clock measures elapsed time inside the worker. Process wall spans launch through child completion. Child CPU sums the measured user and system times for the entire process. The difference cannot identify a cause or isolate time spent waiting inside count. For ordinary joint, dividing grand count totals gives 1.64861 for local/fill, falling to 1.15659 without block 4. The registered median of matched block ratios keeps every observation.

On the active 10-core, 64 GiB macOS arm64 host, [boundary readings](host.json) show 19,512.62 MiB of swap use and memory pressure level 1. Filesystem events used about one CPU and a system security scan used 74–84% of one CPU at the two boundaries. No per-call contention measurements are available.

## Checking the work predictions

[Replay](pages_replay.py) uses the earlier [independent counter](../prices.rs) ledger for logical First work, recomputes mass from positive distances and checks aggregate search, selection, gap, learning and peak counters. Every call satisfies `positions = decoded + link_hits`. Meeting-probe counts can vary. The [prediction reader](page_models.py) retains three complete historical aggregate files with their original uncompressed SHA-256 values. The predicted counters are checked separately on the 80 pilot and 6,050 registered calls.

- [Links model](link-model.json.gz) gives the position total and the local, both and empty vectors.
- [Single-entry model](single-model.json.gz) supplies `Split.First` for pinned.
- [Page model](page-model.json.gz) supplies `10.Pin`, `10.Last`, `10.Fill`, `12.Fill` and `16.Fill`.

For active tables, predicted logical bytes start with the earlier local calibration charge, subtract the local miss charge and add the candidate miss charge. The [prior calls digest](../links/README.md) is checked before using that calibration. No byte prediction is claimed for FX or a bypassed table. The historical ledgers record aggregate predictions only. The graph, individual position streams and full event traces are absent. Offline replay verifies consistency with these pinned inputs and cannot regenerate the underlying streams.

The original worker used `e24c24d40fd675d78c278349b3e1c80dd48bbc5e`. The public revision `7def489a75b752583f002f8593c8c1bbe662a79f` contains the same trial sources. The dependency tree now includes the grouped-count guards in [#737](https://github.com/odysa/triplelight/pull/737). To recover the measured dependency sources in a throwaway checkout of this revision, restore `crates` from `46c738e6c86cbc2cf63504db0bf466e2a28225ad`. The trial source check compares its declared file list. It does not rebuild the worker or certify a new timing.
