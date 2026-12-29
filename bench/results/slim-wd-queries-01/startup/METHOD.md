# Registration, failure accounting and evidence

## What was planned

This was a single-client Linux comparison on the mapped WDBench graph
`derived-55-v1`. The graph has 1,253,567,798 triples. All scheduled jobs used
one frozen boot and eight visible CPUs. The collector checked the binaries
and both complete image inventories before registration.

| Label | Binary | Image | Additional setting | Outcome |
|---|---|---|---|---|
| S | Clean release | Stock V5 | None | First embedded startup killed |
| O | Revision 5 | Compact offsets | None | Blocked |
| R | Same revision 5 | Same compact image | `TL_SLIM_RANGES=1` | Blocked |

The S process used the standard embedded database path with optimizer
statistics enabled. It requested four Rayon threads and a 1,024 MiB cache.
Those were experiment controls. Neither is a whole-process memory bound.
The R/O comparison would have isolated requesting range reuse. O/S and R/S
would have changed both the reader and the storage layout. No comparison
was possible. The [previous synthetic query study](../../slim-directories-01/revision5/README.md)
used different data and contributes no timing or answers here.

### Cohort boundaries

The private source contained 2,658 normalized SELECT requests. The earlier
reference ledger covered 1,249 originals, including 1,065 direct Jena
references. No original query used a written COUNT projection. A written
candidate for a predicate–object lookup binds the predicate and object
and leaves the subject variable. These are syntactic categories. A query
can contain such a pattern without physically reading that index.

| Cohort | Size | With mandatory candidate | Oracle for planned calls | Status |
|---|---:|---:|---|---|
| Full original corpus | 2,658 | 1,394 | Separate corpus protocol | Outside registration |
| Natural original pool | 482 | 422 | Mapped Jena result bags | Outside registration |
| Mini subset | 36 | 32 | Mapped Jena result bags with types and multiplicities | Registered |
| Transformed counts | 280 | 168 | Typed integer from independent HDT subject scans | Registered |

The natural pool included Jena-verified originals with written candidates
and all Jena-verified single triples. Mini selected small, previously verified
answers across posting-length and repetition strata, with additional linked
cases. Its 26 single patterns, five multiple patterns, three OPTIONAL forms and
two path queries would have produced 17,258 reference rows per pass. Historical
answer availability can bias selection. The 280 count tasks replaced only the
projection of each original single-triple request. The oracle for each expected
one integer. Counts include 112 controls without a mandatory candidate.

The [study receipt](receipts/study.json) records forecasts separately from
the [actual audit](receipts/audit.json). The optional natural pool had an
excluded, cold-only estimate of 34,704 slots requiring 22,085,082,144 body
bytes. The campaign budget was 5 GiB. The registered two-cohort schedule,
including reopens, projected 750,496,396 bytes with file rounding and
administrative allowances. These forecasts are neither measured answers
nor a temporary-disk high-water mark.

### Matched schedule

The six rows below applied first to mini and then to counts. Each adjacent
pair reversed the implementation and request orders. Every implementation
occupied every launch position once under each leading API. Each directed
neighbor occurred twice. API lead and reversal direction were partly
confounded.

| Zero-based block | First API | Arm order |
|---:|---|---|
| 0 | Embedded | S O R |
| 1 | HTTP | R O S |
| 2 | HTTP | O S R |
| 3 | Embedded | R S O |
| 4 | Embedded | O R S |
| 5 | HTTP | S R O |

Each registered cohort had 6 blocks × 3 implementations × 2 APIs × 2 startup
conditions = 72 planned engine processes. The two passes were fresh and
repeat in a single process. Each API had its own cold process and a separate
reopen process intended to inherit resident pages. A cold admission required
zero observed source pages immediately before launch. Opening and computing
statistics could warm later calls. There was no per-request cold guarantee.

The owned-result Rust helper would time execution through traversal and
record destruction separately. The HTTP plan included connection setup
through draining the response body. Both required startup readiness before
the first request. The controller budgeted 320 seconds for readiness, 60
seconds per request and 900 seconds per worker. The response cap was 32 MiB.
The external scorer also limited answers to 100,000 rows. No request clock
started.

The [assignment ledger](receipts/assignments.tsv) records all 36 planned jobs.
Only the first has an entered service. The [four attempt records](receipts/attempts.tsv)
for that service distinguish one launched child from three preflight records.
Fresh and repeat columns each contain 36 skipped slots in every record.
The verifier expands the plan to 288 pass-level cells. This number happens
to equal the skipped query count. The units differ. The audit's `started`
counts entered jobs, `observed_workers` counts engine processes and
`not_started` counts blocked request slots.

## What happened

All elapsed values use the recorded monotonic clock relative to the
supervisor start. The [chronology](receipts/chronology.tsv) preserves
integer nanoseconds. These are controller observations and bounds on
event order. They do not timestamp the exact instant of the OOM kill.

