# Does one-hop lookahead pay for fewer search events?

**Cover reduced aggregate search events and increased elapsed count time.** With reciprocal learning enabled for both methods, Cover (CX) took about three times as long as First (FX) on the ordinary products. The median paired count ratio favored FX on all 55 individual products, including the nine controls. On the supplemental products, CX beat raw counting in aggregate while losing to FX.

## Offline replay

Keep this directory inside the [First results package](../README.md). Run here with Python 3.11 or newer. Replay needs the standard library and four shared files from the parent directory, `replay.py`, `first_stats.py`, `registry.json.gz` and `prices.rs`. All five arms were timed afresh with the same worker. The earlier experiment supplies packets, positive distances and independent work counts only.

```sh
python3 -B cover_replay.py
python3 -B -m unittest -v test_cover
python3 -B cover_replay.py --json
python3 -B cover_replay.py --calls
python3 -B cover_replay.py --diagnostics
```

The first command checks the pilot, registration, worker outputs, process receipts and both report digests. The final three commands emit the registered summary, the normalized call ledger and separate post hoc checks. With a checkout at `d7a47454798bd8a4aebf3d5aac855395cb123769`, add `--source "$CHECKOUT"` to check the relevant source files. Offline replay performs no compilation or timing.

| Original record | SHA-256 |
| --- | --- |
| Plan | `d13afce9ad444eb0e9258741afef40ba0e4b95f43e19da34ea6976b9ea767899` |
| Registered capture inventory | `d388826032583c11c33cf608a906e995bfe802aeb2e3679697cfc7c3998885b0` |
| Normalized calls | `e02afe16cb9ce020a966d46e4066418f6b35bfdfa58c37463349b0bd0c16f6d2` |
| Summary | `4e8d0099763acc16c13eafb2baed4f86a072d061f95f4a578558c060770c2467` |

`registry.json.gz` contains the plan and start record. `pilot.jsonl.gz` stores all 40 preliminary calls, covering skew, expanded-label, compact-subClassOf and citations on both layouts. `calls.jsonl.gz` retains all 275 calibrations and 2,750 scored calls. All three files have zero gzip timestamps. Each call contains its phase, process receipt and worker output. Replay restores the registered inventory with empty stderr and compact, key-sorted JSON ending in a newline. The separate pilot passed and contributes no timings to the estimates.

## Matched comparison

The 55 products use 39 images. Each layout has 13 ordinary products across citations, GO-basic, 10M skew and five requests on each of two YAGO views. Each also has ten synthetic supplemental products. Five alias and four hub controls use the role layout and stay outside both pools.

| Arm | Projection | Reciprocal learning | Independent work series |
| --- | --- | --- | --- |
| raw | Original identifiers | Off | Raw |
| IX | Indexed | On | Marks |
| FX | First | On | First |
| C | Cover | Off | Cover |
| CX | Cover | On | Cover |

[Cover](../../../vldb/unified/hybrid/reach/cover.rs) scans a row of posting heads to track terminal classes already promised by the queue. A cursor can retain the smallest positive predecessor seen for each class. An initial seed alone cannot prove a positive return. This extra scan can avoid later events. FX/CX tests lookahead with learning held fixed. C/CX isolates learning within Cover. FX/C changes both.

The [worker](../../../vldb/unified/trial/reach.rs) uses source-major positive paths, Meeting, positions and retirement after last use. All four projected arms use the selected guard. Each request allows 4,194,304 records, 1,048,576 owner keys and 524,288 mask words. The reciprocal cell budget is 131,072 bytes per count and excludes other structures. The [launcher](../../../vldb/unified/trial/resources.py) uses one fresh process per call with a 420 s timeout, `LC_ALL=C`, `RAYON_NUM_THREADS=1`, `TL_FIBER_GAP=bounded`, `TL_FIBER_WALK=both` and `TL_SUCCINCT_CUTS=span`. File caches may persist.

