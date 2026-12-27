# Where direction choice changes WDBench time

Across seven policies, both interfaces returned **the same 1,252 complete answers**.
Four path queries accounted for most of the reduction in verified response time.
For the remaining 1,232 primary matches, all six alternatives took less total time
in embedded Rust and more over HTTP. No policy gained a verified answer.

![WDBench direction policies, four cases and remaining cases in each interface](contrast.svg)

[Latency, throughput and memory](metrics.md) · [Outcome counts and path groups](tables.md) ·
[Per-policy regression IDs](contrast.json) · [Replay instructions](replay.md)

## What completed

Each of 14 passes attempted the same 2,658 queries on a
[1,253,567,798-triple mapped graph](../wd-linux-import-01/README.md).
Every pass had 1,236 typed matches against 1,249 primary references.
All 16 other complete answers agreed with independent supplementary
HDT bags in a separate check. Those 16 remain outside the primary score
and the timing cohort. No complete answer disagreed with another worker
or a supplied reference under the isolated blank-node protocol.

The other **1,406 assignments per pass** have no verified body. In baseline
embedded Rust, 752 hit the memory limit, 645 crossed the row limit, one crossed
the byte limit, five timed out and three exceeded the blank-node protocol.
Baseline HTTP recorded 753 memory limits, 116 row limits, 530 byte limits,
four timeouts and three unsupported blank-node cases. No OOM kill or
other execution error was recorded in any pass.

Row and byte limits can overlap in reality. These outcomes record the
first applicable refusal. The embedded worker can report a row count
before the body arrives. The HTTP client may stop at its byte boundary.
A memory refusal does not imply an operating-system kill.

## Concentration of the effect

The [earlier W1 comparison](../wd-linux-full-01/README.md) identified
`c2rpqs/125`, `/129`, `/132` and `/133` after seeing its results.
We reuse those IDs for a sensitivity check. The main comparison always
includes them. A separate [historical observer](../crj-corpus/summary.json) identified
ten candidate queries in the corpus. Nine reached the common cohort,
including those four. The remaining candidate, `c2rpqs/143`, has 709,993
independent rows, well over the registered limit.

* **Embedded Rust.** With meeting requested, the total on the 1,236 verified
  queries went from 393.302 to 345.518 s. The four queries account for
  38.552 s of the 47.784 s difference. The nine historical candidates
  account for 39.166 s. The median rose from 3.023 to 3.065 ms and
  119 queries took more than 1.5 times their baseline duration.
  Heuristic had a lower total of 344.766 s.
* **HTTP.** Meeting took 320.423 s against 346.757 s. The four contributed
  35.914 s of savings while the rest cost an additional 9.580 s.
  The nine contributed 35.962 s while the other 1,227 cost an additional
  9.627 s. Forward had the lowest total here at 312.053 s.

The two groupings overlap and cannot be added together. These differences
come from one pass per policy and interface, with no dispatch logs in the
timed runs. They cannot isolate the cost of the scheduler, demonstrate an
activation rate or establish a statistically reliable ranking. We retain
CRJ as a specialized candidate for batched reachability.

## Measurement boundaries

The [runner](../../vldb/wdbench/README.md) uses separate clocks.
Embedded Rust covers parsing, planning, execution and visiting ID slices.
HTTP includes a new loopback connection, a POST and reading the full JSON
body. The workers ran serially on one x86-64 Linux boot with eight visible
CPUs and four Rayon threads. Each pass used a 12 GiB worker cgroup with
swap disabled, a 6 GiB cache, a 1 GiB query budget, a 60 s deadline with
2 s grace and answer caps of 100,000 rows and 32 MiB. The source was
`f852799d7b308a8193d610461858b5ba64f0f06b`. Each policy used the same
embedded binary or the same server binary for its interface.

The [sweep order](tables.md) alternated interfaces and reversed policy
order on HTTP. Every sweep started with zero observed resident pages of the
six store files. File pages could warm within the sweep. Embedded Rust used
one worker segment per sweep, HTTP used 531 or 532. Whole-window throughput
charges startup, interruptions and recovery. Comparing the two clock
definitions directly would conflate these costs with different work.

## Verify the release

Run `bash bench/results/wd-directions-01/check.sh` in a full checkout
with Python 3.11 or newer. The checker regenerates the tables and verifies
the figure, individual regressions and all associations with the original
collection index. Use the [collector link](INDEX_LINK.md) and the
[consistency checks](INTEGRITY.md) to interpret the trust boundary.

* The collector index SHA-256 is `b453ac7812612bee7b51547bc7b2769cf01091e9bf4ab9fad23368b3ebd902e4`.
* The release lock SHA-256 is `799976c7848178173d8e31ad53779499723186735d036c7e604e8ccb90923008`.

Keep both commitments independently of the files under test. The public
evidence omits private queries, raw results and graph IDs. It supports
replaying the recorded answers and counters, subject to trust in the
collection and reference procedures.
