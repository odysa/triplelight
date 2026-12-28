# WDBench coverage with the guarded bundle and path reducers

On each interface, the combined policy (G) matched **1,247 of 2,658** requests against frozen V3 references. Stock (N) matched **1,236**. Pairing N and G within that interface gave **11 gains and zero losses**. Another 16 complete answers per sweep lacked a primary reference. They count only toward completion.

The [earlier guard study](../wdbench-guard-coverage-01/README.md) reported the same gain and loss counts on a different revision. This follow-up measures G against stock on a single build per interface. It provides no same-build guard-only arm, component speedup, or estimate on unseen workloads. Development used earlier failures from this corpus. Full sweeps had no plan trace. Separate traced diagnostics observed declines and no reducer admissions under G, so the evidence does not establish that reducers produced the coverage gains.

## Full sweeps

Each row covers one pass over all 2,658 requests. The IDs interface uses embedded Rust. The HTTP interface uses a loopback server.

| API | Policy | V3 match | Unverified | Memory limit | Output limit | Timeout | Unsupported blank nodes | Other errors | OOM | Mismatch |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| IDs | N | 1,236 | 16 | 752 | 645 | 6 | 3 | 0 | 0 | 0 |
| IDs | G | 1,247 | 16 | 739 | 649 | 4 | 3 | 0 | 0 | 0 |
| HTTP | N | 1,236 | 16 | 753 | 646 | 4 | 3 | 0 | 0 | 0 |
| HTTP | G | 1,247 | 16 | 740 | 649 | 3 | 3 | 0 | 0 | 0 |

The output limit combines the 100,000-row cap and the 32 MiB byte cap. A memory-limit refusal is a query outcome. No worker cgroup reported an out-of-memory event or kill. Both full ID workers reached the cgroup limit, including charged file pages.

A match requires the complete typed binding multiset, with duplicate counts preserved, to agree with the frozen answer count and digest. The isolated blank-node rule canonicalizes each label by its incident rows. A binding with multiple distinct blank labels falls outside that rule. V3 covers 1,249 requests, of which 1,247 fit the row cap. V3 combines Jena-tagged and other sources. The figures are mixed-source checks. This study performed no fresh Jena grading. Zero observed mismatches applies only where comparable evidence exists.

Stock completed 1,252 requests on each interface and left 1,406 incomplete. G completed 1,263 and left 1,395 incomplete. Within either interface, 1,236 matched under both policies, 11 matched only under G, and 1,411 matched under neither. The last group can include complete unverified responses. A request can switch failure category without completing.

Compared with the guard in the earlier study, G recorded one more timeout on IDs and one fewer on HTTP. Memory-limit counts moved in the opposite directions. Equal verification counts can conceal different failure counts. Both the revision and the treatment changed.

## Conditions and scope

The follow-up used #766 (`9591f5626`). The earlier guard study used #762 (`19b3b16bf`). Both ran on the same Linux x86-64 boot and six-file store with 1,253,567,798 triples. One client used four Rayon threads with affinity to eight CPUs. Each session observed zero resident store pages before startup. Later calls could reuse cached data. Budgets were 6 GiB cache, 1 GiB per query, 12 GiB per worker cgroup and 13 GiB for the enclosing service, with swap disabled. Startup had 300 seconds, and each request had 60 seconds plus two seconds of grace.

N omitted all bundle settings. G requested the ten settings in [the earlier profile](../wdbench-guard-coverage-01/facts.json) under `profile.V` and added `TL_PATH_REDUCE=all`. Only the diagnostic enabled plan tracing on both policies and a temporary dispatch log under G. Each phase used fixed order N IDs, G IDs, G HTTP, N HTTP. No timing comparison is intended.

The gate, diagnostic and full phases accounted for 120, 328 and 10,632 assignments, respectively. All 11,080 were recorded. The first two phases reuse requests from the full panel. Only the full sweeps enter the coverage comparison. For those two phases we publish only assignment counts and an aggregate observation about reducer activity. Detailed dispositions, plans and transitions remain with the holder.

## What can be inferred

[Outcomes](outcomes.tsv) gives separate policy totals. [Pairs](paired.tsv) retains only the four verification combinations within each interface. No row identifies a request, a source-specific subgroup, or a transition between studies. A verified gain is an N miss paired with a G match. Equal totals across two runs cannot identify common gains.

Both sets of eleven gains are subsets of the 1,247 row-eligible positions. For two sets of sizes a and b in a universe of m, their intersection can range from max(0, a + b − m) to min(a, b) given only these sizes. Here the range is **0 through 11** when comparing the two interfaces or comparing to the earlier gain count on one interface. The tests construct anonymous allocations preserving every released full-sweep marginal and paired count at every overlap. They describe possible allocations of counts, without asserting that the engine produced those alternatives.

Exact totals still disclose information. For example, G matches the entire row-eligible reference set. A reader with external knowledge of eligibility can infer that G matched any such request. The export pools output limits, omits detailed transition cells and carries no request keys or answer fingerprints. Counts can still differ by one across tables. It gives no anonymity guarantee.

## Replay

Use Python 3.12 and its standard library. Compare the manifest digest with an independently retained copy before checking files.

```sh
shasum -a 256 SHA256SUMS
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror replay.py
python3.12 -IBS -Werror replay.py --emit | cmp - summary.json
python3.12 -IBS -Werror test_replay.py -v
```

Run `python3.12 -IBS -Werror replay.py --guard ../wdbench-guard-coverage-01` to check the earlier public summary against its pinned digest and compare coverage totals and compute those failure differences. The reader performs no join by request. Public replay checks the consistency of the supplied counts and recreates [the summary](summary.json). Authentication of individual assignments, physical plans, identities and answers requires the restricted records.
