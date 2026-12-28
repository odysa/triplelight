# Can the same dependency question be written either way?

**The primary criterion failed.** Meeting reduced the aggregate time for both spellings in all four cells, yet repeat HTTP showed a 10.32% direct-to-inverse gap. The acceptance band allowed 5%. This follow-up uses the same dependency history as the [first study](../first/README.md). It probes the mechanism behind that earlier asymmetry on related inputs.

## Replay

Use Python 3.12 or later, standard library only. Run in this directory with fresh output names.

```sh
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror replay.py --self-test --siblings .. --output regenerated
python3.12 -IBS -Werror replay.py --expand-losses all-policy-losses.tsv.gz
```

The first replay recomputes the archived grade and all tables. It checks integers, types, keys and decisions exactly, with relative tolerance 1e-12 and absolute tolerance 1e-14 for floats. The exported tables must match after decompression. Omit `--siblings ..` for a standalone run. The second replay optionally expands the 423,999 strictly slower calls across all 28 unordered policy pairs per request. Another 705 comparisons tie. The smaller shipped ledger reports every declared win, tie and loss.

For a **new** acquisition follow [the methods](../methods/README.md) with `S=spelling`. Supply the export directory to the same scorer.

```sh
python3.12 -IBS -Werror replay.py --siblings .. --rerun ../../new-spelling --output new-tables
```

This reads `calls.tsv`, `sessions.tsv`, `diagnostics.tsv`, `profile.json` and, for a nonportable run, `launcher.tsv`. The assignment and counters must match the original design. The exporter validates status, row counts, answers and drop clocks before projecting the six call columns. Replay of a new export relies on that validation and skips comparison with the original grade. Keep failed runs separately. The analysis requires complete observations.

## Primary comparison

The questions ask whether one package depends transitively on another. Both ticket forms bind x then y and return the same ordered, typed result, including repeated questions at separate positions. The direct form `t` uses `?x p+ ?y`. Its twin `i` uses `?y ^p+ ?x`. N is stock and M selects meeting. Ratios divide times, so 1 means equal time.

| Review cell | N direct / inverse | M direct / inverse | N held | M held | M / N both forms | Result |
|---|---:|---:|---:|---:|---:|---|
| Embedded first | 1.8994 | 0.9648 | 1.8994 | 1.0324 | 0.6191 | Pass |
| Embedded repeat | 2.0688 | 0.9986 | 2.0688 | 1.0130 | 0.6123 | Pass |
| HTTP first | 1.1822 | 0.9705 | 1.1448 | 0.9669 | 0.8542 | Pass |
| HTTP repeat | 1.1990 | 1.1032 | 1.1971 | 0.9111 | 0.9415 | Fail |

The predeclared rule requires all four cells to meet all three conditions. M direct / inverse must lie in [1/1.05, 1.05]. The M held ratio must be smaller than N's. The total across both forms must be lower for M. A different spelling control, policy or family cannot override failure.

For each panel and policy, withhold blocks `b` and `7-b` together. Predict inverse if the median direct-minus-inverse duration across the other six blocks is positive. Otherwise choose direct. In each held block divide the sum for the predicted slower spelling by the sum for the predicted faster one. A prediction can be wrong, so a ratio below one is possible. All time ratios in the table are geometric means of the eight paired block-total ratios. The omission summaries drop a held pair from that average without refitting.

**The failed cell illustrates a limitation of prediction-based evaluation.** For `review-20-add` in repeat HTTP block 7, M's direct call took 10,404,083 ns against 269,834 ns inverse. The predictor chose direct. That duration therefore increased the denominator of the held ratio, making the score look better. The direct / inverse block ratio reached 2.2648. Omitting each opposed pair in turn gives a geometric mean range of 0.9914–1.1502. The full result retains the call. Its cause is unknown.

Other losses remain visible. On repeat HTTP, M direct p99 was 1.275 times stock. On repeat embedded, M inverse p95 was 1.166 times stock and 75 of 296 inverse calls were slower. The separate diagnostic pass counted 16,138 forward seeks on direct review tickets and 2,973 on inverse. M used 3,284 in either spelling. Identical work counts do not establish identical end-to-end costs.

## Secondary check for both spellings

For each panel and held pair, sum the two direct times and separately sum the two inverse times. Compare the **larger** sum with the cost of the N spelling selected on the other six blocks. Each row below covers 37 panels × four folds. N evaluated against its own trained choice gives context. The 10% margin is inclusive.

| Review cell | N within 10% | M within 10% | M share weighting each transition equally | M p95 ratio |
|---|---:|---:|---:|---:|
| Embedded first | 4 / 148 | 122 / 148 | 83.6% | 1.283 |
| Embedded repeat | 0 / 148 | 124 / 148 | 84.9% | 1.203 |
| HTTP first | 58 / 148 | 118 / 148 | 78.9% | 1.394 |
| HTTP repeat | 27 / 148 | 122 / 148 | 82.3% | 1.185 |

