# Sat8 measured full-width saturation against cumulative reserve

**Keep saturation experimental.** Replacing cumulative integer reserve with saturated reserve under the same copy budget took 3.04% longer on embedded Rust IDs after eviction and 2.86% longer on immediate repeat by the registered block estimator. HTTP moved by less than 0.3% in each treatment and the direction depended on query composition. Neither interface supports a default change here.

The independent verifier recorded **2,560 matches from 2,560 assigned requests**, with zero mismatches, timeouts, restarts or other incomplete attempts. The 256 sessions comprise eight blocks of eight arms, two APIs and two cache starts. All ten cases meet both the all-arm and pairwise inclusion rules. Results for those cohorts coincide throughout, so each row below represents both. This packet checks the arithmetic of the approved grades. The [replay](../replay/README.md) checks recorded grades and selected diagnostic counters. A [separate check](../answers/README.md) compares Jena commitments to independent HDT answers. Original answer terms and scheduler traces stay private.

These are ten historically dispatched WDBench path cases on a 1,253,567,798-triple store. The order within a session was c2rpqs/234, /129, /133, /125, /126, /143, /124, /132, /127, /123. The population is selected. It supports no inference over all 2,658 queries, other engines, storage or ingestion.

## Primary comparison

Each cell uses the sum of ten native query durations per arm per block. Divide the left sum by the right sum, then take the geometric mean of eight block ratios with equal weight. **Above one favors the right arm.** A win requires a strictly smaller right sum. The median averages the two middle ratios. The estimator for the relative increase in right-arm time is the reciprocal of the geometric mean minus one.

| Start | 4/5 | Median | 5 wins | Drop any one block | Drop any one case | Drop /143 | /143 alone |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| IDs cold | 0.97052 | 0.97289 | 1/8 | 0.96315–0.97699 | 0.95928–0.97832 | 0.96688 | 0.98071 |
| IDs repeat | 0.97220 | 0.98278 | 1/8 | 0.96398–0.98885 | 0.95856–0.98251 | 0.98251 | 0.94344 |
| HTTP cold | 0.99756 | 1.00526 | 5/8 | 0.99351–1.00427 | 0.99327–1.00115 | 1.00115 | 0.99087 |
| HTTP repeat | 0.99734 | 1.01029 | 5/8 | 0.99072–1.00562 | 0.99074–1.00464 | 1.00101 | 0.99006 |

HTTP illustrates why a win count alone is insufficient. Arm 5 won five blocks in each treatment. The three losses outweighed those wins on the log scale. Omitting /143 reverses both HTTP signs, as does omitting /125 on repeat only. Dropping the case with the largest net candidate time loss in each stratum gives 0.97832 without /132, 0.98251 without /143, 1.00115 without /143 and 1.00464 without /125, respectively.

For IDs, removing any four or fewer whole cases from both arms in all blocks leaves the same direction. Of the 252 ways to remove five, only three after eviction and sixteen on repeat favor saturation. The bound is exact for these observed cases. It says nothing about run-to-run uncertainty or unseen workloads.

## All scheduled contrasts

All arms used the meeting convention. Arms 0 and 1 are the frozen main and candidate equal-event controls. Arm 2 introduces shared postings and unit bids. Arm 3 uses common-subadditive calibrated bids. Arms 4 and 5 use cumulative and saturated integer reserves at Q = 65,536 and full certified copy count n. Arms 6 and 7 use saturation with min(4,n) and min(2,n) charged marginals. Those caps affect the price model. They leave FIFO occurrences possible beyond the cap, so a bound on all delivery costs does not follow.

Each entry gives the geometric mean followed by the right-arm win count out of eight. There were no tied blocks. Only 4/5 is primary.

| Arms | IDs cold | IDs repeat | HTTP cold | HTTP repeat |
| --- | ---: | ---: | ---: | ---: |
| 4/5 | 0.97052 (1) | 0.97220 (1) | 0.99756 (5) | 0.99734 (5) |
| 0/1 | 1.01275 (6) | 0.97539 (3) | 1.01776 (5) | 0.99579 (4) |
| 1/2 | 1.01276 (6) | 1.03513 (6) | 1.02474 (6) | 1.04215 (7) |
| 2/3 | 1.03440 (6) | 1.00568 (5) | 0.99572 (4) | 1.00475 (6) |
| 3/4 | 0.99802 (3) | 1.02668 (6) | 0.99642 (3) | 0.97999 (3) |
| 3/5 | 0.96860 (1) | 0.99814 (4) | 0.99399 (3) | 0.97738 (2) |
| 5/6 | 1.01489 (5) | 1.01949 (6) | 1.02062 (7) | 1.01803 (6) |
| 5/7 | 1.03093 (6) | 1.00945 (4) | 1.00658 (5) | 1.01405 (6) |
| 6/7 | 1.01580 (5) | 0.99015 (4) | 0.98625 (3) | 0.99608 (4) |
| 0/3 | 1.06095 (6) | 1.01539 (4) | 1.03847 (7) | 1.04269 (7) |
| 0/4 | 1.05885 (7) | 1.04248 (6) | 1.03476 (6) | 1.02183 (5) |
| 0/5 | 1.02764 (6) | 1.01350 (6) | 1.03223 (6) | 1.01911 (5) |
| 0/6 | 1.04294 (7) | 1.03326 (7) | 1.05351 (7) | 1.03748 (6) |
| 0/7 | 1.05942 (7) | 1.02308 (7) | 1.03902 (7) | 1.03342 (6) |

