# Two additional WDBench answers with a metered chain

With bound selection held on, adding `--memory-chain paid-pivots` raised verified completion
from **9 to 11 of 11** on each interface. The two extra typed answers had **21 and 276 rows**.
Both had a completed, metered chain event. With bound selection off, the same two answers
returned, raising completion from 8 to 10.

This was a single untimed diagnostic on [eleven selected queries](../../vldb/wdbench/paired_cases/reference-limits.json).
A previous embedded run had hit the query memory limit on all eleven. Each had a V3 reference
with at most 100,000 rows. Selection on these failures limits generalization. The study
provides no speed estimate or basis for changing defaults.

![Each interface matched nine answers in A, eleven in B, eight in C and ten in D. The two paid recoveries were c2rpqs/462 and paths/128. Bound selection recovered c2rpqs/176.](activation.svg)

## Four settings, 44 assignments per interface

The [guard driver](../../vldb/wdbench/paired_guards.py) held the physical chain setting fixed
in all four arms. C retains the common settings. The two varied requests were
`--crj-select bound` and `--memory-chain paid-pivots`.

| Arm | Bound selection | Metered chain | V3 matches | Empty matches | Matched rows | Memory refusals |
| --- | --- | --- | ---: | ---: | ---: | --- |
| A | Yes | No | 9/11 | 4 | 18,807 | c2rpqs/462, paths/128 |
| B | Yes | Yes | 11/11 | 4 | 19,104 | None |
| C | No | No | 8/11 | 4 | 17,673 | c2rpqs/462, paths/128, c2rpqs/176 |
| D | No | Yes | 10/11 | 4 | 17,970 | c2rpqs/176 |

Embedded Rust IDs and HTTP agreed on all 44 statuses, complete typed results and diagnostic
markers. Each interface contributed 38 matches and six memory refusals. The [paired assignments](assignments.tsv)
show each interface separately. The [eight comparisons](contrasts.tsv) retain common matches,
common failures, gains and losses. There were no losses on either addition. At each query,
the match indicator satisfied `B − A = D − C`. That equality concerns these two backgrounds only.

### What actually ran

All four arms requested `--chain paid-pivots --product anchors --sip auto --anchor frontier --crj meeting`
and `--support bits --bridge bits --closed components --path-factor both --disjoint star-loop-guards`.
Every arm used `--case-list reference-limits --trace-plan --verify-chain-budget` with the
V3 reference and `--isolated-bnodes`. Only B and D attached the chain to the existing query
budget. The 1 GiB per-query limit stayed fixed.

The [launcher](../../vldb/wdbench/worker.py) clears inherited policy settings. The
[budget constructor](../../../crates/triplelight-exec/src/limits/chain.rs) requires both
`TL_MEMORY_CHAIN=paid-pivots` and exactly one matching `chain=paid-pivots` in `TL_PHYSICAL`.
The [IDs worker](../../vldb/wdbench/src/main.rs) and [read-only HTTP server](../../../src/bin/server.rs)
give each query its own budget. The [whole-SELECT path](../../../crates/triplelight-exec/src/path/sequence/chain/mod.rs)
starts the meter after successful plan compilation. On a resource refusal it discards staged
rows before ordinary execution resumes. The [trace reader](../../vldb/wdbench/paired_trace.py)
distinguishes a metered root from a width-only `anchored-chain` plan that the bridge can emit.

Each line below describes one `paid-pivots / Complete` event. Each occurred once per interface
in B and once in D, giving eight events across 88 diagnostic calls.

| Query | Output and staged rows | Work | Seeks | Probes | Seeds | Arrivals | Transfers |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| c2rpqs/462 | 21 | 410 | 92 | 134 | 27 | 35 | 23 |
| paths/128 | 276 | 3,022 | 575 | 1,170 | 24 | 300 | 23 |

The meter permits 67,108,864 work units and 100,000 staged rows. Counting staged rows
once, the six visible charges sum to 332 and 2,368 units. The remaining 78 and 654 units
include the anchor lookup. The trace does not break them down further or identify which
internal matrix, if any, handled contacts. Work units measure logical operations.

- `c2rpqs/217` matched 183 rows in every arm. Its eight width-only markers supplied no
  metered chain event. The projection does not retain the bridge width.
- Bound selection recovered `c2rpqs/176` with 1,134 rows in A versus C and B versus D.
  Each recovered call had two greedy plan records and a fixed-endpoint meeting decline
  on 3,033,342 input rows. The four `paths/128` refusals recorded unbound declines on one row.
  None of the eight batches was eligible or recorded traversal, fallback or handoff.
- All arms matched empty answers for `multiple_bgps/171` and `multiple_bgps/139`.
  Each diagnostic session recorded an empty-star proof and an exhausted loop guard. The loop guard
  examined all 2,807,145 loaded rows with zero hits, skips or seeks and a 98,328-byte counter.
  The other two empty answers, `c2rpqs/6` and `c2rpqs/152`, had no plan marker.

## The two qualification gates

