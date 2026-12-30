# Smaller stores and faster pages are separate questions

On a fixed Linux snapshot of **1,253,567,798 triples**, the incidence store
(SEG) used **8.85 bytes per triple** with its dictionary, compared with
**21.10** for four-order V5. This experiment asks which query costs change
when the layout changes, and which change when the reader can address a
page by its join weight.

**The smaller layout won at fixed rank access and lost at fixed
profile and suffix access.** On SEG, selecting by join weight cut
API time by 37–38% compared with its suffix reader. The result depends on
the measurement boundary. Relative to V5 suffix, SEG weighted had much
faster repeats, slower first calls and **30–37% higher summed API time**
over the four-call workers. Its faster startup cut total worker lifetime
by about two thirds. These results favor reducing the first-access cost
before a wider rollout.

## What changed on disk

```mermaid
flowchart LR
    G["One default graph"] --> A["Before • V5"]
    A --> A1["Four orderings • SPO, OSP, PSO, POS"]
    A1 --> R["Fixed policy • rank, profile or suffix"]
    G --> B["After • read-only SEG"]
    B --> B1["One segment • shared relation per predicate"]
    B1 --> R
    B1 --> W["Weighted or weighted-sparse address selection"]
    R --> P["Same bounded page and answer checks"]
    W --> P
```

| Layout | Numeric bytes | Dictionary bytes | Manifest bytes | Total bytes | Numeric B/triple | Total B/triple |
|---|---:|---:|---:|---:|---:|---:|
| V5 | 23,365,420,672 | 3,086,177,252 | 170 | 26,451,598,094 | 18.64 | 21.10 |
| SEG | 8,004,449,712 | 3,086,177,252 | 0 | 11,090,626,964 | 6.39 | 8.85 |

Each total includes one copy of the same dictionary. SEG stores metadata
inside its numeric file. The numeric reduction is **65.74%**. Including
the dictionary and manifest, the reduction is **58.07%** or 15,360,971,130
logical bytes. V5 already used four orders. This study has no six-index
baseline, build-time measurement or ingestion comparison.

## Scope and failures

These are **bounded derivatives** of WDBench `multiple_bgps/155` and
`multiple_bgps/158`. Each asks for up to 127 rows of a two-edge join.
The logical answer sizes are 3,798,059,560,441 and 368,869,491. The [13
offsets](results/cases.csv) include the head, middle, inner-list boundaries,
last 127 and 17 rows and two out-of-range requests. There is no
`ORDER BY`. Exact sequence and multiset agreement test these physical
pages. No worker was asked for either complete join.

The [pilot](evidence/pilot/summary.json) enrolled cases 1, 7 and 12 only.
All 72 enabled diagnostics agreed with the storage reference. Both
ordinary arms refused memory on all 18 attempts, including six HTTP 503s.
No pilot timings were scheduled or pooled with the full run.

The full run had a **1 GiB engine query budget**. It used one executable
per API for all ten arms. The two flag-off arms failed all 78 diagnostics,
including 26 HTTP 503 responses. Each blocked two four-call workers.
No duration or speed ratio is assigned against a failed control.

| Full run | Slots assigned | Slots run | Requests planned | Correct | Refused | Unissued | Timeouts |
|---|---:|---:|---:|---:|---:|---:|---:|
| Diagnostic | 390 | 390 | 390 | 312 | 78 | 0 | 0 |
| Timed | 780 | 624 | 3,120 | 2,496 | 0 | 624 | 0 |

All 2,808 successful requests matched the independent page commitments.
Responses agreed across APIs, policies and layouts for every case.
Of 3,510 planned block contrasts, 2,184 qualified. A failed control
excluded 1,014, a failed trial excluded 234, and both sides failed in
78. The run's completeness flag remains false.

## Isolating layout and reader effects

Each cell follows **Rust IDs / Rust owned / HTTP**. The ratios below
divide summed trial API time by summed control time. Lower is better.
Each enabled arm supplies 26 first calls and 78 repeats per API. The first call
follows store cache preparation and process readiness. The three repeats
are a proxy for warm access within that process.

