# A change from 162 to 163 MiB reversed the next query’s miss difference

At 162 MiB, asking the preceding merge to skip blocks saved **1,121 shared cache misses** on the next Feature7 query. At 163 MiB it added **192**. At 164 MiB it added **2,134**. The two sweeps matched the forecast exactly. Feature3, a second query on disjoint products, showed almost the same reversal. Its immediate repeat behaved differently.

![Forecast and both diagnostic sweeps agree. The first Feature7 and Feature3 queries go from fewer misses at 162 MiB to more at 163 and 164. Repeating Feature7 retains this sign change, while repeating Feature3 always gives fewer misses after the prior fence.](comparison.svg)

The [figure data](comparison.tsv) give the forecast and both measurements separately, including each arm, each prior, the control and sums. Counts refer to the shared decoded **predicate–subject–object (PSO)** index blocks. Each budget is for the whole snapshot. Under the model, a single additional MiB in this range adds one decoded PSO block to each of 16 cache shards.

## What changed between arms

The [capacity experiment](../merge-capacity-01/) used one Rust executable returning term IDs on a synthetic graph of 101,277,080 triples. Each diagnostic process ran a prior, a first target and an immediate repeat in sequence. OO disabled the fence throughout. FO requested it only on the prior. The fence checks block boundaries so a producer join can avoid blocks without a candidate key. Every comparison below gives FO minus OO. Negative means fewer misses after the fence request.

| Panel | Prior | Target and repeat | First target at 162 / 163 / 164 MiB | Repeat at 162 / 163 / 164 MiB |
|---|---|---|---:|---:|
| Active | types4 | Feature7 | −1,121 / +192 / +2,134 | −1,442 / +473 / +68 |
| Bypass | types3 | Feature7 | 0 / 0 / 0 | 0 / 0 / 0 |
| Held out | types4 | Feature3 | −1,120 / +193 / +2,134 | −1,794 / −1,873 / −2,000 |

The prior types4 saved 2,352 misses at every budget. Including the first Feature7 left savings of 3,473, 2,160 and 218. Across all three calls those savings were 4,915, 1,687 and 150. The bypass prior used a cursor, so the fence had no opportunity to act. Every bypass contrast in the four predicted counters was zero.

Only **process-local state** started fresh for each arm, panel, capacity and sweep. The OS page cache remained uncontrolled. The separate diagnostic sweeps bracketed the timed processes. These counts say nothing directly about device reads, elapsed time or throughput. The [acquisition and timing analysis](../merge-capacity-01/) covers the separately stated timing hypotheses.

## Why the next request changed

The main change came from the unfiltered history. In the active panel, OO target misses fell by 3,256 as the total budget rose from 162 to 164 MiB. FO target misses fell by just one. The table separates **measured totals** from one **simulated explanation**.

| MiB | PSO slots per shard | Measured OO misses | Measured FO misses | Modeled OO blocks absent at start | Modeled OO blocks present at start but missed later |
|---:|---:|---:|---:|---:|---:|
| 162 | 216 | 3,474 | 2,353 | 27 | 3,447 |
| 163 | 217 | 2,161 | 2,353 | 11 | 2,150 |
| 164 | 218 | 218 | 2,352 | 1 | 217 |

In the [simulation](original/transitions.tsv) the target touches 3,483 distinct blocks. At 162 MiB the OO scan starts with 3,456 of them present. Of those, 3,447 incur at least one miss later in the request. FO starts with only 1,131 present and misses just one of those. A block can count as lost even if an earlier lookup hit it. The order of references and the CLOCK replacement state matter. Aggregate counters cannot identify which blocks were resident or evicted, or establish a unique execution path.

The [Feature3 model](heldout/README.md) predicts a different country join. It predicts 66,000 input rows, enough to build a hash table over all 121,000 country rows. For Feature7 it predicts 44,000 input rows and sorted cursor probes. At 164 MiB, the model with a full country scan forecasts **3,912** OO misses on the Feature3 repeat. Forcing a sorted cursor in the [alternative calculation](heldout/sensitivity.tsv) gives **four**. Both measured sweeps recorded 3,912.

## What was selected and when

The [earlier model](../merge-forecast-01/) and results at 128, 256 and 384 MiB informed this test. The [full screen](original/screen.tsv) covers 49 modeled budgets from 64 to 384 MiB, with and without a Feature7 warm-up. Columns ending in `delta` compare target misses, `sum` compares prior plus target and `repeat` compares the immediate repeat. Each subtracts OO from FO and excludes warm-up counts. The three new budgets were deliberately chosen around the forecast sign change. Only those three were measured here. The optional warm-up belongs to the screen alone.

Feature3 changes one feature constant. Its 66,000 products are disjoint from Feature7's 44,000 on the same snapshot. Both models share generator and cache assumptions. The two sweeps repeat a fixed schedule in opposite orders. This test cannot estimate accuracy on arbitrary graphs, budgets, schedules or interfaces.

The local [acquisition inventory](record/kit.sha256) binds the [original forecast](original/SHA256SUMS), [Feature3 commitment](heldout/commitment.sha256), their two count tables and the combined [360-row forecast](record/predictions.tsv). The [public registration record](../merge-capacity-01/evidence/registration.json) lists the plan and both commitments. The local controller recorded acquisition from **18:20:17 to 18:22:41 UTC on 29 December 2026**. Prediction agreement never gated acquisition. The [score manifest](record/score.json) links the plan, close and score digests. These local records provide no external preregistration or trusted timestamp. Public replay checks the commitments and calculations. It cannot independently date the files or reconstruct the original private plan and close records.

## Exact score

Each [diagnostic sweep](../merge-capacity-01/diagnostics.tsv) covered 18 workers with three calls per worker. Trace slot 2 measures the change across each request and typed answer export. Thread-local memo hits can bypass that shared cache. Of **432 raw counter values**, all 432 matched across the 108 calls. These include 108 each of shared hits, misses, file read attempts and evictions. Read attempts equaled misses here.

| Checked quantity | Exact | Total |
|---|---:|---:|
| Raw counts on individual calls | 432 | 432 |
| FO minus OO on individual calls | 216 | 216 |
| Per-arm sums through target and through repeat | 288 | 288 |
| FO minus OO on those sums | 144 | 144 |

The last three rows are **648 derived values** that reuse the original observations. Neither those values nor the related counters and repeated sweeps are independent trials. [Scores](record/scores.csv) retain all 450 rows, with error defined as observed minus predicted and zero as its own sign. The 90 byte rows have empty prediction and score fields. Logical block positions do not determine compressed lengths. [Totals](record/totals.tsv) count only individual calls.

## Offline verification

Keep the two sibling packets beside this one. From the repository root, use CPython 3.12 or 3.14 with its standard library.

```sh
python3.12 -IBS -Werror bench/results/merge-capacity-model-01/verify.py
```

[Replay](verify.py) checks the release inventory and pinned sibling inputs, regenerates the entire screen and both forecasts, and independently rebuilds the scored tables and figure. It checks incorrect signs, malformed data, sum errors, missing rows and unscored byte changes using [synthetic controls](controls.py). No engine or graph is required.

The original panel directory is byte-identical to its local commitment. The Feature3 program, source inventories and output tables retain their original digests. Its notes and checks were adapted for public paths. The original digests of those two files remain in the commitment. The score CSV uses commas in place of tabs to preserve trailing empty cells. Replay reconstructs the original TSV in memory and checks the exact score manifest digest `80d13e38e2ad0cd4d9321d7d013013b6443dc6187bde5ef5f2ac064441c9281d`.