A comparison with main combines several changes. For example, 0/5 favors arm 5 four times, yet the isolated saturation step loses four times. Even 0/5 becomes 0.99174 and 0.99578 on IDs without /143. The control change 0/1 has mixed signs. Unit-bid sharing 1/2 is favorable throughout, although removing /143 takes cold IDs to 0.99155. Calibration 2/3 varies with the start and interface.

## Wall throughput and tails

The embedded Rust IDs clock covers parse, plan, execution and ID visitation before typed export. HTTP includes the request and response exchange. Compare policies inside each API and each treatment separately. A cold session starts a fresh worker with zero resident pages observed across six store files. Later queries can reuse preceding reads. Repeat starts another fresh worker immediately without eviction. Neither treatment establishes individual query page residency.

| Start | Verified/s 4 → 5 | Native p50 ms | Native p95 ms | Native p99 = max ms | Peak MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| IDs cold | 0.43934 → 0.43130 | 676 → 710 | 2,137 → 2,175 | 2,255 → 2,331 | 7,035 → 7,016 |
| IDs repeat | 0.48599 → 0.47983 | 684 → 647 | 1,891 → 1,968 | 1,977 → 2,186 | 5,680 → 5,629 |
| HTTP cold | 0.44183 → 0.44090 | 683 → 705 | 3,566 → 3,577 | 3,681 → 3,784 | 7,045 → 7,054 |
| HTTP repeat | 0.48031 → 0.48273 | 702 → 702 | 3,027 → 3,084 | 3,166 → 3,189 | 5,762 → 5,693 |

Native p95 and maximum are worse under full saturation in every stratum. On repeat IDs, the median improves even as both tail measurements and throughput worsen. With 80 observations per row and nearest ranks 40, 76 and 80, p99 is literally the maximum. These are workload mixtures. [Service metrics](tables/service.tsv) lists all arms and a second rate using the outer session bracket. Verified/s divides 80 by the sum of eight elapsed session seconds, including startup, checks and teardown. It excludes intersession gaps. It measures serial verified service under this harness. Peak is the largest cgroup charge across sessions including file pages. Pressure counts refer to cgroup max events. No cgroup kills or max events were recorded. The small peak differences give no directional memory result.

## Every strict 1.5× crossing

Across 4,480 paired comparisons, the right arm was strictly more than 1.5 times slower eight times and the left arm four times. The [crossing ledger](tables/crossings.tsv) reports **right time divided by left time** to express the size of a regression directly. It retains the eight distinct block, case, interface and start combinations represented by those twelve comparisons. Shared measurements preclude treating them as independent incidents.

* The only primary crossing favored arm 5 on HTTP repeat, block 1, /234. Arm 4 was also slow against 3 and 0 on that same request. Dropping /234 throughout takes the HTTP repeat estimate to 0.99728.
* Against main, arm 4 exceeded the threshold on cold IDs /125 in block 0 and the HTTP /234 above. Arm 3 crossed on repeat IDs /127 in block 5, also exceeding arm 2 there. Equal-event control 1 crossed on cold IDs /124 in block 6.
* Five crossings involve /125. In cold IDs block 7, 6 took 1.616 times as long as 5 while 5 took 0.645 times as long as main. That is one unusually short arm-5 observation relative to both peers. No causal explanation follows from the timing ledger.

## Carry and selection sensitivity

The scheduled order balances within-API slots. It leaves 4 and 5 in **disjoint physical positions** when each cold/repeat pair is treated as one unit. The four cold HTTP blocks led by IDs give 1.00874 and those led by HTTP give 0.98650. Both splits favor 4 for IDs in either treatment. These splits describe the recorded order and cannot isolate drift.

Let D count unmatched exposures per arm after cancelling common categories over the eight blocks. Under a shared multiplicative nuisance depending only on that category, with maximum/minimum at most C, an observed ratio R allows an underlying value in [R / C^(D/8), R × C^(D/8)]. This follows by bounding each unmatched numerator/denominator factor in the product and taking an eighth root. For 4/5 the within-API slot has D = 0, the prior same-API label has D = 1, physical position has D = 8, and the immediately preceding physical label across block boundaries has D = 5. Separable position and preceding-label effects each bounded by C add to D = 13.

