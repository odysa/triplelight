# Expanded policy controls on WDBench

The expanded policy X returned **seven more independently verified answers** than P on each interface. All seven were memory refusals under P. No verified answer was lost. Both interfaces had higher median and p99 latency on the common matches. Six controls changed together, so this comparison cannot attribute a gain to any individual operator.

## Evidence and replay

Run from the repository root using Bash and Python 3.11 or later.

```sh
bash bench/vldb/wdbench/w1_replay.sh
bash bench/vldb/wdbench/w4_replay.sh
```

The scripts verify [the earlier comparison](../wd-linux-full-01/README.md), [the 30-case gate](gate/roster.json), [the full roster](full/roster.json), all compressed archives and the reports below. The gate repeats cases from full and contributes no rows to its statistics.

* [Full results](review/results.md) include raw outcomes, the slowest regressions and separate clocks. [All 2,658 dispositions](full/dispositions.tsv) and [the shape breakdown](full/shapes.json) retain every attempted query.
* [Policy history](history/review.md) compares verified membership across eight runs. It keeps W1 A to P and W4 P to X distinct. Across the two P controls the verified IDs were identical for each interface.
* [Guard diagnostics](guards.md) come from a separate follow-up with plan tracing. They cannot supply a timing or operator activation count for W4.

## Scope

A single Linux x86-64 boot ran P IDs, X IDs, X HTTP and P HTTP in that order on the [verified import](../wd-linux-import-01/README.md) of 1,253,567,798 triples. Both policies used worker revision `83eafe4243f60b9a3620b5d4ee3261bd68a6db89`. Each sweep had its own 12 GiB cgroup, a 6 GiB cache, four Rayon threads and a 1 GiB query budget. Cold residency was checked before each sweep. Each interface has one ordered comparison. The results describe these runs, with possible position and cache effects.

Each arm attempted all 2,658 queries. X verified 1,246 against the 1,249 primary references, completed another 16 typed answers without a primary reference, and retained 1,396 other outcomes. The 16 answers agreed with later independent HDT commitments in every run. Their labels and the timing cohort remain frozen.

On the 1,239 paired primary matches the embedded Rust sum fell from 361.912 to 323.734 seconds and the loopback HTTP sum from 333.707 to 301.017 seconds. Sorting each interface by the larger of the two latencies and dropping the slowest 13 pairs leaves savings of only 0.870 and 0.335 seconds, respectively. That sensitivity check leaves the full results intact. X took over 1.5 times P on 144 embedded and 60 HTTP matches. The [matched analysis](review/summary.json) retains the omitted IDs, denominators and sensitivity checks. Both complete series remain in the archives.

## Commitments and reproduction

The [collection protocol](../../vldb/wdbench/expanded.md) describes the inputs and controls. Reproduction of the historical worker requires the original binary digests and the sources used for collection. A fresh collection needs its own source digest, output directory and registration.

| Commitment | SHA or SHA-256 |
| --- | --- |
| Collector revision | `2fe693511208e551342840e67dbc6b570ee99dda` |
| Collector source digest | `cc91d7340ccad7c86b2ac8728429a996798c97cde4f3b1208e57b659ae22b7e1` |
| Gate roster | `fbb003f49fe6b1fe718067535b958444f8d8bf1a6906fc0f8f70ea1cf30af4bc` |
| Full roster | `2b2d424935a607008f7fc2326065ab51841d16f385f1e0c6059b7b3a779cd004` |

The historical digest covers several scripts that later changed. The replay accepts that exact historical digest and reconstructs the original settings. Fresh capture and packing require the current collector digest. The public roster binds the archive bytes, registration, query membership, cache observations and commitments to the private reports. It does not independently prove the history of the physical hardware or the source-to-binary relationship.