Grouped shares average within each of 29 transition numbers before weighting those equally. The worst M ratio in the four cells reached 21.70 on `review-20-add`. Fold sums can hide individual misses. For example, at 200 µs on repeat HTTP, M had 94 panel-blocks with both spellings inside the budget, 54 with only inverse, 54 with only direct and 94 with neither. These budgets are sensitivity checks. No actual user deadline is inferred.

## Assignment, validation and boundaries

The [generator](../generator/README.md) uses 30 Cargo.lock states of one project with 5,108 dependency and 5,370 ticket triples. The questions are constructed from changes. Of 145 candidate panels, 66 were empty and received no requests. Review covers 37 active panels. Monitor covers 28 and alternate covers 14. Monitor repeats 1,068 addition review slots. The families are reported separately. Forms `u/z` reverse the two ticket patterns and `v/w` supply VALUES with integer slots. The first letter of each pair is direct. The controls met the three thresholds in all eight review cells. Five secondary cells missed at least one threshold.

Public commit `21bdaff90aadda0d3c76e6be420c0e9c1ad6a151` has the measured source tree `b6f1af87e99ba0d562f162b9b90949f124a224f5`. Binary identity can vary by build. N leaves `TL_CRJ` unset. F, R, H, B, P, M and S select forward, reverse, heuristic, independent, paired, meeting and saturated-meeting.

Eight blocks each contain both APIs and every policy. Even blocks start with embedded and odd blocks with HTTP. Rotate the seed NFSRMHPB through alphabet NFRHBPMS by offsets 0, 1, 2, 3, 7, 6, 5, 4 for embedded and reverse each row for HTTP. Sort the 474 keys in each block by SHA-256 of ASCII `order-twin-184|k|key` with the integer `k = min(b, 7-b)` and actual key substituted. Reverse that query order in blocks 4–7. Use the same order for both passes in all sessions of the block.

The 128 fresh sessions each processed 948 calls. All 121,344 calls succeeded, including 7,680 empty results. There were 2,366,976 bindings, zero observed timeouts and zero omitted timings. Original verification compared ordered typed answers to a closure and Jena ARQ 5.4.0. Preparation of this packet checked every response digest in the recorded inventory against its review record and verified a representative of each of the 137 distinct byte patterns against the expected bindings. No recorded answer bodies are distributed.

The replay checks the canonical digest of all 3,318 diagnostic rows. In separate diagnostics, both APIs and passes agreed on strategy, eligibility, direction, absence of fallback and counters, covering 15,168 calls including stock. No stock counters were available. The timed workers ran without traces. With `--siblings` the replay also binds schedules and counters to the acquisition identity, expands the generator's reference digests to all 474 forms and compares the 711 shared diagnostic rows with the first study.

This was one macOS boot with 10 logical CPUs, 64 GiB memory, a 128 MiB cache setting, one Rayon thread and serial requests. Endpoint snapshots showed background CPU near one core and low free disk space (roughly 16–17 GiB). They cannot attribute individual delays. A fresh worker and store copy do not guarantee cold pages. The first pass can also reuse data between questions. The second repeats the same sequence. The observations are correlated and do not support independent-sample, concurrent-load or large-graph conclusions.

## Reading the files

All indices start at zero except the transition number. `calls.tsv.gz` preserves the original six-column projection in execution order. Its rows align with `checks.tsv.gz`, which adds session, pass, ordinal, status, result count and destruction time. Embedded measures through ID traversal before serialization and destruction. HTTP covers construction of a fresh loopback connection through the last response byte, with zero as the destruction placeholder. `sessions.tsv` adds worker peak RSS, CPU and session wall time including store copy and startup. `launcher.tsv` records outer timing and counters including validation.

The original numeric grade is in `analysis.json.gz`. Its per-form `dist.passed` field applies a historical latency screen. Only `group.passed` in the four primary cells determines the joint gate. `binding.json` pins the companion identities. Derived tables use nine significant digits, with decisions at full precision.

| Table under `tables/` | Interpretation |
|---|---|
| `gates.tsv` | Every cell and primary membership. Joint decision only for review `ti`. |
| `margins.tsv` | Direct / inverse, held, both forms versus N, direct versus N's selected spelling, same N-selected spelling versus N, and mean cost of both versus N's choice. Omission suffixes identify paired blocks. |
| `ledger.tsv.gz` | Every paired request with four original clocks. Selected 0 means direct, 1 inverse. The last seven fields give the signs of numerator minus denominator for the comparisons, splitting both-form stock comparisons in two. Positive means slower. |
| `latency.tsv` | Median across eight block totals and nearest-rank quantiles, geometric means of corresponding ratios to N, losses, counts over 1.5× and 2× and the worst median panel ratio. |
| `folds.tsv.gz`, `usability.tsv` | Fold IDs 0–3 correspond to pairs (0,7) through (3,4). Counts cover margins 0%, 5%, 10%, 25%, 50% and 100%. A dash denotes no omission. Pooled ratios divide summed costs within one cell. |
| `deadlines.tsv` | Both, inverse alone, direct alone or neither within each absolute budget. |
| `work.tsv`, `throughput.tsv` | Work by family and form from the separate diagnostics. Operational rates use the complete fixed request mix by API and setting, dividing calls by the sum of query or session wall clocks. These rates play no part in the gate. |
