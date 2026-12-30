# A 127-row page from a large join

How much of a join must a reader visit when the caller wants only a small
slice? This Linux study fixes the four-order V5 store at **1,253,567,798
triples** and the engine query budget at **1 GiB**. The workload contains
13 bounded pages derived from two WDBench patterns. It tests join expansion
on a fixed store. It provides no timing for either original full query, no
coverage estimate for the WDBench corpus and no cross-system ranking.

**Admission is the first result.** Both stock and flag-off workers returned
a memory refusal in every diagnostic, including the first-page requests.
Their timings were blocked. All five enabled strategies passed all 195
diagnostics and returned the expected results on all 1,560 issued timed
calls. No speed ratio is available against stock or flag-off.

**The largest gain among successful strategies came from reusing exact
degrees.** Across these 13 pages the profile strategy spent 5.7–5.9% of
adaptive's summed API time. The additional suffix strategy helped most on
the last pages. Across the nine other pages, its summed time increased by
5.0% for IDs and 2.0% for HTTP, and fell by 0.9% for owned values. This
evidence supports selective use and leaves broader deployment open.

## What changed

```mermaid
flowchart TD
    Q["Same two-edge join, LIMIT and OFFSET on V5"] --> U["Before • stock or candidate with flag unset"]
    U --> R["Ordinary execution • memory refusal in 78 diagnostics"]
    Q --> F["After • opt-in factorized page reader"]
    F --> O["Outer runs in predicate order"]
    O --> C["Exact inner degree by center"]
    O --> P["Optional bounded degree table"]
    P --> C
    P --> T["Complete support certifies total join size"]
    T --> E["Past end • empty page"]
    T --> S["Near end • try forward seeks and weigh a suffix"]
    S -->|enough weight| L["Resume at local offset"]
    S -->|fall back| C
    C --> D["Skip or clip rectangles by exact weight"]
    L --> D
    D --> V["Read requested intervals by rank or scan"]
    V --> A["Return at most 127 ordered bindings"]
```

For a run of `h` outer rows sharing one center and an inner degree of `d`,
the join contributes `h × d` rows. The reader can skip a whole rectangle
using its weight. Inside a rectangle, the inner ranks repeat every `d`
rows. A clipped page needs at most two contiguous inner intervals per
rectangle. Multiplicities remain intact.

## Workload and failure accounting

| WDBench source | Predicates meeting at the object | Logical join rows | Pages |
|---|---|---:|---:|
| `multiple_bgps/155` | P106 and P106 | 3,798,059,560,441 | 6 |
| `multiple_bgps/158` | P106 and P279 | 368,869,491 | 7 |

Each page adds `LIMIT 127 OFFSET k`. For each pattern the offsets include
zero, half the total rounded down, 127 and 17 rows before the end, and 29
rows beyond it. Three more probes target inner-list boundaries in at least one orientation. The
[case register](results/cases.csv) lists exact offsets, row counts, chosen
orientation and commitments. The sources have no `ORDER BY`. Exact order
agreement here tests reproducibility with this reader and snapshot.
SPARQL permits other orders.

| Phase | Workers assigned | Workers run | Calls assigned | Successful | Memory refusals | Unissued | Timeouts |
|---|---:|---:|---:|---:|---:|---:|---:|
| Traced diagnostic | 273 | 273 | 273 | 195 | 78 | 0 | 0 |
| Timed | 546 | 390 | 2,184 | 1,560 | 0 | 624 | 0 |

Of the 78 refusals, 26 were HTTP 503. Each refusal blocked two workers
and eight planned calls. The archived completeness flag is false.
[Failures](evidence/archive/failures.csv) and [all 1,638 planned block
comparisons](evidence/archive/blocks.csv) retain 780 eligible pairs, 780
with a failed control and 78 with both sides ineligible.

## Matched differences

All entries in each cell follow **IDs / owned / HTTP**. Ratios divide trial
duration by control duration, so lower is better. Total ratios pool API
nanoseconds. Median ratios give each case one vote after summing its two
blocks. Losses count strictly slower cases or blocks. Each API has 13 cases,
26 blocks and 104 timed calls per enabled arm. `on` is the factorized scan.

