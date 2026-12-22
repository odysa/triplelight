# FIFO window results and failure audit

**Keeping only cursor heads saved eight reserved bytes per lane.**
It did not make ID retrieval free. The extra indirections can exceed
the saved bytes by two orders of magnitude when a chain or a long
gap walk repeatedly reuses a small scratch allocation. The new
arm remains opt-in. The [registration](runtime-window-plan.md)
defines the two panels, owner-addressing proof, separate access counts
and quota checks.

## The first launch failed its denominator check

Revision `9639c77f4a199e58e18f23f6a7be70d6fc1bee64` included the
new counters and policy setup but left the original loops over 13
and seven arms. The shallow worker reported 15,444 calls instead of
51,084. Ticket 14 was an owned disabled control instead of the
registered raw-ID singleton count with a window. The supervisor
rejected the order, and the deep worker did not start. The
[rejected launch receipt](../bench/results/runtime-accounting/flow/window-failed.json)
records the observed and expected counts, first mismatch, binary
identity and full trace digest. Every row is exactly reconstructible
by appending two tab-separated zeros to the corresponding old shallow
row. The failed run contributes no completed panel.

Revision `8862647107fb48b04ba4d148aaebe8f0e3e7c5e7` repaired the
test harness's arm lists and added non-ignored tests checking the
lists and order. The execution engine, preregistered matrix and
Python model were unchanged. The measured integration test binary
had SHA-256 `24200264167b9fdf09f1d1d94a4f686af479be3fbde0f6a97d6af0436b013ffe`.
Two complete launches gave byte-identical ordered [shallow](../bench/results/runtime-accounting/flow/window-shallow.tsv.gz)
and [deep](../bench/results/runtime-accounting/flow/window-deep.tsv.gz)
traces and the same [summary](../bench/results/runtime-accounting/flow/window-summary.json).
Each took two sequential processes under Rust 1.100.0. The repeat
checks reproducibility and adds no new observations to the denominator.

## Findings

Of 58,644 registered calls, 56,696 completed with the independently
predicted typed bag and 1,948 hit the query memory limit. All
19,756 repeated historical calls were identical to their archived
records in every common column. Every new activation, traversal,
owner read and directory count matched the model. Both delivery
paths gave equal aggregate counters. The paired tables use the IDs
calls, counting each scheduled graph and arm once. Neither interface
is a statistical replicate.

### Shallow probes

All 51,084 calls succeeded. For each membership index, the 594 graphs
and ten batched schedules give 5,940 comparisons of window storage to
the same copied-owner schedule. Query reservation peaks fell in
4,980 and tied in 960. The 960 tied calls found a witness and ran
the fallback. Charged work was identical in all 5,940 comparisons.
The extra owner and directory accesses below are deliberately reported
separately. The values agree between the two membership indexes.

| Batch rule | Graphs | Non-anchor owner reads | Directory probes | Above 1/8 | Above 1 | Above 8 |
|---|---:|---:|---:|---:|---:|---:|
| Scalar singleton groups | 594 | 98,556 | 1,590 | 594 | 423 | 220 |
| Aligned singleton groups | 594 | 46,266 | 1,590 | 594 | 413 | 51 |
| Always omit when eligible | 594 | 44,398 | 1,590 | 594 | 380 | 49 |
| Calibrated seed 0 | 594 | 43,088 | 1,590 | 594 | 380 | 49 |
| All ten schedules | 5,940 | 603,149 | 15,900 | 5,940 | 3,989 | 1,005 |

The final three columns count strict excesses of owner reads plus
directory inspections per saved scratch byte at three registered
thresholds. These are gross extra accesses. The metric does not
estimate actual cache misses or time. The single largest owner-read
count was 1,033 in the scalar singleton rule. The choices that moved
fewer owners during gap traversal were less sensitive to eliminating
cached IDs. The result depends on the chosen workloads and schedules.

### Deep probes

The 28 graphs at 15 limits give 420 calls per arm per interface.
Across both paths and all nine arms, 5,612 of 7,560 calls succeeded.
The serial count and aligned schedules had matching totals on these
single-center shapes. This generated panel includes no real WDBench request.

| Index | Schedule | Success | Memory limit | Empty | Witness | Workspace | Work cutoff | Vertex cutoff |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| None | Off | 288 | 132 | 0 | 0 | 0 | 0 | 0 |
| Tiers | Serial count or aligned, each | 314 | 106 | 98 | 98 | 184 | 32 | 8 |
| Tiers | Copied | 292 | 128 | 36 | 36 | 308 | 32 | 8 |
| Tiers | Window | 300 | 120 | 64 | 64 | 252 | 32 | 8 |
| Linear | Serial count or aligned, each | 332 | 88 | 178 | 178 | 28 | 32 | 4 |
| Linear | Copied | 310 | 110 | 116 | 116 | 152 | 32 | 4 |
| Linear | Window | 324 | 96 | 150 | 150 | 84 | 32 | 4 |

Windows recovered eight answers with tiers and fourteen with the
linear frontier, losing none against the copied controls. Those
controls hold 128 scratch bytes for eight lanes. Windows hold 64.
Each serial schedule still completed more requests than its batched
counterpart. Under the normal 32 MiB quota all arms completed every
request, including the previously observed work cutoffs by fallback.

| Index | Work lower / equal / higher | Peak lower / equal / higher | Owner reads | Directory probes | Above 1/8 | Above 1 | Above 8 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Tiers | 0 / 112 / 308 | 184 / 42 / 194 | 559,747 | 404,878 | 216 | 135 | 110 |
| Linear | 0 / 268 / 152 | 240 / 180 / 0 | 863,917 | 487,570 | 334 | 237 | 182 |

A smaller scratch grant leaves room to visit more vertices before a
cutoff or proof. This explains the extra charged work. With 24-byte
tiered entries a 64-byte saving can be consumed by three additional
entries costing 72 bytes. For the 16-vertex chain miss at a 239-byte
quota both tiered policies ran out of workspace and failed in the
fallback. The copied arm stopped at 224 bytes and 29 work units.
The window arm reached 232 bytes and 41 units. Linear entries divide
the 64-byte difference evenly, and no paired peak increase occurred
on that index in this panel.

For the expanded 4,097-vertex chain miss, the linear window needed
8,193 owner reads and 8,203 directory inspections, against a saving
of 64 scratch bytes. The fan of the same size used the same number
of owner reads and only 523 directory inspections. The chain
repeatedly sees a single available owner. Keeping a wide scratch
grant across its expansions has little justification. The fan can
amortize discovery across eight ready owners at a time.

## Reproduction and limits

The [full registered commands](runtime-window-plan.md) use the ignored
integration workers. Replay the archived diagnostics from the repository
root with

```sh
python3 -B -m unittest bench.vldb.component_flow.test_window
python3 -B -m bench.vldb.component_flow.window replay
cargo test --locked -p triplelight-exec --lib join::support_guard
cargo test --locked -p triplelight --test spill component::
ci/deslop.sh
```

All shapes are generated. The reservation ledger excludes fixed
metadata, store residency, compiler temporaries, allocator overhead
and the verifier. The access count does not price rank arithmetic,
lane scans or locality. No HTTP, end-to-end throughput, isolated
latency or production-default claim follows.
