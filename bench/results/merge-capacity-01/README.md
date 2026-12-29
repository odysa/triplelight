# Two MiB changed whether skipping blocks helped the next query

A merge join can skip blocks it will never use. A later query may need those same blocks. **On a 101,277,080-triple synthetic graph, the next query took 8.2% less Rust ID time after filtering at 162 MiB and 39.6% more at 164 MiB.** It ran with the filter off in both cases.

Most of the shift came from the unfiltered arm. As the aggregate cache target grew by two MiB, the next query after an unfiltered merge fell from 27.28 to 17.83 ms. After a filtered merge it stayed near 25 ms. A planner that measures only the first query would miss this effect.

## What changed between runs

Each fresh process ran a prior request, a target and one repeat. All joined synthetic products to makers and counted products and distinct makers by country. Only the prior changed policy. **FO** requested a block filter called Fence on the prior, then Off on the target. **OO** requested Off on both. The repeat always used Off. The same executable and first-target request bytes served each matched pair.

The [earlier experiment](../merge-crossover-01/README.md) showed that the prior policy could matter even when the target opted out. A cache model suggested a transition within two MiB. We deliberately selected three capacities around it before this run. We measured all three in each of 16 balanced blocks.

![The first-target FO/OO time ratio across all blocks. It rises from 0.918 to 1.396 in the active comparison and from 1.014 to 1.401 in the held-out query. The bypass comparison stays near one.](capacity.svg)

### First-target Rust ID time

The clocks and ratios are geometric means. The slower column counts blocks where FO took longer. The final column gives the change in shared predicate–subject–object (PSO) cache misses, FO minus OO, in each of two **separate diagnostic sweeps**.

| Prior → target | MiB | OO ms | FO ms | FO/OO | Slower | Δ misses |
|---|---:|---:|---:|---:|---:|---:|
| Active · types4 → Feature7 | 162 | 27.28 | 25.03 | 0.9177 | 6/16 | −1,121 |
| | 163 | 22.87 | 25.42 | 1.1118 | 14/16 | +192 |
| | 164 | 17.83 | 24.89 | 1.3959 | 16/16 | +2,134 |
| Held out · types4 → Feature3 | 162 | 29.16 | 29.56 | 1.0137 | 11/16 | −1,120 |
| | 163 | 27.43 | 33.66 | 1.2269 | 14/16 | +193 |
| | 164 | 23.16 | 32.45 | 1.4011 | 16/16 | +2,134 |
| Bypass · types3 → Feature7 | 162 | 27.17 | 27.97 | 1.0295 | 7/16 | 0 |
| | 163 | 26.92 | 26.40 | 0.9806 | 5/16 | 0 |
| | 164 | 26.60 | 26.61 | 1.0005 | 6/16 | 0 |

## How much depends on a single block?

The primary test divides the FO/OO ratio at 164 MiB by that at 162 MiB **within each block**. The active target's ratio grew in all 16 blocks. Its geometric mean interaction was **1.5211**. Omitting each block in turn gave 1.4416–1.5492. The corresponding interaction was 1.3822 for the held-out target and 0.9718 for bypass. The [sensitivity table](sensitivity.tsv) retains all observations and omissions.

Block 4 matters at 162 MiB. Its active target took 64.468 ms in OO and 23.622 ms in FO. Its 0.3664 ratio generated the largest interaction, 3.4050. Omitting this block moves the 162 MiB estimate from 0.9177 to 0.9756. That smaller effect shares the predicted sign. The headline estimate retains the slow observation.

## What the counters explain and what remains open

* **The baseline gained useful reuse.** At 162 and 164 MiB the active OO target recorded 3,474 and 218 PSO misses. FO recorded 2,353 and 2,352. In the traced runs, the prior filter skipped 2,352 of 3,443 logical visits at both capacities. The skipped count alone could not predict the later cost.
* **A correct miss forecast did not guarantee faster execution.** The [fixed count tables](acquire/forecasts/registered.tsv) matched 432 of 432 individual arm counts across both diagnostic sweeps. At 162 MiB, Feature3 still took 1.4% longer after filtering despite 1,120 fewer misses. Feature3 selects different products on the same graph and changes the input size. There was no registered timing prediction for this query.
* **What counts as a win depends on the request boundary.** At 164 MiB, the active prior alone took 2.4% less time with Fence. The first target lost in all 16 blocks. Summed across all three requests, the paired ratio was 0.99994, the pooled ratio was 1.00012 and FO lost seven blocks. The held-out repeat alone had a ratio of 0.82993.

These observations motivate pricing the cache state a join leaves behind. They do not identify individual cache victims, establish that misses caused a particular timing change or validate a general scheduling policy.

## Replay

All 972 responses matched the ordered, typed [generator oracle](answers.tsv). There were 864 timed calls and 108 diagnostic calls, with no timeout or restart. The [full results](RESULTS.md) include every clock, regression, control, opening cost, tail, throughput and peak memory. The [method](METHOD.md) describes the assignments, preserved sources, receipts, redactions and independent acquisition.

From this directory, run either standard-library check.

```sh
PYTHON=python3.12 ./verify.sh
PYTHON=python3.14 ./verify.sh
```

One serial session used a Mac with background file-event and display activity. The 16 blocks share one physical image and deterministic ordering. The evidence covers embedded Rust IDs. HTTP, concurrent workloads, cold OS caches and production policy selection were outside this experiment. The benchmark makes no engine or default change.
