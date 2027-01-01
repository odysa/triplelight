# Embedded grouped joins after #832

These local experiments use the [same 29 derived queries](../embedded-star-groups-01/roster.tsv)
and 1,253,567,798-triple Wikidata snapshot as [the preceding study](../embedded-star-groups-01/).
They test the embedded Rust consumer on an Apple M1 Max with eight Rayon threads.
Each full panel uses one persistent process per mode and rotates the execution
order on each query. One request runs at a time. The filesystem cache remains
warm or uncontrolled. Each query has a 2 s deadline and 1 MiB of tracked
workspace. The graph cache is configured separately at 128 MiB.

| Experiment and mode | Completed | Memory failures | Timeouts | Successes/s | Peak RSS MiB | Max tracked bytes |
|---|---:|---:|---:|---:|---:|---:|
| 1641 ID original | 23 | 1 | 5 | 1.358 | 226.67 | 1048576 |
| 1641 ID adaptive | 25 | 0 | 4 | 1.564 | 228.05 | 378648 |
| 1641 decode original | 22 | 1 | 6 | 1.080 | 228.52 | 1048576 |
| 1641 decode adaptive | 24 | 0 | 5 | 1.242 | 300.66 | 378648 |
| 1642 decode normal | 24 | 0 | 5 | 1.229 | 243.44 | 378648 |
| 1642 decode serial | 24 | 0 | 5 | 1.263 | 227.39 | 378648 |
| 1642 decode parallel | 24 | 0 | 5 | 1.267 | 192.42 | 378648 |

Compare modes within each build. Throughput charges all failed requests.
Each full mode ran once. The original 1641 modes use the prior routing policy
in the same binary. Adaptive gained 168 and 253 without losing any completions.
The 23 shared ID successes took 6798 vs 6957 ms combined, a 2.3% regression.
The 22 shared decode successes took 8229 vs 7544 ms. Decode RSS rose by
72.14 MiB. Distinguish whole-process RSS from peak tracked workspace.

All 1642 modes use adaptive routing. All missed 126, 151, 357, 435 and 144.
On six selected cases with reversed startup order and two repetitions,
parallel finished 10/12 at 0.835 successes/s vs normal 10/12 at 0.768.
Peak RSS was 227.44 vs 244.25 MiB, a smaller gap than in the full panel.
The 126-only panel completed 0/3, 2/3 and 0/3 with parallel batches of
256, 1024 and 4096. Every 126 cross trial timed out. A stable fix remains open.

## Verification

Run `python3 bench/vldb/check_group_routing.py` from the repository root.
The checker verifies the two observation files and matches successful
counts and digests against #832 by query and output path. In separate
60 s audit runs, all 13,879,437 decoded groups in each build matched sorted
HDT reference pairs byte for byte and reproduced the [published hashes](../embedded-star-groups-01/decoded.sha256).
Timed streams hash ordered IDs and counts. Partial results never count.
The delivered field can include an unflushed ID batch at timeout.
Decode time includes consumer work. Dictionary counters are enabled only
for audit and profile. They measure logical reads.

The 1641 file includes a prior-binary preflight (before), pilot, audit,
full and a seven-case ablation (ab). The 1642 file includes audit, full,
cross, batch and profile. See the [handoff](../../../docs/vldb/group-routing.md)
for implementation scope. These are observations from research builds.
Rerunning the experiments requires the local engine, workload and graph.
