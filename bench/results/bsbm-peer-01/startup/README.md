# Opening costs for the owned Rust comparison

The two TripleLight workload workers reported **603.087 and 621.757 ms** to open the database and wait for optimizer statistics. That occupied 70.27% and 70.66% of their respective process intervals. Oxigraph’s read-only open took 21.391 and 19.026 ms, or 1.44% and 1.34%. **These timers cover different operations.** They cannot isolate filesystem speed or the cost of computing statistics.

This secondary decomposition adds no starts to the paired BSBM Explore experiment. Each start used separate workers for two graph counts and 120 query calls. All eight gate calls and 480 owned-result calls matched. Pair 1 ran TripleLight then Oxigraph. Pair 2 reversed that order.

## Eight process intervals

All durations use milliseconds. Open preserves the observed log precision. Other table columns round to three decimals. [Exact reconciliation](reconciled.csv) includes the destructor time in nanoseconds.

| Pair | Engine | Worker | Calls | Open | Sum of query clocks | Residual | Process |
|---|---|---|---:|---:|---:|---:|---:|
| 1 | TripleLight | Probe | 2 | 622.248842 | 0.484 | 6.665 | 629.398 |
| 1 | TripleLight | Workload | 120 | 603.086761 | 234.449 | 20.551 | 858.217 |
| 1 | Oxigraph | Probe | 2 | 18.514665 | 7337.003 | 15.567 | 7371.087 |
| 1 | Oxigraph | Workload | 120 | 21.391406 | 1425.255 | 36.080 | 1482.987 |
| 2 | Oxigraph | Probe | 2 | 17.321806 | 7363.941 | 15.289 | 7396.553 |
| 2 | Oxigraph | Workload | 120 | 19.026266 | 1366.800 | 35.280 | 1421.250 |
| 2 | TripleLight | Probe | 2 | 604.119054 | 0.490 | 6.277 | 610.886 |
| 2 | TripleLight | Workload | 120 | 621.757373 | 237.303 | 20.795 | 879.986 |

In the two workload pairs, Oxigraph divided by TripleLight was 6.079 and 5.760 for the sums of 120 query clocks, versus 1.728 and 1.615 for entire worker intervals. These ratios weight labels by measured duration. The paired release compares warm medians per label. Keep the two count workers per pair separate from the workload workers.

## Clock boundaries

* **Fresh statistics.** The original collector created distinct `probe-db` and `owned-db` directories for TripleLight. It copied the immutable image to `base-0`, wrote `CURRENT` and supplied no sibling `stats-0.v1`. Each worker therefore paid for first-time statistics. The probe’s statistics were unavailable to the workload worker. The [separate six-block study](../../bsbm-peer-02/README.md) measures reopens with persisted statistics on another build. Oxigraph opened the same compacted image read-only in both workers. The operating-system cache was left in place. Copies, checks and probes can warm files.
* The outer driver starts a monotonic wall timer before launching the process and stops it on return from `wait4`. Preparing the store, copying the TripleLight base and checking image identity fall outside this interval.
* At revision `ca204fa03` both Rust workers load request text before the opening clock. In `examples/embedded_bench.rs` lines 65–73 the clock spans `Database::open` and polling `stats_ready` with 10 ms sleeps. This includes any delay before observing readiness. In `bench/vldb/oxigraph/src/main.rs` lines 80–82 it spans `Store::open_read_only`. A query’s first-call latency excludes opening.
* In `bench/vldb/passes.rs` lines 59–70 the query clock spans evaluation through owned materialization and row count. Export follows. A second timer measures destruction of each answer.
* For each worker, `residual_ns = process_ns − open_ns − query_ns − drop_ns`. The last two operands sum all calls. The residual covers work including process launch, request loading, export, bookkeeping and exit. It cannot measure any one component. Display precision does not imply nanosecond measurement accuracy. No cold-cache, concurrency, HTTP or extrapolated break-even conclusion follows.

## Replay

With Python 3.11 or newer, from this directory run the standard-library checks.

~~~sh
python3 -IB replay.py
python3 -IB test_replay.py -v
~~~

Supply a separately verified directory containing the owned numerical release and the independently retained digest of [observations.csv](observations.csv) for a stronger check.

~~~sh
python3 -IB replay.py --paired "$OWNED" --pin "$OBSERVATIONS_SHA256"
~~~

The optional comparison reconciles process and query clocks for all eight workers, plus destructor sums for the four workload workers. The paired release contains no separate opening timers or probe destructor clocks. Only the private receipt audit can authenticate these observations against the original stderr and stdout. This release contains no answers, query text or machine identifiers.