| Trial / control | Ratio of totals | Median case ratio | Cases slower of 13 | Blocks slower of 26 |
|---|---|---|---|---|
| rank / on | 0.9919 / 0.9964 / 0.9966 | 0.9930 / 0.9874 / 0.9869 | 4 / 3 / 5 | 11 / 11 / 9 |
| adaptive / rank | 1.0026 / 0.9957 / 1.0098 | 0.9954 / 1.0099 / 1.0045 | 5 / 8 / 7 | 14 / 14 / 17 |
| profile / adaptive | 0.0567 / 0.0583 / 0.0586 | 0.1133 / 0.1064 / 0.1131 | 1 / 1 / 2 | 2 / 2 / 3 |
| suffix / profile | 0.5734 / 0.5605 / 0.5927 | 0.9805 / 0.9727 / 0.9590 | 4 / 4 / 1 | 10 / 9 / 8 |
| suffix / on | 0.0323 / 0.0324 / 0.0349 | 0.0534 / 0.0566 / 0.0604 | 1 / 1 / 0 | 1 / 1 / 1 |

Rank alone changed total time by less than 1% per API. No merge activated
in the adaptive diagnostics. The profile strategy lost the HTTP head case
for 155 by 10.7% versus adaptive. The worst suffix losses versus profile
were 14.8% on case 12 for IDs, 6.1% on case 11 for owned values and 9.8% on
case 10 for HTTP. A large gain in total time can coexist with a small
change in the typical case.

### Where the suffix helped

The table compares suffix to profile by **summed API duration** within
each matched subset. First calls followed verified store page eviction
and process readiness. Repeats are the next three calls in that process,
a proxy for warm access. There was no independently primed warm arm.

| Cases | Calls | IDs | Owned | HTTP |
|---|---|---:|---:|---:|
| all | first | 0.6767 | 0.6719 | 0.6900 |
| all | repeat | 0.5014 | 0.4788 | 0.5253 |
| all | all | 0.5734 | 0.5605 | 0.5927 |
| tail | first | 0.2971 | 0.3308 | 0.3495 |
| tail | repeat | 0.0632 | 0.0621 | 0.0726 |
| tail | all | 0.1512 | 0.1668 | 0.1785 |
| non_tail | first | 1.0352 | 0.9883 | 0.9980 |
| non_tail | repeat | 1.0616 | 0.9938 | 1.0378 |
| non_tail | all | 1.0497 | 0.9913 | 1.0204 |

All 24 matched tail blocks across APIs favored suffix. These four tail
cases are exactly the four where a suffix was accepted. The other nine
include two empty pages whose join total can already be certified by
profile. This breakdown explains the workload mix. It cannot estimate how
frequently tail pages occur in deployment.

### Latency, throughput and memory