Replay reconstructs all 275 request digests from the original weighted packets. It recomputes answer mass from positive distances and checks events by direction, starts, rounds, pairs, ends, meetings, reuse and selected axes against the ledger from the [independent counter](../prices.rs). The earlier untimed Cover series supplies the expected work for C and CX here. Both arms must agree on aggregate search, gap, First and lookahead counters and logical peak records. Individual ordered event traces were never captured. The [triple check](../README.md#rechecking-work-from-triples) requires the original rows. Offline replay trusts image identities and registered distances.

## Results

Block zero calibrates all five arms. The ten scored orders balance arm position and adjacent predecessors within products. Every product passed all 50 scored calls. For each block, sum over matched products, using maxima for peak records, RSS, mask bytes and retained cell bytes. Divide within each block before taking the median. Ratios above one favor the denominator. A zero denominator in any block gives a null ratio. The summary includes vectors, extrema and strict win counts for four pooled groups and all 55 individual products.

Arm columns show median count sums in milliseconds. Count time includes demand preparation, search, scalar payment and learning. It excludes image opening, reader preparation, SPARQL parsing and factor generation.

| Products | n | raw | IX | FX | C | CX | raw/CX | FX/CX | C/CX |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Ordinary role | 13 | 582.25 | 575.00 | 535.12 | 1674.27 | 1667.84 | 0.3481 | 0.3204 | 1.0007 |
| Ordinary joint | 13 | 561.23 | 508.17 | 513.45 | 1674.95 | 1672.31 | 0.3363 | 0.3072 | 1.0041 |
| Supplemental role | 10 | 52.20 | 46.53 | 19.00 | 38.99 | 39.05 | 1.3386 | 0.4857 | 0.9995 |
| Supplemental joint | 10 | 52.26 | 41.16 | 18.79 | 39.28 | 39.21 | 1.3430 | 0.4803 | 1.0003 |

CX lost to FX in all ten blocks of each pool. Ordinary FX/CX ranged from 0.3107 to 0.3288 on role and 0.3005 to 0.3151 on joint. The corresponding median process wall ratios were 0.4948 and 0.4741. The supplemental raw/CX aggregate hides variation. CX beat raw on two of ten individual role products and three of ten joint products by median paired ratio.

| Ordinary work per block | Role FX | Role CX | Joint FX | Joint CX |
| --- | ---: | ---: | ---: | ---: |
| Directional events combined | 166,624 | 143,770 | 168,290 | 144,842 |
| Decoded positions | 671,340 | 1,821,290 | 685,284 | 1,886,883 |
| Logical search bytes | 646,682,734 | 2,142,848,815 | 626,512,128 | 2,147,577,652 |
| Peak records | 90,293 | 284,594 | 91,797 | 288,631 |
| Lookahead rows | 0 | 103,707 | 0 | 103,796 |
| Lookahead heads | 0 | 1,393,255 | 0 | 1,448,157 |

The event count omits the work of looking ahead. A lower event count can coincide with more decoding and more retained records. Logical bytes measure reader work and do not establish physical disk traffic.

## Sensitivity and limits

Enabling learning permits the worker to activate the table on demand. In both FX and CX, activation occurred only on citations and collision for each layout. On citations alone, C/CX was 1.0065 on role and 1.0080 on joint. The pooled C/CX ratio therefore mixes active and inactive calls.

Post hoc, omitting citations leaves ordinary FX/CX at 0.1201 on role and 0.1021 on joint. Omitting collision leaves supplemental FX/CX at 0.4850 and 0.4795. All four comparisons still favor FX in every block. The registered results retain every observation, including slot 2030, where wall time exceeded child user plus system CPU by 13.47 ms. The cause is unknown.

On this active 10-core, 64 GiB macOS arm64 host, [boundary samples](host.json) show 19,520.62 MiB of swap in use, memory pressure level 1 and a filesystem events daemon using about one CPU. Media analysis used about 47% of one CPU at the start. These readings cannot establish per-call contention. The ranges describe repeated calls on this host and these products.

The public worker at `c6d420f1e6faca7be7d7acb7fbe8646dab16e4b5` has the same trial sources as the original worker at `d7a47454798bd8a4aebf3d5aac855395cb123769`. The replay can check either with `--source`.
