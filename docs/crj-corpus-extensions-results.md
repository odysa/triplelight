# Which path improvements survive answer and memory limits?

On a selected fifteen-query subgroup of WDBench, the integrated
producer completed **13 of 15** queries at the ordinary answer
limit. The control completed nine. Each result held for all four
scheduled repetitions on each interface. With expanded answer and
time budgets, both builds reproduced the 709,993-row HDT bag
for `c2rpqs/143`. One query, `c2rpqs/217`, still exceeded query
memory under every policy in these runs.

These are selected path queries from the
[earlier census](crj-corpus.md) and [four independent HDT evaluations](crj-corpus-extensions.md#inputs).
They cannot estimate the completion rate over the whole 2,658-query
corpus. Both interfaces ran on one Linux boot and the same
1,253,567,798-triple store. The frozen control was `198e5420` and
the candidate `ec899a32`. Disabled, auto and integrated select
different settings of that candidate binary. The
[protocol](crj-corpus-extensions.md) specifies the ordering, caps,
startup model and reconstruction commands.

[Full tables](../bench/results/crj-corpus/extensions/tables.md) ·
[Recomputed summary](../bench/results/crj-corpus/extensions/summary.json) ·
[Preserved interruption](../bench/results/crj-corpus/extensions/interrupted/summary.json)

## Accounting for failures

Of 850 assigned slots in eight complete schedules, 486 returned independent
typed matches, 332 hit the query memory limit and 16 timed out. Eight
embedded attempts exceeded the row cap and eight HTTP attempts exceeded the
byte cap. No worker cgroup recorded an OOM kill. The 94 scheduled workers
required 102 starts including replacements.

Across 425 corresponding embedded and HTTP assignments, 243 pairs returned
matching bags on both sides, totaling 2,574,589 rows per interface with
repeats. In eight slots the same large answer hit different caps. All
remaining pairs failed the same way. The earlier interrupted HTTP attempt
contributed no slots to those totals. Its 195 observed outcomes were
reproduced exactly. The other 45 dispositions remain unknown.

Four observed calls per ID do not provide four independent samples.
The tables report both mirrored blocks, every loss, the effect of
keeping one entire worker per arm, and the effect of dropping one
query. Server timing includes reading the response body. Rust
timing uses the embedded ID clock. Queries repeat in fixed order
with no explicit warmup. A reboot, OS cache reset or controlled
cold read is outside this design.

## Conditional latency

Only the same nine IDs completed in every timed slot of all four
arms. Each row below uses 36 complete calls. Percentiles are nearest
ranks. The p99 is the maximum. Exchange rate divides by the sum of
request wall times on these same IDs. It excludes launches and
does not estimate concurrent capacity.

| Interface | Arm | p50 ms | p95 ms | p99 ms | Exchanges/s | Peak MiB |
|---|---|---|---|---|---|---|
| Rust | main | 1,625.734 | 10,845.036 | 10,892.327 | 0.196 | 4,201.9 |
| Rust | integrated | 768.745 | 1,553.693 | 1,650.092 | 1.170 | 4,223.2 |
| HTTP | main | 1,861.893 | 11,193.332 | 11,772.626 | 0.190 | 4,337.9 |
| HTTP | integrated | 823.453 | 1,795.715 | 1,825.553 | 1.074 | 3,917.3 |

Peak MiB is the largest worker cgroup lifetime high-water mark for that
arm across all sixty timed assignments, including failures and restarts.
All request-level read counters for these four arms were zero. Process
caches and CPU history remain possible sources of variation.

The largest absolute gains were on `/125`, `/129`, `/132` and
`/133`. The [worker-history controls](crj-corpus-worker-age-results.md)
show why `/124`, which produces an empty bag, needs separate care.
It immediately follows `/143`. On the HTTP path, aborting a capped
response can give the next query a different worker history.
`/124` was slower on embedded IDs even when there were no restarts.

Under integrated execution the paired median for `/124` increased by 138.096
ms through HTTP and 6.593 ms through embedded Rust. In each HTTP repetition
it was the seventh request of the original control process and the first of
a replacement integrated process. Nine IDs per repetition had different HTTP
process histories across arms. The two embedded arms had the same positions.
This contrast is consistent with a history effect and does not identify its
cause.

## Isolating the effects

| Interface | Control/treatment | Block 0 | Block 1 | IDs faster of 9 | One-launch range |
|---|---|---|---|---|---|
| Rust | main/disabled | 0.991 | 1.001 | 2 | 0.970–1.022 |
| Rust | disabled/auto | 3.981 | 4.082 | 8 | 3.943–4.189 |
| Rust | auto/integrated | 1.061 | 1.146 | 5 | 1.027–1.179 |
| Rust | main/integrated | 4.186 | 4.682 | 8 | 4.006–4.795 |
| HTTP | main/disabled | 1.015 | 0.997 | 3 | 0.972–1.054 |
| HTTP | disabled/auto | 3.755 | 3.865 | 7 | 3.635–3.953 |
| HTTP | auto/integrated | 1.108 | 1.027 | 7 | 0.988–1.149 |
| HTTP | main/integrated | 4.222 | 3.958 | 8 | 3.811–4.402 |

On the common IDs, the expanded diagnostic logs show exactly one
change from auto to integrated traversal routing. For `/234`, auto
used 358 events. Integrated used support propagation from one seed
with 71 list probes. The two operations have different units. The
other eight common IDs retained matching event counts. The expanded
run also retained the same 647,158 events for `/143`. The normal
timing run deliberately omitted these traces.

The block ratios divide control by treatment and then take a geometric mean
over the same nine queries. Values above one favor treatment. The last
column uses one whole launch per arm in each block, giving eight ratios per
row. The same-binary disabled/auto gain is present in every launch pair. The
incremental auto/integrated timing change is much less stable. Dropping
`/234` leaves Rust block ratios of 0.993 and 1.020 and HTTP ratios of 1.043
and 0.972. One whole-launch choice already favors auto through HTTP with all
nine queries retained.

The clearest benefit of adding the two producers is the four new
answers. In the diagnostic isolation, both support variants
completed `/6`, `/152` and `/273`. The three closed-walk variants
completed `paths/201`. Their selected normalized work agreed exactly
with the corresponding producer in the integrated policy on both
interfaces. Each single-family variant still failed on the other
family. The diagnostic recovery targets were two empty results, a
1,445-row bag and a 92-row bag.

The scalar support arm made 1,235 list probes. Bit-parallel support
made 1,225. All ten saved probes came from `/273`. On `/152` the
1,194 seeds had no matching edges. On `/6` there was one seed and
no opportunity for batching across seeds.

Despite the reduction in probes, scalar/bit-parallel ratios on the three IDs
were 0.917 and 0.962 in Rust. All three paired medians rose by 0.037 to
0.606 ms. HTTP gave 0.901 and 1.051. Its paired medians fell by 0.075 and
0.343 ms on `/152` and `/273`, and rose by 0.131 ms on `/6`. This small
cohort provides no consistent latency advantage for batching.

All three closed-walk arms used 228,445 domain seeks to find 34,743
IDs. Filtering to cyclic vertices added 53,599 component-search
seeks but reduced enumerated prefixes from 18,587 to 92. The
internal-edge variant kept those same 92 vertices and 92 edges.
It reduced support seeks from 204 to 10 and removed the remaining
204 CRJ events. These reproduce the
[earlier operator counts](crj-closed.md) on this one query. Equal
edge counts leave cross-component pruning untested on this predicate.

On this one query the domain/components ratios were 1.041 and 1.032 in Rust
and 1.064 and 1.037 in HTTP. The paired median fell by 13.419 and 18.951 ms
respectively. Compared with the intermediate vertex filter, components saved
5.243 and 10.318 ms. The HTTP comparison to vertices reversed sign in the
first block, with a ratio of 0.997.

## Waiting for a complete answer

A raw request-time reduction can reflect an earlier error. For the
embedded control against integrated, the total wall difference over
60 assignments was −385.684 s. Four timeouts changing to row caps
accounted for −234.305 s. Neither arm returned a complete result on
those slots. The 36 paired successes accounted for −152.975 s.
Recovering sixteen answers from memory errors added 1.573 s. Four
continuing memory errors added 0.023 s.

The HTTP reduction of 387.598 s splits into 231.935 s from timeouts changing
to byte caps, 156.401 s from paired successes and 0.862 s from continuing
memory failures. Returning sixteen additional answers cost 1.600 s. The
incremental auto/integrated comparison illustrates the distinction
especially well. Returning more complete answers increased total request
wall time slightly on both interfaces.

For a complementary view, charge every failed request the entire
60 s horizon and a success its observed wall time up to that
horizon. This values an earlier error exactly like any other
failure. Allow any first request after launch to absorb unobserved
initialization time, with one shared budget per job. The
[sharp allocation bounds](crj-corpus-extensions.md#completion-under-uncertain-launch-costs)
hold the observed execution and restarts fixed.

| Interface | Control/treatment | Wall Δ s | Wait Δ s | Wait Δ with starts, s | Robust from ns |
|---|---|---|---|---|---|
| Rust | main/integrated | -385.684 | -1,111.346 | [-1,200.482, -1,022.211] | 463,814 |
| Rust | auto/integrated | +1.274 | -958.759 | [-1,047.895, -869.623] | 463,814 |
| HTTP | main/integrated | -387.598 | -1,114.663 | [-1,250.982, -978.344] | 1,052,123 |
| HTTP | auto/integrated | +1.393 | -958.801 | [-1,095.120, -822.482] | 1,052,123 |

Differences are treatment minus control, summed over 60 assigned calls. The
final column gives the first integer deadline in a continuous interval of
strict advantage through 60 s under every allowed overhead allocation. These
are descriptive bounds on the recorded requests. A new cancellation deadline
could alter the actual execution order.

The finite timings and sensitivity bounds justify further testing of
the integrated route. They leave the automatic selection rule and the
choice of scalar or bit-parallel support open. The smaller comparison
on `paths/201` cannot support a default policy for closed walks.
