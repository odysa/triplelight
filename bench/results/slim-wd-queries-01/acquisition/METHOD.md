# Acquisition and audit method

## Registration boundary

These measurements cover the mapped WDBench `derived-55-v1` graph of
1,253,567,798 triples. The panel was selected retrospectively, using independent
historical answers and written query shapes before the measured runs. Neither
candidate timings nor their success determined inclusion. External-reference
availability and a size cap favor tractable queries. No sampling argument
extends these results to the whole workload.

| Population | Statements | Mandatory direct POS | Primary reference | Measured here |
|---|---:|---:|---|---|
| Original corpus | 2,658 | 1,394 | Historical coverage varies | No full run |
| Larger original panel | 482 | 422 | Mapped Jena | Excluded |
| Mini | 36 | 32 | Mapped Jena | Original SELECTs |
| Counts | 280 | 168 | Independent HDT subject scans | Rewritten projection |

The larger original panel alone had a forecast of 22,368,849,228 bytes even
for a cold-only schedule, beyond the 5 GiB output cap. Mini uses a subset of
that panel with up to 4,096 expected rows. Its selection covers single
triples in different cardinality ranges, repeated keys, multiple keys and
cross-query sharing. It contains 26 single-triple queries, five multiple basic
graph patterns, three with optional patterns and two with property paths.
For counts the original 280 single triples retained the same graph patterns,
but projected `(COUNT(*) AS ?n)` instead of all bindings. They return one
typed integer per query. A count agreement does not verify the original bag.
The populations overlap in source statements. Never sum them as distinct
original queries.

A direct POS pattern here has a variable subject, constant predicate and
constant object. In the following controls, `none` means no written direct POS,
`short` means direct POS without a certified long posting, and `long` means
at least one certified long posting in the enrollment data. The middle group
may include postings whose length was unknown. No member of these two measured
panels had optional-only direct exposure. These groups do not certify a plan,
probe, block read, reuse hit or miss.

| Cohort | None | Short | Long |
|---|---:|---:|---:|
| Mini | 4 | 17 | 15 |
| Counts | 112 | 91 | 77 |

## Execution order

The original order in each even block came from a fixed hash ordering of the
registered identifiers. Each odd block reversed that order. The first three
permutation pairs of the enrolled five were run. All arms and both passes in
each block used the same order. Anonymous integer labels start at zero in
block 0, separately for each cohort. The schedule ran all six mini blocks
before the six counts blocks, serially on one Linux boot with a fixed mask of
eight logical CPUs. Each arm ran twice in each position per cohort.

| Block | Order of services | Leading API | Query order |
|---:|---|---|---|
| 0 | S O R | Embedded | First |
| 1 | R O S | HTTP | Reverse first |
| 2 | O S R | HTTP | Second |
| 3 | R S O | Embedded | Reverse second |
| 4 | O R S | Embedded | Third |
| 5 | S R O | HTTP | Reverse third |

Each service ran four processes in order. With an embedded lead the sequence
was embedded cold, embedded reopen, HTTP cold, HTTP reopen. With an HTTP lead,
the APIs swapped places. Every process executed its complete fresh pass, then
its repeat pass. Neither the order of cold and reopen nor the order of passes
was randomized. The arm order, API lead and roster order change together at
reversals. Six blocks provide only three such pairs. Variation across these
splits does not identify an independent causal effect.

### Configurations

S uses the clean reader with V5. O uses the revision 5 reader with compact
offsets. R uses the same executable and compact bytes as O, with
`TL_SLIM_RANGES=1`. The design omitted a patched reader on V5. O/S and R/S
therefore include differences in both reader and image. R/O measures enabling
the switch on the compact image, including any overhead. These runs contain
no per-request mechanism instrumentation.

The two HTTP server binaries match the
[adjacent storage experiment](../../slim-directories-01/billion/README.md).
The embedded helpers changed to a common benchmark adapter on their respective
builds. It opened the disk snapshot directly, used owned results and disabled
optimizer statistics. Both HTTP binaries used `--no-stats`. The admission
checks required the matching readiness marker or markers and no observed
statistics sidecar. The earlier [startup failure](../startup/README.md)
remains a separate experiment. The successful registration supplies no
paired estimate of disabling statistics.

