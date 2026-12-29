# A two-MiB change in a merge join's cache footprint

This is a local prediction recorded before the new worker run. We chose three unseen capacities after inspecting the [entire model screen](screen.tsv) and the 128, 256 and 384 MiB experiments on the same snapshot. These choices deliberately bracket a transition. They do not constitute random sampling, an externally timestamped registration or an independent test on a new dataset.

Every process begins with the same triple store and a new local cache. In OO, both calls leave the filter off. In FO, the first asks for a fence and the target keeps it off. Both arms repeat the target with the filter off. The active predecessor joins the products chosen from four product types. The bypass predecessor uses three. The original target selects Feature7.

## What could fail?

For each capacity the model predicts exact PSO hits, misses, block reads and evictions on the predecessor, first target and repeat. It predicts no contrast after the bypass. All [36 rows](counts.tsv) are commitments for each diagnostic sweep. No forecast is a correctness or timing admission criterion. Retain every residual. Compressed bytes, worker time and memory are outside this count model. Feature3 has a separate prediction.

| MiB | Slots per shard | OO misses on target | FO misses on target | FO minus OO | Change in prior + target | Change on repeat |
|---:|---:|---:|---:|---:|---:|---:|
|162|216|3,474|2,353|−1,121|−3,473|−1,442|
|163|217|2,161|2,353|+192|−2,160|+473|
|164|218|218|2,352|+2,134|−218|+68|

The predicted increase of 3,255 in the first-target contrast between 162 and 164 MiB comes almost entirely from a more effective unfiltered scan. Its estimated number of misses drops by 3,256. With the prior fence, it drops by one. A miss counts a shared-cache lookup with no resident result. A read into the process need not fetch bytes from storage media.

The explanation is testable. The [predicted starting state](transitions.tsv) leaves just 27, 11 and 1 requested block absent in OO. It also loses 3,447, 2,150 and 217 initially present blocks before their first miss. In FO the number absent remains 2,352. Initial residency alone cannot account for the sign. Starting state and losses are modeled, not directly observed.

## Elapsed time

The primary time question is whether the FO/OO target ratio in the active panel increases from 162 to 164 MiB. Within each complete block divide the ratio at 164 by the ratio at 162. Report every ratio, the geometric mean over all 16 blocks, wins and losses and every single-block omission. The directional predictions are a ratio below one at 162 MiB and above one at 164 MiB. No directional time prediction is made at 163 MiB. Report the same endpoints for bypass as a negative control, both total times through the first target, and the sum including the repeat. Do not pool capacities, substitute alternate openings, or infer gains on other applications. A diagnostic match is not evidence for the timing hypotheses.

## Replay

Pass the original forecast program as the sole argument. The predictor checks the program digest before loading it. It uses only the Python standard library. The schedule assumes a fixed generator and ordering, two thread-local memos, the registered scan decisions and 16 independent CLOCK shards. See the model notes for exact conditions.
