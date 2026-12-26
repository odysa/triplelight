# WDBench under four Linux memory caps

**104 of 236 attempted queries matched the independent V3 reference.**
The remaining 132 consisted of 117 engine memory refusals and 15 worker
OOMs. There were no typed disagreements, timeouts or output caps. These
counts include separate, deliberately overlapping panels and conditional
cache reruns. They do not estimate completion across WDBench.

The embedded Rust worker used the [W1 binaries and settings](../wd-linux-full-01/README.md)
on the same [1,253,567,798-triple mapped snapshot](../wd-linux-import-01/README.md).
A is the stock worker. P requests paid pivots, product anchors, automatic
SIP, frontier handoff and meeting. A and P are different revisions.
This contrasts the whole treatment. A setting alone cannot prove activation.

## Replay offline

Use Python 3.11 or newer in the repository root. The CLI checks the
[archive](panel.json.gz) against the pin below and compares the recomputed
[summary](summary.json) byte for byte. No private data or worker is required.

~~~bash
w=bench/vldb/wdbench
d=bench/results/wd-linux-memory-01
export PYTHONPATH="$PWD:$PWD/$w"
python3 -B -W error -m bench.vldb.wdbench.memory_panel \
  "$d/panel.json.gz" "$d/summary.json" \
  --sha256 e821a2fd44047cbb1c2bccb658946ec0e8abd83dcbb69afbbd4b546372ce919a
python3 -B -W error -m unittest "$w/memory_panel/test_replay.py"
~~~

The [reviewer](../../vldb/wdbench/memory_panel/replay.py) reconstructs
the V3 typed bags from the existing independent receipts. It restores
the interface and recomputes the comparison label before verifying the
original sample stream, worker stream and coverage hashes. It replays
the assignment order, per-file page counts, cgroup lifetimes, exit reasons,
eligibility and joins. The pinned source inventory covers all 222 original
files, including private records represented only by their checksums.

## Protocol

Each launched slot used a separate service and four Rayon threads. The
worker cgroup had swap disabled and group OOM killing enabled. Its memory
cap changed independently of the 1,024 MiB query budget. Main and tail
used a 6,144 MiB cache target, intentionally above the two smallest caps.
The target does not measure resident bytes. Startup allowed 300 s.
The 60 s query deadline had 2 s transfer grace. Output limits were
100,000 rows and 33,554,432 bytes.

The [registered order](../../vldb/wdbench/memory_panel/protocol.py)
uses 12, 8, 4 and 2 GiB for main, alternating AP and PA. Fallback reverses
each within-cap order. Tail runs from 2 to 12 GiB, alternating AP and PA.
No new slot was admitted after the 1,500 s cutoff. No eligible slot was
missed. The service windows did not overlap.

* **Main** covers [11 earlier A refusals](../../vldb/wdbench/paired_cases/reference-limits.json)
  at each cap for both workers, giving 88 assignments.
* **Fallback** runs both arms with a 256 MiB cache only if either main
  arm had a worker segment ending in OOM with both a local OOM event
  and a kill. Only 4 and 2 GiB qualified, adding 44 assignments.
  The four skipped slots remain in the archive.
* **Tail** covers [13 post-selected IDs](../../vldb/wdbench/paired_cases/ids-tail.json)
  for 104 assignments. Three IDs are also in main. The original selection
  included ten common matches and three P gains.

All 20 launched slots began with zero resident pages in the six store
files after targeted eviction. This is a file-cold observation at panel
entry. Later requests inherit worker and cache state until a restart.
The 34 worker lifetimes include 15 stopped for OOM. The sum of kernel
oom_kill counters is 30, so counting that sum as failed queries would
double-count failures. Peak memory includes charged file pages. No
worker supplied a read-byte counter.

## Outcomes and regressions

A matched 0/11 and P matched 3/11 at every main cap. The same counts
held on fallback. There are no shared main answers to time. Lowering
the cache changed three A outcomes from worker OOM to engine refusal,
one at 4 GiB and two at 2 GiB. It added no verified result for either arm.

Tail timings sum signed P minus A differences in seconds on **shared
verified answers within that cap**. Negative sums favor P. The embedded
clock and request wall clock are separate.

| GiB | A matches | P matches | Shared | P faster / slower | Embedded Δ s | Wall Δ s |
|---:|---:|---:|---:|---:|---:|---:|
| 12 | 10 | 13 | 10 | 4 / 6 | −25.329 | −25.344 |
| 8 | 10 | 13 | 10 | 4 / 6 | −22.882 | −22.851 |
| 4 | 10 | 12 | 9 | 5 / 4 | −39.280 | −39.360 |
| 2 | 8 | 10 | 6 | 4 / 2 | −23.890 | −23.889 |

At 4 GiB P lost c2rpqs/427 to OOM. At 2 GiB it lost c2rpqs/528 and
c2rpqs/230 relative to A. At that lower cap c2rpqs/427 completed on
P's fourth worker following three earlier stops. The data do not support
a monotone memory threshold. Only five tail IDs matched on both workers
at every cap. On this further selected set, the embedded totals changed
by −25.392, −25.653, −25.714 and −26.608 seconds in descending cap order.

## Evidence boundary

The [projector](../../vldb/wdbench/memory_panel/project.py) verifies
the retained source inventory, settings, W1 boot match and store file sizes
before stripping host identifiers, paths and logs. A custodian can
regenerate the projection with --project and a private campaign directory
instead of --sha256, using two fresh output paths. The archive stores
only relative monotonic windows for the two probes and service, per-file
resident page counts, normalized samples, worker counters and commitments.
Public replay relies on the projection for the machine identity check
and cache observations. It cannot independently inspect the original
host, prove isolation or rehash its snapshot. One ordered boot with
post-selected IDs and conditional reruns cannot establish repeatability
or separate host drift, order and restart effects.
