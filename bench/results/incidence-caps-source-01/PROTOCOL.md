# What the bounded sweeps establish

The experiment used the same numeric stores and public query identities as [the earlier WDBench evaluation](../incidence-wd-01/README.md). A separate collector negotiated the response limits in each worker. Read the corresponding [results](../incidence-caps-01/README.md) with all four denominators present.

| Order | Interface | Layout | Assigned | Issued | Unissued | Sweep outcome |
|---|---|---|---:|---:|---:|---|
| 0 | Embedded IDs | V5 | 2,658 | 2,658 | 0 | Complete |
| 1 | Embedded IDs | SEG | 2,658 | 596 | 2,062 | Monitor error |
| 2 | HTTP | SEG | 2,658 | 107 | 2,551 | Monitor error |
| 3 | HTTP | V5 | 2,658 | 628 | 2,030 | Monitor error |

“Complete” describes reaching the last assignment. Issued requests can still time out, exceed delivery limits or fail validation. A sweep halt records the remaining positions without issuing them. Assign no response times or answer grades to that missing work. Comparing only common successes conditions on delivery by both arms. It cannot recover full-corpus speed or a causal effect of bounded delivery. There is one attempted sequence per arm, with serial requests and no warm repeat.

## Delivery and clocks

[The collector](collector/full.py.in) enrolled `bounded-v1`, pages off, no periodic recycling and one Rayon thread. [The launcher](collector/engine.py.in) sets `TL_SEGMENT_STORE=1` only for SEG. It pins an address-space limit of 12 GiB per worker and disables core dumps. Both modes use 1,024 MiB cache and query memory settings, a 60-second execution timeout and a 62-second transport deadline. Startup has a separate 300-second allowance and the sweep halts on two consecutive failed starts.


- The embedded worker must announce the graph size and both caps in `ready-bounded-v1`. Each reply carries a status, engine nanoseconds, row count or permitted dash, and byte length. Native success timing covers query execution and visiting returned IDs. JSON serialization and pipe transfer are outside that clock.
- The HTTP worker must return exactly one matching `TripleLight-Select-Cap` marker on the startup count and each request. It serves loopback POSTs in disk mode with statistics off and connection close. Its client timer includes request transfer and reading the response. HTTP cap refusals require status 503 and the exact refusal body.
- The exchange clock `wall_ns` surrounds the full pipe or HTTP exchange. The broader `call_ns` can include startup, retirement and typed checking. The sweep clock includes per-request logging and worker shutdown. Do not pool these clocks.

[Frame handling](collector/driver/wdbench/worker.py.in) and [delivery checks](collector/common.py.in) keep the 100,000-row and 33,554,432-byte limits inclusive. A worker-certified row overflow is a lower bound of 100,001 unless the native frame supplies an exact larger cardinality. A confirmed byte refusal certifies at least 33,554,433 bytes. An aborted client exchange with an oversized status supplies no worker certificate. A refusal never counts as a returned answer. Only successful complete payloads can receive typed bag comparisons. The reference cohort consists of 1,249 primary cases, 16 secondary answers, one separate secondary refusal and 1,392 without direct answers. Two primary answers exceed the row cap.

## Monitor scope

[The monitor](collector/monitor.py.in) follows one direct child. It samples at launch, then after roughly 100 ms waits, and once on close. The visible scratch walk counts allocated regular-file blocks as 512 times `st_blocks`, deduplicating by device and inode. The descriptor scan can add files still held open by that process under the designated scratch prefix, including unlinked files. A single descriptor may disappear while being inspected. Such disappearances have their own count. The same tick also checks free space.


An error opening, listing, reading or inspecting a child descriptor can coincide with exit. For a narrow set of errors the collector can accept direct child wait status within 25 ms. If the first poll does not show exit, a later status must be SIGABRT. An exact terminal allocation-failure message can extend this wait to one second when no previous guard or excessive observed scratch intervenes. During extended waits it repeats visible-file and free-space checks after wait requests of at most 50 ms. A message alone cannot establish exit. The public replay checks recorded exit evidence and the allocation count when used. At request entry the driver waits if the monitor has flagged an unresolved decision. The samples do not establish a total order of concurrent events.

An unconfirmed observation produces `monitor_error`. Exceeding 8 GiB of observed scratch or falling below 2 GiB free activates a guard. The monitor can terminate a live child. In the three historical halts the terminal worker recorded a descriptor-directory open error with errno 13, a transport failure and final status −6. Their coincidence does not establish the order or cause of failure. A later status cannot retroactively satisfy the bounded wait. Keep the original halts in all comparisons.

This monitor does not enforce a hard disk quota. It may miss short-lived files, bytes outside the selected directory and other processes. The reported child high-water RSS is the Linux cumulative child maximum for the dedicated sweep process. Combined memory and per-query peaks require separate measurements. File-specific eviction requests and residency snapshots precede each sweep. Startup can repopulate pages. There is no control over device-cache state or interference from unrelated work.

## Source and evidence boundaries

The public worker reconstruction uses staged tree label `b0c7652b516b9849fc7a10ed20bdb91364f18807`. The [deployment record](../incidence-latin-tools-01/worker/deployment.json) binds the historical Linux programs. [verify.py](verify.py) expands the registered source map, checks its deployment digest, and uses the recorded HTTP and IDs binary hashes to regenerate the exact historical public design. A fresh campaign commits to its own program hashes, prlimit executable, environment, store identities and boot.


The historical plan, host identifiers, query text, bindings, detailed logs and private answer file are omitted. The optional result check pins the released design and final receipt, then verifies each of the four original sweep seals and its link to the preceding seal. This validates the historical chain of commitments. It cannot authenticate an omitted plan, independently regrade bindings or prove that the host stayed isolated.
