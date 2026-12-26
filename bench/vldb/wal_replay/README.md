# Foreground reads during WAL updates and compaction

On the linked fixture, B had a lower absolute overlapping p99 than A in
four of four adjacent write pairs and three of four compaction pairs.
B also started from a faster baseline. Its median block **relative**
p99 multiplier was higher for both operations. The original pilot failed
its overlap requirement. Neither tail comparison is reported for that pilot.

These are two historical calibrations of the experimental Q67 build. The
package replays their measurements offline. It does not run a database.

## Reproduce

Run in this directory with Python 3.12 and the standard library. Choose a
fresh output directory for every invocation. Replay verifies the graph
hashes by streaming the deterministic fixture into SHA-256 in memory.

```sh
python3.12 -B -W error -m unittest -v test_replay
python3.12 -B -W error replay.py --study links16 --out linked-report
python3.12 -B -W error replay.py --out both-reports
```

The tests and links16 command return 0. The last command returns **1**
because it retains the verified, ineligible pilot. This is also the expected
status for `--study pilot`. Status 2 indicates invalid evidence or an output
failure. Stdout is JSON. The combined invocation regenerates the original
two-schedule `endpoints.json` byte for byte.

* `summary.json` gives eligibility, reasons, denominators, build costs and
  separate absolute and normalized results for each eligible schedule.
* `links16/p99_pairs.csv` gives each adjacent comparison, including both
  baselines, overlap counts, absolute differences and multipliers.
  `p99_blocks.csv` groups the same processes by ABBA block.
  `operating_points.csv` gives per-arm medians of process p50, p95 and p99.
* Both folders contain `active_processes.csv` and `build_and_space.csv`.
  The original `coverage.json` and `reduction.json` are reproduced exactly
  for each schedule. These diagnostics include the pilot's raw window
  percentiles. Its paired comparisons are null. No pilot tail table is emitted.

The [integrity notes](INTEGRITY.md) give the original and public hashes,
export procedure, pseudonym transformation and limits of offline verification.

## Scope and workload

Both schedules used revision `a95d90d391b1e7301bb6f389ec0053b24130f59e`.
A used the ordinary dictionary (`TL_VALUE_IDS=0`), B inline source IDs
(`TL_VALUE_IDS=source`). All other engine switches prefixed `TL_` or
`TRIPLELIGHT_` were cleared. The same binary and embedded driver ran two
ABBA blocks on one arm64 macOS host with 10 reported CPUs, two engine
threads, four disk orders, a 256 MiB cache and a 30 s query deadline.
Each trial built a fresh store. Both the per-process timeout and the
outer collector watchdog were 1,800 s.

Each store had 100,000 item scores (`i mod 1024`) and two integer scores
per editable subject for 1,000 subjects. Each of 1,000 transactions removed
the two old scores and inserted two distinct lexical forms of the same
negative integer, such as `-1` and `-01`. The pilot had 102,000 triples.
For links16, each item `i` also linked to
`(i + floor(j * 100000 / 17)) mod 100000` for `j` from 1 through 16.
The additional 1,600,000 IRI triples used a separate predicate. The score
queries and edits were unchanged. These extra links changed the store,
its working set and the duration of background work.

The foreground SELECT counts and sums scores in [32, 64), with expected
count 3,136 and sum 148,960. The audit SELECT returns the 2,000 out-of-range
terms before and after edits. Each schedule includes four Jena ARQ 5.4.0
reference responses across the two queries and two graph states. Replay
checks term identity and multiplicity against independently generated
answers, including the leading zeroes.

Each store ran four separate processes in order, scan, WAL, compact and
reopen. Each opened the store, made a first read, audited it and collected
300 baseline reads. WAL and compact also ran a single closed-loop reader
against one writer, followed by an audit and 300 post-operation reads.
WAL had 1,000 calls per trial and compact had one. Overlap requires a
strictly positive intersection with a recorded worker call. Endpoint
contact contributes nothing. A read straddling multiple calls counts once.
Gaps between updates and the subsequent statistics wait do not extend
the calls.

## Every attempt

| Schedule | Stores | Stage processes | Foreground | Audit | WAL | Compact | Total calls | Tail gate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Pilot | 8 | 32 | 23,462 | 48 | 8,000 | 8 | 31,518 | Ineligible |
| Links16 | 8 | 32 | 27,142 | 48 | 8,000 | 8 | 35,198 | Eligible |

All calls completed. Both schedules had zero timeouts, OOMs, errors, wrong
answers, late completed reads and unstarted stages. All concurrent reads
intersected a call. Each schedule also had eight completed builds and four
Jena invocations. The table counts each observed engine read or worker call
once. It excludes builds, opening and statistics activity, and Jena.
The foreground column includes overlap reads.