| Setting | Value |
|---|---|
| Service memory and swap limits | 12 GiB and 0 |
| Rayon threads and cache | 4 and 1,024 MiB |
| Query memory, spill, execution limit | 1,024 MiB, enabled, 60 s |
| Readiness, outer request, worker limits | 320 s, 62 s, 900 s |
| HTTP response bound | 32 MiB |
| Independent grading row cap | 100,000 |

### Cache checks

All six files per image were observed on both images. The private acquisition
used targeted file advice and sequential `mincore` scans, with 4,096-byte pages
and partial final pages counted. The first advice round sufficed on all 72
cold processes. Both scans after eviction required zero resident pages across
the 12 files. The launch gap is explicit. File opens and earlier queries can
warm later requests before their own timers begin. Device caches, filesystem
metadata, executable residency and unrelated files were outside this test.

Each reopened process got a fresh application cache. The previous process of
the same API had just exited. There was no intervening eviction or warmup.
At least one page of the active image and none of the inactive image had
to be resident. [The file table](RESULTS.md#file-residency-at-reopen) gives
the observed ranges. Reopen does not guarantee a fully resident image.
A repeat pass retains engine and operating system state within a worker.

The supervisor checked registered identities, the fixed boot, affinity,
process membership and write confinement. Each service observed successful
Landlock protection, ABI 4, and inherited restrictions. The source mounts
themselves were writable. The controller locked handles and watched the files.
It observed one read-only open and close for each active member per worker and
no events on the idle image. Process checks, access events, free space,
sidecar counts and cache scans are observations at specific times. They
cannot exclude every transient file, coalesced event or unrelated activity.

## Clocks and estimators

- **Embedded** times budget construction, query execution and traversal of
  owned rows. Successful passes skip fingerprinting. Export takes place
  separately outside the request clock. The worker records result destruction
  in its own `drop_ns` field. The index contains exported byte counts and no
  separate export duration. Process wall includes export and destruction.
- **HTTP** measures a new loopback POST through the final entity byte or
  chunk terminator. Body hashing and persistence follow the request clock.
  The collector stops a successful server with SIGTERM. Raw wait 15 and
  decoded exit −15 are expected after a complete HTTP run.
- **Process** starts before spawn and ends after reaping. It includes disk
  open, observed readiness, both passes, driver gaps, output and shutdown.
  Marker polling can delay observed readiness. The child CPU, faults, block
  operations and high-water RSS come from `wait4`. Kernel block counters
  are accounting units, with no direct conversion to physical storage bytes.
- **Service** covers all four workers including cache preparation, surveys
  and coordination. The service memory peak is the cgroup high-water value,
  which can include controller, descendants and charged file cache. It must
  stay separate from individual process RSS. A lower service peak cannot
  establish a lower per-query working set.

For one API, cohort, startup condition and pass, sum request nanoseconds over
the full ordered roster separately in each arm. In each of six blocks divide
the candidate sum by the control sum. The primary estimate is the sixth root
of the product of those six ratios. Slow requests receive greater weight
within blocks. Each block receives equal weight. Above one means more time.
For each comparison report all six ratios, geometric means on the three
reversal pairs, geometric means by leading API and the range of six estimates after
omitting one block at a time. The omission range measures sensitivity, without a
confidence level. Report pooled nearest-rank percentiles at ranks
`ceil(p × n)` for each arm, then divide the corresponding quantiles. These
ratios differ from percentiles of paired differences.

Serial QPS divides measured calls by their summed request seconds. Lifecycle
QPS divides calls in both passes by the summed wall time across six processes.
All requests were serial. Neither measure tests multiple concurrent clients.
The supplementary breakdowns apply the same block-sum rule within exposure
groups or split the six ratios according to arm position. These checks are
exploratory. Counts of favorable cells are descriptive. Processes share a
boot and many calls share a process, so treating 45,504 calls as independent
replications would understate uncertainty.

### A conditional bound on direct-request savings

Fix one arm as baseline. In block `b`, let `T_b` be the sum of all request
times and `C_b` the sum for cases with no written direct POS. Under the
restricted hypothesis that only exposed requests can change and all other
times stay fixed, the candidate sum in that block is at least `C_b`. Request
durations are nonnegative. Dividing by `T_b` and multiplying the six
inequalities gives a lower bound on the time ratio of
`(product_b (C_b / T_b))^(1/6)`. The bound is tight in this model if the
exposed calls can cost zero. It uses the same six-block estimator as the
primary result. This exploratory check tests an explanation. It supplies
neither a physical speed limit nor a statistical significance test. Shared memory,
cross-request cache effects, alternative execution plans and timing noise
can all change the control times.

## Chain of evidence

The [study record](receipts/study.json) commits to the registration, terminal
receipt, complete private archive, panel, references, binaries, source bundles,
image files, private audit, original paired table and original summary by
SHA-256. It records the enrollment denominators and the normalized output
hashes. No private archive, payload, original identifier, per-query hash, term,
host name, machine identifier, absolute clock or local path is distributed.

The original audit admitted 36 complete services with no blocked jobs,
timeouts, nonzero service exits or verification errors. A second extraction
read the sealed 58,388-file archive as regular files in memory. It checked
the registration and preceding image records, ordered manifests, staged
queries, build identities, mode switches, process settings, chronology and
bindings between plans, receipts, evidence, logs and response bytes. It also
decoded all 45,504 private response bodies independently of the acquisition
grader and checked all 72 original graded stream commitments.

For mini, the second decoder rejected duplicate JSON keys, malformed variables,
unexpected term fields and unsupported terms. It sorted variable names,
represented an unbound position as JSON null, preserved lexical values,
language, datatype and repeated rows, sorted the compact encoded rows and
compared the row count and typed bag hash to the frozen mapped Jena reference.
For counts it required exactly one binding of `n`, including the exact
`xsd:integer` datatype and lexical value from the independent HDT reference.
For HTTP it also required status 200 and the SPARQL JSON media type. Embedded
row counters had to match decoded lengths.

The private reducer restored the original identifiers before comparison.
Its reconstructed paired TSV matched the private file byte for byte.
Every original registered metric matched, with absolute or relative tolerance
of `1e-12` for floating-point values. The public version substitutes anonymous
labels before reduction. Its JSON uses nine significant digits for floating
point values while preserving integer counters exactly.

**Public verification stops at the anonymized receipts.** It reproduces the
schedule, recorded pass and agreement counts, pairings, timing statistics,
resource accounting and published tables. Regrading the answer bytes or
checking capture authenticity independently requires the restricted inputs.
The digest list guards against drift when its own digest comes from a trusted
copy. It is not a digital signature.

## File guide

All `*_ns` durations are nanoseconds. Event times use a common monotonic origin
at campaign start. All `*_B` sizes are bytes. A dash means inapplicable.

| Receipt | Meaning |
|---|---|
| [services.tsv](receipts/services.tsv) | Service order, scope clocks, return codes, disk observations before launch and before scratch cleanup |
| [workers.tsv](receipts/workers.tsv) | Chronological worker numbers, attempts, waits, readiness, memory, CPU, block and fault counters |
| [memory.tsv](receipts/memory.tsv) | Cgroup before and after each service, plus before, live and after each process. File and anonymous memory columns are bytes. |
| [cache.tsv](receipts/cache.tsv) | Every scan interval and resident pages per file. `stock` is V5 and `offsets` is compact. |
| [passes.tsv](receipts/passes.tsv) | Sweeps per worker, total request and drop times, response bytes, accepted rows, recorded agreements and serialization changes |
| [calls.tsv](receipts/calls.tsv) | Worker, zero-based pass (0 fresh, 1 repeat), ordinal and anonymous label, exposure, request and drop times, transport and agreement flags |

For each call `ok` means the recorded transport succeeded and `verified` means
the independent private comparison passed. The `changed` bit compares actual
serialized bytes by digest to the first returned body of the same registered
case. All 45,504 bits are zero. This last observation is stronger than equality
of unordered bags within this run, but does not imply that SPARQL guarantees
that byte order in future runs.