API quantiles below are nearest ranks in milliseconds. First and repeat
medians use 26 and 78 calls respectively. Rates are serial completed
requests per second using API time, worker lifetime and finally elapsed
time including preparation. Peak RSS is the maximum over timed workers.
Native clocks stop before JSON export. HTTP includes response transfer.
Use [the clock definitions](METHOD.md#clocks-and-resources) before comparing
rates.

| API | Arm | p50 / p95 / p99 ms | First / repeat p50 ms | API / worker / elapsed QPS | RSS MiB |
|---|---|---:|---:|---:|---:|
| ids | on | 694.82 / 4,391.52 / 4,473.42 | 882.96 / 690.01 | 0.538 / 0.414 / 0.359 | 1210.8 |
| ids | rank | 682.38 / 4,380.88 / 4,518.62 | 926.01 / 678.43 | 0.542 / 0.416 / 0.361 | 1173.9 |
| ids | adaptive | 684.82 / 4,527.35 / 4,576.49 | 883.20 / 676.52 | 0.541 / 0.416 / 0.360 | 1174.0 |
| ids | profile | 46.12 / 306.22 / 329.71 | 146.57 / 28.68 | 9.537 / 1.502 / 0.971 | 1216.0 |
| ids | suffix | 18.80 / 236.36 / 287.02 | 88.57 / 13.19 | 16.632 / 1.615 / 0.993 | 1215.9 |
| owned | on | 695.51 / 4,440.82 / 4,530.53 | 907.06 / 683.14 | 0.543 / 0.416 / 0.361 | 1211.4 |
| owned | rank | 682.63 / 4,414.37 / 4,639.86 | 892.79 / 673.39 | 0.545 / 0.418 / 0.362 | 1174.0 |
| owned | adaptive | 694.19 / 4,416.39 / 4,593.41 | 878.83 / 685.10 | 0.547 / 0.419 / 0.364 | 1173.9 |
| owned | profile | 42.47 / 299.34 / 369.93 | 156.89 / 31.67 | 9.382 / 1.505 / 0.970 | 1216.0 |
| owned | suffix | 27.05 / 190.51 / 289.09 | 97.32 / 12.82 | 16.739 / 1.617 / 1.017 | 1216.0 |
| http | on | 711.75 / 4,401.05 / 4,506.17 | 924.23 / 704.12 | 0.543 / 0.417 / 0.361 | 1224.0 |
| http | rank | 713.78 / 4,439.66 / 4,518.75 | 902.79 / 687.55 | 0.545 / 0.418 / 0.362 | 1184.8 |
| http | adaptive | 691.94 / 4,490.86 / 4,785.84 | 885.94 / 680.21 | 0.539 / 0.414 / 0.360 | 1184.6 |
| http | profile | 44.95 / 284.04 / 365.67 | 148.42 / 34.50 | 9.210 / 1.496 / 0.966 | 1219.2 |
| http | suffix | 22.83 / 234.35 / 291.61 | 98.17 / 14.66 | 15.539 / 1.602 / 1.012 | 1214.9 |

For HTTP the suffix strategy sustained 15.539 requests/s within the API
clock and 1.012 requests/s when each four-call worker included preparation.
The 1 GiB query budget applies inside the engine. The largest observed
process RSS including refused workers was 3,361.94 MiB. The maximum
sampled linked scratch allocation was zero across 66,278 samples.
Short-lived or unlinked files could escape observation.

### What the engine actually did

Traced diagnostics were separate from timings. Counters agreed across the
three APIs. Each line below counts the 13 diagnostics for **one** API.

| Strategy | Outer runs | Rank visits | Profile hits | Complete totals | Accepted suffixes |
|---|---:|---:|---:|---:|---:|
| on | 40,645,766 | 0 | — | — | — |
| rank | 40,645,766 | 20 | — | — | — |
| adaptive | 40,645,766 | 20 | — | — | — |
| profile | 32,005,313 | 20 | 32,002,137 | 11 | — |
| suffix | 14,727,981 | 20 | 14,726,313 | 11 | 4 |

The 20 accepted rank visits supplied 1,176 IDs on 11 pages. Each profile
arm recorded 450,688 build reads and 790 point probes. The suffix arm
recorded 250 seeks and 6,152 **admitted rows**. In this version
`page_suffix_rows` excludes batches rejected before admission and excludes
physical I/O accounting. Trace counters cannot establish activation during
an untraced call.

## Replay and inspect

From this directory, use Python 3.12 or 3.14 with the standard library.
The commands verify the release and regenerate the tables in a fresh
directory. They require no graph, network or running database.

```sh
PYTHON=python3.12 ./verify.sh
python3.12 -IBS -Werror replay.py "$NEW_DIRECTORY"
```

- [Method and provenance](METHOD.md) cover the interface contract,
  controls, admission checks, limitations and original export.
- [Per-case latencies](evidence/archive/latency.csv) include API, wall
  and exchange p50, p95, p99 and rates. [Paired ratios](evidence/archive/pairs.csv)
  retain every assigned case, including blank ratios where a control failed.
- [Arm totals](results/arms.csv), [matched contrasts](results/comparisons.csv),
  [worker resources](results/resources.csv) and [diagnostic work](results/work_totals.csv)
  support comparisons by pattern, offset group and call position where applicable.

Two reversed blocks per case and correlated repeats support descriptive
comparisons. They provide little information about independent tail
probabilities. The observed gains apply to these fixed requests, limits
and binaries. The experiment leaves storage size, ingestion speed and
performance on other joins unresolved.