The strict gate requires at least 300 completed baseline reads and 300
completed overlap reads in **each** of 16 active processes, alongside a
qualified lifecycle with clean, timely calls. The pilot had 1,044–1,110 WAL
overlaps per process. Compaction overlaps, in execution order, were
45, 62, 62, 44, 45, 62, 61 and 45. All eight compaction windows fell short.
The pilot remains ineligible for both tail comparisons. The linked
schedule is a separate calibration.

## Individual absolute and normalized p99

Use the nearest rank, sorted duration at zero-based index `(99*n-1)//100`
for `n` completed reads. Write `o` for this process's overlap p99 in ms,
`b` for its baseline p99, and `r = o/b`. Absolute B/A is `o_B/o_A`.
Normalized B/A is `r_B/r_A`. Values below one favor B in the respective
unit. All calculations use unrounded observations.

The following adjacent AB and BA pairs are descriptive. Trial numbers
are zero-based. Each baseline contains 300 reads. Δ is B minus A for
overlap p99. Only the final column uses normalization.

| Work | A/B trial | Overlaps A/B | A base → overlap ms | B base → overlap ms | Δ µs | Absolute B/A | Normalized B/A |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| WAL | 0/1 | 1024/1068 | 4.182458 → 5.740292 | 3.795750 → 5.478209 | −262.083 | 0.954343 | 1.051571 |
| WAL | 3/2 | 1019/1087 | 3.965041 → 5.831166 | 3.730500 → 5.517875 | −313.291 | 0.946273 | 1.005766 |
| WAL | 4/5 | 1014/1078 | 4.272250 → 5.737375 | 3.715333 → 5.572125 | −165.250 | 0.971198 | 1.116777 |
| WAL | 7/6 | 1018/1079 | 4.068083 → 5.824125 | 3.591042 → 5.478084 | −346.041 | 0.940585 | 1.065534 |
| Compact | 0/1 | 523/560 | 5.648041 → 5.939667 | 5.376083 → 5.531667 | −408.000 | 0.931309 | 0.978421 |
| Compact | 3/2 | 521/558 | 5.383208 → 5.637417 | 5.365541 → 5.642125 | +4.708 | 1.000835 | 1.004131 |
| Compact | 4/5 | 526/555 | 5.687417 → 5.738375 | 5.363625 → 5.574875 | −163.500 | 0.971508 | 1.030156 |
| Compact | 7/6 | 522/558 | 5.611250 → 5.676208 | 5.289125 → 5.608250 | −67.958 | 0.988028 | 1.048202 |

The historical comparison first takes the median of the two `r` values
in each arm of an ABBA block. It divides B's median by A's, then takes
the median of the two block ratios. The added absolute summary uses the
same rule with `o`. Neither statistic pools reads or takes a median of
the four adjacent ratios.

| Work | Absolute B/A by block | Absolute median | Normalized B/A by block | Historical normalized median |
| --- | --- | ---: | --- | ---: |
| WAL | 0.950276, 0.955776 | 0.953026 | 1.027878, 1.090336 | 1.059107 |
| Compact | 0.965165, 0.979723 | 0.972444 | 0.991249, 1.039190 | 1.015220 |

The historical normalized p95 ratios were 1.044707 for WAL and 0.986979
for compaction. At p99 the compaction blocks disagree on the direction
of the normalized effect. Two blocks on one host and differing overlap
counts support a description of these runs only. They establish neither
a general improvement in tail protection nor an independent replication.

## Space and build tradeoffs

The links16 medians below use all four stores in each arm. Database
sizes sum file lengths at the stated checkpoints.

| Metric | A | B |
| --- | ---: | ---: |
| Initial bytes | 19,847,033 | 28,816,315 |
| Initial bytes per triple | 11.661 | 16.931 |
| Initial SPO bytes | 5,309,601 | 14,235,693 |
| Sampled peak allocated build bytes | 37,404,672 | 48,115,712 |
| Peak build RSS bytes | 93,028,352 | 92,626,944 |
| Build triples per second | 2,707,708 | 2,669,743 |
| Database after WAL, bytes | 20,285,028 | 29,254,310 |
| Database after compaction, both generations, bytes | 39,671,534 | 57,667,378 |
| Database after reopen, bytes | 19,824,508 | 28,851,070 |

SPO grew by 8,926,092 bytes out of an initial increase of 8,969,282.
This identifies the file carrying most of the increase. These data alone
cannot isolate an encoding mechanism. The WAL file itself was 433,346
bytes after writes in every trial of both schedules and empty after
compaction. Reopen removed the obsolete base generation.

Build allocation was sampled every 25 ms. Allocated bytes use filesystem
block counts times 512, including directories and counting each device
and inode once. Database checkpoints follow process exit. There is no
measurement of peak WAL or compaction space, allocation per WAL file,
in-flight footprint, device traffic, crash recovery or tail latency under
open-loop arrivals. `endpoints.json` leaves those footprint fields null.
