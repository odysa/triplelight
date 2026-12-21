# Which adjacency operations make competitive joins faster?

Reusing a decoded frame improved latency on a synthetic reachability
workload. Forcing the engine to read packed columns on every eligible
probe was expensive. Restricting packed access to continued postings
removed most of those reads but still lost to decoded reuse. The fastest
combination on embedded Rust also regressed at the HTTP p99. Keep all
selectors [opt-in](crj-frames.md#scope-and-independent-switches).

## Same-boot experiment

The [driver](../bench/vldb/crj/frame_trial.sh) compared
`b1cd61742410ef7091eccb44d303fef59f0ec731` with
`f036c2c3f05fa53712a07513bda12cd031414a6b` on one GCP `n2-highmem-4`
boot. The older executable built and verified one common store of
177,152 triples. Each executable used four Rayon threads, a 512 MiB
cache and a 60 s timeout. This run did not limit the process with a
cgroup. The two interfaces ran separately. Workers start fresh. The
driver does not clear OS caches. The [measured build hashes](../bench/results/crj-frames-gcp/provenance.json)
refer to these historical revisions. The release also handles later
schedulers and bypasses the packed cursor on V6 files, which have a
different codec. These measurements cover the V5 store only.

The [generator](../bench/vldb/crj/workloads/frame_cases.py) crosses
12 families with widths 512, 4,096 and 16,384. Each family fixes a
different demand or adjacency pattern. Its independent closure code
supplies typed solution bags with duplicates. This is a test of
selected mechanisms. The suite does not estimate their prevalence
or performance on WDBench. Separate [real-graph observations](crj-frames.md#local-controls-and-negative-results)
cover four derived scalar queries.

Of 12,960 requests including diagnostics and warmups, 12,872 completed
and matched the fixture. The remaining 88 hit the 1 MiB query budget.
At that budget, on each interface, the historical main and disabled
arms each lost six of 36 cases. Plain meeting and each of the seven
frame arms lost the same four cases. They completed `span-meet-16384`
and `woven-hit-16384` beyond the ordinary engine. Each of these eight
search arms attempted fallback on five cases, finishing only
`span-mixed-16384` that way. The exact status and fallback sets are in
[effects.json](../bench/results/crj-frames-gcp/effects.json).

Every arm completed all 36 cases at 32 MiB. Timings use that budget
alone. Two rotations each launch one process per arm in forward and
reverse order. Each process visits every case once for warmup and
three times for timing, for 432 timed requests per arm and interface.
For each case take the median of the six calls per rotation and then
the median of the two rotation medians. The table gives the geometric
mean of control time divided by variant time across 36 cases. Wins count
faster cases and the last two columns show each rotation separately.
All seven arms use the same candidate executable.

| Change from `frame-control` | Rust ratio | Wins | HTTP ratio | Wins | Rust rotations | HTTP rotations |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| Advance | 1.093 | 29 | 1.072 | 34 | 1.097, 1.088 | 1.080, 1.064 |
| Range | 0.990 | 17 | 0.988 | 12 | 0.989, 0.991 | 0.988, 0.988 |
| Direct | 1.045 | 34 | 1.024 | 26 | 1.050, 1.039 | 1.029, 1.019 |
| Combined decoded | 1.127 | 31 | 1.068 | 29 | 1.134, 1.120 | 1.052, 1.084 |
| Force packed | 0.691 | 12 | 0.764 | 15 | 0.684, 0.698 | 0.755, 0.772 |
| Carry packed | 1.003 | 22 | 0.995 | 17 | 0.994, 1.012 | 0.992, 0.998 |

Combined decoded beat the control in both rotations on 29 Rust and
28 HTTP cases. Omitting each family in turn gives ranges of 1.107–1.141
and 1.060–1.075. Compared with advance alone, the combination scored
1.031 on Rust and 0.996 on HTTP. The design does not isolate the
interaction of direct and range after enabling advance. The next
comparison should keep advance fixed and vary those checks separately.

Plain meeting with the selector unset divided by combined decoded
gives 1.136 on Rust and 1.090 on HTTP. Dividing the historical main
by combined decoded instead gives 2.710 and 2.350, but only 24 wins
on each interface. That comparison changes the whole reachability
algorithm. Automatic admission requires evidence on ordinary workloads
and attention to the losses.

## Tails and throughput

The latencies below are nearest-rank quantiles across measured requests,
in milliseconds. Rust measures embedded evaluation through visiting
result IDs. HTTP runs through the last response byte. QPS uses total
supervisor exchange time, including typed export and pipe transfer on
Rust. Peak is the largest observed process high-water RSS in MiB,
including warmups. Requests run serially. A larger experimental grid
or more concurrent clients could give different results.

| Policy | Rust p50 | p95 | p99 | QPS | Peak | HTTP p50 | p95 | p99 | QPS | Peak |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Historical main | 3.245 | 773.171 | 2083.768 | 11.36 | 44.73 | 3.950 | 776.395 | 2052.036 | 11.39 | 90.94 |
| Disabled | 3.262 | 770.392 | 2084.004 | 11.34 | 44.70 | 3.974 | 778.361 | 2097.141 | 11.23 | 90.46 |
| Plain meeting | 1.438 | 5.747 | 6.075 | 406.88 | 36.92 | 1.974 | 7.039 | 8.993 | 315.82 | 100.66 |
| Frame control | 1.423 | 5.621 | 6.089 | 408.90 | 36.95 | 1.922 | 6.644 | 7.009 | 330.12 | 100.41 |
| Advance | 1.201 | 4.736 | 5.045 | 449.28 | 36.96 | 1.832 | 6.106 | 6.544 | 351.50 | 100.42 |
| Range | 1.385 | 5.718 | 6.289 | 404.37 | 40.69 | 1.943 | 6.653 | 6.929 | 322.51 | 100.65 |
| Direct | 1.350 | 5.550 | 5.955 | 416.66 | 36.98 | 1.882 | 6.551 | 7.923 | 336.88 | 100.35 |
| Combined decoded | 1.149 | 4.536 | 4.834 | 460.45 | 36.91 | 1.769 | 6.288 | 7.273 | 352.47 | 98.61 |
| Force packed | 2.434 | 13.073 | 13.501 | 235.16 | 32.90 | 2.895 | 13.997 | 14.712 | 207.15 | 100.86 |
| Carry packed | 1.363 | 5.706 | 5.942 | 411.38 | 36.91 | 1.968 | 6.448 | 6.828 | 329.07 | 100.61 |

Combined decoded raised HTTP p99 by 3.76% relative to frame control.
Its five slowest HTTP observations were `span-star-16384` and
`span-inverse-16384` in the same worker, number 12. Rotation p99s were
7.396 and 7.002 ms versus 6.960 and 7.094 ms. Omitting each of the four
matching launch positions in turn keeps the regression three times.
Omitting the second position, which includes worker 12, gives 6.897
versus 7.050 ms. Advance alone decreased p99 in both rotations and
under all four omissions. The full ledger retains all launches. This
sensitivity analysis cannot establish a cause or an independent
replication interval.

## Reconciled work

At 32 MiB the seven instrumented arms had identical ordered demand,
event and proof digests across both interfaces for every case. Each
arm consumed 577,608 events across 9,348 distinct demands summed by
case. Those events included 374,847 returned edges. Advance replaced
366,495 of 577,608 general seeks (63.45%), including 11,439 list
ends. The range check used 160,566 endpoint bounds and 50,961
resident answers on 321,135 questions in the combined decoded arm.
Replacing hash probes alone did not improve the geometric mean.

The maximum CRJ charge with decoded access was 1,705,288 bytes. The
two packed policies charged 4,560 more. Restricting packed reads to
posting continuations reduced attempted loads from 31,685 to 1,298,
while still serving 322,374 advances and 40,445 point checks directly
from packed bytes. Against combined decoded, carry's speed ratios
were 0.890 on Rust and 0.932 on HTTP. The extra lane validation
and unpacking remain costs even after avoiding most reads.

The 32 MiB Rust diagnostics recorded 136.1 ms in scheduler work and
40.8 ms in probes for control, versus 135.1 and 34.7 ms for combined
decoded, 135.7 and 99.4 ms for forced packed and 131.5 and 37.6 ms
for carry. These totals include instrumentation. In particular,
plain meeting without ordered hashing reported 48.3 ms of scheduler
work. All timed runs disable logging and hashing.

## Replay

Use the [Linux driver instructions](crj-frames.md#synthetic-replay)
with the worker revisions above for a fresh run. The frozen replay
regenerates both the graph and its reference answers. It checks every
typed completion, ordering digest and traversal counter, including
correspondence between the two interfaces. It separately reports
outcomes for incomplete and fallback requests.

~~~sh
p=bench/vldb/crj
r=bench/results/crj-frames-gcp
python3 -B "$p/replay_campaign.py" "$r" | cmp - "$r/summary.json"
python3 -B "$p/frame_effects.py" "$r" | cmp - "$r/effects.json"
python3 -B -m unittest discover -s "$p" -p test_frame_metrics.py
~~~
