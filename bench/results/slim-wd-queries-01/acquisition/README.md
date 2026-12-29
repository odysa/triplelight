# Compact WDBench directories opened faster, but requests often took longer

On a 1,253,567,798-triple graph, the compact reader and image were ready
about three quarters of a second sooner on a cold start. Both compact
configurations also had lower peak service memory. **Neither delivered a
general query speedup.** The counts workloads expose a tradeoff. Even when
a process finished both passes sooner thanks to faster startup, the queries
inside that process could take more time.

This registration ran on one Linux boot with optimizer statistics disabled
for all arms. The separate [statistics-enabled startup failure](../startup/README.md)
is retained. Only 36 original SELECTs were measured here. Another 280
statements were rewritten to count results. This experiment supplies no
full-corpus WDBench completion rate.

## What was compared

| Arm | Reader and image | Range reuse flag |
|---|---|---|
| S | Clean reader on stock V5 | Unset |
| O | Revision 5 reader on compact offsets | Unset |
| R | Same revision 5 reader on the same compact offsets | Enabled |

O/S compares the reader and layout together. R/O isolates the switch on the
compact image. R/S compares the entire intervention. There was no patched
reader on V5 or probe instrumentation in this run. No observed timing difference
can establish that the reuse route executed.

Each of six blocks per cohort compared all three arms in matched order.
Each service ran embedded Rust and loopback HTTP, each in a cold process
followed by a reopened process. Each process ran a fresh pass followed by
a repeat. All 144 processes finished their assigned calls. The two APIs
measure different work. [The method](METHOD.md) defines the exact clocks.

| Registered cohort | Calls | Reference agreements | Timeouts | Reference |
|---|---:|---:|---:|---|
| Mini, 36 original SELECTs | 5,184 | 5,184 | 0 | Mapped Jena typed bags |
| Counts, 280 transformed statements | 40,320 | 40,320 | 0 | HDT subject scans, exact typed integers |

## What improved

The [storage study](../../slim-directories-01/billion/README.md) measured
385,256,902 fewer logical bytes in the compact image. The same two image
digests apply here. The table reports median time to observed readiness,
including snapshot opening, followed by lifecycle calls per second over
both passes. Each entry lists **S / O / R** in that order.

| Cohort and API | Cold readiness, s | Cold lifecycle QPS | Reopen lifecycle QPS |
|---|---|---|---|
| Mini, Rust | 2.191 / 1.415 / 1.396 | 8.02 / 8.57 / 8.73 | 12.56 / 12.72 / 12.33 |
| Mini, HTTP | 2.189 / 1.431 / 1.413 | 8.04 / 8.57 / 8.46 | 12.14 / 12.08 / 12.41 |
| Counts, Rust | 2.163 / 1.404 / 1.395 | 82.64 / 89.11 / 89.77 | 103.53 / 99.19 / 99.22 |
| Counts, HTTP | 2.164 / 1.410 / 1.395 | 76.11 / 82.26 / 82.25 | 96.10 / 90.28 / 91.61 |

| Highest service memory, bytes | S | O | R |
|---|---:|---:|---:|
| Mini | 3,950,108,672 | 3,576,823,808 | 3,562,008,576 |
| Counts | 2,598,899,712 | 2,200,338,432 | 2,197,663,744 |

The peaks include the controller and charged file cache. Child peak RSS
did not always fall. For example, the counts cold HTTP maximum was higher
in both compact arms. The highest individual worker RSS was 2,878,976,000
bytes. No service reported memory-limit events or out-of-memory kills at
the 12 GiB limit with swap disabled.

The campaign lasted 1,508.264 seconds including service preparation and
intervening checks. Final accounting recorded 58,357 files, 261,860,166
logical bytes and 484,401,152 allocated bytes of campaign output. The
largest observed charge before scratch cleanup was 484,388,864 bytes.
These observations do not capture transient disk high-water marks.

## Where the comparison reverses

The primary measure is the geometric mean of six matched block time ratios
on the same ordered statements. **Above one means slower.** Each cohort has
eight separate cells, from the two APIs, two startup conditions and two
passes. Each range below shows the minimum and maximum across those cells.
The cells share data and process state.

| Cohort | Contrast | Range of time ratios | Slower cells |
|---|---|---:|---:|
| Mini | O/S | 0.987–1.060 | 7 of 8 |
| Mini | R/O | 0.961–1.034 | 4 of 8 |
| Mini | R/S | 0.974–1.061 | 6 of 8 |
| Counts | O/S | 1.021–1.113 | 8 of 8 |
| Counts | R/O | 0.963–1.031 | 3 of 8 |
| Counts | R/S | 1.039–1.081 | 8 of 8 |

For example, in the counts cold HTTP fresh pass, R/S was 1.053 even though
the pooled p99 ratio was 0.660. Tail quantiles and total service demand
can move in opposite directions. Once reopened, both compact arms also lost
lifecycle throughput to S on counts in both APIs. Mini had smaller and less
consistent differences. The [complete tables](RESULTS.md) preserve the
regressions, call and case losses, three reversal pairs, API leads,
leave-one-block ranges, diagnostic controls, memory and per-file cache state.

## Why the largest counts win needs a control

The 112 counts cases without a written direct predicate–object pattern
consumed **92.56% to 99.77% of request time** across individual passes.
The four analogous mini cases consumed at most 2.97%. The number of queries
that mention a feature can therefore be a poor guide to how much elapsed
time it could possibly save.

On reopened HTTP counts repeats, R/O was 0.9625. Suppose the switch could
change only requests with written direct patterns. Even allowing all 168
of those requests to finish instantly, with other times held fixed, the
ratio could fall only to 0.9696. The control cases alone measured 0.9620.
This rules out explaining the entire observed gain by faster direct requests
alone. Cross-request effects, work outside the written patterns and normal
run variation remain possible. One of the three reversal pairs lost time
despite the favorable six-block mean.

The appropriate decision for these cohorts is to keep the feature opt-in.
A stronger follow-up would add a patched reader on the stock image and
vary process lifetime on the same rosters. That would separate reader
changes from layout changes and measure how quickly any opening advantage
is consumed. Reuse activation would need separate diagnostics.

## Verify without access to the private workload

Run in this directory with Python 3.12 or 3.14 and the standard library.
No engine, server or network is needed.

```sh
python3.12 -IBS -Werror verify.py
python3.12 -IBS -Werror tests.py
```

Inspect the paired request times, registered summary or supplementary
controls on standard output. The last command also compares digests against
the neighboring storage release.

```sh
python3.12 -IBS -Werror verify.py --pairs
python3.12 -IBS -Werror verify.py --registered
python3.12 -IBS -Werror verify.py --diagnostics
python3.12 -IBS -Werror verify.py --prior ../../slim-directories-01
```

The offline check replays anonymized measurements and recorded comparisons.
The [audit description](METHOD.md#chain-of-evidence) distinguishes private
answer decoding from public replay. No third-party queries or responses
are included.
