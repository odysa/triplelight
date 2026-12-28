# What changed when CRJ ran across WDBench?

**Four queries explain about 89% of the net time saved on verified answers.**
On the same binary, enabling competitive reachability joins (CRJ) with
saturated meeting reduced the sum of verified latencies by 10.54% in
embedded Rust and 11.47% over loopback HTTP. Verified p95 rose on both
interfaces. The option stays off by default.

![Six full WDBench sweeps, separated by interface and source](wdbench-full.svg)

This run used 1,253,567,798 mapped Wikidata triples on one Linux host.
Every configuration attempted all 2,658 queries once. The same 1,252
completed each time (47.10%). The same 1,236 matched registered typed
answer references (46.50%). Another 16 have
[secondary HDT agreements](secondary/NOTE.md). Their timings stay outside
the verified comparison. The other 1,406 attempts in each sweep remain in
the [service analysis](SERVICE.md).

## Three comparisons

| Arm | Engine source | Configuration |
| --- | --- | --- |
| M | [Earlier main at #752](https://github.com/odysa/triplelight/commit/b034a321791328c1872c5d1307038f3c7e1ab5b2) | Default |
| N | [Trial source](https://github.com/odysa/triplelight/commit/b8cd36fbbc74c0f92179d58b2c06029b666e69ac) | Default |
| S | Same executable as N within each API | `TL_CRJ=saturated-meeting` |

The registered M/S ratio of sums was 1.137× for Rust IDs and 1.102× for
HTTP. M/N compares results between the two stock runs, including
source drift and run order. N/S holds the binary fixed. It measures
enabling CRJ together with its meeting strategy. All three arms used
the trial driver. Neither control ran ordinary meeting.

## Why the aggregate can mislead

- Removing `c2rpqs/125`, `129`, `132` and `133` leaves N/S at 1.013×
  for Rust and 1.015× for HTTP. M/S falls to 1.030× and 0.985×. These
  four cases form the prespecified overlap of the CRJ and ID tail panels.
  They returned 830 rows in total per sweep.
- S won 564 and lost 672 matched Rust comparisons against N. HTTP gave
  610 wins and 626 losses. The strict 1.5× screen found 74 gains and
  119 losses for Rust, 42 gains and 38 losses for HTTP. Marginal p99
  improved on both. The [interval analysis](WINDOWS.md) tests contiguous deletions.
  A single measurement per cell cannot estimate
  run-to-run variation.
- Verified throughput rose 3.34% for Rust and 4.12% for HTTP against N.
  Incomplete attempts contributed over half of each driver-time saving.
  One timeout became a faster refusal in both APIs.
- The separate 82-query diagnostic recorded eligible work on ten queries
  in each API. Private traces recorded no saturation. One over-cap query
  accounted for 587,628 of 605,223 posting events in each API. Diagnostics
  establish neither operator selection in the timed sweeps nor an
  independent benefit from saturation.

## Reproduce the analysis

From this directory, use Bash and CPython 3.12 with the standard library.
Use fresh filenames for the optional exports.

```sh
bash check.sh
python3 -IBS replay.py > wd-crj-score.json
python3 -IBS tables.py --tsv > wd-crj-attempts.tsv
```

[Results](RESULTS.md) include both latency distributions, throughput,
strict comparisons, failure transitions and diagnostic counts.
[Protocol and disclosure](PROTOCOL.md) describe what the replay can
verify. [The roster](cases.tsv) and compact ledger retain all 16,620
assignments including the gate and the diagnostic sessions.