The first three rows change only the layout selection. The next four
keep SEG fixed. The last row changes both factors. The `inc_` prefix
indicates SEG. The last column counts slower cases out of 13 per API
using all calls and both orders.

| Trial / control | First ratio | Repeat ratio | All ratio | Cases slower |
|---|---|---|---|---|
| inc_rank / rank | 0.621 / 0.633 / 0.637 | 0.490 / 0.489 / 0.488 | 0.525 / 0.527 / 0.528 | 3 / 2 / 5 |
| inc_profile / profile | 2.469 / 2.408 / 2.382 | 1.148 / 1.147 / 1.149 | 1.663 / 1.649 / 1.623 | 13 / 13 / 13 |
| inc_suffix / suffix | 3.261 / 3.238 / 3.144 | 1.153 / 1.218 / 1.153 | 2.113 / 2.185 / 2.064 | 13 / 13 / 13 |
| inc_weighted / inc_rank | 0.280 / 0.291 / 0.286 | 0.005 / 0.005 / 0.007 | 0.092 / 0.096 / 0.097 | 1 / 2 / 1 |
| inc_weighted / inc_profile | 0.746 / 0.764 / 0.756 | 0.040 / 0.041 / 0.048 | 0.448 / 0.462 / 0.447 | 2 / 2 / 2 |
| inc_weighted / inc_suffix | 0.848 / 0.852 / 0.862 | 0.078 / 0.081 / 0.098 | 0.619 / 0.628 / 0.631 | 0 / 2 / 2 |
| inc_sparse / inc_weighted | 1.016 / 1.006 / 1.013 | 0.986 / 0.984 / 0.971 | 1.015 / 1.005 / 1.011 | 8 / 6 / 5 |
| inc_weighted / suffix | 2.766 / 2.760 / 2.711 | 0.090 / 0.098 / 0.113 | 1.308 / 1.372 / 1.302 | 11 / 11 / 11 |

- At fixed rank access the totals fell by about 47%, but the median
  case ratios were 0.934, 0.891 and 0.913. A few expensive pages account
  for much of the gain. At fixed profile and suffix access SEG lost
  **all 78 paired blocks** for each policy.
- Within SEG, weighted versus suffix saved the most on interior pages,
  with total ratios of 0.425, 0.427 and 0.433. The head-page ratios were
  0.956, 1.059 and 0.966. Weighted won all 78 repeat blocks but lost
  10 of 78 blocks when the first call was included.
- Compared with V5 suffix, SEG weighted won the repeat total for all
  39 case/API cells and 76 of the 78 repeat blocks. With the first call
  included it won only cases 1 and 10 on each API. The first-page IDs
  request in case 0 averaged 266.52 ms versus 1.84 ms on first calls.
  This large regression disappears in the pooled median.

### What the combined comparison includes

Suffix had the lowest pooled API time among the successful V5 readers.
The following splits its comparison with SEG weighted into two measured
steps on the same 104 requests per API. Durations and changes are in
seconds. Positive changes cost time. Rounding can affect the displayed
sums.

| API | V5 suffix | SEG suffix | SEG weighted | Layout change | Reader change | Net change |
|---|---:|---:|---:|---:|---:|---:|
| ids | 7.044 | 14.882 | 9.214 | +7.838 | -5.669 | +2.170 |
| owned | 7.042 | 15.386 | 9.664 | +8.344 | -5.722 | +2.622 |
| http | 7.494 | 15.464 | 9.753 | +7.970 | -5.711 | +2.259 |

On HTTP, moving suffix to SEG cost 7.970 seconds. Using the SEG weighted
reader recovered 5.711 seconds. Even with its lower pooled median, SEG
weighted had a higher HTTP p95 and lower API throughput than V5 suffix.
The [three-arm table](results/decomposition.csv) also gives the splits
through rank and profile with identical case support.

## Latency and throughput

Quantiles use the nearest rank of individual timed calls in milliseconds.
The two rates divide completed calls by API time and whole-worker time
respectively. Worker time includes startup, four calls and teardown.
RSS is the largest timed process peak in MiB. Native clocks finish before
JSON export. HTTP includes transfer of the response body.

