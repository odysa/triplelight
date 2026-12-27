# Learning role facts during a path count

Can a bounded table of facts learned during a single count reduce the cost of guarded search? Across 13 ordinary products per layout, learning recovered most of the gap between guarded streaming and raw counting. The table activated for just one ordinary product, citations. That product accounts for roughly 85% of raw time on each layout.

The host was a 10-core Apple M1 Max with 64 GiB running macOS on arm64. It was an active workstation. At both boundaries the OS reported 19,544.62 MiB of swap in use and pressure level 1. The filesystem event service used about one CPU. No other benchmark or build was scheduled on the host during these calls.

## Offline replay

Use Python 3.11 or newer from this directory. No packages, network access, graph files or compilation are required.

```sh
python3 -B replay.py
python3 -B -m unittest -v test_replay
python3 -B replay.py --json
python3 -B replay.py --calls
python3 -B replay.py --diagnostics
```

The first command verifies the plan, requests, oracle counters, capture and both original reports. It prints the registered comparisons followed by separate sensitivity checks. The last three commands emit the complete registered summary, normalized calls and post hoc diagnostics, respectively. Use `python3 -B replay.py --source "$CHECKOUT"` to check five implementation files at revision `24af6764cf6773a4fd192569e68f1374ccd5f6c5` by content. The same trial sources are available at `b3cffc67ea271454e836a78557ef0fcbc6713f0b`. The public commit replays the worker change on the branch containing the [earlier matched study](../role-clock-01/README.md).

| Record | SHA-256 of the original canonical JSON |
| --- | --- |
| Plan | `30a878d4dc4ab785a0f38c53c307c206da19818c7bf188ebf7678b292e0459e3` |
| Capture inventory | `febf6a4e25e9bbda2c99f0deb83939da0527121160f081a38c43413ad399eeab` |
| Normalized calls | `5dbdb3e0e0ab5be0eaa81085ba7c42b7f6c1260fea7d5af8e72cf34e9d073e01` |
| Registered summary | `335ab1091f1f9d775ed7560fee659ca0cdca1ed397a4e2a268c7f7833a4b0e48` |

- `registry.json.gz` contains the original plan and start record, the inherited oracle plan, image sizes and the ordered endpoint packets. `replay.request` regenerates all 275 requests across panels and arms and checks their hashes. Shared packets yield 155 distinct request digests. The historical control reader identifies input provenance. **All five arms used the same new worker**, including raw.
- Each line of `calls.jsonl.gz` preserves one phase label, process receipt and complete worker output. All 3,025 registered calls succeeded. Block zero contains 275 calibration calls. The ten scored blocks contain 2,750 calls. There were no failures, exclusions or replacements. Replay restores each empty stderr and hashes the original files using compact key-sorted JSON with a final newline.
- `pilot.jsonl.gz` preserves a separate 30-call correctness pilot on six products. Those records reuse calibration slot numbers. They were outside the original capture seal and never enter the timing results. The release checks their digest separately. All three archives use gzip timestamp zero.

## Policies and limits

| Arm | Work performed |
| --- | --- |
| raw | Original identifiers on the same physical quotient |
| SG | Stream projection with the selected guard |
| R | SG plus cached role lookups |
| X | R plus reciprocal leader facts and reuse of empty alias spans |
| S | X plus counting proven singleton marks without storing each in a set |

The arm label R means role learning in this experiment. The earlier [matched count experiments](../role-clock-01/README.md) used R for raw. Their registered products and counters are the baseline here. The replay checks answers, both directional counts and starts, rounds, pairs, ends, meetings, reuse and selected cells. SG, R, X and S must also agree within each block on the complete selection object and every search field except physical work. These are aggregate checks. No ordered event trace was captured.

[Memo activation](../../vldb/unified/hybrid/reach/memo.rs) counts actual head deliveries. After as many deliveries as the combined subject and object domain lengths, the next head triggers one allocation attempt. Two bytes per identifier cover the inclusive ID range. Allocation must fit the registered **131,072-byte cell budget**. Unknown entries use the original lookup. A count can finish before activation or decline the table at activation. The budget covers retained cells only. [Mixed mark rows](../../vldb/unified/hybrid/reach/row.rs) incur separately recorded header allocations.

