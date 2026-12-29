# A faster join can leave the next query slower

On a synthetic graph of 101,277,080 triples, asking TripleLight to skip blocks on one merge reduced its Rust ID time by **3.29%**. The next query took **34.53% longer**. Summed across the two queries, ID time fell **1.20%**. A policy chosen for the first query can improve the total while making a short request behind it slower.

The [earlier trial](../merge-request-01/README.md) kept one policy for every request in a process. A dispersed query called `feature7` slowed down even though the reader declined the fence in diagnostics. Was that the cost of asking, or did the previous request matter? This follow-up independently switches the policy on two consecutive requests. **Even with the fence explicitly off on `feature7`, it took longer in all 16 blocks after a fence request on `types4`.** A declined request on the target cannot explain that contrast.

![Individual block ratios for the earlier and current policy. Changing the earlier policy shifted the next feature7 time in every block.](transfer.svg)

## The two choices

Each fresh process opens the same read-only graph. The active panel runs `types4`, then `feature7`, then one repeat of `feature7`. Both queries join 44,000 product keys to their makers and count products and distinct makers by country. Their key placement differs. Clustered `types4` keys allowed the reader to skip 2,352 of 3,443 logical block visits in diagnostics. For the dispersed `feature7` keys the reader declined all six batches when asked.

O explicitly disables the filter. F requests it. The first letter controls the earlier request (A). The second controls the next request and its repeat (B). The same executable handles all four combinations. Each cell below is a median over 16 workers in the active panel.

| Arm | Earlier types4 | Next feature7 | Target ID time |
|---|---|---|---:|
| OO | Off | Off | 17.842 ms |
| OF | Off | Fence | 17.756 ms |
| FO | Fence | Off | 22.766 ms |
| FF | Fence | Fence | 22.975 ms |

Ratios below use matched blocks. Each changes one choice while keeping the other fixed. A ratio above one means more time. The absolute column is the median of paired time differences.

| Change | Comparison | Target time ratio | Median change | Slower blocks |
|---|---|---:|---:|---:|
| Earlier policy, target off | FO/OO | 1.3790 | +5.069 ms | 16/16 |
| Earlier policy, target fence | FF/OF | 1.3125 | +6.152 ms | 16/16 |
| Target policy, earlier off | OF/OO | 1.0212 | +0.481 ms | 9/16 |
| Target policy, earlier fence | FF/FO | 0.9720 | +0.413 ms | 9/16 |

Averaging the two earlier-policy contrasts on a log scale gives **1.3453** for the target. The current-policy estimate is **0.9963**, with eight slower blocks. In block 5, FO took 48.654 ms and OO took 18.108 ms. That block also pulls FF/FO below one despite a positive median difference. Dropping each four-block cycle in turn gives ranges of 1.2716–1.3925 for the earlier choice and 0.9757–1.0201 for the current choice. The [paired ledger](pairs.tsv) retains the extreme observation and every regression.

## What the controls showed

* **Warm-up did not remove the effect.** With an additional `feature7` request before `types4`, changing the earlier policy gave 1.3901 on the next `feature7`. For an immediate repeat after the active target, the ratio was 1.0183.
* **Removing the eligible predecessor changed the comparison.** With `types3`, a predecessor that bypassed the merge, the ratio was 0.9851. With no predecessor, the sham label gave 1.0056. In that fresh process the current choice itself gave 1.0196 and lost 12 of 16 comparisons. Small costs can still matter.
* **The sum conceals variation.** Changing the earlier policy gave 0.9671 on `types4` and 0.9880 on the two-clock sum. That sum still increased in three blocks. It excludes the repeat, process startup and validation export.

Separate traced processes counted predicate–subject–object (PSO) cache misses. At a 256 MiB aggregate cache target, the active pair recorded **6,921 misses in total** with either earlier policy. With O they split 6,921 then 0. With F they split 4,568 then 2,353. At 128 MiB the target instead recorded 855 fewer misses after F. The [counter table](counters.tsv) includes both sweeps at 128, 256 and 384 MiB. Only 256 MiB has timed workers. The counters describe separate executions and cannot identify which operations account for the timing differences.

## Evidence and scope

All 1,056 answers from 352 workers matched the independent generator oracle. No worker restarted or timed out. The [full results](RESULTS.md) cover all controls, losses, tails, throughput and memory. The [method](METHOD.md) explains the source delta, assignment, clocks and independent acquisition.

```sh
python3.12 -IBS -Werror verify.py --tests
```

This offline check needs only the packet and Python's standard library. It reconstructs three audit reports from the normalized evidence and verifies the [call](calls.tsv) and [worker](workers.tsv) clocks, all 450 PSO counter rows and the figure.

These are three derived synthetic queries with one requested Rayon thread on one Mac boot. The measurements cover the embedded Rust ID path. They do not establish general SPARQL performance, HTTP latency, concurrent behavior or cold OS-cache effects. The benchmark adds a per-request frame to a separate worker. The engine and its defaults are unchanged.
