# First arrivals and minimum witnesses in positive-path counts

On the ordinary products, First with reciprocal learning (FX) beat raw counting in all ten matched blocks on each layout. The closer comparison holds the indexed witness table and learning policy fixed. Against indexed counting (IX), FX won ten blocks on role and three on joint. First delivered fewer search events on both layouts while decoding more postings.

## Replay

Run from this directory with Python 3.11 or newer. The standard library and local files suffice. Replay runs neither the worker nor the independent Rust counter.

```sh
python3 -B replay.py
python3 -B -m unittest -v test_replay
python3 -B replay.py --json
python3 -B replay.py --calls
python3 -B replay.py --prices
python3 -B replay.py --diagnostics
```

The first command verifies both pilots, every measured call and both report digests. The last four commands emit the full registered summary, normalized calls, independent work ledger and separate post hoc checks. With a checkout at `05b37f5242447c6c0c643af0c31200414060f83e`, add `--source "$CHECKOUT"` to verify the relevant worker files by digest. The public implementation at `46f02759e3a59ee10220a7c6e937421b754f7220` has the same worker sources as the original trial. The [preceding study](../role-gap-01/README.md) isolates the role lookup and interval traversal effects. The [positive-prefix proof and verifier](../../vldb/unified/prefix_evidence/README.md) explain the stopping rule.

| Original record | SHA-256 |
| --- | --- |
| Rejected pilot plan | `c3ee606534ef9d92e7ed01222e0551db5e9a1ab4cf12543e9dc33309bf4a33da` |
| Corrected plan | `76ab87730d6d057d0736490f69b8a3daa285427679a16902dd62e04fe861cdc5` |
| Independent work ledger | `d35cb5c31a95e84b74da0dac61363f9ab862990eb66e7cade9da1e19490125d5` |
| Capture inventory | `bca0ccad311d57955807c256317072cf48371c0c705afaeef3aa0060548452ea` |
| Normalized calls | `b5646598d6a0ce65706fe18730a02b2dfaf202e8223ba0c3ded371745f31d00c` |
| Registered summary | `ed9e83a2c0ab2ae002d04b532c6b1090a5f6bfdac6bc6302ed7095a9792a0044` |

## Coverage and corrections

- **Pilot 1** requested `reuse=separate` without pending support. The worker rejected all 40 requests with exit code 1 and the message “reuse requires pending support”. The original receipts, empty stdout and exact error messages are in `pilots.jsonl.gz`.
- **Pilot 2** removed the incompatible request field and made table counters optional in the analysis. The revised plan dropped those counters from the aggregate metrics. All 40 calls on the same eight products passed. Each pilot is identified separately because the slot numbers overlap calibration. Neither pilot contributes timings.
- **Registered run** used the corrected plan. All 3,025 calls passed with no missing or replaced observations. Block zero contains 275 calibrations. The remaining ten blocks supply 2,750 scored calls. `calls.jsonl.gz` retains the phase, process receipt and worker output for each call. Replay restores empty stderr entries and reconstructs the original inventory using compact, key-sorted JSON with a final newline.

`registry.json.gz` contains both plans, the start record, original endpoint packets and positive-distance matrices, image sizes, historical work estimates and the independent ledger. All gzip timestamps are zero. Only numeric identifiers and weights are needed to reconstruct the 275 requests for each plan. Replay sums the products of the endpoint weights wherever distance is positive, including repeated endpoint occurrences. This verifies the answer against the registered distances. It trusts the underlying graph and worker identities.

## Five arms

| Arm | Projection | Reciprocal learning | Independent work series |
| --- | --- | --- | --- |
| raw | Original identifiers on the same physical quotient | Off | Raw |
| GX | Gaps | On | Marks |
| IX | Indexed | On | Marks |
| F | First | Off | First |
| FX | First | On | First |

The four projected arms use the selected guard. [Indexed](../../vldb/unified/hybrid/reach/mod.rs) uses one minimum-witness table per guarded cursor. [First](../../vldb/unified/hybrid/reach/row/record.rs) also skips a posting head after a prior positive arrival on that cursor. For a live alias, a prior witness no larger than the candidate can rule out the alias. An initial seed alone cannot establish a positive return. [Reciprocal learning](../../vldb/unified/hybrid/reach/memo.rs) lasts one count and allows 131,072 bytes of retained cells. This cap excludes other structures.

Replay compares answers, starts, directional events, rounds, ends, pairs, meetings and reuse to the schedule-specific ledger. It also checks selected axes and cells. GX and IX must agree on the logical search counters, as must F and FX. The latter pair must also agree on logical peak records. These are aggregate checks. Ordered event traces were not recorded.

The 55 products share 39 images from the [matched count experiments](../role-clock-01/README.md). Each layout has 13 ordinary products across citations, GO-basic, 10M skew and five requests on each of two YAGO views. Ten synthetic fixtures per layout and nine role controls are reported separately. All arms use the same release [worker](../../vldb/unified/trial/reach.rs), source-major positive paths, Meeting, positions and retirement after final use. Each request allows 4,194,304 records, 1,048,576 owner keys and 524,288 mask words.