| Start | Position break-even C | Preceding label break-even C | Separable break-even C |
| --- | ---: | ---: | ---: |
| IDs cold | 1.03038 | 1.04904 | 1.01859 |
| IDs repeat | 1.02859 | 1.04614 | 1.01750 |
| HTTP cold | 1.00245 | 1.00392 | 1.00150 |
| HTTP repeat | 1.00267 | 1.00428 | 1.00164 |

These thresholds show how little systematic variation could explain the observed direction under the model. They are sensitivity limits. The experiment does not identify actual drift or arbitrary interactions. Omissions and order splits have no confidence-interval interpretation.

### Which experiment merits a fresh run?

Arm 6 merits replication against 5 and main. Both 5/6 and 0/6 favor it after every single-block or single-query omission. The main comparison has zero strict crossings. That comparison balances physical position but has fully disjoint previous-label exposure across block boundaries. The incremental 5/6 comparison has disjoint physical positions, the /125 regression above, and a cold IDs estimate of 0.99891 when HTTP leads. Reducing the cap further yields mixed 6/7 results.

An **exploratory check added after replay** drops one common block and one common query together in all 80 ways per contrast and stratum. Primary 4/5 favors 5 in 0, 0, 22 and 27 of 80 combinations, respectively. Every 5/6 combination still favors 6, narrowly in some cases. For 0/6, removing /143 together with block 4 on cold IDs or block 0 on repeat IDs yields 0.99734 or 0.99861. These reversals are obscured by the two separate omission checks. They leave the original estimates unchanged.

A fresh replication should balance physical position and predecessor exposure, rotate query order across blocks, reserve unseen workloads and retain the original /125 and /234 cases. Measure actual copy multiplicity and unpriced deliveries separately from timing. This would test the capped-price hypothesis while keeping its guarantee distinct from the full-cost objective.

## Reproduction

The [standalone Python 3.12 program](derive.py) takes only the byte-identical approved session projection. The SHA-256 check rejects any other input, including incomplete runs. Run from this directory with SESSIONS set to that file. The first command checks this packet and the second recalculates every table. To regenerate into a new directory, replace `tables --check` with the new path.

```sh
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror derive.py "$SESSIONS" tables --check
```

The original frozen analysis and this separate implementation agreed across 6,820 aggregate rows checked, including both cohorts, and all 4,480 raw pair comparisons were checked privately. The independent code uses rational medians, 80-digit decimal evaluation and subset sums generated by adding one query at a time. Direction and extrema use exact integer products. It displays six decimal places, whole milliseconds and whole MiB. The report rounds independently from full precision. The joint deletion check is supplemental and was separately recomputed from the pair ledger.

* [Summary](tables/summary.tsv) and [blocks](tables/blocks.tsv) give every arm-pair estimate and each block deletion. Block indices are zero-based. A win always favors the right arm. The first reversal is the smallest number of whole-query deletions for which at least one retained set reverses the observed strict direction.
* [Omissions](tables/omissions.tsv) removes each case from both arms in all blocks and also considers /143 alone. For candidate regret, rank positive right-minus-left total duration gaps over eight blocks. For control regret reverse the sign, and for absolute change take absolute net gaps. Break ties by registered order and remove each positive prefix leaving at least one query. These rankings use the outcomes.
* [Frontier](tables/frontier.tsv) enumerates all 1,023 nonempty retained sets for each of 56 comparisons. It gives signs, extrema and omitted IDs at each removal count. [Joint deletions](tables/joint.tsv) gives the additional 80 checks per comparison, with the block and case removed at each extreme.
* [Order](tables/order.tsv) splits by the leading API and whether the left arm ran first. [Carry](tables/carry.tsv) gives D and the break-even C plus conditional bounds at 1.05, 1.10, 1.25 and 1.50. Prior resets at each block, history crosses block boundaries and joint pairs physical position with the within-block predecessor. NA denotes no finite threshold for D = 0.

| Artifact | SHA-256 |
| --- | --- |
| Operator plan | `577cfc269a4350ebdddaccf0aa378bbb0fc61816b90c298574e4616092b431ea` |
| Scheduled order | `aa6b8f42f09ea2507d72840e26af44620508102b25d3426e0153e1724695abdd` |
| Frozen analysis manifest | `9bd9a0bdf08193a69c5fed85ea7ee3c583c5060a1ce80a4a09af2d4c782177ce` |
| Approved sessions | `6d21172287d3ad2b6545954b70b94da4626c172ae5eff2f9cd6e0164021a86b5` |
