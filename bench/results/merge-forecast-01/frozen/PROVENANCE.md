# Scope and provenance

This forecast was prepared for the specified 454 protocol before inspecting any 454 observations. It preserves the earlier 441 time analysis and does not revise its hypotheses. The model code shares the decimal-rank arithmetic from the exploratory analysis. The memo, endpoint, cursor, positioned-batch and history calculations are derived from the candidate code. No measured miss distribution, fitted coefficient or engine execution enters the forecast.

| Prior input | Pin |
|---|---|
| Candidate source tree | `c18545bd32a30713290de4ab548d7df7ead49fb6` |
| 454 design kit manifest | `0a5720d8c44753f91b5b6a1c92e095958b735f847ba973d0792000a16a3bdb7f` |
| 441 design kit manifest | `90cc57d0692d0c8e0e52656c99da7a0cd9189d382173e4cdce13876c686721cf` |
| 441 audited report | `5a3c3e2317ba5a4b929a8726dbf881aa870090b2e1ac47da5bf40cde6af7c7f3` |
| 441 audited call table | `70d7593af213eb5dbfbd57bceb6a35f40978161117795947907286dceb04feea` |
| 441 post-hoc analysis manifest | `c713e295b33559934d4f6243a1c9c1c70855efce61782c30ca2f195b64bd523b` |
| Registered placement | `e7d2a40849e63cd248c7aa39ed0b85bd21fc086270ceb69db2b23677c506b6ca` |

[Source pins](source.sha256) are relative to the candidate repository root. [Protocol pins](protocol.sha256) are relative to the 454 design kit. The files are optional for offline arithmetic. Digests commit to bytes. Establishing when a seal was recorded relative to an acquisition requires the external experiment log.

The previous 441 experiment held request policy fixed within each process. Its 1,008 successful calls include 864 timed and 144 untimed calls. The 72 O/F diagnostic calls consist of 12 of each policy and query. On F, 4 always accepted all six merge morsels, 7 declined all six and 3 bypassed merge. All 30 matched timed 4 → 7 comparisons across three interfaces were slower on 7 under F, with geometric mean F/O 1.31162. After 3, 7 was slower in 15/30 with ratio 0.99972. After 4, 3 was slower in 2/30 with ratio 0.96494. These dependent, post-hoc windows motivated this study. No cache counts were measured in that panel. Its earlier model used sorted unique blocks and repeated permutations. The new fixed sequences start in new workers and use a different event model. In particular the old second-pass 4 → 7 involved a new 4 in between, unlike the immediate 7 → 7 repeat here.

## Review map

| Source | Relevant behavior |
|---|---|
| `bench/vldb/workload.py` lines 6–70 | Synthetic entities, predicates and deterministic assignments |
| Executor `lib.rs` lines 900–950, 1230–1237 and `bgp/nested/mod.rs` lines 341–364 | Nested projection, binding, greedy estimates |
| Executor `bgp/mod.rs` lines 100–113, 355–454, 632–659, 738–853, 1811–1827 | Route thresholds, positioned merge, probe ordering, permutation choice |
| Executor `bgp/scan/merge_sip.rs` lines 197–214 and `bgp/expansion.rs` lines 32–91 | Refusal fallback and run grouping |
| Storage `disk_snapshot/mod.rs` lines 315–370, 829–843, 868–873, 898–933 | Shares, ranges, caller counts and batch sizes |
| Storage `disk_index/mod.rs` lines 128–143, 462–470, 683–710, 769–876, 934–1021, 1052–1086 | Trace slot 2, shard budget, memo, CLOCK, bounds and cached scan |
| Storage `disk_index/packed.rs` lines 271–279, 587–614 and `disk_index/tail.rs` lines 136–167 | Unpacked cursor and prefix termination |
| Storage `disk_index/reader/subjects.rs` lines 14–110, `disk_index/reader.rs` lines 36–68 | Candidate mask and one traced block read assuming a complete read |
| 454 `native/src/main.rs` lines 61–115, 140–193, `protocol.py` lines 148–188 and `capacity.py` lines 12–55 | Process, cache counter boundaries, assignments, additive contrasts |

## Quality checks

The tests compare CLOCK with a separate circular-slot algorithm for every length-six word over three same-shard keys, check a second shard, lexical ranks through the entire producer domain, crossing a batch or probe fence, memo replacement and both scorer schemas. Synthetic counter mutations must be reported or rejected. An initial two-frame test expected a recently hit block to survive despite all bits being set. It failed before sealing. A full revolution clears both bits and then evicts the original head. Both that case and a three-frame true second chance are retained. Correcting the test left the model unchanged.
