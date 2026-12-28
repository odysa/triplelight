# Dependency lineage timing replay

Two of nine predeclared review comparisons met the joint criterion. Saturated meeting beat the unset setting on supplied bindings and direct ticket queries. The same comparison failed on inverse ticket queries. Meeting was faster than saturated meeting on every review total despite the latter's smaller seek count. These measurements support keeping the settings experimental.

## Reproduce the analysis

Use Python 3.12 or later with the standard library. Run in this directory. Choose an unused output path.

```sh
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror replay.py --self-test --output regenerated
```

The script checks the packet, reconstructs the order, validates every status and count, and recomputes the archived analysis. Integers, decisions, keys and types must match exactly. Floating point comparisons allow relative error 1e-12 or absolute error 1e-14. The exported tables must match after decompression. Tests reject changed assignments, missing or duplicate observations, bad counters and altered decisions. They exercise threshold boundaries and a slowdown hidden by a faster total.

With the public dependency workload in the sibling [generator](../generator/) directory, also run `python3.12 -IBS -Werror replay.py --workload ../generator`. This pins `REGENERATED.sha256`, `arq.tsv` and `denominator.tsv` and checks each active panel's expected row count. The workload packet separately supports generating the 251 input and reference files and independently checking the reference with Apache Jena ARQ 5.4.0.

To analyze a **distinct** complete run, use `replay.py --rerun NEW_RUN --output NEW_TABLES` with the same interpreter flags. Supply `sessions.tsv` and exactly one of `calls.tsv` or `calls.tsv.gz` in the published formats and order. Optional `launcher.tsv` and `diagnostics.tsv` must use the same conventions. Without diagnostics, `work.tsv` has only a header. This mode trusts the supplied correctness statuses, applies the original panel design and skips comparison to the historical grade. Retain any failed run separately. The analyzer rejects it in full.

## Frozen decision

Each entry is candidate time divided by reference time. Columns show geometric means of eight paired block-total ratios for the **37 active review panels**. The last numeric column counts strictly slower calls among 1,184 matched comparisons across the four columns. Each column has its own decision.

| Form | Comparison | IDs first | IDs repeat | HTTP first | HTTP repeat | Slower calls | Joint |
|---|---|---:|---:|---:|---:|---:|---|
| VALUES | S/N | 0.6890 | 0.6608 | 0.8571 | 0.7810 | 36 | Pass |
| Direct ticket | S/N | 0.5482 | 0.5147 | 0.8608 | 0.7462 | 40 | Pass |
| Inverse ticket | S/N | 1.0313 | 1.0070 | 0.9700 | 0.8618 | 448 | Fail |
| VALUES | M/P | 0.9873 | 0.9940 | 0.9457 | 1.0012 | 480 | Fail |
| Direct ticket | M/P | 0.9760 | 0.9739 | 0.9176 | 1.0107 | 493 | Fail |
| Inverse ticket | M/P | 1.0230 | 0.9791 | 0.9523 | 1.0174 | 517 | Fail |
| VALUES | S/M | 1.0874 | 1.0647 | 1.0783 | 1.0274 | 908 | Fail |
| Direct ticket | S/M | 1.1270 | 1.1371 | 1.1580 | 1.0348 | 926 | Fail |
| Inverse ticket | S/M | 1.0901 | 1.1396 | 1.1267 | 1.0135 | 936 | Fail |

N leaves `TL_CRJ` unset, P selects `paired`, M selects `meeting` and S selects `saturated-meeting`. These are configuration contrasts within one study. The archive does not uniquely identify the executable build. The workload history pin `dfed40a4b6f65d7f109c44a122fcd141de81d9ec` identifies the source of the dependency states only.

For each family, form, API, pass and setting, measure the sum and nearest-rank p50, p95 and p99 within each block. Rank is the ceiling of the percentage times the panel count, starting at one. The absolute table reports the median of each measure over blocks. A contrast takes the geometric mean of eight ratios of corresponding measures. For each panel separately take the median of its eight paired call ratios. Each review cell requires a total ratio below 1, both tail ratios at most 1.05, and a maximum panel median at most 1.50. All four cells have to pass with complete and correct results. No decisions use other comparisons or families.

* On inverse tickets, S/N embedded repeat p95 and p99 were 1.204 and 1.389. The median ratio for `i-review-06-add` was 1.527. Omitting one mirrored block pair at a time shifted the total from 0.979 to 1.049. First-pass HTTP improved in total but its p99 ratio reached 1.335.
* On direct tickets, S/N embedded first remained between 0.542 and 0.555 under those omissions. S/M lost 252 of 296 matched calls in that cell. Diagnostic seeks fell from 3,284 to 1,846 across the review panels, while rounds rose from 1,642 to 2,421 and maximum reported working bytes rose from 26,744 to 63,184. These observations cannot attribute the slowdown to a single cause.
* S/M lost every total on both secondary families as well. Across all 432 ordered contrasts the largest panel median was 3.588 for N/M on `v-alternate-24-drop` during embedded repeat. At 14 panels, alternate p95 and p99 both select the maximum.

