# Warm intersection counts on ranked million-row subsets

Two six-reader experiments tested a count operator over BSBM-BI, LUBM and WatDiv. Each experiment retained every one of its 196,992 measured calls in 31,104 clock intervals. **The batch inverse helped the eligible requests on its own layout. The full reader still has severe regressions against the cross plan.** For the A116 reverse BSBM-BI subject miss, the median paired ratio was 21.844 against cross and 0.657 against the same layout without the batch inverse.

This archive supports offline verification of the recorded timings. It covers warm serial calls on selected requests. It gives no deployment estimate for end-to-end SPARQL, HTTP, ingestion, cold reads or concurrency. No arm is selected as a default.

## Verify locally

Use Python 3.11 or later with its standard library. Verification here used 3.14.3. Check the package manifest against an independently retained digest before executing its scripts.

```sh
shasum -a 256 -c SHA256SUMS
python3 -IB -W error replay.py A115 --sha256 e8255efd90271b798a42fc8e558fc1ff1434e4e71acfa87eee4c97c6cc498539
python3 -IB -W error replay.py A116 --sha256 6c694566145e5ac6ea9db533c61a69045aa02615854cf99e49225f6d9d5bf55c
python3 -IB -W error report.py
python3 -IB -W error test_replay.py -v
python3 -IB -W error test_audit.py -v
```

The release removes one trailing blank line from the A115 reducer and updates its hash and index. All measured traces and score tables retain their original bytes.

The two replays reconstruct the clock streams and diagnostic commitments, then use the original score reducers. The private exporter required byte equality with every original score table. Replay accepts relative floating error up to 1e-13 on derived ratios and rates. The independent path in `evidence.py`, `audit.py` and `report.py` imports neither reducer. It fixes both archive pins, inverts the schedule, reconstructs the full pairing and checks every row against independent calculations. It uses rational medians for paired ratios, a direct product for geometric means and exact signed nanosecond sums. The tests include fake re-sealing, swapped assignments, missing records, preserved totals with corrupted tails, timer zeros and sign reversals.

## Reading the two experiments

Each row below belongs to a separate process. Cross uses an alternate intersection plan over the historical image. A115 compares lift with cross, with the first three frozen packets as the primary endpoints. The A115 extensions are secondary. A116 compares band-lift with cross separately on all six packets. Both comparisons change layout and execution. The primary flag in the archived tables identifies an arm pair, even for subgroup and secondary rows.

For each of 24 directed requests, divide the candidate's 16-call time by the reference time in each matched round and take the median of the twelve ratios. **Mean** gives the geometric mean of these 24 medians. **Total** divides the sums of all 288 block intervals per arm. **W/L/T** counts directional medians below, above or exactly one. **Worst** gives the largest directional median. All elapsed sums below use milliseconds and exclude other interval lengths. The delta is candidate minus reference. A negative value favors the candidate.

| Run | Packet | Mean | Total | Candidate ms | Cross ms | Delta ms | W/L/T | Worst |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A115 | BSBM-BI frozen | 0.392 | 0.759 | 17.946 | 23.655 | -5.709 | 22/2/0 | 1.626 |
| A115 | LUBM frozen | 1.207 | 3.324 | 17.990 | 5.412 | 12.578 | 10/14/0 | 5.768 |
| A115 | WatDiv frozen | 2.627 | 2.990 | 10.176 | 3.403 | 6.773 | 2/22/0 | 6.481 |
| A115 | BSBM-BI extended | 0.778 | 0.435 | 613.339 | 1408.798 | -795.459 | 20/4/0 | 27.768 |
| A115 | LUBM extended | 1.146 | 3.553 | 51.265 | 14.430 | 36.836 | 12/12/0 | 6.697 |
| A115 | WatDiv extended | 0.855 | 1.508 | 93.591 | 62.063 | 31.528 | 8/16/0 | 2.288 |
| A116 | BSBM-BI frozen | 0.313 | 0.799 | 18.607 | 23.296 | -4.689 | 23/0/1 | 1.000 |
| A116 | LUBM frozen | 0.661 | 2.536 | 13.612 | 5.368 | 8.244 | 14/10/0 | 4.842 |
| A116 | WatDiv frozen | 1.282 | 2.483 | 8.314 | 3.348 | 4.966 | 6/18/0 | 5.676 |
| A116 | BSBM-BI extended | 0.549 | 0.303 | 415.970 | 1371.019 | -955.049 | 20/4/0 | 21.844 |
| A116 | LUBM extended | 0.558 | 1.973 | 28.212 | 14.299 | 13.913 | 16/8/0 | 4.981 |
| A116 | WatDiv extended | 0.336 | 1.265 | 76.750 | 60.656 | 16.093 | 18/6/0 | 1.895 |

* Equal-direction and total-time conclusions differ for A115 extended WatDiv and for A116 frozen LUBM, extended LUBM and extended WatDiv. Do not pool packets or divide clocks across experiments.
* Removing both directions of A115 extended BSBM-BI `s_hit0` changes the total ratio from 0.435 to 1.288. Removing both A116 extended WatDiv `s_miss1` directions changes it from 1.265 to 0.678. Those two WatDiv directions alone added 25,027,838 ns. The original denominators remain intact.
* In the A116 extended packets, `s_miss1` is eligible in both directions on all three datasets. Every one of these directions has a lower summed time than band and a higher summed time than cross. The reverse BSBM-BI example above uses the paired median ratio.

## Layout and kernel controls

A115 runs verified, cross, direct, interval, direct-lift and lift. Verified and cross share a wire layout. Direct-lift uses the direct layout and lift uses interval. The four layout-by-kernel contrasts are in [overview.tsv](overview.tsv). In all six processes, enabling the alternate kernel on either layout reduced both the direction mean and the total. Moving from direct to interval increased the direction mean with either kernel. The historical all-labels opening check has no timed seat.