The [process wrapper](../../vldb/unified/trial/resources.py) launched a new process per call with a 420 s timeout. It set `LC_ALL=C`, `RAYON_NUM_THREADS=1`, `TL_SUCCINCT_CUTS=span`, `TL_FIBER_GAP=bounded` and `TL_FIBER_WALK=both`. File caches could persist. The active macOS arm64 host had 10 cores and 64 GiB of memory. At both [measurement boundaries](host.json), swap use was 19,520.62 MiB, memory pressure was level 1 and the filesystem events daemon used about one CPU. These boundary readings do not establish the load during each call.

## Registered results

The ten scored orders balance position and adjacent predecessors. Each product requires all 50 scored calls with positive count times. Within each block, sum over matched products and take maxima for peak records, mask bytes, cell bytes and peak RSS. Divide matched totals before taking the median. Ratios above one favor the denominator. Any zero denominator makes the ratio null. The complete report retains all vectors, extrema and strict win counts across 59 populations.

Arm columns give median count sums in milliseconds. Count time includes demand preparation, search, scalar payment and learning. It excludes reader preparation, image opening, SPARQL parsing and factor generation.

| Products | n | raw | GX | IX | F | FX | raw/FX | GX/FX | IX/FX | F/FX |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Ordinary role | 13 | 592.25 | 580.95 | 573.91 | 552.13 | 548.48 | 1.0943 | 1.0749 | 1.0596 | 1.0057 |
| Ordinary joint | 13 | 585.26 | 533.26 | 526.41 | 529.44 | 530.45 | 1.1059 | 1.0032 | 0.9899 | 0.9934 |
| Supplemental role | 10 | 51.52 | 47.18 | 44.39 | 19.04 | 19.03 | 2.7064 | 2.4436 | 2.3040 | 1.0005 |
| Supplemental joint | 10 | 52.45 | 41.46 | 39.04 | 18.74 | 18.83 | 2.7962 | 2.2110 | 2.0885 | 0.9942 |

Ordinary raw/FX ranged from 1.0450 to 1.1164 on role and 1.0666 to 1.2762 on joint. Including reader preparation and opening gives medians of 1.0459 and 1.0602. Whole-process wall medians are 1.0427 and 1.0575. For the matched IX/FX comparison, the ranges are 1.0299–1.0729 and 0.9517–1.0114. The F/FX ratios show little incremental benefit from learning within First.

| Ordinary layout | Arm | Events | Decoded | Logical bytes read | Peak records | Repeated heads | Dominated aliases |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| role | GX | 637,228 | 586,028 | 602,480,237 | 133,188 | 0 | 0 |
| role | IX | 637,228 | 586,028 | 602,480,237 | 90,008 | 0 | 0 |
| role | FX | 166,624 | 671,340 | 646,682,734 | 90,293 | 558,400 | 5 |
| joint | GX | 641,082 | 597,621 | 572,174,512 | 133,750 | 0 | 0 |
| joint | IX | 641,082 | 597,621 | 572,174,512 | 90,461 | 0 | 0 |
| joint | FX | 168,290 | 685,284 | 626,512,128 | 91,797 | 565,863 | 0 |

The table reports one block of ordinary products. These counters were stable across repetitions. The IX to FX reduction in events coincides with higher peak records and logical reads on both layouts. GX and IX activated learning on eight products each. FX activated on four. None declined the table. Optional table fields remain available on individual projected calls. Raw lacks those fields. Meeting probe counts can vary by repetition.

## Post hoc sensitivity

Citations accounts for 84.5% and 85.4% of ordinary raw count time on role and joint. FX beat raw by median paired time on 7 and 12 of the 13 individual products. Omitting citations gives raw/FX of 1.0965 and 1.1598, and IX/FX of 1.1853 and 1.1127. The latter ratios favor FX in every remaining block. The joint aggregate is sensitive to citations, where IX/FX alone is 0.9701. Omitting collision from the synthetic fixtures gives raw/FX of 2.2986 and 2.3292.

The registered estimates retain every outlier. At joint citations slot 1927 in block seven, raw process wall time exceeded child user plus system CPU by 124.13 ms. The cause is unknown. Omitting the whole matched block gives ordinary raw/FX of 1.0935 and 1.1052. Ranges describe repeated first calls on one host.

## Rechecking work from triples

[The independent counter](prices.rs) reads sorted, unique subject–predicate–object triples as three little-endian unsigned 64-bit integers per row. It constructs classes and traverses original adjacency lists without using worker code. The ledger also preserves Cover, an untimed reference series. The original First experiment assigns no elapsed time to Cover.

For a separate check with the registered triples, set `ROWS` to the corresponding binary file. The example uses the role citations product. The final command checks both the triple digest and the counter output. No triples are bundled here.

```sh
rustc +1.100.0 --edition=2024 -O prices.rs -o prices
python3 -B replay.py --oracle-input role-citations | ./prices "$ROWS" | python3 -B replay.py --check-oracle role-citations "$ROWS"
```

The [coverage experiment](cover/README.md) tests whether avoiding more queue insertions saves time. Its separate measurements include both versions of Cover and the First control.

The [position experiment](links/README.md) keeps the First event counts fixed and tests whether retaining decoded neighbors reduces time and reads.

The [gap table comparison](pages/README.md) tests compressed position entries against single-entry and reciprocal policies at equal lane budgets. The pooled gain reverses after omitting the citation graph.
