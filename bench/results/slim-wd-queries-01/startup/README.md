# The stock WDBench process ran out of memory during startup

**One embedded Rust process started. It was killed before readiness. No query ran.**
This was the clean release on the stock V5 image of 1,253,567,798 triples. The
controller required optimizer statistics at startup. Neither compact-directory
configuration ran. HTTP never started.

The service reached its 12 GiB memory limit with swap disabled. Its Linux cgroup
recorded one out-of-memory kill. The child exited on signal 9 after 11.324 seconds
from launch through collection of its exit status. The entire protected attempt
lasted 20.071 seconds, including cache preparation and cleanup. **Neither duration
measures query latency.** There are no answers, correctness comparisons, speed
ratios or throughput estimates from this registration.

## What stopped

| Registered cohort | Requests per pass | Planned processes | Processes started | Planned calls | Skipped | Blocked | Verified answers |
|---|---:|---:|---:|---:|---:|---:|---:|
| Mini, original SELECT queries | 36 | 72 | 1 | 5,184 | 288 | 4,896 | 0 |
| Counts, transformed single triples | 280 | 72 | 0 | 40,320 | 0 | 40,320 | 0 |
| Total schedule | | 144 | 1 | 45,504 | 288 | 45,216 | 0 |

A job assigns one implementation to one block of one cohort. The first job
reserved two APIs, a cold process and a reopened process per API, and two passes
in each process. All 288 slots in that job were marked skipped. Only 72 belonged
to the launched child. The other three process records are preflight cancellations.

The protocol stopped at the first failure. The remaining 35 jobs were blocked.
The audit recorded 37 errors, comprising one incomplete campaign, one failed job
qualification and 35 jobs with no output directory. There was **one failed service**
and zero request timeouts. Converting unattempted slots to wrong answers or
timeouts would misstate this result.

The full 2,658-query corpus and an optional 482-query original panel were outside
this registration. The 280 transformations changed the projection to a scalar
count. They must stay separate from original WDBench completion statistics.

## Evidence for the diagnosis

| Recorded event | Observation |
|---|---|
| Prelaunch residency | Zero resident pages on both six-file images after targeted eviction |
| Child launch | Clean owned-result Rust helper, stock V5, four requested Rayon threads and 1,024 MiB cache |
| Last worker stage | Waiting for the combined open and statistics marker, no active request |
| Child peak RSS | 12,843,577,344 bytes |
| Cgroup peak and configured limit | 12,884,901,888 bytes each |
| Change in `memory.events` | `max` +702, `oom` +3, `oom_kill` +1, `oom_group_kill` +0 |
| Wait status | Raw 9, decoded exit −9, no child stdout or stderr |
| Recovery of final state | Post-launch residency check interrupted. Statistics file status unknown. |

The [cgroup samples](receipts/cgroup.json) show only the controller before
launch, the controller and child during startup, and only the controller after
the wait. All OOM counters were zero through the live observation. One kill
appeared by the next sample. The child died on SIGKILL. The controller recorded
receiving SIGTERM and sending SIGTERM during cleanup. A separate Linux journal
check reported the OOM kill. The replay uses the cgroup and process receipts alone.
The raw journal is outside this packet.

**The exact allocation is unknown.** The stock embedded path normally builds
statistics for a fresh wrapper. That work can retain many per-subject and
per-predicate structures outside the block cache. It is a plausible source of
pressure. The only readiness marker covers both opening the snapshot and
finishing statistics. The capture contains no intermediate marker or allocation
profile to locate the failure within that interval.

The [separate storage study](../../slim-directories-01/billion/README.md)
reported 385,256,902 fewer logical bytes for the compact image. It also reached
the service memory limit during import and verification, with zero OOM kills.
The difference between hitting a limit and a recorded kill matters here.
This startup failure supplies no evidence for the relative query cost of
the two images.

## Verify offline

Run from this folder with Python 3.12 or 3.14 and the standard library. These
checks read the sanitized receipts without starting TripleLight.

```sh
python3.12 -IBS -Werror verify.py
python3.12 -IBS -Werror tests.py
```

For a breakdown by block, implementation, API, startup condition and pass, or
to compare image and executable digests with the neighboring public release,
run the additional checks below.

```sh
python3.12 -IBS -Werror verify.py --by-cell
python3.12 -IBS -Werror verify.py --prior ../../slim-directories-01
```

A successful verification confirms the record of the failure. The replay
returns `query_metrics` as null. The [method and timeline](METHOD.md) explain
the enrollment, clocks, pressure counters and privacy boundary. Any later
statistics-disabled experiment changes the startup contract and must keep its
own registration and results.
