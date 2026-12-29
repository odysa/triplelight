# How skipping blocks changes the next query’s cache misses

At 256 MiB, a fence on `types4` saved **2,353 shared cache misses** on that request and added **2,353** to the next `feature7`. Together the two requests missed equally often with and without the fence. At 128 MiB the direction reversed on `feature7`, saving 855 misses there too. At 384 MiB a single earlier `feature7` warm-up eliminated the difference. The [frozen model](frozen/README.md) predicted the exact numbers in both diagnostic sweeps.

![Forecast and observations for the first target, with and without warm-up. At 128, 256 and 384 MiB the miss differences are −855, +2,353 and +2,352, or −729, +2,352 and zero with warm-up.](comparison.svg)

The [comparison table](comparison.tsv) gives absolute counts and signed differences, including prior, repeat and control requests. These are shared decoded **predicate–subject–object (PSO)** block counters on a 101,277,080-triple synthetic graph. The fence checks the last key of each block to identify blocks the producer join can skip. The next request can then see different cached blocks.

## What the comparison measures

The [crossover](../merge-crossover-01/) used one Rust IDs executable. A fresh worker opened the snapshot for each configuration and ran its assigned requests serially. O disables the fence and F requests it. The first letter sets the prior policy. The second sets the target and its immediate repeat. The chart compares FO with OO to hold the target policy off. The optional warm-up always uses O. A warm-up changes worker state without controlling the OS page cache.

* **Active** runs `types4 → feature7 → feature7`. **Prewarm** adds `feature7` at the start. The `types4` producer join accepts six fence masks.
* **Bypass** substitutes `types3`, which takes a cursor path. **Fresh** omits the prior entirely. Both controls have zero policy contrasts in all four predicted counters.
* `feature7` declines all six masks when asked. Switching its own policy changes none of the predicted counters. The immediate repeat also has zero policy contrast. At 128 MiB that repeat still incurs 3,481 misses in active, prewarm and bypass, and 3,483 in fresh.

The model assumes canonical lexical ID order, four kept indexes, a single Rayon worker, separate eight-entry thread memos, the registered request sequence and a 16-shard second-chance CLOCK. Total cache budgets of 128, 256 and 384 MiB give PSO **170, 341 and 512 decoded blocks per shard**. At 128 MiB the target alone exceeds shard capacity. The [simulated handoff](frozen/handoff.tsv) predicts that the scan can evict nearly all initially useful frames before reuse. Aggregate counts cannot identify the individual victims. [Alternative assumptions](frozen/stress.tsv) were frozen alongside the primary forecast.

## What matched

Each of three budgets had two sweeps of 48 diagnostic requests across four panels and four policy combinations. The worker subtracted per-process trace slot 2 (PSO) before each request from its value after execution and typed response serialization. Startup falls outside this interval. All **1,152 raw counter values** agreed exactly, four per request. The [scorer](frozen/score.py) also matched all **2,448 derived values**. The two sweeps used the same predictions.

| Quantity | Compared | Exact |
|---|---:|---:|
| Shared hits | 288 | 288 |
| Shared misses | 288 | 288 |
| Positional read attempts | 288 | 288 |
| Evictions | 288 | 288 |
| Contrasts on individual requests | 1,728 | 1,728 |
| Prior + target sums | 288 | 288 |
| Contrasts on those sums | 432 | 432 |

There are 288 diagnostic requests, with dependence within each worker. The derived values reuse those counts. Read attempts also coincide with misses here, as assumed for a single complete read per missed block. Cursor and thread-memo hits bypass the shared counters. The [joined evidence](../merge-crossover-01/counters.tsv) includes compressed bytes, which were **excluded from prediction** because the sampled directory witnesses lack full block lengths. The diagnostic counters give no device I/O, elapsed-time or throughput forecast. Only 256 MiB had timed workers, separate from the two diagnostic sweeps. No generalization to other graphs, schedules, APIs or default settings follows from this experiment.

## When the forecast was fixed

The earlier [post-hoc result](frozen/PROVENANCE.md) motivated this test. The time sequence below comes from local records on 29 December 2026 UTC. There was **no external preregistration or trusted timestamp**.

1. At 17:50:21 the local seal recorded the forecast, predictions, protocol, build and all three plans. The original registration digest was `2b3dd8f949f129dcdaba22419032bbdf39312c0bfec3038d1b5891d4ffc901f7`.
2. The coordinator reported first acquisition at 17:52:57. The [join receipt](record/capacities.json) lists 256, 128, then 384 MiB in acquisition order.
3. After acquisition, the first scoring shell invocation stopped before evaluation. With `noclobber` enabled, it required a missing inputs log. The operator created that log and reran the same scoring code. The completed [score manifest](record/SCORED) has digest `9f024d8937ab240a398dcf720a239d4c462a1e4c7ea0bbe810fb8c83911c1ed0`.

The [original forecast directory](frozen/SHA256SUMS) is byte-identical, with manifest digest `b1f83e30431f674a063fcebb973c1fb7f2451e499529885d6e7eb9529d7712dd`. The [redacted record](record/local.json) retains preflight text, digest order and descriptive labels. The original registration and scoring-input manifests contain private paths. Their hashes remain commitments that cannot be recomputed from the public labels. The record preserves the reported chronology without independently authenticating it.

## Offline replay

Keep this directory beside `merge-crossover-01`. Run from the repository root with CPython 3.12 or 3.14. Only the standard library and the sibling table are needed.

```sh
python3.12 -IBS -Werror bench/results/merge-forecast-01/verify.py
```

Replay checks both inventories and the sibling table digest, runs the seven original tests, reconstructs the frozen predictions and all three diagnostic inputs, reproduces the [joined score](record/all.json) and individual scores, and independently checks the contrast arithmetic. It also regenerates the table and SVG in memory. The two Python versions produced byte-identical reports and empty error streams. The release stores one copy per report. The verifier reconstructs the original score manifest using both interpreter labels and the two retained private-manifest hashes. The sibling packet covers acquisition integrity and answer checks.
