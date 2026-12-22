# Spill policy selection and evidence map

**Keep the released default for general workloads.** These experiments
target blocking compatible-mapping joins. The [WDBench activation
study](runtime-real.md) excludes this operator on all 2,658 originals.
A separate diagnostic returned 96 verified original and 352 verified
projected answers, plus 96 projected memory refusals. Every failure
preceded a scratch write. No candidate added a completion. The synthetic
panels below isolate implementation effects. Every new switch is per
query and opt-in. There is no change to the persistent database format.
The [integration guide](runtime-integration.md) separates input residency,
spilling and whole-query component checks.

For the next controlled comparison, use streaming with both reusable
scratch rows, inline-aware runs and a gated retained index. Use staged
growth when the peak itself matters, or residual file summaries when
recovering a tight-memory completion matters more. Keep a pure
count-only arm to isolate the extra work of retaining lengths.

| Observed pressure | Candidate to test | Evidence and reason to retain the control |
|---|---|---|
| One partition dominates either input | [Smaller-side streaming](runtime-stream.md) | Four skewed typed calls recovered. The first tagged prototype lost a dense 128 KiB call. The direct-order rule recovered that call. Dense 64 KiB still failed. |
| Temporary write volume | [Inline-aware runs](runtime-packed.md) | One-byte inline sort payload fell from 49,272 to 12,318 bytes. Seven-byte literals stayed at 49,272. Codec CPU cost remains open. |
| Repeated candidate conflicts | [Reader and merge scratch](runtime-scratch.md) | Conflicts can reuse a single private row. The whole-process allocation forecast disagreed in 34 of 144 differences. No time estimate follows from allocator calls alone. |
| Large decoded build under a tight limit | [Exact retention gate](runtime-retained.md) | 42 of 72 completed with the packed gate compared with 22 of 72 without retention. Wide files fell back to decoded storage. |
| Many output slots survive into another partition | [Prefix guard](runtime-growth.md) and [staged growth](runtime-staged.md) | The guard preserved a lost completion. Staging completed 17 of 20 planted suffixes with retention. The decoded guard gained one and lost another relative to unprotected staging. |
| A later growth may no longer fit | [Certified growth](runtime-certified.md) | 19 of those 20 completed. The peak reservation rose in 16 of 17 common successes, by up to 2,376 bytes. |
| Future table sizes vary at the same counts | [One-word residual](runtime-lengths.md) | One additional completion on the 20 separate boundaries. Individual lengths still cannot predict the last record's compatibility. |
| More than 2,147,483,647 records in a single file | [Dense one-word rank](runtime-lengths.md) | Exact lengths through 3,120,183,087 records under the specified count contract. Only arithmetic boundaries were tested at this scale. Decoding includes integer square roots. |
| Spare slots at the last build | [Transactional contraction](runtime-contraction.md) | One more boundary success. The optimized rule preserves the primary completions, with one 61-byte peak increase. Trimming every output to the row count loses two primary and eight boundary completions. |
| Two allocations before the final index could fit | [Bidirectional replacement](runtime-repacking.md) | The credited two-step policy completes four of five planted 399-row cases versus two under contraction. It installs 260,208 replacement header bytes versus 24,768 with no additional primary completion. |
| The output is likely to fit the paid slots | [Tentative final pass](runtime-tentative.md) | Drops all 260,208 primary replacement header bytes. In the 99 planted cases it rereads 332,504 bytes of records and fetches 389,264 additional bytes at weight zero. |
| Expensive prefix replay after a trial overflow | [Probe checkpoint](runtime-checkpoint.md) | Seek past leading misses, then compare retention at fixed replacement price. Every rewind still rebuilds the table and can pay a higher reservation peak. |
| A strict extra header budget | [Paid prefix](runtime-reprice.md) | The highest allowance buys 7,888 fewer encoded replay bytes with 80,400 more replacement header bytes. Retain the fixed-price control. |
| Costly stretches of incompatible probe rows | [Observed checkpoint](runtime-observed.md) | Unit value saves 13,748 replay bytes for 2,688 extra header bytes on three planted internal gaps only. No gain across the original 19 cases. |

## Independent arms

Use a spilling `MemoryBudget`, leaving all flags absent for the
baseline. With a production-sized byte limit, check the recorded
spill count before interpreting the arm. Forced spills via
`with_spill_rows` are only a diagnostic. Each step below keeps
the earlier controls unless explicitly replaced.

| Arm | Rust budget option |
|---|---|
| Streaming | `with_streaming_join_spill()` |
| Scratch factorial | Replace streaming with `with_streaming_join_scratch(reader, merge)` for each Boolean pair |
| Codec | No codec, `with_packed_spills()` or `with_inline_packed_spills()` |
| Retention | Add `with_packed_join_index()`, with the raw codec retained as a fallback control |
| Staged | Add `with_staged_spill_growth()` |
| Terminal | Replace staged with `with_certified_spill_growth(false)` |
| Count certificate | Replace staged with `with_certified_spill_growth(true)` |
| Residual summary | Replace staged with `with_spill_length_growth(false)` |
| Dense summary | Replace staged with `with_spill_length_growth(true)` |
| Contraction | Replace staged with `with_contracting_spill_growth()` |
| Bidirectional | Replace staged with `with_repacking_spill_growth(two_moves, credit)` for each Boolean pair |
| Tentative | Replace staged with `with_tentative_spill_growth(weight)` for weights 0, 1 and 4 |
| Probe checkpoint | Replace staged with `with_checkpoint_spill_growth(weight, retain)` for weight 0 and both values of `retain` |
| Paid prefix | Replace staged with `with_priced_checkpoint_spill_growth(weight, extra_bytes)` for weight 0 and allowances 0, 48 and 65,535 |
| Observed checkpoint | Replace staged with `with_observed_checkpoint_spill_growth(weight, extra_bytes, value)` for weight 0, allowance 65,535 and values 1, 8, 32 and 128 |

The codec also applies to other temporary sorts and grouping runs.
The length-summary mode specializes only the streaming join writer.
Use `with_accounting()` in separate diagnostics and preserve every
refusal, aborted file, cleanup result and ordered answer. The
[accounting definition](runtime-staged.md#what-these-bytes-bound)
explains why a smaller reservation can coexist with higher physical
allocation costs. Absolute compressed size, throughput and cold-cache
performance need controlled measurements on full datasets.

Each linked note pins its measured implementation, preconditions,
failure cases, verification commands and evidence. The panels have
different populations. Combining their completion percentages would
give a misleading aggregate.
