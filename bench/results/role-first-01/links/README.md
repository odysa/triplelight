# Paired positions in positive-path counts

**Writing the inverse position on every miss cost more than storing only the endpoint just visited.** On the ordinary products, `both` lost to `local` in all ten pooled blocks of each layout. Yet `both` won the median paired comparison on 8 of 13 individual role products and 10 of 13 joint products. Citations accounted for a median 83.83% of ordinary `local` count time per block on role and 85.13% on joint.

The baseline matters. On ordinary products, `local` beat First without a position table (FX) in all ten pooled blocks per layout. On the synthetic supplemental products, FX beat `local` in all ten. These are measurements on a fixed set of products.

## Offline replay

Run here with Python 3.11 or newer. Keep this directory under the [First results package](../README.md) beside its `replay.py`, `first_stats.py`, `registry.json.gz` and `prices.rs`. All five arms were measured anew. Replay uses only the standard library and the packaged files.

```sh
python3 -B links_replay.py
python3 -B -m unittest -v test_links
python3 -B links_replay.py --json
python3 -B links_replay.py --calls
python3 -B links_replay.py --positions
python3 -B links_replay.py --diagnostics
```

The first command verifies both the pilot and the registered run. The output options emit the original summary, original normalized calls, position and table counters including the pilot, and post hoc sensitivity checks. For a source check, add `--source "$CHECKOUT"` with a checkout at `644761583e6046c62e56e7c1f57e4cecd9036056`. No compilation or new measurement is required.

| Original record | SHA-256 |
| --- | --- |
| Worker | `33072356c3575240829cbda722de3ab9fa5d3a30786d1ff8eb5d4f3e6bdd0501` |
| Plan | `4be6f29dfdd2d5e924446e723c94eb037f84df9723ff19f5d72ee308341f892b` |
| Capture inventory | `9f854d8f05acbeb697cd8e80bc5a7ba083b1ce6e930a62903aa7d91acd2c1a30` |
| Normalized calls | `4f87bbd742dc4580ac3eff4057d869eea7dee73efc91de615e8c7891584b7705` |
| Summary | `ae7b7625b35db417e471e7f2289a6d36b99dec98d9bee959fbe3bc52fe1285c5` |

`registry.json.gz` holds the plan and start receipt. `pilot.jsonl.gz` contains all 40 preliminary calls across skew, expanded-label, compact-subClassOf and citations on both layouts. `calls.jsonl.gz` contains all 275 calibrations and 2,750 scored calls. Every call passed. The two call archives retain the phase, process receipt and complete worker output. Their gzip timestamps are zero. Replay reconstructs the registered inventory with empty stderr and compact, key-sorted JSON ending in a newline.

## What changes

All arms use the same weighted positive-path requests with First, the selected guard, Meeting, positions, retirement after final use and reciprocal learning. The learner retains at most 131,072 bytes of cells per count. Each of the four added policies has a separate 131,072-byte position-table budget. The two budgets exclude the rest of the reader.

| Arm | Position policy |
| --- | --- |
| FX | Use the original position reader without the link table. |
| local | On a miss, store the endpoint for the visited position. |
| both | Also store the owner at the opposite position, replacing any entry there. |
| empty | As in both, but skip the inverse write when its slot is occupied. |
| delayed | As in both, after bypassing the first 1,024 positions in the count. |

The [reader](../../../vldb/unified/succinct/scan.rs) obtains an endpoint and its mate in the opposite order from the same [forward or reverse traversal](../../../vldb/unified/succinct/bits.rs). The [table](../../../vldb/unified/hybrid/reach/links.rs) indexes by side and low position bits. A 32-bit entry stores the remaining position quotient plus one, the exact endpoint offset from its domain minimum and an inverse flag. Zero marks a vacancy. A tag mismatch misses. Unrepresentable keys or offsets cause refused writes. A refused write leaves the decoded answer intact.

The comparison of `local` with `both` isolates the extra inverse write policy at the same budget. Moving from FX to `local` also changes the [cursor and miss path](../../../vldb/unified/hybrid/reach/heads.rs). The delayed policy still uses the linked cursor during its bypass prefix.

### Checks and timing