| Seconds | Recorded point |
|---:|---|
| 0.000000 | Supervisor starts |
| 0.001993 | First service dispatch |
| 0.153151 | Protected arm begins |
| 0.261849–1.870608 | Initial file residency scan |
| 1.870827 | Targeted eviction begins |
| 6.861809–7.780628 | Readback scan |
| 7.780639–8.727019 | Final prelaunch scan |
| 8.728341 | Clock starts immediately before process launch |
| 8.729199 | Child observed, executable and resource controls checked |
| 20.051929 | Elapsed time recorded after the child was reaped |
| 20.051966 | Observer starts postchecks |
| 20.223950 | Protected arm ends |
| 20.303990 | Service receipt ends |
| 20.306022 | Final campaign record |

The first [residency scan](receipts/residency.tsv) saw 841,387 resident
4 KiB pages for stock and 2,177,322 for compact. One round of targeted
eviction preceded two zero-page observations on both images. This check
covers only those twelve files. It does not measure hardware caches,
filesystem metadata caches or overall host activity.

Landlock write confinement, inherited protection, a write-denial canary
and no-new-privileges were recorded. The supervisor found no competing
source matches in its checks. The [file notification sequence](receipts/notifications.tsv)
records six stock opens with mask 32 and six closes without write with
mask 16. The manifest closed before the backing files. There is no second
manifest open in the observed sequence. No compact member appears. The
postcheck was interrupted before both the final residency measurement
and the statistics-file check. The access and transport gates stayed
false. The notification drain cannot establish complete postconditions,
physical read counts or a missing statistics file.

### The cgroup evidence

The controller sampled the same protected unit before eviction, with the
child present and after waiting for the child. An earlier unit-entry sample
is retained as well. The cgroup's 12 GiB cap included the controller and
file cache. The swap cap was zero. Process counts refer to the observed
members at each sample, not continuous tracking.

| Sample | Processes | Current bytes | Peak bytes | max | oom | oom_kill | oom_group_kill |
|---|---:|---:|---:|---:|---:|---:|---:|
| Entry | 1 | 17,272,832 | 18,571,264 | 0 | 0 | 0 | 0 |
| Before eviction | 1 | 18,059,264 | 18,571,264 | 0 | 0 | 0 | 0 |
| Child present | 2 | 18,595,840 | 18,857,984 | 0 | 0 | 0 | 0 |
| After wait | 1 | 21,020,672 | 12,884,901,888 | 702 | 3 | 1 | 0 |

The replay subtracts the live sample's counters from the after-wait sample.
`max` counts pressure at the limit and `oom` records OOM events. The kill
count comes from `oom_kill`. The three OOM events accompanied a **single
kill**. The observed controller survived and the only observed engine
child ended on signal 9. The [wait record](receipts/service.json) shows
a raw wait status of 9. Its `signals_sent` field lists the driver's cleanup
signals, not the kernel's reason for exit. The controller received signal 15
and its cleanup routine sent SIGTERM. No driver SIGKILL appears. The
supervisor recorded no deadline or disk stop.

The launch-through-wait interval was 11.323587727 seconds, within a
20.070799089-second protected interval. The peak child RSS was
12,542,556 KiB × 1,024 = 12,843,577,344 bytes. Child user and system CPU
were 26.268236 and 41.869340 seconds. These counters can exceed elapsed
time when several threads work concurrently. The 2,476,672 input blocks
are operating-system accounting units. They do not establish how much of
the SPO order was scanned. After-wait anonymous and file counters describe
surviving state. They cannot reconstruct the composition of memory at the
peak. Peaks from different instruments need not be simultaneous.

The worker stage named `ready` means waiting for a marker. Neither the
marker nor a request start was observed. The clean helper waits for
snapshot open and optimizer statistics before its first progress line.
Uncached statistics construction can retain sharded state across a
scan, including subject identifiers, characteristic sets and per-predicate
summaries. That mechanism is a hypothesis. The trace does not isolate a
scan, allocation or execution phase within readiness.

### Failure propagation

Both cold and reopen batches failed protocol verification. Their individual
slot records were all skipped, with no body, answer digest, row count or
query duration. The transport check was invalid. The service, supervisor
and final audit each returned status 1. The first job had a sealed failure
receipt but did not qualify. The remaining 35 assignments had no job
directory. No observational pairs or latency table were admitted.
No retry, replacement or resume is included.

## Replay boundary

The public verifier checks nine sanitized receipts against an independently
pinned checksum manifest. It derives event deltas, checks resource limits,
reconstructs enrollment, balances, slot outcomes and trace chronology, and
rejects contradictory observations. The optional prior check compares the
four release binary digests and twelve image member lengths and hashes with
the sibling release. It reads previously published inventories, without
opening the original graph.

The private extractor first matched the compressed capture digest and all
127 regular members against the staged evidence. It checked the plan,
frozen input chain, program identities, within-boot consistency, request
orders and hashes, service receipt, final failure record and audit. It
checked all 288 skipped slots before aggregation. The public receipts retain
aggregate commitments and omit source texts, individual request identifiers
and digests, absolute clocks, machine identifiers, boot digest, process
numbers, tracebacks and journal lines. The commitment binds bytes. It
supplies neither an independent timestamp nor a way to re-read private
evidence from this public release.