A116 runs verified, cross, direct, lift, band and band-lift. **Band-lift divided by band** isolates the batch inverse on the same image in that process. The additional kernel requires a free subject, unequal predicates, nonempty operands and a matrix encoding on the smaller side, choosing left on ties. The eligibility label comes from the sealed frame and the request. No counter measured how often the branch actually ran.

| A116 packet | All total | Eligible directions | Eligible mean | Eligible total | Eligible delta ns | Other W/L/T | Other delta ns |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| BSBM-BI frozen | 0.520 | 6 | 0.521 | 0.519 | -17183966 | 3/5/10 | 812 |
| LUBM frozen | 0.738 | 6 | 0.580 | 0.518 | -4872009 | 7/6/5 | 33292 |
| WatDiv frozen | 0.893 | 6 | 0.742 | 0.751 | -979373 | 3/10/5 | -15163 |
| BSBM-BI extended | 0.770 | 4 | 0.635 | 0.630 | -124189920 | 7/10/3 | 7095 |
| LUBM extended | 0.476 | 4 | 0.403 | 0.390 | -31006000 | 7/9/4 | -12675 |
| WatDiv extended | 0.614 | 4 | 0.578 | 0.602 | -48256253 | 7/10/3 | -301 |

All 30 eligible directed medians favored band-lift. Each of the 15 mirrored omissions on the eligible subset also retained a total ratio below one. The other 114 directions include 34 wins, 50 losses and 30 ties. Fourteen of their 57 mirrored pairs change from a win to a loss or vice versa when reversed. The eligible sample includes only eight directions with smaller side 1–8, twelve with 9–64 and ten above 64. Exposure to these groups depends on the packet. These are sensitivity checks on selected requests, with no population confidence interval.

## Assignment, clocks and answer checks

* Each subset contains one million distinct ranked SPO rows. Frozen requests keep subject free. The extension uses each free role for two witness pairs and two nonempty misses, always in both directions. Its selector uses sampled midpoint rows and explicit witnesses, with preference rules for degrees, predicate differences and functional incompatibility. No self-intersection is admitted. A116 reused all six A115 request packets byte for byte. Neither packet is a new holdout for A116.
* Within each experiment three frozen processes precede the three extended processes in the table's order. Each process contains six open readers. For each direction and clock order the six-seat Williams pattern visits each seat once per arm and each ordered pair of distinct arms once as neighbors. The base sequence is 0, 1, 5, 2, 4, 3 shifted by round, direction and process ordinal modulo six. Request order rotates by five positions per round. Predecessors across request boundaries and process order remain uncontrolled. Compiler layout, cache residency and shared dispatch can affect small times.
* A separate check verified every reader on the input rows and all 144 arm/request assignments per process. Each timing process also checked the two counts and their intersection before the clock loop. The worker asserted each individual result after the corresponding interval stopped. The recorded answer is the expected count. The archive preserves the schedule, diagnostics commitments and timing rows. The private exit receipts and the separate result of each individual call are unavailable here.
* Each process measures 24 directions × 12 rounds × 6 arms. A turn has three intervals for one, two and sixteen calls. Single and pair order is balanced, and the block always runs last. All 10,368 turns per experiment remain available. A115 had 395 zero singles and 4 zero pairs. A116 had 455 and 45. Neither had a zero block. A zero on either side invalidates the entire direction's ratio for that interval length and any geometric mean containing it. Any zero block disqualifies the panel. No time substitution or removal occurs.
* Quantiles describe whole intervals. The median averages the two middle observations for even lengths. The 95th and 99th percentiles use nearest rank. Serial rates divide measured calls by the sum of elapsed intervals of the same length. Reported wire and reader-retained bytes describe individual images. They exclude process-level peak memory.

## Data and replay boundary

`python3 -IB report.py --view VIEW` emits tab-separated data after independently checking both experiments. Rounded printed ratios do not determine classifications. The eight views are alternative views of the same evidence.

| View | Rows | Description |
| --- | ---: | --- |
| overview | 54 | Full reader contrasts and targeted controls, mirrored reversals and signed totals |
| strata | 1,980 | All 15 arm pairs per packet with overlapping subgroups |
| directions | 4,320 | Three paired medians, zeros on each side, signed totals and round tails |
| omissions | 2,385 | Exclude one whole mirrored pair, including 225 A116 eligibility-only checks |
| turns | 20,736 | All clock rows in original order within each process |
| clocks | 5,184 | Three absolute clock summaries for each arm and direction |
| zeros | 899 | Every zero interval with round, seat and clock order |
| sizes | 72 | Serialized and retained bytes for each arm and process |

Each archive's `panel.json.gz` holds six process records. Requests contain free role (0 subject, 1 predicate, 2 object), left and right degrees, expected answer, functional flag and unequal-first-bound-fields flag. Turns contain round, direction ordinal, seat, arm, pair-first flag, single ns, pair ns, block ns and expected answer. Reader bytes are in arm order. A116 adds the structural route. The score tables remain as compressed TSV. The two `index.json` files commit to each archive, its worker and scorer identities, and all four private phase inventories.

The exporter validated the private inventory ancestry, packet identities, mirrored keys, assignments, exit receipts and matching reader diagnostics. This release omits graph rows, bound identifiers, programs used to collect timings, raw commands, host details and private paths. Replay substitutes equality-preserving placeholders for the reducer's first-field comparisons. A reader can audit every elapsed value, grouping and comparison, but cannot reconstruct the graph, validate the private semantic oracle independently, inspect the underlying matrix lane or reproduce the original execution from this archive alone.
