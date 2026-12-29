# Rank selection for small ordered pages

**One synthetic study, one machine, one build.** R was faster than A in all 1,056 matched calls predicted to fit the occurrence masks. One shape exceeded the 128-position capacity. It accounted for **all 75 slower R/A calls** and **80–87% of R’s measured query time** across the eight panels. The experiment supports testing a cheaper refusal check. It cannot justify a default change.

## What was compared

| Arm | Configuration in the measured build | Interpretation |
|---|---|---|
| A | Ordinary terminal pagination, selectors unset | In-build control |
| R | `TL_BRIDGE=bits-few`, `TL_ORDERED_PROJECT=1`, `TL_GROUP_PROJECT=page-rank` | Full opt-in path, including producer and any refusal before fallback |
| S | Identical to R in a separate fresh process | Sham label for measuring run-to-run variation |

R/A measures the joint effect of the three settings. S/A repeats that contrast. S/R compares identical code. Numeric launch slots concealed the sham label from the binary. The analyst knew the assignments. There was no separate main build, competitor or older clip, transfer or remap implementation in this comparison. See the [source, execution diagram and prior failures](source/README.md).

The workload requests 32 rows from ordered bags of 8,192–20,352 occurrences. Each of twelve synthetic shapes contributes one fixed random page and one stress page. Both panels **include** the refusal. Timing used twelve paired blocks per API, with each process doing a first sweep and a repeat. These are repeated observations of 24 page texts. No workload frequency, independent-sample significance, cold-OS, concurrency, cross-machine or billion-scale claims follow.

## Elapsed time ratios

Values below one favor the numerator. Each row compares 144 matched timings per pair. GM gives each page in each block equal weight on the log scale. Sum divides the two sums of nanoseconds, so expensive calls matter more. The refusal columns describe the twelve `tightwide` calls per row. A loss means a strictly longer clock.

| Panel | API | Sweep | R/A GM | S/A GM | S/R GM | R/A sum | Refusal R/A GM | Refusal R/A losses |
|---|---|---|---:|---:|---:|---:|---:|---:|
| Random | IDs | First | 0.037023 | 0.036245 | 0.979000 | 0.137775 | 1.203834 | 11/12 |
| Random | IDs | Repeat | 0.031729 | 0.031864 | 1.004268 | 0.114452 | 0.951605 | 6/12 |
| Random | HTTP | First | 0.059558 | 0.059075 | 0.991896 | 0.148394 | 1.201022 | 11/12 |
| Random | HTTP | Repeat | 0.054019 | 0.053433 | 0.989160 | 0.129221 | 1.076808 | 9/12 |
| Stress | IDs | First | 0.031398 | 0.030945 | 0.985557 | 0.127269 | 1.231307 | 12/12 |
| Stress | IDs | Repeat | 0.027261 | 0.027450 | 1.006928 | 0.103580 | 0.977092 | 7/12 |
| Stress | HTTP | First | 0.049922 | 0.049539 | 0.992316 | 0.131614 | 1.252911 | 11/12 |
| Stress | HTTP | Repeat | 0.046008 | 0.045475 | 0.988424 | 0.114899 | 1.027284 | 8/12 |

The four **random R/A GMs** are the [registered primary comparisons](measurements/intent.json). The stress comparison is secondary. [Strata and elapsed shares](tables/strata.tsv) are additional descriptive checks. The fixed random sample missed every visible inversion induced by the hidden key. Five stress pages expose that mistake. Eleven of the 22 fitting timed pages have **no strictly interior occurrences** between their two boundary runs. Extending this result to pages with much larger interiors would require more measurements.

### Tails and refusal

On first HTTP random pages, the pooled median fell from 27.49 ms with A to 1.47 ms with R and p99 from 228.17 ms to 76.93 ms. Restricting to the 132 requests predicted to fit gives R a p99 of 3.13 ms. On the other twelve, R lost 11 matches with a GM slowdown of 20.1%. The fallback had 129 inner occurrences. Diagnostic traces show the bridge ran before refusal. The timing does not isolate the cost of that work. Both ID repeat refusal GMs were below one despite losing at least half their matches.

| Random panel | A p50 / p95 / p99 (ms) | R p50 / p95 / p99 (ms) | A / R serial queries per second |
|---|---|---|---|
| IDs first | 26.62 / 215.96 / 225.55 | 0.93 / 60.77 / 70.03 | 22.56 / 163.75 |
| IDs repeat | 29.00 / 214.50 / 221.58 | 0.55 / 50.34 / 56.87 | 22.44 / 196.08 |
| HTTP first | 27.49 / 217.10 / 228.17 | 1.47 / 62.52 / 76.93 | 22.13 / 149.16 |
| HTTP repeat | 28.10 / 215.48 / 220.00 | 1.14 / 48.99 / 62.41 | 22.84 / 176.76 |

See [all latency cells including S](tables/latency.tsv), [paired splits and mirrored blocks](tables/ratios.tsv) and [all page contrasts](tables/keys.tsv). Throughput uses summed serial query clocks. Over all timed processes, maximum resident bytes for A / R / S were 869,826,560 / 238,583,808 / 238,567,424 for IDs and 889,618,432 / 240,500,736 / 240,582,656 for HTTP. These are process peaks across both panels and both sweeps. The [workers](tables/workers.tsv) and [paired resource ratios](tables/worker_ratios.tsv) retain every process.

### Failures and negative evidence

All 432 traced responses and 3,456 timed responses matched their independent ordered references. All 78 slots completed as assigned. No recorded retries, rejected bodies, timeouts or undispatched slots. The server's exit −15 records intentional shutdown. All 684 [slower paired calls](tables/losses.tsv) remain, comprising 75 R/A, 75 S/A and 534 S/R. The worst R/A loss was 1.530808 on the first ID stress sweep, block 2, `tightwide`. The worst S/A loss reached 1.682876 on first HTTP stress, block 1, the same shape. All 41 [slower blocks](tables/block_losses.tsv) were S/R. Contrasts reuse calls, so loss counts are comparison counts.

Separate QA evidence includes a lint failure in the first intake, two structure findings in the second and an unresolved `cast/cast-decimal` failure in all four W3C configurations. See [check history](source/history/checks.tsv) and [W3C records](source/history/w3c.tsv). Only the third intake supplied timing results.

## Offline replay

From this directory, use CPython 3.12 or 3.14 with assertions enabled. The replay needs the adjacent [guarded fixture kit](../ordered-groups-05/guarded/source/README.md). It uses the standard library and starts no database, compiler or JVM.

```sh
python3.12 -IBS -Werror replay.py
python3.12 -IBS -Werror tests.py
```

Pass `--source DIR` to each command if the earlier guarded fixture directory moved. Supply `--out NEW_DIRECTORY` to `replay.py` to emit all fourteen tables, including every diagnostic, untraced clock, matched action and block. Without that option both commands are read-only. The [methods and receipt guide](METHODS.md) describes the public checks, remaining trust boundaries and normalization. The [fresh driver](source/driver/README.md) covers acquisition. The [recording manifest](SHA256SUMS) and [source manifest](source/SHA256SUMS) are independent.