Replay reconstructs all 275 request digests from the original packets and recomputes mass from positive endpoint distances. Directional events, starts, rounds, ends, pairs, meetings, reuse and selected axes must match the independent First work ledger for all arms. The [counter](../prices.rs) and [instructions for checking triples](../README.md#rechecking-work-from-triples) are shared. The image identities and registered distances remain trusted inputs to offline replay.

Every recorded call satisfies `positions = decoded + link_hits`. Replay checks the position totals, events, gap and First counters, learning, logical peaks and the decoded work after adding back hits across each matched group. It also checks that install, skip and refusal totals account for one write attempt per miss for `local` and two per miss for the other linked policies. The recorded counters give totals. Individual position traces were never captured. Witness meeting probes vary on citations and skew in all scored blocks on both layouts.

The [worker](../../../vldb/unified/trial/reach.rs) measures image read and open in `open_ns`, navigator setup in `prepare_ns` and the call to `count` in `count_ns`. Count includes search, scalar payment and any lazy table allocation. The sum of setup and count gives `prepared_ns`. Adding open gives `open_prepared_ns`. Process wall time includes the launch and request handling. These calls exclude factor generation and SPARQL parsing.

The [launcher](../../../vldb/unified/trial/resources.py) runs one fresh process per call with a 420 s timeout, `LC_ALL=C`, `RAYON_NUM_THREADS=1`, `TL_FIBER_GAP=bounded`, `TL_FIBER_WALK=both` and `TL_SUCCINCT_CUTS=span`. File caches can persist. Requests permit 4,194,304 records, 1,048,576 owner keys and 524,288 mask words.

## Registered comparisons

The 55 products share 39 images. Each layout has 13 ordinary products across citations, GO-basic, 10M skew and five requests on each of two YAGO views. Ten synthetic supplemental products per layout and nine role controls stay separate. Block zero calibrates the worker. The ten scored orders balance position and adjacent predecessors within a product. Each product needs all 50 scored calls with positive count times. No products were excluded.

Within each block, sum over matched products and take maxima for peak records, peak RSS, mask bytes, retained cell bytes and link payload and capacity. Divide totals before taking medians. Ratios above one favor the denominator. A zero denominator in any block gives a null ratio. The complete report retains all ten pairings with vectors, ranges and strict wins for four pools and all 55 individual products.

Arm columns below give median count sums in milliseconds.

| Pool | FX | local | both | empty | delayed | FX/local | local/both | local/empty | local/delayed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Ordinary role | 531.59 | 479.16 | 519.20 | 484.23 | 517.11 | 1.1082 | 0.9256 | 0.9913 | 0.9297 |
| Ordinary joint | 508.23 | 454.05 | 491.62 | 454.32 | 495.35 | 1.1196 | 0.9253 | 0.9937 | 0.9261 |
| Supplemental role | 19.14 | 20.02 | 20.79 | 20.58 | 20.68 | 0.9482 | 0.9726 | 0.9736 | 0.9748 |
| Supplemental joint | 18.69 | 19.74 | 20.21 | 20.16 | 20.16 | 0.9477 | 0.9764 | 0.9770 | 0.9808 |

Ordinary `local/both` ranged from 0.8968 to 0.9335 on role and 0.8951 to 0.9386 on joint. Including setup and open puts the medians at 0.9626 and 0.9613. Process wall medians were 0.9646 and 0.9637. Among the nine role controls, alias-8192 gave 0.9880 and hub-128 gave 1.0086. Median `local` count times for these two products were 10.299 ms and 0.048 ms.

| Ordinary totals per block | Role local | Role both | Joint local | Joint both |
| --- | ---: | ---: | ---: | ---: |
| Positions | 671,340 | 671,340 | 685,284 | 685,284 |
| Decoded | 594,594 | 642,102 | 604,433 | 652,581 |
| Hits, including inverse | 76,746 | 29,238 | 80,851 | 32,703 |
| Inverse hits | 0 | 756 | 0 | 766 |
| Inverse installations | 0 | 641,491 | 0 | 651,479 |
| Replacements | 539,420 | 1,219,635 | 545,108 | 1,239,424 |
| Refused writes | 813 | 1,424 | 885 | 1,987 |
| Logical search bytes | 571,883,550 | 615,968,446 | 548,952,384 | 593,954,792 |

Inverse hits on ordinary products did little to offset the loss of same-side hits. Restricting inverse writes to empty slots recovered 76,909 total role hits and 81,044 joint hits. On the supplemental products, `both` increased hits over `local` from 1 to 136 on role and 2 to 140 on joint, yet lost in every pooled count block. Logical search bytes describe reader work. They do not measure disk traffic.

## Sensitivity and limits

Post hoc, removing citations reduces `FX/local` to 1.0320 on role and 1.0399 on joint. The `local/both` ratio moves to 0.9847 and 0.9897. After this omission `both` wins zero blocks on role and one on joint. Removing collision from the supplemental products leaves `local/both` at 0.9726 and 0.9764.

The registered results retain every outlier. At slot 930, joint skew with `both`, process wall exceeded child user plus system CPU by 53.15 ms. The cause is unknown. Omitting all of block three gives ordinary `local/both` of 0.9254 on role and 0.9256 on joint.

The active 10-core macOS arm64 host had 64 GiB of memory. At both [boundaries](host.json) swap use was 19,520.62 MiB and memory pressure was level 1. Filesystem events used roughly one CPU. A virtualization helper used 79.6% of a CPU at the start and 1.5% at the end. These readings cannot establish per-call contention. The ranges describe ten matched blocks on this machine.

The original worker used `644761583e6046c62e56e7c1f57e4cecd9036056`. The public revision `b0d862197277bd967bc59e6b8343fbfe64047d85` contains the same trial sources. The dependency tree now includes the grouped-count guards in [#737](https://github.com/odysa/triplelight/pull/737). To recover the measured dependency sources in a throwaway checkout of this revision, restore `crates` from `46c738e6c86cbc2cf63504db0bf466e2a28225ad`. The trial source check compares its declared file list. It does not rebuild the worker or certify a new timing.
