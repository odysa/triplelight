# Smaller RDF storage and the cost of delivering WDBench answers

**The shared SEG image saved 58.07% of disk space. It delivered 74 fewer HTTP answers and the embedded SEG run stopped at request 137.** The HTTP delivery loss occurred entirely at the client deadline. The smaller layout remains experimental.

The [WDBench queries](https://github.com/MillenniumDB/WDBench/tree/6767ee2612ad0cde510c3e2791f4ad7acf7794ab) ran against a mapped view (`derived-55-v1`) of the [dataset](https://doi.org/10.5281/zenodo.13741626), with 1,253,567,798 triples. The [store inventory](resources.tsv) counts each complete store, including a byte-identical 3,086,177,252-byte dictionary in each.

| Store | Components besides dictionary | Total bytes | Bytes/triple |
| --- | --- | ---: | ---: |
| V5 | SPO, OSP, POS, PSO and manifest | 26,451,598,094 | 21.101 |
| SEG | One shared 8,004,449,712-byte graph image | 11,090,626,964 | 8.847 |

V5 already stores **four** permutations. This comparison measures the cost of switching layouts within one incidence-enabled build, including each layout's access and retention behavior. The binaries are fixed per API. There is no six-index baseline, current-main build comparison or ingestion trial here.

## Coverage before latency

Each arm had 2,658 assignments in the same order. The table follows execution order. [Coverage](coverage.tsv) includes exact elapsed time and rates. [Workload families](workloads.tsv) preserve the denominator for each family.

| Arm | Attempted | Unissued | Delivered | V3 + HDT | % assigned | % attempted | Elapsed s | Delivered/s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Rust IDs V5 | 2,658 | 0 | 1,252 | 1,236 + 16 | 47.10 | 47.10 | 2,830.26 | 0.442 |
| Rust IDs SEG, halted | 137 | 2,521 | 69 | 69 + 0 | 2.60 | 50.36 | 576.59 | 0.120 |
| HTTP SEG | 2,658 | 0 | 1,178 | 1,163 + 15 | 44.32 | 44.32 | 13,799.82 | 0.085 |
| HTTP V5 | 2,658 | 0 | 1,252 | 1,236 + 16 | 47.10 | 47.10 | 3,843.92 | 0.326 |

The 10,632 assignments include 8,111 attempted exchanges and 2,521 unissued positions. Every attempt has exactly one [outcome](outcomes.tsv). All 3,751 deliveries matched a registered answer under the capture protocol. These counts include repeated cases across arms. The other 4,360 attempts delivered no graded answer.

| Arm | Memory limit | Byte cap | Row cap | Engine timeout | Client deadline | Unsupported blanks | Transport error |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Rust IDs V5 | 751 | 1 | 645 | 6 | 0 | 3 | 0 |
| Rust IDs SEG | 25 | 0 | 35 | 4 | 3 | 0 | 1 |
| HTTP SEG | 701 | 522 | 113 | 4 | 137 | 3 | 0 |
| HTTP V5 | 751 | 530 | 116 | 6 | 0 | 3 | 0 |

An attempt starts when the controller enters a measured exchange. A read abort overlaps a failure. It adds no attempt. HTTP can cross the byte cap before a row count is available. Embedded execution can report a row count without delivering bindings. This explains why cap categories depend on the interface.

**The embedded halt limits the comparison.** At position 137, `multiple_bgps/224`, the controller recorded a transport error on the fourth SEG worker. Both the observed and final exit were −6 (Linux SIGABRT), with guard `monitor_error`. The cause remains undetermined. V5 IDs reported 18,712,619 rows and refused delivery. Both HTTP arms hit the byte cap. The SEG IDs suffix begins at `c2rpqs/440` (138) and has no timings or deliveries.

On the 137 jointly attempted embedded requests, 69 pairs agreed. V5 alone delivered `single_bgps/277`, which timed out on SEG. Another 1,182 V5 deliveries had no SEG attempt. The [status transitions](transitions.tsv) separate those cases. All four arms attempted the same 137 positions and agreed on 66 joint deliveries. There is no embedded layout speed ratio. The Rust IDs API p50/p95/p99 among all 1,252 V5 deliveries were 2.109/968.914/6,366.342 ms. For the 69 SEG prefix deliveries they were 4.485/3,513.632/13,641.548 ms. The latter p99 is the sample maximum.

## Where the HTTP time went

Both HTTP arms attempted every position. They agreed on 1,178 deliveries, including 1,163 primary and 15 supplementary cases. The 74 V5-only deliveries comprised 73 primary and one supplementary. Every one hit the client deadline on SEG, including **47 requests that finished in under 10 ms on V5**. There were no SEG-only deliveries. Another 63 SEG client deadlines corresponded to 51 V5 memory limits, nine byte caps and three row caps.

[Paired time accounting](http_budget.tsv) subtracts V5 exchange time at the **same positions** before summing. The last component is elapsed time less all exchanges, including launches, validation and cleanup. Values below are seconds.

| Disjoint component | Positions | V5 | SEG | SEG − V5 |
| --- | ---: | ---: | ---: | ---: |
| V5 delivered, SEG client deadline | 74 | 45.45 | 4,588.02 | +4,542.57 |
| V5 failed, SEG client deadline | 63 | 483.81 | 3,906.02 | +3,422.21 |
| Both delivered | 1,178 | 454.83 | 1,357.97 | +903.15 |
| Other joint failures | 1,343 | 2,051.71 | 3,509.04 | +1,457.34 |
| Outside exchanges | – | 808.12 | 438.77 | −369.36 |
| **Full sweep** | **2,658** | **3,843.92** | **13,799.82** | **+9,955.90** |

The 137 SEG deadlines consumed 8,494.04 s, or 61.55% of SEG elapsed time. Their net difference of 7,964.78 s accounts for **80.00% of the total elapsed gap**. This is a retrospective partition. It does not predict how much time a particular fix could recover.

[Latency by cohort](http.tsv) uses nearest ranks and keeps the two reference groups separate. On the 1,163 shared primary successes, SEG was faster on 101 and slower on 1,062. Each row below uses the HTTP API clock. Totals exclude failed and one-sided calls.

| Store | p50 ms | p95 ms | p99 ms | Sum s |
| --- | ---: | ---: | ---: | ---: |
| V5 | 14.456 | 819.656 | 5,337.440 | 429.922 |
| SEG | 399.436 | 3,740.031 | 7,677.747 | 1,318.148 |

## Cache state and process boundaries

The Linux driver requested file-specific `DONTNEED` on both stores before each sweep. `mincore` reported zero resident pages in each inventory before all four startups (V5 6,457,914 pages, SEG 2,707,674). [Resources](resources.tsv) records end residency, including the stopped prefix. Startup can repopulate pages, device cache state is unknown and later requests may reuse pages and relation bodies. There was **no separate warm repeat**.

HTTP byte aborts and client deadlines retired workers. SEG had 660 launches and V5 had 531. Classifying the common primary successes by the first request position of each active worker gives a descriptive check on restart effects.

| Worker history | Pairs | V5 median ms | SEG median ms |
| --- | ---: | ---: | ---: |
| First request on both | 244 | 15.23 | 2,683.91 |
| Same starting position, later request | 678 | 13.91 | 294.34 |
| Different starting positions | 241 | 16.89 | 369.62 |

The median gap persists on later requests with the same start position. These post-hoc groups cannot isolate cache warmth or control for workload mix. Profiling the deadline cases and repeating the same later-request sequence with controlled retention are separate follow-ups.

## Measurement contract

- Each original pattern was wrapped in `SELECT * WHERE { … }` and ordered by the SHA-256 of its case ID. [The roster](evidence/eligibility.csv) preserves all query hashes. None has LIMIT or OFFSET. Factor pages were off. These data do not measure a page optimization or isolate a join algorithm.
- The protocol required one Linux boot, one in-flight request, one Rayon thread, 60 s execution plus 2 s transport grace, 100,000 rows and 32 MiB per response. HTTP used the loopback server in disk mode, connection close and statistics disabled. The embedded worker used Rust IDs directly. Owned RDF terms were outside the design.
- The embedded API clock spans parsing, execution and row visitation before typed serialization. HTTP spans the request and response read. `wall_ns` spans the driver exchange. `call_ns` can include setup and validation. Whole-sweep elapsed includes failures, launch, readiness, restarts, grading and cleanup, excluding enrollment, cache preparation and finalization. No cross-API latency ratio is meaningful. Rates divide observed counts by full elapsed time, including the halted arm's prefix. No missing latency was imputed.
- The query budget and cache setting were 1,024 MiB each. SEG can also retain compressed bodies. A per-engine 12 GiB address-space limit includes mappings. It does not constrain driver memory or system page cache. Sweep peak child RSS was 5,614,698,496 and 10,718,965,760 bytes for V5 and halted SEG IDs, then 9,014,419,456 and 5,218,656,256 bytes for SEG and V5 HTTP. This measures the largest child peak via `RUSAGE_CHILDREN`, without summing restarts. Sampled scratch usage was zero under an 8 GiB guard and 2 GiB free-space floor. Samples about 100 ms apart can miss shorter peaks.
- At most one fixed-order attempt per case in each arm supports descriptive comparisons. The public files bind executable and graph hashes. They cannot establish hardware isolation, independently authenticate the boot, reconstruct an exact source build or estimate run-to-run variance.

## What was checked

The [reference inventory](evidence/reference.json) distinguishes 1,249 V3 identities, 16 separate HDT answers, one HDT refusal and 1,392 missing references. Two V3 answers exceed the row cap. The maximum within the row cap is 1,263, with further time, memory and byte limits. Historical direct mapped Jena evidence covers 1,100 identities, of which 1,099 fit. V3 draws on multiple sources. The historical totals are supplied as an aggregate and no Jena run was repeated here.

The collector compares typed multiset commitments including projection, RDF term fields, unbound columns and duplicate counts. Blank-label canonicalization supports at most one distinct blank per row. Failed calls carry no answer. The public `answer` number groups matching commitments only within a case. Agreement between arms supplies no new authority.

[Sixteen earlier path targets](evidence/targets.tsv) are joined to all four arms in [focus.tsv](focus.tsv). The verifier checks identity, registered grade, published cardinality and blank count on delivered targets. For example, `c2rpqs/337` has 861 rows and one blank label under the supplementary reference. Both V5 arms match, SEG HTTP reaches its deadline, and SEG IDs never attempts it. `c2rpqs/509` has no reference.

## Offline verification

Run here with Python 3.12 or 3.14, the standard library and a SHA-256 utility.

```sh
PYTHON=python3.12 sh verify.sh
PYTHON=python3.14 sh verify.sh
python3.12 -IBS verify.py --print http_budget
```

The verifier checks [the release inventory](SHA256SUMS) and [original evidence index](evidence/index.json), reconstructs [the original summary](evidence/summary.json) and a separate exposure report, and rederives eight TSVs. All TSV durations use nanoseconds. The two rate columns in coverage.tsv count events per elapsed second. The [campaign](evidence/campaign.json.gz) records design, resources and closures. [Observations](evidence/observations.json.gz) contains four arrays in execution order. Worker `start` is an ordinal local to its sweep. The in-memory tests reject thirteen changes, including invented suffix latency and altered reference shapes.

To print the independent exposure accounting and check its digest, use

```sh
python3.12 -IBS exposure.py evidence bba1e70e6c93b297d206327c6a8d704a1e13d31252451a3d087a6a50f519a7c0 | shasum -a 256
```

Expected SHA-256 is `3b4a9b60af2775ac97e2684c7cf7078a6f2e174fd2eacae6112c908b675c98fc`. Hashes detect drift against independently retained values. Public replay checks accounting and released grade consistency. Re-executing queries or independently regrading RDF terms requires additional inputs. This bundle omits bindings, answer digests, machine identifiers and private audit records.
