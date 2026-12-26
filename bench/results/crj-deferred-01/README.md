# Reordering paid ties in the common-goal reachability operator

This is a paired in-memory **work** experiment. All three schedules use the
same executable, fixed inputs, stable FIFO postings and comparison oracle.
The default query policy is unchanged. The fixtures bypass parsing, plan
selection, HTTP and persistent storage. No latency result follows from
these data.

## Reproduce

From the repository root with Python 3.11 or newer, run

```sh
sh bench/vldb/crj/composite/replay.sh
```

The [receipt](bundle/receipt.json) binds nine compressed streams. Replay
compares the ordered answer, edge and end events, skipped work, proof
decisions and logical meters to a set-based simulator that calculates
absolute prices. It also checks the per-job saving identity against the
captured control. Every schedule uses the same 14,184 cutoff positions
checked by two oracle implementations. The control must reproduce the
previously locked traces and answers byte for byte. The independent
[build descriptor](build.json) identifies the instrumented test at
`69c710e8a34e2ec705f1295d01d3acd21f1c2b85`. The release was compiled for
Apple silicon with Rust 1.100.0 and a fresh, locked target directory.
Follow the [release procedure](../../vldb/crj/composite/RELEASE.md) with
`--deferred` on both capture and verify to make a fresh matrix.
Do not reuse these digests for a different executable.

## Outcome

The [summary](summary.json) covers 18 graphs × 3 price pairs × 2 proof
rules × 2 directions × 2 inverse flags. Each arm has 432 of 432 completed
requests with zero errors, incorrect answers or refusals. No time or
memory limit was imposed. These are transformations of the same small
graphs. They are not independent performance samples.

| Schedule | Delivered events | Edge visits | START quotes | Weighted work | Cheaper | Equal | Costlier |
|---|---:|---:|---:|---:|---:|---:|---:|
| Control | 6,920 | 5,208 | 248 | 21,492 | — | — | — |
| Repeat tie | 6,892 | 5,192 | 144 | 21,452 | 28 | 404 | 0 |
| Both ties | 6,700 | 5,084 | 144 | 20,872 | 208 | 224 | 0 |

The price pairs differ across jobs. Sums are checksums of the assigned
units, with each price reported separately in the summary. Both new
policies still attain twice the single-plan optimum on some jobs.
The second policy skips 28 repeats and 192 first touches. It pays 24 of
the resulting claims later. Direct-proof work goes from 11,540 to
11,328, with meetings from 9,952 to 9,544. The largest observed memory
charge is 7,624 bytes for every schedule. That maximum hides regressions.
The both-ties schedule uses 8 more bytes in 48 requests and 136 more in
four. It uses less in 88 and ties in 292. These are operator charges,
not process RSS.

The [proof and interruption example](../../vldb/crj/composite/DEFERRED.md)
specify the units and comparator. In particular a zero-gap tie can spend
one full opposite step before advancing the selected prefix. No guarantee
is made for arbitrary cancellation, reordering, eviction or hardware
costs. The original quote counter excludes normal posting opens. An
implementation that merges all speculative lookups with ordinary opens
could erase the advantage in this counter. The instrumented clock fields
are retained for diagnosis. This single capture ran alongside local
builds and used a fixed schedule order. It cannot rank elapsed times.
