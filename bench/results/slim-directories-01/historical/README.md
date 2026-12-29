# Historical Slim prototype on Linux

This package covers the `slim322-src` prototype only. Project history records three `deslop-please` findings on that prototype. Treat these as historical measurements. The executable digests in [context.json](receipts/context.json) identify the measured binaries. No lint report or engine source is included.

**The offsets image saved 4.37% of logical storage. The pilot provided no consistent ingestion or query gain.** With the same offsets image and binary, requesting range reuse increased repeat-pass time by 12.73% in embedded Rust and 2.19% over HTTP.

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
| stock | 7,338,025 | 7,352,320 | 7.33277 | 2,613,547 | 174,501,888 |
| unset | 7,338,025 | 7,352,320 | 7.33277 | 2,645,360 | 176,730,112 |
| literal | 7,040,873 | 7,057,408 | 7.03583 | 2,593,373 | 180,830,208 |
| repeat | 7,016,865 | 7,032,832 | 7.01184 | 2,618,842 | 170,430,464 |
| offsets | 7,017,361 | 7,032,832 | 7.01233 | 2,587,020 | 170,582,016 |

Narrow literal directories accounted for 297,152 of the 320,664 bytes saved. Repeated POS entries saved another 24,008 bytes. Offsets cost 496 bytes. The primary offsets/unset geometric mean build-time ratio was **1.00257** with 6 of 10 blocks slower. Offsets/stock was 0.99830 with 5 of 10 slower.

The largest sampled temporary footprint was 26,823,122 logical bytes and 26,841,088 allocated bytes. Across 1,940 build samples, 10 file disappearances occurred during scans in 6 jobs. The records also preserve 655 verifier sample offsets. True instantaneous peaks remain uncertain.

## Range reuse on the same physical image

| API | Pass | Time ratio reuse/offsets | Slower blocks of 12 | Slower calls of 192 | p99 ratio | Time ratio reuse/stock |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Embedded | First | 0.99231 | 4 | 97 | 0.92929 | 1.00984 |
| Embedded | Repeat | 1.12729 | 8 | 116 | 1.15298 | 1.07201 |
| HTTP | First | 0.98805 | 3 | 100 | 0.99439 | 0.95350 |
| HTTP | Repeat | 1.02188 | 7 | 107 | 1.00566 | 0.97691 |

The small first-pass gains depended on a control query. When q15, a subject-only lookup, is omitted from the recorded sums, the first-pass ratios rise to 1.00346 embedded and 1.00328 HTTP. The repeat-pass losses survive omitting any single label. These are post hoc sensitivity checks. All primary estimates retain all 16 queries.

| API | Pass | Arm | p50 µs | p95 µs | p99 µs | Serial QPS |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| Embedded | First | offsets | 187.1 | 2,791.1 | 4,113.1 | 2,267 |
| Embedded | First | reuse | 201.3 | 2,798.3 | 3,822.2 | 2,290 |
| Embedded | Repeat | offsets | 30.1 | 343.5 | 404.8 | 13,135 |
| Embedded | Repeat | reuse | 31.9 | 378.7 | 466.7 | 11,640 |
| HTTP | First | offsets | 730.3 | 3,765.2 | 4,820.7 | 869 |
| HTTP | First | reuse | 771.4 | 3,721.2 | 4,793.6 | 880 |
| HTTP | Repeat | offsets | 453.0 | 840.3 | 1,000.2 | 1,987 |
| HTTP | Repeat | reuse | 470.9 | 851.4 | 1,005.9 | 1,938 |

All 144 prelaunch snapshot checks reported zero resident bytes. Startup and earlier requests can warm a first pass. Readiness observations ranged from 51.43 to 63.59 ms for embedded and 42.19 to 56.92 ms for HTTP. Maximum worker RSS was 57,991,168 bytes and 67,411,968 bytes respectively.

See the [complete six-arm summary](tables/summary.tsv), [all matched comparisons](tables/pairs.tsv), [worker clocks](tables/workers.tsv) and [methods and limits](METHODS.md). Ratios above one mean slower. The workload was fixed and synthetic. No default enablement follows from this pilot.
