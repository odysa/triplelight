# Which representation actually ran?

The selector can ask for a packed intersection and still get a refusal from storage. It can also spend work pricing alternatives after the operator has already been fixed. The [candidate change](REPLAY.md#source-and-optional-isolated-harness) makes the selection, reader outcome and completed count fallback visible in EXPLAIN. It skips per-input profile requests when the operator cannot use them and no detailed log was requested.

**All 142 retained native answer bodies agreed with strict Apache Jena ARQ 5.4.0 and two arithmetic checks.** These are small, controlled correctness results on synthetic RDF. The experiment did not measure latency, throughput, memory or physical reads.

| Evidence | Original | Two membership changes |
|---|---:|---:|
| Triples | 11,748 | 11,748 |
| Configurations | 43 | 8 |
| Distinct registered SELECT texts, excluding inventory | 17 | 8 |
| Distinct predicate sets | 13 | 6 |
| Distinct subject bags | 10 | 6 |
| Native CLI calls, both builds | 207 | 43 |
| Native answer bodies, both builds | 118 | 24 |
| Strict Jena SELECTs including inventory and extra projections | 35 | 15 |
| Answer discrepancies | 0 | 0 |

The baseline is revision `b034a321791328c1872c5d1307038f3c7e1ab5b2` (#752). The other build applies the five-file overlay to this revision. Both used a debug CLI with overflow checks. Each graph has one four-order disk image built by the baseline. Both builds verified it and returned identical full ordered inventories from disk and memory. The original answer denominator is 86 traced SELECTs, 28 plain controls and four inventories. The add-on contains 16 traced SELECTs, four plain controls and four inventories. Other calls built and verified the image or requested EXPLAIN. Repeated controls do not constitute independent workloads. Twenty-four original configurations reuse a single COUNT text.

## A count can conceal a different set of subjects

Replacing subject 160 with 159 on predicate 10 and subject 159 with 193 on predicate 14 retained all 17 predicate cardinalities and the complete subject universe. The two changes separated boundary cases that initially returned the same answer.

| Control | Original | Changed | What the result checks |
|---|---:|---:|---|
| small31 / small32 | 16 / 16 | 16 / 17 | Only the larger range includes 159 |
| small / short64 | 64 / 64 | 63 / 64 | Only the three-arm query loses 159 |
| stride2 / ids | 480 | 480 | Both native builds report 159 in place of 160 in the projected bag |
| general65 / general65-ids | 65 | 65 | Both native builds return the new projected bag containing 193 in place of 159 |

The original 65-subject projection was an extra Jena control. Native projection of that case was added on the changed graph. [Membership changes](contrasts.tsv) include the source query labels. Labels beginning with q identify registered SELECTs or the inventory. Labels beginning with x switch COUNT and subject projection in Jena. Extra projections check the arithmetic behind a COUNT. They cannot reveal which subjects a native COUNT kernel visited.

## Admission versus selection

| Candidate EXPLAIN observation | Original | Changed |
|---|---:|---:|
| Storage accepted | 18 | 2 |
| Storage declined | 13 | 2 |
| Cursor selected and reader skipped | 10 | 3 |
| No selection event | 2 | 1 |
| Confirmed ordinary count fallback, overlapping the rows above | 21 | 4 |

The 65-member forced packed request was declined on both graphs. On the changed graph the COUNT completed through ordinary scan-and-seek, while EXPLAIN for the subject projection reported a handoff. The stride2 and ids packed requests were accepted on both graphs. A successful empty intersection also counts as accepted. The missing predicate and short two-list cases have no selection event. [All configurations](cases.tsv) include controls for missing profiles and unrecognized selector names.

The verifier checks the V5 POS directory, checksums and incidence signatures, reconstructs prices and expected trace fields, and validates 144 retained `repr-1` records. Each of 36 logged configurations had identical bytes across both builds, queries and EXPLAIN. An analytic price is a planner input. A reader acceptance alone cannot establish the exact instruction sequence or a performance benefit.

## When profile lookups can be skipped

For a configured intersection of k inputs, the old admission function requested k prefix profiles. The candidate requests k when the full log is enabled or automatic choice can price two through eight arms. Otherwise it requests zero. Inherited selection requests zero on both revisions. [Per-call accounting](logical.tsv) applies those source rules to the registered single-star shapes. The following counts are **logical calls reconstructed from source and controls**. They do not measure CPU instructions, physical accesses or elapsed time.

| Configuration group | Cases | Baseline calls | Candidate calls |
|---|---:|---:|---:|
| Original traced queries | 43 | 121 | 106 |
| Original plain controls | 14 | 30 | 18 |
| Changed traced queries | 8 | 19 | 19 |
| Changed plain controls | 2 | 5 | 3 |

The EXPLAIN counts duplicate the traced counts. Three original traced cases account for all 15 avoided requests, two forced three-arm choices and one automatic nine-arm choice. Supplying the detailed logger preserves the original profile work. In particular, the eight traced add-on cases show no logical reduction. The default inherited path and ordinary priceable automatic choices have no such savings.

A separate [source harness](profiles/harness.txt) observed actual callback counts with a deterministic substitute reader in 160 paired tests. Per ten-case panel, forced cursor and forced packed each went from 83 requests to zero without logging. Automatic selection went from 83 to 17. The savings came from one single-arm and one 65-arm stress case. Retained count entries went from 81 to zero and 81 to 15 respectively. Each recognized logged policy stayed at 83 requests and 81 retained counts. Thirty log records matched byte-for-byte. This check used extracted source and a substitute storage contract. Its distribution carries no estimate of production incidence.

## Limits and replay

[Replay instructions](REPLAY.md) cover offline checks, source staging, strict Jena and fresh native runs. [Machine-readable totals](summary.json) include reader states and per-build row totals. The companion checker rejects both stale equal-count memberships, stale result counts, malformed typing, missing or repeated rows and inventory reordering. This evidence concerns a narrow CLI fixture. HTTP, embedded APIs, concurrency, cold caches, billion-scale datasets and comparative speed require separate experiments.
