# Mandatory-component diagnostics

## Registered synthetic panel

Worker, registration and controller revision
`379c1e3e17d53a8d5b894cc3c9511d9e0f5fa287`,
binary SHA-256
`7fd843bd09f43832c2c585f06d5ac7270be1dde289e222144c5dd8c2e79087bb`.
The [registered experiment](runtime-component-plan.md) used
[the original component gate](runtime-component.md), a 32 MiB
nonspilling operator budget, two passes and both embedded result paths.
The second pass reversed policy order. The [per-attempt stream](../bench/results/runtime-accounting/component/synthetic.json.gz)
and [summary](../bench/results/runtime-accounting/component/synthetic-summary.json)
contain all 352 tickets. All 352 produced the independently predicted
typed answer bag. All 22 child processes started and exited cleanly.
There were **no baseline failures to recover** in these fixtures.

| Arm | Calls | Empty proofs | Witnesses | Work cutoffs | Typed | Total admitted bytes |
|---|---:|---:|---:|---:|---:|---:|
| Off | 88 | 0 | 0 | 0 | 88 | 152,282,752 |
| Scalar | 88 | 52 | 24 | 12 | 88 | 1,645,872 |
| Aligned | 88 | 52 | 24 | 12 | 88 | 1,645,872 |
| Tiny | 88 | 24 | 24 | 40 | 88 | 1,081,072 |

Each fixture-arm pair gave identical typed digests and counters in
the four calls across passes and delivery paths. The table therefore
describes a fixed workload with repeated checks. The tiny arm limits
the walk to 16 vertices and 64 work units. Scalar and aligned permit
4,096 vertices and 65,536 work units. All witnesses and work cutoffs
fall through to ordinary evaluation. A work cutoff is an unsuccessful
speculation, even when the original query then completes.

Total admitted bytes count all successful reservation grants. They
are neither concurrent memory nor process RSS. Each arm materialized
32,896 rows in the recorded ledger. There was no spilling, retained
reservation, residual temporary file or cleanup error. The largest
worker `ru_maxrss` was 25,296,896 bytes on Darwin arm64, with 16,023
minor and zero major faults summed over processes. These statistics
include startup, snapshot loading, both passes, response handling and
exit. No per-query RSS, first-row latency, HTTP or clock result can be
derived from this shared-host diagnostic.

## What the quota and ordering controls reveal

The following are **per invocation**. The work unit is one dictionary
lookup, seek, exact prefix count, visited-slot probe or initialization
of at most 64 words. It excludes work in the fallback evaluator.
A count and a seek can have different costs in an actual index.

| Fixtures | Scalar work | Aligned work | Aligned result |
|---|---:|---:|---|
| Gap, reversed | 523 | 13 | Empty |
| Fragmented | 523 | 523 | Empty |
| Missing free leaf | 1,035 | 1,035 | Empty |
| First, duplicate | 12 | 12 | Witness |
| Last | 522 | 14 | Witness |
| Direct | 10 | 10 | Empty |
| Depth 16, 17 | 83, 89 | 83, 89 | Empty |
| Depth 4,096 and 4,097 | 65,536 | 65,536 | Work cutoff |
| Work 16,380 | 65,531 | 65,531 | Empty |
| Work 16,384 | 65,536 | 65,536 | Work cutoff |

Only six of 22 fixtures improved their logical work with alignment.
The fragmented and reversed cases differ by the fixed-clause order.
A succession of one-step gaps can hide a long gap. Aligned leading
seeks totaled 166,760 against scalar's 172,872. The corresponding
scalar count total was 407,560, while aligned used 133,128 counts
and 268,320 spoke seeks. Total measured work fell from 1,074,524
to 1,062,300. These totals include capped walks, and neither arm
changed the set of completed proofs.

Both full arms decreased peak reserved bytes on 13 fixtures, tied
on seven and increased it on two. The direct large empty case fell
from 18,875,136 bytes to 6 bytes of recorded peak. It accounts for
much of the aggregate savings. The duplicate large case preserved
2,048 answer rows and the 65,536-byte baseline peak. The two long
cycles **regressed** from 800 to 98,280 bytes at peak, with no
proof. Both stopped at vertex 3,924. The 65,536 units comprised
53,626 visited-slot probes, 7,848 closure seeks, 3,924 leading seeks,
130 initialization blocks and eight lookups. The work budget fired
before the vertex cap. The tiny arm sometimes admitted fewer bytes
by abandoning expensive speculation sooner. These failures motivate
separate checks of cursor ordering and visited-frontier storage.

## Reproduction

Use the [registered build and raw collection instructions](runtime-component-plan.md).
The synthetic receipt omits random openings and retains every query
digest and validated result digest. The gzip wrapper is lossless.
The archive can be checked directly from the repository root.

```sh
w=bench/vldb/wdbench
a=bench/results/runtime-accounting/component
python3 -B "$w/component_verify.py" replay "$a/synthetic.json.gz" --output "$a/synthetic-summary.json"
```

Re-running on another machine may change the process metrics. Verify
each new stream against its own summary and compare logical results
and typed digests separately.
