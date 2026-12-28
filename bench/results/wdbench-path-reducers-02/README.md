# What changed after the path reducers merged?

On three expensive WDBench queries, first-pass time fell by a factor of
**39.55 in embedded Rust and 34.31 over HTTP** from #765 with the flag
absent to #766 with all three reducers. These are geometric means of
paired time ratios across six blocks. The same comparison on three short
controls showed increases of about 4.3% and 5.1% respectively.
The reducers remain opt-in.

One Linux boot, a 1,253,567,798-triple mapped store, six settings and six
paired blocks covered both APIs. Each timing worker ran six cases twice.
All 72 diagnostic and 864 timing assignments matched frozen references.
The [historical grades](../wdbench-path-reducers-01/answers/README.md)
use four direct Jena checks and two HDT supplements. Later references
leave those grades unchanged. The
[study design](records/README.md) describes selection, answer coverage,
budgets and API clocks. The diagnostic saw every expected admission and
no events on the controls. Timing had no dispatch trace.

## Results on merged builds

Divide the time on merged #765 with the flag absent by the time on
merged #766 with `TL_PATH_REDUCE=all`. Each ratio is the geometric mean
of six paired ratios of native time sums. Above one favors the reducers.
The first pass starts in a worker launched after the six store files
passed a zero-resident-page check. Startup and earlier requests can warm
the files. The repeat pass reuses the process.

| API | Pass | Three targets | Three controls | Slower controls | Over 1.5× slower |
| --- | --- | ---: | ---: | ---: | ---: |
| Rust IDs | First | 39.552 | 0.959 | 13/18 | 4/18 |
| Rust IDs | Repeat | 66.511 | 1.079 | 6/18 | 0/18 |
| HTTP | First | 34.313 | 0.951 | 12/18 | 2/18 |
| HTTP | Repeat | 65.802 | 1.126 | 4/18 | 0/18 |

[Individual results and ablations](records/RESULTS.md) include each
operator on its target, the unset build and omission ranges. The
[loss ledger](records/tables/regressions.tsv) retains 604 increases
in 1,728 comparisons including 39 over 1.5×. Several comparisons reuse
the same call. Selection used prior results. These six cases cannot
establish a corpus-wide gain.

### What the aggregate hides

All six first-pass control losses over 1.5× in the table occurred on
`paths/10`. Within #766, enabling the reducers added 2.715 ms on average
to that request in Rust and 2.193 ms over HTTP. Savings on the other two
controls offset those increases in the within-build sum. Comparing the
builds with the flag absent also shows a change in total control time.

On each API the request lost all four blocks after a costly target.
Those were also its four latest positions. The [control analysis](controls/README.md)
reconstructs earlier work and order from the public records. The
[registered crossover](controls/CROSSOVER.md) holds the position fixed and
varies the preceding request. Its [results](../wdbench-path-reducers-03/README.md)
show the first-probe costs and the full five-request session separately.

### Session cost and latency

These figures pool the six cases in their scheduled proportions.

| API | Build and flag | Verified requests/s | Max worker charge (GiB) | Repeat p50 (ms) | Repeat p95 (ms) | Repeat p99 (ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Rust IDs | #765 absent | 0.051 | 9.80 | 2.56 | 53,799 | 53,830 |
| Rust IDs | #766 all | 1.415 | 4.18 | 2.93 | 1,313 | 1,366 |
| HTTP | #765 absent | 0.051 | 10.05 | 4.65 | 54,159 | 54,341 |
| HTTP | #766 all | 1.410 | 4.23 | 3.64 | 1,299 | 1,330 |

[Throughput](records/tables/throughput.tsv) uses 72 verified calls per
row across both passes and the sum of outer session durations including
startup, checks and teardown. Cgroup peak bytes include file pages.
[Native percentiles](records/tables/latency.tsv) use nearest rank on
36 calls per row and pass. The p99 is the maximum. Rust repeat p50 rose
despite the large tail reduction.

## Check the public evidence

Run `bash check.sh` from this directory with Python 3.12 available as
`python3`, or set `PYTHON` to its executable. The check reconstructs both
analyses, the frozen schedule and the published tables. It uses only the
standard library and standard command-line utilities. The ledger contains
recorded answer grades. Independent re-execution or regrading requires
the original inputs and answer records. The public check cannot establish
machine or boot identity. We verified all 72 timing sessions
against the full schedule after losing the terminal connection to the
supervisor. Its original terminal status remains unavailable.

Before publication we corrected 18 counts in the
[pass comparison](controls/tables/switch.tsv). They used the first
control’s ratio for all three together. The reader now compares sums
by integer cross multiplication and checks the result independently
from raw observation clocks. The recorded calls, primary estimates and
frozen crossover design are unchanged.

The [earlier study](../wdbench-path-reducers-01/README.md) preserves a
blocked experiment and results on different revisions. Compare each
study within its own boot. Keep their observations separate.