Before the diagnostic, each interface ran 30 queries without physical overrides.
The gate drew the first six cases in each of five categories. V3 covered **14 per interface**.
Admission required 13 matches outside `multiple_bgps/171`, no reference mismatch and no
disagreement between complete pairs. The rules allowed memory, row, byte and time limits.
Both interfaces passed with **13/14** referenced matches. All 13 were Jena references,
totaling 65,701 rows per interface. Gate slot 18 hit the memory limit in both gates.
Its HDT reference has zero rows. That same query matched in all eight diagnostic assignments as slot 1.
All 16 unreferenced gate cases per interface also failed to complete. The panels share just
that one query and span 40 distinct queries.

| Phase | Interface | Assigned | Matches | Memory | Row cap | Byte cap | Worker starts |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Gate | IDs | 30 | 13 | 8 | 9 | 0 | 1 |
| Gate | HTTP | 30 | 13 | 8 | 2 | 7 | 8 |
| Diagnostic | IDs | 44 | 38 | 6 | 0 | 0 | 4 |
| Diagnostic | HTTP | 44 | 38 | 6 | 0 | 0 | 4 |
| Total | Both | 148 | 102 | 28 | 11 | 7 | 17 |

Each HTTP byte refusal caused a restart. Keep the recorded stopping reason even if IDs
hit a different cap. HTTP memory refusals carried status 503. No worker was killed for
exceeding its group memory limit. An over-limit count is never a verified answer.
The 278,510 matched rows include repetitions.

## Provenance and limits

The gates ran IDs then HTTP. The diagnostic order was A IDs, D HTTP, B IDs, C HTTP,
C IDs, B HTTP, D IDs, A HTTP. Each of ten sessions started after an observation of zero
resident pages in six files. Startup and earlier queries could warm them. Linux used four
Rayon threads, statistics off, a 6 GiB cache, 1 GiB query memory, 12 GiB worker group
with swap disabled, 60 s deadline, 2 s grace, 300 s startup allowance, 100,000 rows and 32 MiB.
[Worker peaks](workers.tsv) reached 8,939,945,984 bytes for IDs and 9,036,546,048 bytes for HTTP,
both in A. They include file cache over the process lifetime and cannot measure query allocations.
Worker exit −15 records termination after completion or a byte abort.

The [derived HDT base](../../vldb/wdbench/README.md#scope-and-provenance) used `derived-55-v1`.
Startup checked 1,253,567,798 triples. A cardinality check alone cannot establish graph identity.
The combined V3 ledger covered 1,249 of 2,658 requests under `isolated-v1` blank handling.
The diagnostic used six earlier HDT references, three mapped HDT projections, one derived
empty result and one separate challenge check. All three recovered answers used mapped projections.

- The [earlier empty-proof study](../wd-guards-01/README.md) recorded eight matches with
  both proofs on W5 and eleven on experimental J71. C and B respectively match those
  outcomes. Both paid-chain traces in B reproduce the earlier J71 counters. On
  `c2rpqs/176` J71 recorded an accepted anchor product. B recorded no product event.
- The [six-switch study](../wd-switches-01/README.md) kept `c2rpqs/462` and `paths/128`
  over budget in all 15 settings. Its X-combined arm and this study's A have identical
  requested physical options, outcomes and projected traces.
- This study used worker revision `af6b086d68fb152a3ec3060cc2274d40ce92b28f`.
  The worker and [driver](../../vldb/wdbench/paired_subset.md#paid-pivots-under-a-query-budget)
  sources match revision `ffd50813f315666541e30a646c55abd5aee72620` from PR #747.
  Only within-study contrasts hold this build fixed. Earlier panels reuse these queries.

## Offline verification

Use Python 3.10+ with the standard library in this directory.

```sh
python3 -IB replay.py
python3 -IB test_replay.py
```

[Replay](replay.py) checks the pinned [projection](observations.json.gz), order, settings,
recorded grades, budgets, worker boundaries and [activation records](markers.csv).
It recomputes all six tables and the diagram and compares every byte. Use `--write`
to regenerate them. Within the repository, `python3 -IB compare.py` checks both prior archives.

The [sessions](sessions.csv) and [148 attempts](attempts.csv) are chronological. Gate labels
use the slot number except for the shared case.
Arm 0 is the gate, followed by codes 1–4 for A–D. The HTTP flag distinguishes the interfaces.
Outcome codes 0–3 mean match, memory refusal, row cap and byte cap. A missing match uses −1,
while zero is verified empty. The [reader](observations.py) defines source codes. The paired table
leaves absent counts blank. Its HTTP code column records 503 only when explicitly observed.
Physical marker codes 0–3 mean absent, empty star, exhausted loop guard and complete chain.
Batch codes 0–2 mean absent, unbound decline and fixed decline. Unused counters are padded with zeros.

A separate recount compared every complete recorded typed bag digest and row count to V3.
IDs completions also agreed with the native row count. This projection omits answer and query
fingerprints, terms, raw plans, machine identifiers and request clocks. Public replay trusts
the recorded grades. Independent grading requires the original observations and references.
