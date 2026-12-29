# Slim revision 5 replication on Linux

This package covers a separately measured candidate revision. Its build label is revision 5. The executable digests in [context.json](receipts/context.json) identify the binaries. The treatment names refer to this campaign only. The release includes no engine source or lint report.

**The offsets image saved 4.37% of logical storage and took 4.14% longer to build than the unset control.** Requesting range reuse reduced both embedded time ratios but raised HTTP p99 by 13.58% on first passes and 7.77% on repeats. Relative to stock, HTTP time increased on both passes.

## Verify offline

Run from this directory with Python 3.12 and its standard library. The replay checks the file manifest, all response bytes, the independent ARQ receipts and every result table.

```sh
python3.12 -IBS -Werror replay.py
python3.12 -IBS -Werror tests.py -v
python3.12 -IBS -Werror jena/tests.py -v
```

All **50 scheduled builds and 50 verifications** succeeded. All 72 sessions passed, with 4,608 of 4,608 completed calls and 8,928 ordered answer rows matching the independent full-graph reference. There were no timeouts, retries, missing response bodies or grading failures. All 72 planned HTTP shutdowns are retained.

## Building 1,000,717 distinct triples

| Arm | Logical bytes | Allocated bytes | Logical B/triple | Median triples/s | Max build RSS, bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| stock | 7,338,025 | 7,352,320 | 7.33277 | 2,637,550 | 181,047,296 |
| unset | 7,338,025 | 7,352,320 | 7.33277 | 2,584,486 | 185,016,320 |
| literal | 7,040,873 | 7,057,408 | 7.03583 | 2,514,658 | 178,798,592 |
| repeat | 7,016,865 | 7,032,832 | 7.01184 | 2,662,822 | 178,851,840 |
| offsets | 7,017,361 | 7,032,832 | 7.01233 | 2,579,602 | 176,463,872 |

Narrow literal directories accounted for 297,152 of the 320,664 bytes saved. Repeated POS entries saved another 24,008 bytes. Offsets cost 496 bytes. The primary offsets/unset geometric mean build-time ratio was **1.04141** with 7 of 10 blocks slower. Offsets/stock was 1.05613 with 6 of 10 slower.

The largest sampled temporary footprint was 26,823,122 logical bytes and 26,841,088 allocated bytes. Across 1,964 build samples, 22 file disappearances occurred during scans in 13 jobs. The records also preserve 672 verifier sample offsets. True instantaneous peaks remain uncertain.

## Range reuse on the same physical image

| API | Pass | Time ratio reuse/offsets | Slower blocks of 12 | Slower calls of 192 | p99 ratio | Time ratio reuse/stock |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Embedded | First | 0.97465 | 4 | 86 | 0.99072 | 0.99049 |
| Embedded | Repeat | 0.97637 | 5 | 84 | 0.92423 | 0.92469 |
| HTTP | First | 1.01367 | 9 | 95 | 1.13576 | 1.00364 |
| HTTP | Repeat | 0.95276 | 4 | 80 | 1.07774 | 1.01002 |

The primary embedded ratios depend on leading API order. In the six embedded-first blocks they are 0.93596 and 0.92874 for the first and repeat passes. In the six HTTP-first blocks they are 1.01494 and 1.02646. Leading API and sequence reversal changed together, so this split cannot identify a cause. Omitting any single query from the recorded sums preserves the direction of all four full-panel comparisons. These are post hoc checks. All primary estimates retain all 16 queries.

| API | Pass | Arm | p50 µs | p95 µs | p99 µs | Serial QPS |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| Embedded | First | offsets | 196.0 | 2,782.6 | 4,054.4 | 2,245 |
| Embedded | First | reuse | 193.1 | 2,858.5 | 4,016.8 | 2,306 |
| Embedded | Repeat | offsets | 29.9 | 303.9 | 443.4 | 12,858 |
| Embedded | Repeat | reuse | 30.5 | 299.2 | 409.8 | 13,222 |
| HTTP | First | offsets | 741.6 | 3,942.1 | 4,250.1 | 882 |
| HTTP | First | reuse | 728.8 | 3,949.1 | 4,827.1 | 872 |
| HTTP | Repeat | offsets | 468.5 | 876.1 | 1,026.6 | 1,873 |
| HTTP | Repeat | reuse | 437.4 | 844.6 | 1,106.4 | 1,989 |

All 144 prelaunch snapshot checks reported zero resident bytes. Startup and earlier requests can warm a first pass. Readiness observations ranged from 51.25 to 64.05 ms for embedded and 41.45 to 56.23 ms for HTTP. Maximum worker RSS was 56,037,376 bytes and 67,403,776 bytes respectively.

See the [complete six-arm summary](tables/summary.tsv), [all matched comparisons](tables/pairs.tsv), [worker clocks](tables/workers.tsv) and [methods and limits](METHODS.md). Ratios above one mean slower. The workload was fixed and synthetic. No default enablement follows from this pilot.