## Workload and controls

One project supplies 30 chronological Cargo.lock states and 29 changes. The graph contains 5,108 direct dependency and 5,370 ticket triples. The constructed questions model change review, ongoing monitoring and reachability under a neighboring state. A dependency path alone does not establish actual build impact.

| Family | Candidate panels | Empty | Active | Slots per form | Positive | Indirect positive |
|---|---:|---:|---:|---:|---:|---:|
| Review | 58 | 21 | 37 | 1,388 | 739 | 494 |
| Monitor | 29 | 1 | 28 | 1,271 | 782 | 594 |
| Alternate | 58 | 44 | 14 | 26 | 20 | 20 |

Monitor reuses 1,068 review addition slots. States, requests and repeated measurements are correlated. Empty panels have no assignment or time. Nonempty panels returning zero rows remain in every pass. `v` binds supplied slots with VALUES. `t` and `i` differ only in path spelling and have identical ordered typed answers. Comparisons with `v` require mapping each ticket to its integer slot.

Eight blocks each contain both APIs with four setting sessions per API. Even blocks start with embedded IDs. Odd blocks start with HTTP. The first four embedded orders are NPSM, PMNS, MSPN and SNMP. The second half mirrors and reverses them. HTTP reverses each embedded setting order. Within block `b`, sort the 237 public query keys by the SHA-256 bytes of ASCII `order-183|k|query`, replacing `k` with `min(b, 7-b)` and `query` with the key. Reverse in blocks 4–7. All eight sessions use this order twice.

Each session starts a fresh worker on a store copy with a 128 MiB cache setting, one Rayon thread and serial requests. Pass zero is the first traversal and pass one repeats it. No operating-system cache eviction was enforced. Even the first traversal may reuse data across questions. The measurements cover a single macOS boot and offer no cold-cache, concurrent-load or billion-scale estimates.

* Embedded `ids` measures execution through full ID row traversal, excluding JSON emission and destruction. `drop_ns` records destruction separately.
* HTTP measures a fresh loopback connection and POST through the last response byte, including connection setup. Payload preparation and client-side answer checks are outside this clock. HTTP `drop_ns` is a zero placeholder. The client used a 15-second socket timeout. Embedded sessions used a 150-second subprocess timeout.
* Session wall time covers store copy, startup, both passes, result capture and teardown. Child resource usage records peak RSS in bytes and CPU seconds. The outer launcher also covers orchestration and validation and reports elapsed and CPU seconds to hundredths. Query and session throughputs are assigned calls divided by the respective summed clocks. Whole-session rates mix the fixed workload only for operational reporting.

## Evidence and limits

All 64 sessions completed. All 30,336 calls matched, including 1,920 empty results. There were 591,744 ordered bindings, zero observed timeouts and zero dropped calls. The original grade separately checked each ordered typed response against the independent closure and ARQ reference, including slot multiplicity. HTTP success required status 200. The public replay verifies the retained statuses, counts and clocks. It cannot recheck unpublished response bodies or prove which binary ran.

A separate diagnostic run covered 3,792 calls. For P, M and S, four observations per key agreed across both APIs and passes on eligibility, strategy, absence of fallback and the retained counters. Each key is reported once. N had no counters. Timed sessions ran without tracing. The diagnostic observations cannot establish per-call dispatch or precise allocation measurements for those sessions. Functional checks, diagnostics and preparation contribute no timing samples.

| File | Contents |
|---|---|
| `panels.tsv` | All candidates. State is zero-based, transition starts at one. Distinct counts refer to requested pairs within one panel. |
| `sessions.tsv`, `launcher.tsv` | Session schedule, exit status and resource clocks, with a separate outer resource record. |
| `calls.tsv.gz` | Every status, result count and original nanosecond clock in execution order. Session, pass and ordinal start at zero. |
| `diagnostics.tsv`, `tables/work.tsv` | Per-key demand and work counters, sums over distinct panel keys and maximum working memory estimates. Rows here count input slots. |
| `analysis.json.gz` | Original numeric grade, including all block-level ratios. The legacy field `speed` stores time ratios. |
| `tables/primary.tsv`, `tables/contrasts.tsv` | 36 decision cells and all 432 ordered contrasts. Omission ranges recompute total ratios after dropping one block, one opposed pair `(b, 7-b)` or all actions of one represented transition. These descriptive checks are separate from the gate. They provide no confidence intervals. |
| `tables/latency.tsv`, `tables/throughput.tsv` | Absolute nanosecond metrics and separate API-by-setting rates with child peak RSS. |
| `tables/panel_ratios.tsv.gz`, `tables/losses.tsv.gz` | All eight ratios for each ordered panel comparison and both clocks for every strict loss. Across 45,504 unordered matched pairs, 45,467 differ and 37 tie. |

Tables round derived floating point values to nine significant digits. Decisions use full precision. No trimming, substitutions or timing-based exclusions were applied.