The [worker](../../vldb/unified/trial/reach.rs) ran as `relation-trial G-<partition> reach <image> <request>` in a fresh process per call on macOS arm64. It used positive paths, source-major weighted endpoints, Meeting, positions and retirement after final use. Each request allowed 4,194,304 records, 1,048,576 owner keys and 524,288 mask words. The [launcher](../../vldb/unified/trial/resources.py) used a 420 s limit, `LC_ALL=C`, `RAYON_NUM_THREADS=1`, `TL_SUCCINCT_CUTS=span`, `TL_FIBER_GAP=bounded` and `TL_FIBER_WALK=both`. File caches could persist. The release trusts the original binary and image identities. It reproduces the analysis without re-executing the worker.

## Registered results

The 55 products share 39 images. Each layout has 13 ordinary products across citations, GO-basic, 10M skew and five products on each of two YAGO views. Ten synthetic fixtures per layout are reported separately. Nine additional role controls cover five ordered-alias widths and four common hubs. The replay prints each control individually. No control activated a table.

The ten scored arm orders balance positions and adjacent predecessors within a product. Panel traversal alternates direction. Each product needs all 50 positive count clocks to enter a matched comparison. Within each block the analysis sums times and work across the same products. It takes maxima for cell bytes, mask bytes, logical peak records and process peak RSS. Ratios divide matched block totals before taking the median. A ratio above one favors the denominator. A zero denominator in any block makes the whole ratio null. The full report retains each vector, minimum, maximum and number of strict wins.

Count times below are median block sums in milliseconds. They include demand preparation, search, scalar payment and any table activation. They exclude image opening, reader preparation, SPARQL parsing and factor generation. The report also gives preparation plus count, opening plus preparation plus count, and whole-process wall time.

| Products | n | raw | SG | R | X | S | raw/S | SG/S |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Ordinary role | 13 | 607.88 | 709.77 | 644.00 | 605.40 | 601.14 | 1.0079 | 1.1900 |
| Ordinary joint | 13 | 581.75 | 673.39 | 609.17 | 577.42 | 576.44 | 1.0013 | 1.1589 |
| Supplemental role | 10 | 51.94 | 47.29 | 47.30 | 47.01 | 46.88 | 1.1115 | 1.0137 |
| Supplemental joint | 10 | 53.02 | 47.65 | 46.86 | 47.02 | 46.97 | 1.1306 | 1.0079 |

On ordinary role and joint products, respectively, SG/R was 1.1126 and 1.1069, R/X was 1.0651 and 1.0555, and X/S was 1.0013 and 1.0043. SG/S favored S in all ten blocks on both layouts. Against raw, S won seven and six blocks, with raw/S ranges of 0.9732–1.0305 and 0.9872–1.0192. The median process wall ratios raw/S were 1.0015 and 1.0003.

For each learning arm in every scored block, 8 of 55 products activated, 47 finished before activation and zero declined. Each layout activated on citations, collision, early and end. The ordinary totals below cover all 13 products per layout. Header bytes are cumulative allocations. Cell bytes are peak retained payload. Logical reads describe software accounting and cannot establish physical I/O savings.

| S counters per ordinary block | Role | Joint |
| --- | ---: | ---: |
| Role hits / probes | 473,234 / 499,249 | 483,788 / 500,217 |
| Empty span hits | 480,720 | 481,905 |
| Singleton marks | 31,000 | 31,251 |
| Mixed headers / bytes | 6,603 / 369,768 | 6,581 / 368,536 |
| Peak cell bytes | 55,540 | 55,540 |
| SG logical reads in bytes | 725,840,472 | 698,887,464 |
| S logical reads in bytes | 603,623,381 | 594,875,881 |

## Post hoc sensitivity

S beat raw by median paired count time on 4 of 13 individual ordinary products per layout. Without citations, raw/S was 0.8608 on role and 0.8864 on joint, and SG/S was 0.9878 and 0.9993. Without the collision fixture, supplemental raw/S fell to 0.9383 and 0.9435. Raw won every remaining block in each subset. These findings limit the aggregate result to the measured mix.

All primary estimates retain the original timing outliers. The largest scored difference between process wall time and child user plus system CPU was 53.25 ms at slot 2644, role-compact-neighbors, X, block nine. Its cause is unknown. Block ranges describe repetition on this host. They do not measure variation across independent graphs or hosts.

The [interval traversal experiment](../role-gap-01/README.md) tests how much of the learning benefit remains when the worker can avoid redundant alias reads.
