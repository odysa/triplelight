# Which path failures can a change in evaluation order reach?

The [frozen spill study](runtime-real-plan.md) found 750 shared
memory-limit results in the 2,658 original requests. For 670, Jena
reported an answer exceeding its row or byte limit. The remaining
80 had Jena or client timeouts. The [audit](../bench/vldb/spill/path_pressure.py)
takes the 74 of those 80 in `paths` and `c2rpqs`. It uses only
published receipts. It does not open a query file, graph or engine.

```text
Earlier inputs
    full HTTP outcomes     full ID outcomes     mapped Jena outcomes
              ↘                 ↓                 ↙
                    74 shared path refusals
New reconciliation
    74 keys → static sites | observer events | five complete sweeps
            → same-store lower bounds | independent graph references
            → successful typed follow-ups, retaining original failures
            → unresolved cases grouped by dependency structure
```

## Coverage and activation

The cohort contains 35 paths and 39 two-way conjunctive regular
path queries. Every one had a memory limit on both interfaces in
the [earlier sweep](../bench/results/vldb-wave75/), with a 1,024 MiB
query budget, a 100,000-row cap, a 32 MiB response cap and a 60 s
timeout. The mapped Jena run recorded 50 client deadlines and 24
timeouts. The original graph recorded 52 and 22, respectively.
Two switched timeout categories. All 74 again reached a memory
limit on baseline IDs, baseline HTTP, meeting IDs, meeting HTTP
and the ID observer in the [CRJ corpus](../bench/results/crj-corpus/).
These are 370 additional attempts under the same limits. The
individual receipts remain separate even when their outcomes agree.

The [parser census](../bench/results/runtime-accounting/stream/real-plan.json)
excludes the blocking projection join in all 2,658 original requests.
The projected-identity schedule therefore reaches **zero of these
74**. A streaming implementation of that same unary projection
would have the same limitation.

The path-site comparison uses [left-to-right static classification](../bench/vldb/crj/classification/classify.rs)
and the [actual observer](../bench/results/crj-corpus/full-crjobserve-ids-observe.json.gz).
A static candidate has a single-predicate zero- or one-or-more
site with both endpoints bound by earlier patterns. A syntactic
candidate may fail before reaching that site or encounter another
site first. The observer reports one batch for 38 requests, all
ineligible, and no batch for 36. An absent trace cannot identify
which operator caused a failure.

| Static sites per request | Requests | No batch | Unbound | Fixed | Same endpoint | Unsupported | Eligible batch |
|---|---:|---:|---:|---:|---:|---:|---:|
| Both bound, simple path | 6 | 4 | 1 | 1 | 0 | 0 | 0 |
| Both bound, other path only | 2 | 2 | 0 | 0 | 0 | 0 | 0 |
| No both-bound site | 66 | 30 | 21 | 2 | 2 | 11 | 0 |
| **Total** | **74** | **36** | **22** | **3** | **2** | **11** | **0** |

## Independent evidence and recoveries

The [same-store proof ledger](../bench/results/crj-corpus/memory/summary.json)
certifies 33 of these answers above the row cap. The ledger contains
24 mandatory or edge lower bounds, four star witnesses and five
identity witnesses in this subset. The independent HDT references
verify three over-cap counts, two overlapping the 33. Give the
independent count priority when both exist. The [additional HDT
reference](../bench/results/wdbench-hdt-tail/verified.json) resolves
one previously unclassified request. Every column below is disjoint.

| Family | Independent over cap | Index proof only over cap | Typed within rows | Blank-node issue | Unresolved |
|---|---:|---:|---:|---:|---:|
| Paths | 3 | 25 | 1 | 1 | 5 |
| C2RPQs | 0 | 6 | 5 | 0 | 28 |
| **Total** | **3** | **31** | **6** | **1** | **33** |

**34 of 74 cannot fit the original row limit.** The other 40 do
not constitute a forecast of recovery. The blank-node case has a
known count but lacks an accepted cross-engine typed comparison.
A row count within the cap does not by itself establish byte size,
elapsed time or success under a query memory limit.

Three groups of follow-up receipts concern the six independently
typed cases. The audit checks the typed count and digest of every
successful attempt against the separate HDT answer.

* Under the original limits the [integrated extension](../bench/results/crj-corpus/extensions/)
  returned verified answers for four of five cases on both HTTP
  and IDs. Per interface this is 16 successes and four memory limits
  in 20 integrated calls. The main, disabled and automatic arms
  each had 20 memory limits.
* In the [unary factor experiment](../bench/results/vldb-bound-selection/unary.jsonl)
  on one additional case the ordinary arm had two memory limits,
  point evaluation had a verified success and a timeout, and both
  passes of the combined arm matched the reference. That was a local
  ID experiment under the standard response caps and 1,024 MiB.
* The remaining case completed only in the cited [wider bridge
  trials](../bench/results/crj-corpus/v3/) with 180 s, one million
  rows and 512 MiB of response space. Per interface three bridge
  arms had four successes each. The main, disabled and integrated
  arms each had four memory limits. No standard-limit credit follows.

All successes are specific to those runs and configurations.
They do not retroactively change any of the five full sweeps.

## Next experiment

Of 33 unresolved requests, 28 are C2RPQs and five paths. There
are **20 disconnected mandatory patterns** among them, all C2RPQs
and all without a recorded observer batch. Among those 20, 17
include a simple star with a fixed endpoint and 13 have only
one path site, that fixed star. The syntax evidence here does not
identify the variables shared by individual atoms.

Seven of the 20 have a witness factor above the row cap and a
zero factor in the recorded lower-bound product. A zero lower
bound does not establish emptiness. A proof that a whole mandatory
component is empty would establish an empty result before the
engine builds a product. A separate syntax pass must first identify
the actual graph components and distinguish cases already covered
by earlier selectors. This audit gives no new numeric answers.

## Reproduction

The [receipt](../bench/results/runtime-accounting/stream/path-pressure.json)
pins every input digest and commits to all ordered per-request
classifications. Its public tables contain aggregate counts only.
The memory verifier replays the parent ledger before this subset
reconciliation.

```sh
set -eo pipefail
python3 -B bench/vldb/crj/corpus_memory.py bench/results/crj-corpus \
    --verify bench/results/crj-corpus/memory/summary.json
python3 -B -m bench.vldb.spill.path_pressure |
    cmp - bench/results/runtime-accounting/stream/path-pressure.json
python3 -B -m unittest bench.vldb.spill.test_path_pressure
```
