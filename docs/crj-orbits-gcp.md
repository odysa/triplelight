# Where weighted orbit counts help

On a same-boot GCP comparison, the combined operator completed the
32,768-key chain at 1 MiB where compact counting failed. It also reduced
time on the functional and cyclic cases designed to stress repeated
predecessor discovery. The recovery-only arm beat the combined arm on
31 of 32 embedded orbit cases. The two nonempty WDBench overlaps showed
little reuse. The operator remains opt-in.

[Algorithm, bounds and before/after diagrams](crj-orbits.md) ·
[Independent billion-triple checks](crj-orbits.md#billion-triple-graph) ·
[Attempt ledger](../bench/results/crj-orbits/) ·
[Per-query times and failures](../bench/results/crj-orbits/summary.json) ·
[Ablations, tails and losses](../bench/results/crj-orbits/effects.json)

## What was compared

The historical reference is adf1826b from PR 467. The measured candidate
and driver are 01764bd6. The published source applies the operator to a
later main. These timings belong to the named builds. The most informative
comparison is within the candidate binary, switching only the requested
plan. The disabled candidate and historical reference remain in every
panel. No competing RDF engine ran in this experiment.

The same Linux boot, four worker threads, 512 MiB cache, disabled
statistics and 60 s timeout applied to both interfaces. One request ran
at a time. The reference built and verified each store. Its manifest
hash matched across memory caps and interfaces. The fixtures include

- 28 default cases on 6,772 triples, covering seven families, both
  directions and sizes 16 and 192.
- 32 orbit cases on 8,828 triples, covering eight families, both
  directions and the same sizes. These are targeted stress tests.
- Five pressure cases on 262,171 triples at size 32,768, forward only.

Each diagnostic pass used fresh workers. Each timing pass used two
rotations of a mirrored schedule. Per worker and query, one warmup
preceded three measured repetitions. Each case thus had 12 measurements
per arm, excluding four warmups. Only the pressure set was timed at
1 MiB. These are warm, serial synthetic measurements. There was no
operating-system cache eviction.

| Phase | Checked completions | Memory limits | Attempts |
| --- | ---: | ---: | ---: |
| Diagnostic | 2,212 | 128 | 2,340 |
| Warmup | 4,816 | 224 | 5,040 |
| Measured | 14,448 | 672 | 15,120 |
| **Total** | **21,476** | **1,024** | **22,500** |

Each completion matched the independent typed scalar from explicit
reachability. Both interfaces returned identical diagnostic outcomes,
routes and work counters after removing elapsed time. A refused operator
can still complete through a different route. The diagnostic checker
validates the physical strategy, probe and memory bounds, weighted
answer and logical posting volumes where applicable. Timed samples have
no operator log, so a diagnostic route is evidence from a separate pass.

## Matched times and coverage

Each ratio uses the median within a rotation followed by the median of
the two rotation medians for that query. The table gives the geometric
mean of compact time divided by combined time on their common complete
cases. Rust uses the embedded ID-worker timer. HTTP uses its request
timer. A value above one favors the combined operator. A win requires
a smaller per-case median. Rotation counts give wins, losses and changes
of sign or ties across the two rotations.

| Fixture and query cap | Interface | Completed compact / combined | Ratio | Wins / losses | Both rotations win / lose / mixed |
| --- | --- | ---: | ---: | ---: | ---: |
| Default 8 MiB | Rust | 28 / 28 | 1.646 | 18 / 10 | 12 / 5 / 11 |
| Default 8 MiB | HTTP | 28 / 28 | 1.260 | 13 / 15 | 8 / 6 / 14 |
| Orbit 8 MiB | Rust | 32 / 32 | 4.518 | 21 / 11 | 20 / 7 / 5 |
| Orbit 8 MiB | HTTP | 32 / 32 | 2.483 | 23 / 9 | 19 / 8 / 5 |
| Pressure 1 MiB | Rust | 4 / 5 | 1.459 | 4 / 0 | 4 / 0 / 0 |
| Pressure 1 MiB | HTTP | 4 / 5 | 1.368 | 4 / 0 | 3 / 0 / 1 |
| Pressure 8 MiB | Rust | 5 / 5 | 1.482 | 4 / 1 | 4 / 1 / 0 |
| Pressure 8 MiB | HTTP | 5 / 5 | 1.472 | 4 / 1 | 4 / 1 / 0 |

The chain at 1 MiB is a coverage gain. It contributes no timing ratio.
The per-key functional arm alone also recovers this case. Both historical
and disabled controls completed zero pressure cases at either cap.
At 1 MiB they completed 24 of 28 default cases and 18 of 32 orbit cases
per interface in diagnostics. All seven selected count policies completed
those two smaller sets. At 8 MiB the historical and disabled controls
completed both smaller sets. Against the historical reference, the
combined operator's ratios there were 14.862 and 16.546 in Rust, 3.076
and 5.059 over HTTP. These include the benefit of enabling sequence
counting itself.

The default result is sensitive to one family. Removing all four cycle
cases reduces its compact comparison to 1.088 in Rust and 1.001 over
HTTP. In the orbit fixture, removing any single family leaves at least
3.822 in Rust and 2.243 over HTTP. These are descriptive checks.
Two rotations on one boot cannot quantify machine-to-machine variation
or establish that synthetic families represent production frequencies.

## Which contribution matters

The table uses all 32 orbit cases at 8 MiB. Each row divides the first
arm's time by the second's. The two initial compact comparisons isolate
individual features. The other rows incrementally enable coverage,
singleton recovery and reciprocal sharing.

| Comparison | Rust | HTTP |
| --- | ---: | ---: |
| Compact / individual functional walks | 1.035 | 0.994 |
| Compact / reciprocal sharing | 1.004 | 1.001 |
| Individual / group coverage | 2.405 | 1.660 |
| Coverage / singleton recovery | 2.085 | 1.519 |
| Singleton recovery / combined | 0.870 | 0.991 |

The combined arm recorded 2,076 covered roots, eight recovered roots
and zero reciprocal roots here. Its additional reciprocal test yielded
no reused count. The embedded combined arm was slower than recovery
alone in 31 cases, 20 in both rotations. Its two aggregate ratios were
0.862 and 0.877. Across those 32 cases it issued only four additional
orbit probes in total. Six cases changed a non-time work counter.
The recordings do not isolate the cause of the remaining runtime loss.

The largest embedded regression relative to compact on the orbit
fixture was late-fork-192-reverse, from 0.1123 to 0.1649 ms.
Over HTTP it was cycle-gap-16-forward, from 0.5243 to 0.5940 ms.
The combined operator on the default fixture reused eight reciprocal
roots. On pressure it reused two at each cap. At 1 MiB, adding only
reciprocal sharing to compact gave ratios of 1.538 and 1.354 on four
common cases. A single policy does not win across all families.

## Tails and memory

Percentiles are nearest ranks on all measured completions for the arm.
Serial throughput divides successes by total measured wall time including
failures. High-water RSS is the maximum sampled process value including
warmups. The query cap is separate. The 1 MiB pressure comparison changes
the mix of completed queries, so its tails should be read with coverage.

| Fixture, interface | Plan | p50 / p95 / p99 ms | Successes/s | Peak RSS MiB |
| --- | --- | ---: | ---: | ---: |
| Default 8, Rust | Compact | 0.047 / 8.496 / 9.174 | 1,313 | 13.4 |
| Default 8, Rust | Combined | 0.045 / 0.084 / 0.105 | 8,077 | 15.2 |
| Default 8, HTTP | Compact | 0.421 / 9.116 / 9.267 | 886 | 25.2 |
| Default 8, HTTP | Combined | 0.410 / 0.503 / 0.900 | 2,033 | 25.1 |
| Orbit 8, Rust | Compact | 0.153 / 8.637 / 8.798 | 337 | 15.3 |
| Orbit 8, Rust | Combined | 0.091 / 8.608 / 8.882 | 1,374 | 13.4 |
| Orbit 8, HTTP | Compact | 0.558 / 9.416 / 9.528 | 289 | 27.3 |
| Orbit 8, HTTP | Combined | 0.472 / 9.416 / 9.689 | 893 | 27.3 |
| Pressure 1, Rust | Compact | 0.092 / 16.295 / 16.308 | 156 | 29.9 |
| Pressure 1, Rust | Combined | 1.877 / 8.202 / 8.680 | 320 | 19.4 |
| Pressure 1, HTTP | Compact | 0.954 / 17.145 / 17.302 | 135 | 71.9 |
| Pressure 1, HTTP | Combined | 2.409 / 8.949 / 9.119 | 276 | 30.9 |
| Pressure 8, Rust | Compact | 3.577 / 16.041 / 16.118 | 163 | 35.4 |
| Pressure 8, Rust | Combined | 1.831 / 7.936 / 8.106 | 332 | 19.4 |
| Pressure 8, HTTP | Compact | 4.066 / 16.914 / 17.006 | 145 | 59.0 |
| Pressure 8, HTTP | Combined | 2.394 / 8.967 / 9.071 | 277 | 31.1 |

The orbit p99 increased on both interfaces. The combined operator's
individually charged orbit scratch peaked at 336 bytes. Its scratch
plus any residual pivot buffer peaked at 5,488 bytes across these
fixtures. Neither number represents total memory per query.

## Reproduction and interpretation

Use the [driver and fixture commands](crj-orbits.md#reproduction) with
separate locked release builds. For an offline replay, run from the
repository root with the checked-in compressed attempts.

~~~sh
folder=bench/results/crj-orbits
python3 -B bench/vldb/crj/replay_campaign.py "$folder" | cmp - "$folder/summary.json"
python3 -B bench/vldb/crj/orbit_effects.py "$folder" | cmp - "$folder/effects.json"
~~~

The [build record](../bench/results/crj-orbits/provenance.json) pins
the driver, workers, source and original archive. The local billion-triple
test concerns three derived global counts. In the two cases with
nonempty overlap, the new operator saved fewer than 0.5% of induced
seeks while issuing more extra certificate probes than seeks saved.
There is no demonstrated billion-scale latency gain. This experiment
does not change graph storage, ingestion or the default execution policy.