| API | Arm | p50 / p95 / p99 ms | First / repeat p50 ms | API / worker QPS | RSS MiB |
|---|---|---:|---:|---:|---:|
| ids | rank | 691.42 / 4,377.75 / 4,564.05 | 893.32 / 683.89 | 0.55 / 0.42 | 1174.5 |
| ids | inc_rank | 659.74 / 2,067.38 / 2,172.95 | 971.04 / 585.63 | 1.04 / 0.93 | 389.9 |
| ids | profile | 54.93 / 310.63 / 400.46 | 151.31 / 36.51 | 8.41 / 1.47 | 1216.7 |
| ids | inc_profile | 108.53 / 543.07 / 613.35 | 471.56 / 65.12 | 5.06 / 3.15 | 389.8 |
| ids | suffix | 15.54 / 255.43 / 337.85 | 88.64 / 12.89 | 14.76 / 1.60 | 1214.7 |
| ids | inc_suffix | 62.45 / 487.89 / 501.95 | 416.40 / 14.04 | 6.99 / 3.82 | 389.8 |
| ids | inc_weighted | 5.57 / 390.06 / 401.65 | 369.43 / 4.52 | 11.29 / 4.83 | 389.8 |
| ids | inc_sparse | 5.40 / 400.30 / 407.28 | 377.23 / 4.80 | 11.13 / 4.81 | 389.8 |
| owned | rank | 706.23 / 4,439.44 / 4,541.17 | 909.13 / 696.18 | 0.54 / 0.42 | 1174.3 |
| owned | inc_rank | 616.85 / 2,066.69 / 2,202.78 | 942.76 / 572.07 | 1.03 / 0.92 | 389.7 |
| owned | profile | 56.44 / 332.52 / 389.54 | 152.63 / 37.33 | 8.19 / 1.46 | 1216.1 |
| owned | inc_profile | 110.14 / 535.64 / 589.21 | 474.25 / 68.22 | 4.97 / 3.14 | 389.7 |
| owned | suffix | 26.24 / 229.12 / 318.54 | 101.58 / 14.14 | 14.77 / 1.59 | 1216.2 |
| owned | inc_suffix | 63.97 / 461.41 / 608.99 | 421.83 / 15.18 | 6.76 / 3.74 | 389.7 |
| owned | inc_weighted | 5.86 / 406.91 / 443.91 | 375.83 / 5.37 | 10.76 / 4.79 | 389.8 |
| owned | inc_sparse | 5.63 / 410.76 / 436.80 | 380.42 / 5.23 | 10.71 / 4.77 | 389.8 |
| http | rank | 696.96 / 4,418.03 / 4,577.75 | 886.53 / 690.31 | 0.54 / 0.42 | 1184.8 |
| http | inc_rank | 677.72 / 2,090.55 / 2,171.32 | 991.79 / 571.94 | 1.03 / 0.92 | 391.2 |
| http | profile | 57.90 / 341.82 / 394.70 | 160.79 / 53.38 | 7.74 / 1.45 | 1219.6 |
| http | inc_profile | 130.03 / 557.99 / 588.16 | 495.52 / 77.15 | 4.77 / 3.08 | 393.1 |
| http | suffix | 24.07 / 258.40 / 324.30 | 101.37 / 14.40 | 13.88 / 1.58 | 1219.7 |
| http | inc_suffix | 65.24 / 461.37 / 556.94 | 422.86 / 16.49 | 6.73 / 3.77 | 392.8 |
| http | inc_weighted | 7.56 / 405.35 / 448.62 | 378.41 / 6.68 | 10.66 / 4.73 | 391.4 |
| http | inc_sparse | 7.40 / 428.68 / 455.18 | 392.78 / 6.12 | 10.55 / 4.71 | 391.3 |

## Where time and memory went

SEG checks and retains a compressed predicate relation on first access.
The measured workers spent less time starting up and read more bytes
between readiness and teardown. The table reports medians for startup,
resident memory and the OS storage-read delta. Elapsed QPS also charges
the prelaunch hook. The observed split is consistent with work moving
from startup to first access. It cannot isolate validation, loading,
planning and execution costs individually.

| API | Arm | Startup ms | Ready RSS MiB | Last RSS MiB | Read MiB | Elapsed QPS |
|---|---|---:|---:|---:|---:|---:|
| ids | suffix | 2,205.1 | 1161.9 | 1167.9 | 16.0 | 0.905 |
| ids | inc_weighted | 440.7 | 361.0 | 387.2 | 52.9 | 1.456 |
| owned | suffix | 2,216.2 | 1161.6 | 1167.5 | 16.0 | 0.907 |
| owned | inc_weighted | 439.9 | 360.6 | 386.9 | 52.9 | 1.458 |
| http | suffix | 2,222.2 | 1171.7 | 1088.4 | 16.0 | 0.905 |
| http | inc_weighted | 456.7 | 367.0 | 391.1 | 52.9 | 1.435 |

The ratio of summed worker lifetimes for SEG weighted versus V5 suffix
was 0.331, 0.332 and 0.335. Including preparation it was 0.622, 0.622
and 0.631. This is a four-request lifecycle. A persistent service with
a different reuse pattern can have a different result.

Every issued timed worker had one prelaunch cache pass reporting zero
resident pages over all eight store files. The hooks took 1,195.45
seconds in total. Startup and HTTP readiness could load pages before
call one. There was no separately primed warm arm.

Peak process RSS across the full run, including refusals, reached
3,362.22 MiB. The query budget applies to engine workspace. Both layouts
received the same cache setting, but only V5 uses its evictable numeric
cache. The largest sampled linked scratch allocation was zero across
48,412 observations. Sampling can miss temporary or unlinked files.

## What actually executed

Across the 13 diagnostic pages for one API, rank visited 40,645,766
outer runs, profile visited 32,005,313 and suffix visited 14,727,981.
These counters matched across both layouts. Each suffix reader certified
four tail pages. It fetched, admitted and examined 6,152 rows in its
suffix trials. The three counts are separate in this revision.

SEG weighted selected an address using median rounds on five pages per
API and answered eight without those rounds. It checked 177,183 outer
occurrences and recorded 377,841 inverse probes across 91 rounds.
Occurrences, inverse probes and rectangle runs count different work.
All weighted dispatches were accepted. **No sparse continuation heap
activated.** Its standalone contribution remains unmeasured. These are
separate traced diagnostics. Timed workers ran without tracing.

## Offline replay

Use the Python standard library and a fresh output directory. No engine,
network or dataset is required.

```sh
PYTHON=python3.12 ./verify.sh
python3.12 -IBS -Werror replay.py "$NEW_DIRECTORY"
```

[Design and verification](METHOD.md) documents flags, the two layouts,
admission rules, independent reference, clock boundaries and provenance.
[Anchors](anchors.json) pin each acquisition separately. The replay
recreates the original 14 historical tables for each round and the
additional matched analysis.

- [All failed or blocked slots](evidence/full/failures.csv) and
  [completion counts](evidence/full/summary.json) preserve the denominator.
- [Case latencies](evidence/full/latency.csv) include p50, p95 and p99 for
  each API, treatment and call position. [Arms](results/arms.csv) aggregates
  these by source and offset group.
- [Direct layout comparisons](evidence/full/layout.csv) and
  [within-SEG provider comparisons](evidence/full/providers.csv) retain
  treatment identities and agreement flags. The replay also emits every
  assigned block and case contrast in `blocks.csv` and `pairs.csv`.
- [Matched estimates](results/comparisons.csv),
  [three-arm splits](results/decomposition.csv),
  [resource counts](results/resources.csv) and
  [diagnostic work](results/work_totals.csv) give separate views of
  response time, process cost and algorithm activity.

Two reversed blocks and dependent repeats support descriptive estimates.
They cannot establish population tail probabilities, whole-corpus
completion, performance under concurrent load or a cross-system ranking.
